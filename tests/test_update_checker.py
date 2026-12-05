"""Unit tests for dependency version and EFF add-on continuous revision checks."""
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import _bootstrap  # noqa: F401
import studio.core.update_checker as uc


class UpdateCheckerTests(unittest.TestCase):
    def test_version_comparison(self):
        self.assertTrue(uc.is_newer_version('1.0.0', 'v1.0.1'))
        self.assertFalse(uc.is_newer_version('v1.0.1', '1.0.0'))
        self.assertFalse(uc.is_newer_version('1.0.0', '1.0.0'))

    def _continuous_check(self, local_revision: str, relation: str):
        remote_revision = '91eddf29906d8cfa9708240b2ed23402a83c06ef'
        continuous = {
            'ok': True,
            'repo': 'ssice-a/EFF-blender',
            'tag': 'v0.50.39',
            'revision': remote_revision,
            'url': f'https://github.com/ssice-a/EFF-blender/commit/{remote_revision}',
            'published_at': '2026-11-29',
            'notes': '',
            'error': '',
        }

        def release(repo, timeout=10.0):
            return {'ok': True, 'repo': repo, 'tag': 'v1.0.0', 'url': '', 'published_at': '', 'notes': '', 'error': ''}

        env = {'eff_addon': {'ok': True, 'version': '0.50.39', 'revision': local_revision}}
        with tempfile.TemporaryDirectory() as td:
            with (
                mock.patch.object(
                    uc, '_fetch_latest_github_release', side_effect=release
                ),
                mock.patch.object(
                    uc, '_fetch_eff_addon_continuous', return_value=continuous
                ),
                mock.patch.object(
                    uc, '_compare_revisions', return_value=relation
                ),
            ):
                report = uc.check_all_updates(Path(td), env_info=env, force=True)
        return next(item for item in report['modules'] if item['key'] == 'eff_addon')

    def test_eff_addon_continuous_revision_comparison(self):
        old_revision = '9e22ddf500000000000000000000000000000000'
        self.assertTrue(self._continuous_check(old_revision, 'ahead')['has_update'])
        self.assertFalse(self._continuous_check(old_revision, 'behind')['has_update'])
        self.assertFalse(self._continuous_check('91eddf29906d8cfa9708240b2ed23402a83c06ef', '')['has_update'])
        self.assertTrue(self._continuous_check('', '')['has_update'])

    def _switcher_check(self, installed_version: str):
        def release(repo, timeout=10.0):
            return {'ok': True, 'repo': repo, 'tag': 'v1.0.0', 'url': '', 'published_at': '', 'notes': '', 'error': ''}

        env = {
            'eff_switcher': {
                'installed': True,
                'version': installed_version,
                'bundled_version': '1.1.2',
                'installable': True,
            }
        }
        with tempfile.TemporaryDirectory() as td:
            with (
                mock.patch.object(uc, '_fetch_latest_github_release', side_effect=release),
                mock.patch.object(uc, '_fetch_eff_addon_continuous', side_effect=RuntimeError('offline')),
            ):
                report = uc.check_all_updates(Path(td), env_info=env, force=True)
        return next(item for item in report['modules'] if item['key'] == 'eff_switcher')

    def test_switcher_update_uses_embedded_versions(self):
        old = self._switcher_check('1.1.1')
        self.assertTrue(old['has_update'])
        self.assertEqual(old['local_version'], 'v1.1.1')
        self.assertIn('1.1.2', old['remote_version'])

        same = self._switcher_check('1.1.2')
        self.assertFalse(same['has_update'])

        newer = self._switcher_check('1.1.3')
        self.assertFalse(newer['has_update'])

        unknown = self._switcher_check('')
        self.assertTrue(unknown['has_update'])


if __name__ == '__main__':
    unittest.main()
