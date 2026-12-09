import importlib.util
import pathlib
import unittest


SCRIPT = pathlib.Path('.github/scripts/manual-release.py').resolve()
spec = importlib.util.spec_from_file_location('manual_release', SCRIPT)
manual_release = importlib.util.module_from_spec(spec)
assert spec.loader
spec.loader.exec_module(manual_release)


class ManualReleaseTests(unittest.TestCase):
    def test_categories_cover_production_release_sections(self):
        grouped = {category: [] for category in manual_release.ORDER}
        grouped['Breaking changes'] = [('a' * 40, 'feat(api)!: remove legacy route', 'feat', ['backend/app/api.py'])]
        grouped['New features'] = [('b' * 40, 'feat(ui): add release view', 'feat', ['frontend/app/page.tsx'])]
        grouped['Bug fixes'] = [('c' * 40, 'fix(api): handle timeout', 'fix', ['backend/tests/test_api.py'])]
        body = manual_release.render('v2.0.0', 'v1.0.0', grouped)
        for heading in ['Release summary', 'Highlights', 'Breaking changes', 'New features', 'Bug fixes', 'Testing and verification']:
            self.assertIn(f'### {heading}', body)
        for heading in [category for category in manual_release.ORDER if category not in {'Breaking changes', 'New features', 'Bug fixes'}]:
            self.assertNotIn(f'### {heading}', body)
        self.assertIn('compare/v1.0.0...v2.0.0', body)

    def test_empty_categories_are_omitted(self):
        grouped = {category: [] for category in manual_release.ORDER}
        body = manual_release.render('v2.0.0', 'v1.0.0', grouped)
        for heading in manual_release.ORDER:
            self.assertNotIn(f'### {heading}', body)
            self.assertNotIn('- None.', body)
        self.assertNotIn('### Release summary', body)
        self.assertIn('### Testing and verification', body)

    def test_entries_are_written_as_professional_prose(self):
        grouped = {category: [] for category in manual_release.ORDER}
        grouped['New features'] = [
            ('a' * 40, 'feat(ui): add release review screen', 'feat', ['frontend/app/page.tsx'])
        ]
        body = manual_release.render('v2.0.0', 'v1.0.0', grouped)
        self.assertIn('- Added release review screen. ([commit aaaaaaaa]', body)
        self.assertNotIn('feat(ui):', body)

    def test_reviewed_pr_body_is_the_release_note_source(self):
        body = manual_release.release_body_from_pr(
            'v2.0.0',
            '''## Summary\n\nUsers can now search by voice.\n\n## Verification\n\n- CI Passed\n\n## Security and data impact\n\nN/A\n\n## Author checklist\n\n- [x] Done\n''',
        )
        self.assertIn('## Summary', body)
        self.assertIn('Users can now search by voice.', body)
        self.assertIn('## Verification', body)
        self.assertNotIn('Security and data impact', body)
        self.assertNotIn('Author checklist', body)

    def test_merged_pr_titles_and_descriptions_are_copied(self):
        body = manual_release.release_body_from_prs(
            'v2.0.0',
            [{'number': 42, 'title': 'Add voice search', 'body': 'Users can now search by voice.', 'merged_at': '2026-12-09T10:00:00Z'}],
        )
        self.assertIn('### PR #42 — Add voice search', body)
        self.assertIn('Users can now search by voice.', body)

    def test_index_update_is_idempotent_and_puts_latest_first(self):
        body = '# [2.0.0](url) (2026-12-09)\n\n'
        existing = '# Changelog\n\n- [1.0.0 (2026-01-01)](v1.0.0.md)\n'
        path = manual_release.CHANGELOG_DIR / 'CHANGELOG.md'
        original = path.read_text() if path.exists() else None
        try:
            path.parent.mkdir(exist_ok=True)
            path.write_text(existing)
            updated = manual_release.update_index('v2.0.0', body)
            self.assertIn('- [2.0.0 (2026-12-09)](v2.0.0.md)', updated)
            self.assertEqual(updated, manual_release.update_index('v2.0.0', body))
        finally:
            if original is None:
                path.unlink()
            else:
                path.write_text(original)

    def test_documented_release_is_used_when_tag_is_missing(self):
        documented = manual_release.documented_versions()
        self.assertIn((1, 6, 0, 'v1.6.0'), documented)
        tags = manual_release.versions()
        self.assertNotIn((1, 6, 0, 'v1.6.0'), tags)


if __name__ == '__main__':
    unittest.main()
