#!/usr/bin/env python3
"""Resumably populate the multilingual Query tsvector in bounded transactions."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.documents.services.query_search_index import (
    backfill_query_search_vectors_batch,
)
from app.platform.database.session import get_engine


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        required=True,
        choices=("development", "staging", "production", "test"),
        help="Must match AKS_ENV for the database connection used by this process.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=250,
        help="Rows per transaction (1-5000; default: 250).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write missing search vectors. Without this flag, only report counts.",
    )
    return parser.parse_args()


def main() -> int:
    args = _arguments()
    environment = os.getenv("AKS_ENV", "development").strip().lower()
    if environment != args.target:
        print(
            f"Refusing target mismatch: --target={args.target}, AKS_ENV={environment}.",
            file=sys.stderr,
        )
        return 2
    if not 1 <= args.batch_size <= 5000:
        print("--batch-size must be between 1 and 5000.", file=sys.stderr)
        return 2

    # Use the configured app engine; never accept database credentials in argv.
    engine = get_engine()
    url = make_url(str(engine.url))
    target_db = f"{url.host or 'local-socket'}/{url.database or '(default)'}"

    def prepare_maintenance_transaction(connection) -> None:  # type: ignore[no-untyped-def]
        connection.execute(text("SET LOCAL ROLE aks_app"))
        connection.execute(text("SELECT set_config('app.tenant_id', 'bypass', true)"))
        connection.execute(
            text(
                "SELECT set_config('statement_timeout', '30s', true), "
                "set_config('lock_timeout', '10s', true)"
            )
        )

    try:
        with engine.connect() as connection:
            with connection.begin():
                prepare_maintenance_transaction(connection)
                missing = int(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM document_chunks "
                            "WHERE search_vector_simple IS NULL"
                        )
                    ).scalar_one()
                )
        print(f"Target: {args.target} ({target_db}); rows needing backfill: {missing}.")
        if not args.apply:
            print("Read-only check complete. Pass --apply to write in bounded batches.")
            return 0

        updated = 0
        batches = 0
        after_id = None
        while True:
            with engine.connect() as connection:
                with connection.begin():
                    prepare_maintenance_transaction(connection)
                    after_id, batch_count = backfill_query_search_vectors_batch(
                        connection,
                        after_id=after_id,
                        batch_size=args.batch_size,
                    )
            updated += batch_count
            if batch_count == 0:
                break
            batches += 1
            if batches % 20 == 0:
                print(
                    f"Backfilled {updated} rows across {batches} batches.", flush=True
                )

        with engine.connect() as connection:
            with connection.begin():
                prepare_maintenance_transaction(connection)
                remaining = int(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM document_chunks "
                            "WHERE search_vector_simple IS NULL"
                        )
                    ).scalar_one()
                )
        print(f"Updated: {updated}; rows still missing: {remaining}.")
        return 0 if remaining == 0 else 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
