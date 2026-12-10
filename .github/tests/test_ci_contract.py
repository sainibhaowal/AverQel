"""Guard the branch-protection aggregation contract."""
import pathlib
import unittest

import yaml


class CIContractTests(unittest.TestCase):
    def test_safety_uses_a_separate_environment(self):
        workflow = yaml.safe_load(pathlib.Path('.github/workflows/ci.yml').read_text())
        steps = workflow['jobs']['backend-quality']['steps']
        setup = next(step for step in steps if step.get('name') == 'Install Safety in an isolated environment')
        self.assertEqual(setup['if'], "matrix.gate == 'safety'")
        self.assertIn('python -m venv "$RUNNER_TEMP/safety-venv"', setup['run'])
        safety_step = next(step for step in steps if step.get('name') == 'Run backend gate')
        self.assertIn('"$RUNNER_TEMP/safety-venv/bin/safety" check', safety_step['run'])

    def test_every_gate_is_required_and_no_path_filter_skips_ci(self):
        workflow = yaml.safe_load(pathlib.Path('.github/workflows/ci.yml').read_text())
        # PyYAML 1.1 parses the unquoted GitHub Actions key 'on' as True.
        triggers = workflow.get('on', workflow.get(True))
        self.assertIn('pull_request', triggers)
        self.assertIn('merge_group', triggers)
        self.assertNotIn('paths', triggers['pull_request'] or {})
        jobs = workflow['jobs']
        gate = jobs['ci-passed']
        self.assertEqual(gate['name'], 'CI Passed')
        self.assertEqual(set(gate['needs']), set(jobs) - {'ci-passed'})
        # Every gate is schedulable immediately. Only the aggregate result may
        # depend on other jobs; this prevents accidental serial CI execution.
        for name, job in jobs.items():
            if name != 'ci-passed':
                self.assertNotIn('needs', job, name)
        self.assertEqual(gate['if'], 'always()')
        self.assertIn("job['result'] != 'success'", gate['steps'][0]['run'])


if __name__ == '__main__':
    unittest.main()
