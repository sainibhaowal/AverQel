import pathlib
import unittest

import yaml


class ReleaseArtifactsContractTests(unittest.TestCase):
    def test_desktop_pnpm_approves_only_the_reviewed_installer_build_script(self):
        policy = yaml.safe_load(pathlib.Path('applications/desktop/pnpm-workspace.yaml').read_text())
        self.assertEqual(policy, {
            'packages': ['.'],
            'allowBuilds': {'electron-winstaller': True},
        })

    def test_matrix_covers_all_supported_targets(self):
        workflow = yaml.safe_load(
            pathlib.Path(".github/workflows/release-artifacts.yml").read_text()
        )
        matrix = workflow["jobs"]["build"]["strategy"]["matrix"]["include"]
        targets = {entry["target"] for entry in matrix}
        self.assertEqual(
            targets,
            {
                "linux-x64",
                "linux-arm64",
                "windows-x64",
                "windows-arm64",
                "macos-x64",
                "macos-arm64",
                "macos-universal",
            },
        )
        runners = {entry["target"]: entry["runner"] for entry in matrix}
        self.assertEqual(runners["linux-x64"], "ubuntu-24.04")
        self.assertEqual(runners["linux-arm64"], "ubuntu-24.04-arm")
        self.assertEqual(runners["windows-arm64"], "windows-11-arm")
        self.assertEqual(runners["macos-x64"], "macos-15-intel")
        self.assertEqual(runners["macos-arm64"], "macos-14")

    def test_workflow_stamps_release_version_and_declares_unsigned_macos(self):
        text = pathlib.Path(".github/workflows/release-artifacts.yml").read_text()
        self.assertIn("--config.extraMetadata.version=", text)
        self.assertIn("NEXT_PUBLIC_APP_VERSION: ${{ inputs.tag }}", text)
        self.assertIn("xattr -cr /path/to/App.app", text)
        self.assertIn("notarization are required", text)
        self.assertIn("gh release upload", text)


if __name__ == "__main__":
    unittest.main()
