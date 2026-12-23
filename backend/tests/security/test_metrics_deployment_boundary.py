from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit_no_db

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def test_public_gateways_block_the_unauthenticated_prometheus_route() -> None:
    for filename in ("Caddyfile", "Caddyfile.localprod"):
        config = (BACKEND_ROOT / "ops" / "caddy" / filename).read_text()
        assert re.search(
            r"@metrics\s+path\s+/api/v1/metrics\s+handle @metrics\s+\{\s*respond 403\s*\}",
            config,
        )


def test_api_metrics_port_is_internal_in_production_and_loopback_in_development() -> None:
    production = (BACKEND_ROOT / "docker-compose.prod.yml").read_text()
    production_api = re.search(
        r"^  api:\n(?P<service>.*?)(?=^  frontend:)", production, flags=re.MULTILINE | re.DOTALL
    )
    assert production_api is not None
    assert '    expose:\n      - "1000"' in production_api.group("service")
    assert "    ports:" not in production_api.group("service")

    development = (BACKEND_ROOT / "docker-compose.yml").read_text()
    development_api = re.search(
        r"^  api:\n(?P<service>.*?)(?=^  [a-z][a-z0-9_-]*:|^volumes:)",
        development,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert development_api is not None
    assert '      - "127.0.0.1:1000:1000"' in development_api.group("service")


def test_local_https_gateway_accepts_the_localhost_browser_origin() -> None:
    config = (BACKEND_ROOT / "ops" / "caddy" / "Caddyfile.localprod").read_text()

    assert re.search(
        r"https://\{\$AVERQEL_DOMAIN\},\s+https://localhost,\s+https://127\.0\.0\.1\s+\{",
        config,
    )


def test_local_gateway_routes_main_app_public_assets_to_docker_frontend() -> None:
    config = (BACKEND_ROOT / "ops" / "caddy" / "Caddyfile.localprod").read_text()

    app_paths = re.search(
        r"@appPaths path (?P<paths>[^\n]+)\n\s*handle @appPaths\s+\{\s*reverse_proxy frontend:1030",
        config,
    )
    assert app_paths is not None
    assert "/" not in app_paths.group("paths").split()

    frontend_assets = re.search(
        r"@frontendAssets path (?P<paths>[^\n]+)\n\s*handle @frontendAssets\s+\{\s*reverse_proxy frontend:1030",
        config,
    )
    assert frontend_assets is not None
    paths = frontend_assets.group("paths")
    assert '"/AverQel Logo/*"' in paths
    assert '"/DeepSpace Logo/*"' in paths
    assert "/aevora/*" in paths
    assert "/brand/AverQel_Text.svg" in paths
    assert "/brand/AverQel_Animated_Letters.svg" in paths
    assert "/favicon.ico" in paths
    assert "/icon.svg" in paths

    web_assets = re.search(
        r"@webAssets path /web-assets/\*\n\s*handle @webAssets\s+\{\s*reverse_proxy host\.docker\.internal:1035",
        config,
    )
    assert web_assets is not None
    assert re.search(r"handle\s+\{\s*reverse_proxy host\.docker\.internal:1035", config)
