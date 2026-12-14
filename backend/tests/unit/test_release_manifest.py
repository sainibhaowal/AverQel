from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / ".github/scripts/create-artifact-manifest.py"
TARGETS = {
    "linux-x64": ".AppImage",
    "linux-arm64": ".AppImage",
    "linux-x64-deb": ".deb",
    "linux-arm64-deb": ".deb",
    "linux-x64-rpm": ".rpm",
    "linux-arm64-rpm": ".rpm",
    "windows-x64": ".exe",
    "windows-arm64": ".exe",
    "macos-x64": ".dmg",
    "macos-arm64": ".dmg",
    "macos-universal": ".dmg",
}


def _assets(directory: Path, omit: str | None = None) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for target, suffix in TARGETS.items():
        if target != omit:
            (directory / f"{target}-AverQel{suffix}").write_bytes(
                f"artifact:{target}".encode()
            )


def _run(directory: Path, *, tag: str = "v1.2.13", sha: str = "a" * 40):
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--tag",
            tag,
            "--source-sha",
            sha,
            "--artifact-dir",
            str(directory),
            "--output",
            str(directory / "manifest.json"),
        ],
        capture_output=True,
        check=False,
        text=True,
    )


def test_manifest_contains_each_target_hash_and_source_provenance(
    tmp_path: Path,
) -> None:
    _assets(tmp_path)
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["tag"] == "v1.2.13"
    assert manifest["source_sha"] == "a" * 40
    assert {asset["target"] for asset in manifest["artifacts"]} == set(TARGETS)
    for asset in manifest["artifacts"]:
        expected = f"artifact:{asset['target']}".encode()
        assert asset["sha256"] == hashlib.sha256(expected).hexdigest()
        assert asset["bytes"] == len(expected)


def test_manifest_rejects_noncanonical_tag_and_commit_sha(tmp_path: Path) -> None:
    _assets(tmp_path)
    assert "canonical vMAJOR.MINOR.PATCH" in _run(tmp_path, tag="1.2.13").stderr
    assert "full lowercase commit SHA" in _run(tmp_path, sha="a" * 39).stderr


def test_manifest_rejects_incomplete_or_duplicate_target_assets(tmp_path: Path) -> None:
    missing_dir = tmp_path / "missing"
    _assets(missing_dir, omit="macos-x64")
    assert "release asset set mismatch" in _run(missing_dir).stderr

    duplicate_dir = tmp_path / "duplicate"
    _assets(duplicate_dir)
    (duplicate_dir / "macos-x64-second.dmg").write_bytes(b"duplicate")
    assert "duplicate asset for target macos-x64" in _run(duplicate_dir).stderr


def test_artifact_workflow_uses_manifest_validator_and_preserves_release_assets() -> (
    None
):
    workflow = (ROOT / ".github/workflows/release-artifacts.yml").read_text()
    assert "create-artifact-manifest.py" in workflow
    assert "SHA256SUMS-${TAG}.txt" in workflow
    assert "gh release upload" in workflow
    build_targets = {
        entry["target"]
        for entry in yaml.safe_load(workflow)["jobs"]["build"]["strategy"]["matrix"][
            "include"
        ]
    }
    assert build_targets == {
        "linux-x64",
        "linux-arm64",
        "windows-x64",
        "windows-arm64",
        "macos-x64",
        "macos-arm64",
        "macos-universal",
    }
    assert (
        "linux AppImage deb rpm --x64"
        in (ROOT / "applications/desktop/package.json").read_text()
    )
    assert (
        "linux AppImage deb rpm --arm64"
        in (ROOT / "applications/desktop/package.json").read_text()
    )
    assert "release-semantic.yml" not in workflow


def test_desktop_pnpm_approves_only_the_reviewed_installer_build_script() -> None:
    policy = (ROOT / "applications/desktop/pnpm-workspace.yaml").read_text()
    assert yaml.safe_load(policy) == {
        "packages": ["."],
        "allowBuilds": {"electron-winstaller": True},
    }
