from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.unit_no_db


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _workflow(relative: str) -> dict:
    return yaml.load(_read(relative), Loader=yaml.BaseLoader)


def _steps(relative: str) -> list[dict]:
    return [step for job in _workflow(relative)["jobs"].values() for step in job.get("steps", [])]


def test_ci_has_parallel_gates_and_one_required_aggregate() -> None:
    workflow = _workflow(".github/workflows/ci.yml")
    jobs = workflow["jobs"]
    assert "pull_request" in workflow["on"]
    assert "merge_group" in workflow["on"]
    assert jobs["ci-passed"]["if"] == "always()"
    assert set(jobs["ci-passed"]["needs"]) == set(jobs) - {"ci-passed"}
    for name, job in jobs.items():
        if name != "ci-passed":
            assert "needs" not in job, name
    assert "matrix:" in _read(".github/workflows/ci.yml")
    assert "CI Passed" in _read(".github/workflows/ci.yml")


def test_release_please_opens_reviewed_release_pr_from_main() -> None:
    workflow = _workflow(".github/workflows/release-please.yml")
    text = _read(".github/workflows/release-please.yml")
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert "push" not in workflow["on"]
    assert "checks" not in workflow["permissions"]
    assert "refs/heads/main" in text
    assert "wait-for-ci-passed.sh" not in text
    assert "if" not in workflow["jobs"]["release-please"]
    assert "googleapis/release-please-action@v5" in text
    assert "release-please-config.json" in text
    assert ".release-please-manifest.json" in text
    assert "secrets.RELEASE_PLEASE_TOKEN" in text
    assert workflow["permissions"]["contents"] == "write"
    assert workflow["permissions"]["pull-requests"] == "write"
    assert workflow["permissions"]["issues"] == "write"
    # Tag and GitHub Release creation are delegated to Release Please; the
    # workflow must not mint versions, push tags, or push to main itself.
    # The per-version changelog job may only push notes commits to the
    # release-please PR branch.
    assert "gh release create" not in text
    assert "git tag" not in text
    assert "git push --tags" not in text
    assert "refs/tags" not in text
    assert "git push origin main" not in text
    assert "per-version-changelog" in workflow["jobs"]
    assert "write-version-changelog.py" in text


def test_desktop_artifacts_are_separate_and_upload_only_to_existing_release() -> None:
    workflow = _workflow(".github/workflows/release-artifacts.yml")
    text = _read(".github/workflows/release-artifacts.yml")
    assert set(workflow["on"]["workflow_dispatch"]["inputs"]) == {"tag"}
    assert "gh release view" in text
    assert "gh release upload" in text
    assert "gh release create" not in text
    assert "git push" not in text
    assert "CI Passed" in text


def test_vps_deployment_is_manual_and_revalidates_the_current_main_sha() -> None:
    workflow = _workflow(".github/workflows/deploy-vps.yml")
    text = _read(".github/workflows/deploy-vps.yml")
    assert "workflow_dispatch" in text
    assert not workflow["on"]["workflow_dispatch"]
    assert 'SHA="$(git rev-parse HEAD)"' in text
    assert 'MAIN_SHA="$(git rev-parse FETCH_HEAD)"' in text
    assert 'if [[ "$SHA" != "$MAIN_SHA" ]]' in text
    assert "wait-for-ci-passed.sh" in text
    assert "CI Passed" in _read(".github/scripts/wait-for-ci-passed.sh")
    assert "Publish tested images to GHCR" in text
    assert "Recheck main immediately before deployment" in text
    assert "Automatic rollback" in text
    assert "secrets.GITHUB_TOKEN" not in text
    assert "${{ inputs." not in text


def test_release_shell_steps_parse() -> None:
    for relative in (
        ".github/workflows/ci.yml",
        ".github/workflows/release-please.yml",
        ".github/workflows/release-artifacts.yml",
        ".github/workflows/deploy-vps.yml",
    ):
        for step in _steps(relative):
            script = step.get("run")
            if not script:
                continue
            result = subprocess.run(["bash", "-n"], input=script, text=True, capture_output=True)
            assert result.returncode == 0, f"{relative}: {step.get('name')}\n{result.stderr}"


def test_local_hook_helpers_exist_and_parse() -> None:
    for relative in (
        ".github/scripts/install-pre-push-hook.sh",
        ".github/scripts/pre-push-checks.sh",
        ".github/scripts/run-backend-gate.sh",
        ".github/scripts/wait-for-ci-passed.sh",
    ):
        path = ROOT / relative
        assert path.exists()
        result = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        assert result.returncode == 0, f"{relative}: {result.stderr}"
