from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github/scripts/wait-for-ci-passed.sh"
COMMIT_SHA = "d9d552bba52f3967ff17f930a98ffeae51ed5a19"


class WaitForCiPassedTests(unittest.TestCase):
    def run_gate(self, responses: list[str], *, max_attempts: int = 4):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            bin_dir = temp / "bin"
            bin_dir.mkdir()
            response_file = temp / "responses.json"
            response_file.write_text(json.dumps(responses), encoding="utf-8")
            calls_file = temp / "calls.txt"

            gh = bin_dir / "gh"
            gh.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os\n"
                "from pathlib import Path\n"
                "calls = Path(os.environ['GH_CALLS_FILE'])\n"
                "count = int(calls.read_text() or '0') if calls.exists() else 0\n"
                "responses = json.loads(Path(os.environ['GH_RESPONSES_FILE']).read_text())\n"
                "print(responses[min(count, len(responses) - 1)])\n"
                "calls.write_text(str(count + 1))\n",
                encoding="utf-8",
            )
            gh.chmod(0o755)
            sleep = bin_dir / "sleep"
            sleep.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
            sleep.chmod(0o755)

            env = os.environ.copy()
            env.update(
                {
                    "PATH": f"{bin_dir}:{env['PATH']}",
                    "GITHUB_REPOSITORY": "sainibhaowal/AverQel",
                    "GH_TOKEN": "test-token",
                    "GH_CALLS_FILE": str(calls_file),
                    "GH_RESPONSES_FILE": str(response_file),
                    "CI_PASSED_MAX_ATTEMPTS": str(max_attempts),
                    "CI_PASSED_POLL_INTERVAL_SECONDS": "0",
                }
            )
            result = subprocess.run(
                ["bash", str(SCRIPT), COMMIT_SHA],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            calls = int(calls_file.read_text()) if calls_file.exists() else 0
            return result, calls

    def test_waits_until_ci_passed_succeeds(self):
        result, calls = self.run_gate(
            ["missing\t", "in_progress\t", "completed\tsuccess"]
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, 3)
        self.assertIn(f"CI Passed succeeded for {COMMIT_SHA}", result.stdout)

    def test_fails_when_ci_passed_completes_unsuccessfully(self):
        result, calls = self.run_gate(["completed\tfailure"])

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, 1)
        self.assertIn("completed with result: failure", result.stdout)

    def test_fails_after_wait_limit_when_ci_check_never_appears(self):
        result, calls = self.run_gate(["missing\t"], max_attempts=2)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, 2)
        self.assertIn("Timed out waiting for CI Passed", result.stdout)


if __name__ == "__main__":
    unittest.main()
