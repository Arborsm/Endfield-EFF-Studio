"""Unit tests for CHANGELOG.md section parsing and localization."""
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401
import studio.core.changelog as cl
import studio.version as version


SAMPLE_CHANGELOG = (
    '# 更新日志\n'
    '\n'
    '## [Unreleased]\n'
    '\n'
    '- draft\n'
    '\n'
    '## [1.0.2] - 2026-11-28\n'
    '\n'
    '### 新增\n'
    '- new feature\n'
    '\n'
    '## [1.0.1] - 2026-11-27\n'
    '\n'
    '### 修复\n'
    '- bug fix\n'
    '\n'
    '## [1.0.0] - 2026-11-27\n'
    '\n'
    '### 新增\n'
    '- initial release\n'
)


class ChangelogTests(unittest.TestCase):
    def test_extract_version_notes(self):
        notes = cl.extract_version_notes(SAMPLE_CHANGELOG, 'v1.0.1')
        self.assertIn('bug fix', notes)
        self.assertNotIn('new feature', notes)

    def test_extract_upgrade_notes_merges_intermediate_versions(self):
        notes = cl.extract_upgrade_notes(SAMPLE_CHANGELOG, '1.0.2', '1.0.0')
        self.assertIn('1.0.2', notes)
        self.assertIn('1.0.1', notes)
        self.assertNotIn('initial release', notes)

    def test_repository_changelog_covers_current_version(self):
        root = Path(__file__).resolve().parents[1]
        text = (root / 'CHANGELOG.md').read_text(encoding='utf-8-sig')
        self.assertTrue(cl.extract_version_notes(text, version.APP_VERSION))


if __name__ == '__main__':
    unittest.main()
