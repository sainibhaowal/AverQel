"""Guard the branch-protection aggregation contract."""
import pathlib
import unittest

import yaml


class CIContractTests(unittest.TestCase):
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
