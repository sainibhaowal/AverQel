from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.unit_no_db


def _yaml(path: Path) -> dict:
    return yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def _workflow() -> dict:
    return _yaml(ROOT / ".github/workflows/deploy-vps.yml")


def _all_steps(workflow: dict) -> list[dict]:
    return [step for job in workflow["jobs"].values() for step in job["steps"]]


def test_deploy_runs_directly_from_current_main_without_inputs() -> None:
    workflow = _workflow()
    assert not workflow["on"]["workflow_dispatch"]
    resolve = workflow["jobs"]["resolve-source"]["steps"]
    resolve_script = next(
        step["run"]
        for step in resolve
        if step.get("name") == "Resolve current main version and build metadata"
    )

    assert 'test "$GITHUB_REF" = "refs/heads/main"' in resolve[0]["run"]
    assert 'SHA="$(git rev-parse HEAD)"' in resolve_script
    assert 'MAIN_SHA="$(git rev-parse FETCH_HEAD)"' in resolve_script
    assert 'if [[ "$SHA" != "$MAIN_SHA" ]]' in resolve_script
    assert 'bash .github/scripts/wait-for-ci-passed.sh "$SHA"' in resolve_script
    assert 'RELEASE_VERSION="v0.0.0-main.${SHA:0:12}"' in resolve_script
    assert "release_version=$RELEASE_VERSION" in resolve_script

    workflow_text = (ROOT / ".github/workflows/deploy-vps.yml").read_text(encoding="utf-8")
    assert "release_tag" not in workflow_text
    assert "${{ inputs." not in workflow_text

    names = [step.get("name") for step in _all_steps(workflow)]
    assert (
        names.index("Publish tested images to GHCR")
        < names.index("Recheck main immediately before deployment")
        < names.index("SSH deploy without touching VPS-owned files")
    )
    recheck = next(
        step["run"]
        for step in _all_steps(workflow)
        if step.get("name") == "Recheck main immediately before deployment"
    )
    assert "git fetch origin main --no-tags --force" in recheck
    assert 'CURRENT_MAIN_SHA="$(git rev-parse FETCH_HEAD)"' in recheck
    assert 'if [[ "$CURRENT_MAIN_SHA" != "$EXPECTED_SHA" ]]' in recheck


def test_frontend_image_is_built_and_verified_for_the_selected_sha() -> None:
    workflow_text = (ROOT / ".github/workflows/deploy-vps.yml").read_text(encoding="utf-8")
    assert "secrets.GITHUB_TOKEN" not in workflow_text
    assert "GIT_VERSION=${{ needs.resolve-source.outputs.release_version }}" in workflow_text
    assert "GIT_SHA=${{ needs.resolve-source.outputs.sha }}" in workflow_text
    assert "org.opencontainers.image.revision" in workflow_text
    assert "/app/.next/server /app/.next/static" in workflow_text
    assert "docker inspect averqel-frontend --format" in workflow_text
    assert "/app/public/dashboard/deployment/$SHA.json" in workflow_text
    assert (
        'PUBLIC_FRONTEND_MANIFEST_URL="${PUBLIC_ORIGIN_BASE}/dashboard/deployment/${SHA}.json"'
        in workflow_text
    )
    assert "PUBLIC_FRONTEND_STATUS=" in workflow_text
    assert "FRONTEND_RELEASE_MANIFEST=" in workflow_text
    assert """grep -Fq '"git_sha":"'"$SHA"'"'""" in workflow_text
    public_api_check = workflow_text.split('PUBLIC_RESPONSE="$(curl', 1)[1].split(
        "# The public origin root", 1
    )[0]
    assert "grep -Eq" in public_api_check
    assert '"git_sha"' in public_api_check
    assert '"$SHA"' in public_api_check
    assert 'PUBLIC_ORIGIN_BASE="${PUBLIC_ORIGIN%/}"' in workflow_text
    assert '"git_sha"' in workflow_text
    dockerfile = (ROOT / "frontend/Dockerfile").read_text(encoding="utf-8")
    assert "public/dashboard/deployment/${GIT_SHA}.json" in dockerfile

    caddy = (ROOT / "backend/ops/caddy/Caddyfile").read_text(encoding="utf-8")
    assert "@appPaths path /auth /auth/* /dashboard /dashboard/*" in caddy


def test_production_frontend_has_a_compose_readiness_check() -> None:
    compose = _yaml(ROOT / "backend/docker-compose.prod.yml")
    healthcheck = compose["services"]["frontend"]["healthcheck"]

    assert healthcheck["test"][0:3] == ["CMD", "node", "-e"]
    assert "http://127.0.0.1:1030/" in healthcheck["test"][3]
    assert healthcheck["start_period"] == "30s"
    assert healthcheck["retries"] == "12"


def test_minio_uses_pullable_silo_image_with_existing_data_contract() -> None:
    for relative_path in ("backend/docker-compose.prod.yml", "backend/docker-compose.yml"):
        compose = _yaml(ROOT / relative_path)
        minio = compose["services"]["minio"]
        assert minio["image"] == "pgsty/silo:RELEASE.2026-10-26T00-00-00Z"
        assert "minio/minio" not in minio["image"]
        assert minio["command"] == 'server /data --console-address ":9001"'
        assert "minio_data:/data" in minio["volumes"]
        assert "http://localhost:9000/minio/health/live" in " ".join(minio["healthcheck"]["test"])


def test_cleanup_waits_for_public_frontend_manifest_and_never_prunes_volumes_or_images() -> None:
    workflow = _workflow()
    deploy = next(
        step["with"]["script"]
        for step in _all_steps(workflow)
        if step.get("name") == "SSH deploy without touching VPS-owned files"
    )

    assert (
        deploy.index("PUBLIC_FRONTEND_MANIFEST_URL=")
        < deploy.index("--remove-orphans")
        < deploy.index("docker image rm")
    )
    assert '"$PUBLIC_ORIGIN/"' not in deploy
    assert '"$PUBLIC_FRONTEND_MANIFEST_URL"' in deploy
    for forbidden in (
        "docker system prune",
        "docker builder prune",
        "docker image prune",
        "docker volume prune",
    ):
        assert forbidden not in deploy


def test_deployment_shell_scripts_parse() -> None:
    workflow = _workflow()
    scripts = [
        step["run"]
        for step in _all_steps(workflow)
        if step.get("name")
        in {
            "Resolve current main version and build metadata",
            "Smoke-test built image contents",
            "Recheck main immediately before deployment",
        }
    ]
    scripts.append(
        next(
            step["with"]["script"]
            for step in _all_steps(workflow)
            if step.get("name") == "SSH deploy without touching VPS-owned files"
        )
    )

    assert len(scripts) == 4
    for script in scripts:
        result = subprocess.run(
            ["bash", "-n"], input=script, capture_output=True, check=False, text=True
        )
        assert result.returncode == 0, result.stderr
