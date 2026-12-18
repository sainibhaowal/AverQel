import json
import importlib.util
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
VALIDATOR_PATH = ROOT / ".github/scripts/validate-release-metadata.py"
SPEC = importlib.util.spec_from_file_location(
    "release_metadata_validator", VALIDATOR_PATH
)
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


class ReleasePleaseContractTests(unittest.TestCase):
    def test_workflow_runs_official_action_manually_from_ci_green_main(self):
        workflow = yaml.safe_load(
            (ROOT / ".github/workflows/release-please.yml").read_text()
        )
        triggers = workflow.get("on", workflow.get(True))
        self.assertEqual(set(triggers), {"workflow_dispatch"})
        self.assertEqual(workflow["permissions"]["checks"], "read")
        self.assertEqual(workflow["jobs"]["release-please"]["timeout-minutes"], 130)
        self.assertNotIn("if", workflow["jobs"]["release-please"])
        self.assertEqual(workflow["permissions"]["contents"], "write")
        self.assertEqual(workflow["permissions"]["pull-requests"], "write")

        steps = workflow["jobs"]["release-please"]["steps"]
        names = [step.get("name") for step in steps]
        self.assertLess(
            names.index("Require protected main"),
            names.index("Run the official Release Please action"),
        )
        self.assertLess(
            names.index("Wait for CI Passed on the selected main commit"),
            names.index("Run the official Release Please action"),
        )
        action = next(
            step
            for step in steps
            if step.get("uses") == "googleapis/release-please-action@v5"
        )
        self.assertEqual(action["uses"], "googleapis/release-please-action@v5")
        self.assertEqual(
            action["with"]["token"],
            "${{ secrets.RELEASE_PLEASE_TOKEN || github.token }}",
        )
        self.assertEqual(action["with"]["config-file"], "release-please-config.json")
        self.assertEqual(
            action["with"]["manifest-file"], ".release-please-manifest.json"
        )
        self.assertIn(
            "wait-for-ci-passed.sh", "\n".join(step.get("run", "") for step in steps)
        )

    def test_workflow_adds_per_version_changelog_to_release_pr(self):
        workflow = yaml.safe_load(
            (ROOT / ".github/workflows/release-please.yml").read_text()
        )
        job = workflow["jobs"]["per-version-changelog"]
        self.assertEqual(job["needs"], "release-please")
        text = (ROOT / ".github/workflows/release-please.yml").read_text()
        self.assertIn("write-version-changelog.py", text)
        self.assertIn("release-please--branches--", text)
        self.assertIn('git push origin "HEAD:${BRANCH}"', text)

    def test_config_uses_existing_release_tag_and_cumulative_changelog(self):
        config = json.loads((ROOT / "release-please-config.json").read_text())
        manifest = json.loads((ROOT / ".release-please-manifest.json").read_text())
        package = config["packages"]["."]
        self.assertEqual(package["release-type"], "simple")
        self.assertEqual(package["changelog-path"], "VERSION/CHANGELOG.md")
        self.assertEqual(package["version-file"], "VERSION/VERSION.txt")
        self.assertFalse(config["include-component-in-tag"])
        self.assertTrue(config["include-v-in-tag"])
        version = (ROOT / "VERSION/VERSION.txt").read_text().strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertEqual(manifest, {".": version})
        self.assertIn(f"## [{version}]", (ROOT / "VERSION/CHANGELOG.md").read_text())
        self.assertTrue(
            any(
                section["type"] == "security" and not section["hidden"]
                for section in package["changelog-sections"]
            )
        )

    def test_release_metadata_validator_accepts_version_only_update(self):
        version = VALIDATOR.validate_release_metadata(
            [
                ".release-please-manifest.json",
                "VERSION/VERSION.txt",
                "VERSION/CHANGELOG.md",
                "VERSION/v1.7.0.md",
            ],
            '{".": "1.7.0"}',
            "1.7.0\n",
            "# Changelog\n\n## [1.7.0](release-link) (2026-12-12)\n\n### New Features\n\n- Add voice search.\n",
        )
        self.assertEqual(version, "1.7.0")

    def test_release_metadata_validator_rejects_code_or_inconsistent_version(self):
        valid_manifest = '{".": "1.7.0"}'
        valid_changelog = "# Changelog\n\n## [1.7.0] (2026-12-12)\n\n- Change\n"
        with self.assertRaisesRegex(ValueError, "non-release files"):
            VALIDATOR.validate_release_metadata(
                ["VERSION/VERSION.txt", "frontend/app/page.tsx"],
                valid_manifest,
                "1.7.0",
                valid_changelog,
            )
        with self.assertRaisesRegex(ValueError, "does not match"):
            VALIDATOR.validate_release_metadata(
                ["VERSION/VERSION.txt"], valid_manifest, "1.8.0", valid_changelog
            )

    def test_release_metadata_validator_rejects_mismatched_per_version_file(self):
        valid_manifest = '{".": "1.7.0"}'
        valid_changelog = "# Changelog\n\n## [1.7.0] (2026-12-12)\n\n- Change\n"
        with self.assertRaisesRegex(ValueError, "VERSION/v1.7.0.md"):
            VALIDATOR.validate_release_metadata(
                ["VERSION/VERSION.txt", "VERSION/v1.8.0.md"],
                valid_manifest,
                "1.7.0",
                valid_changelog,
            )
        with self.assertRaisesRegex(ValueError, "non-release files"):
            VALIDATOR.validate_release_metadata(
                ["VERSION/VERSION.txt", "VERSION/notes.md"],
                valid_manifest,
                "1.7.0",
                valid_changelog,
            )


if __name__ == "__main__":
    unittest.main()
