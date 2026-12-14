"""Guard the branch-protection aggregation contract."""

import pathlib
import unittest

import yaml


class CIContractTests(unittest.TestCase):
    def test_code_pr_gates_and_release_metadata_gate_are_aggregated(self):
        workflow = yaml.safe_load(pathlib.Path(".github/workflows/ci.yml").read_text())
        # PyYAML 1.1 parses the unquoted GitHub Actions key 'on' as True.
        triggers = workflow.get("on", workflow.get(True))
        self.assertIn("pull_request", triggers)
        self.assertIn("merge_group", triggers)
        self.assertEqual(triggers["push"]["branches"], ["main"])
        self.assertNotIn("paths", triggers["pull_request"] or {})
        jobs = workflow["jobs"]
        gate = jobs["ci-passed"]
        self.assertEqual(gate["name"], "CI Passed")
        self.assertEqual(set(gate["needs"]), set(jobs) - {"ci-passed"})
        self.assertEqual(
            jobs["release-metadata"]["name"], "Release metadata validation"
        )
        self.assertIn(
            "startsWith(github.head_ref, 'release-please--branches--')",
            jobs["release-metadata"]["if"],
        )
        self.assertIn("RELEASE_METADATA_ONLY", gate["steps"][0]["env"])
        self.assertIn(
            "{'release-metadata'} if release_metadata_only", gate["steps"][0]["run"]
        )
        # Code gates remain parallel; only the aggregate waits for them.
        for name, job in jobs.items():
            if name != "ci-passed":
                self.assertNotIn("needs", job, name)
        self.assertEqual(gate["if"], "always()")
        for name in (
            "workflow-validation",
            "backend-quality",
            "backend-tests",
            "frontend",
            "browser",
            "desktop",
        ):
            self.assertIn("release-please--branches--", jobs[name]["if"])


if __name__ == "__main__":
    unittest.main()
