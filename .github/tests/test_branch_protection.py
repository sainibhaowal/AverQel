"""Exercise branch protection without contacting GitHub."""
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path('.github/configure-main-protection.sh').resolve()


class BranchProtectionTests(unittest.TestCase):
    def run_script(self, *args, repository='owner/repo', token=None, curl_exit=0):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            curl = root / 'curl'
            curl.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE"\ncat > "$CAPTURE.stdin"\nexit "$CURL_EXIT"\n')
            curl.chmod(0o755)
            env = os.environ.copy()
            env.update(PATH=f'{root}:{env["PATH"]}', GITHUB_REPOSITORY=repository,
                       CAPTURE=str(root / 'capture'), CURL_EXIT=str(curl_exit))
            env.pop('GH_TOKEN', None)
            env.pop('GITHUB_TOKEN', None)
            if token is not None:
                env['GH_TOKEN'] = token
            result = subprocess.run(['bash', str(SCRIPT), *args], env=env,
                                    text=True, capture_output=True, check=False)
            capture = (root / 'capture').read_text() if (root / 'capture').exists() else None
            return result, capture

    def test_preview_has_policy_and_makes_no_request(self):
        result, capture = self.run_script()
        self.assertEqual(result.returncode, 0)
        self.assertIsNone(capture)
        policy = json.loads(result.stdout[result.stdout.index('{'):])
        self.assertEqual(policy['required_status_checks']['checks'],
                         [{'context': 'CI Passed', 'app_id': 15368}])
        self.assertTrue(policy['required_conversation_resolution'])
        self.assertFalse(policy['allow_force_pushes'])

    def test_refuses_bad_repository_partial_apply_and_missing_token(self):
        for args, repository in [((), '../bad'), (('--apply',), 'owner/repo'),
                                 (('--apply', '--replace-existing'), 'owner/repo')]:
            with self.subTest(args=args, repository=repository):
                result, capture = self.run_script(*args, repository=repository)
                self.assertNotEqual(result.returncode, 0)
                self.assertIsNone(capture)

    def test_apply_targets_explicit_repository_and_propagates_errors(self):
        result, capture = self.run_script('--apply', '--replace-existing', token='test-token')
        self.assertEqual(result.returncode, 0)
        self.assertIn('https://api.github.com/repos/owner/repo/branches/main/protection', capture)
        self.assertIn('"context": "CI Passed"', capture)
        self.assertNotIn('test-token', capture)
        result, capture = self.run_script('--apply', '--replace-existing', token='bad\ntoken')
        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(capture)
        self.assertNotIn('test-token', result.stdout + result.stderr)
        result, _ = self.run_script('--apply', '--replace-existing', token='test-token', curl_exit=22)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Protection updated', result.stdout)


if __name__ == '__main__':
    unittest.main()
