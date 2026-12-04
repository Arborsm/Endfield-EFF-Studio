"""Data-root / resource-root resolution tests (wave W1).

Covered layouts:
1. source checkout: both roots are the repository root;
2. ``EFMI2EFF_DATA_ROOT`` explicit override;
3. frozen portable: resources next to the exe -> exe dir is the data root;
4. frozen installed: launcher config ``dataRoot`` wins over the portable heuristic;
5. frozen fallback: ``%LOCALAPPDATA%/Endfield-EFF-Studio/data``.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import studio.paths as sp
from studio.paths import DATA_ROOT_ENV


def _patch_env(remove=(), **values):
    """Patch os.environ, removing keys in ``remove`` and setting ``values``."""
    flat = {k: v for k, v in values.items()}
    def apply(env):
        env = dict(env)
        for key in remove:
            env.pop(key, None)
        env.update(flat)
        return env
    return mock.patch.dict(os.environ, apply(os.environ), clear=True)


class SourceTreeTests(unittest.TestCase):
    def test_source_tree_roots_match_repo(self):
        with _patch_env(remove=(DATA_ROOT_ENV,)):
            self.assertEqual(sp.data_root(), sp.resource_root())
            self.assertEqual(sp.data_root(), Path(__file__).resolve().parents[1])

    def test_env_override_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            with _patch_env(**{DATA_ROOT_ENV: tmp}):
                self.assertEqual(sp.data_root(), Path(tmp).resolve())


class FrozenLayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        # Build a fake portable layout: <exe>/Endfield-EFF-Studio.exe plus
        # the resource marker studio/pipeline/blender/bone_slots.py.
        self.portable = self.base / 'portable'
        marker = self.portable / 'studio' / 'pipeline' / 'blender'
        marker.mkdir(parents=True)
        (marker / 'bone_slots.py').write_text('# marker', encoding='utf-8')
        self.fake_exe = str(self.portable / 'Endfield-EFF-Studio.exe')

    def _frozen(self, exe=None):
        return mock.patch.multiple(
            sys,
            frozen=True,
            executable=exe or self.fake_exe,
            create=True,
        )

    def test_portable_layout_uses_exe_dir(self):
        env = _patch_env(remove=(DATA_ROOT_ENV,), APPDATA=str(self.base / 'no-appdata'))
        with env, self._frozen():
            self.assertEqual(sp.resource_root(), self.portable.resolve())
            self.assertEqual(sp.data_root(), self.portable.resolve())

    def test_launcher_config_wins_over_portable_heuristic(self):
        appdata = self.base / 'appdata'
        cfg_dir = appdata / 'Endfield-EFF-Studio'
        cfg_dir.mkdir(parents=True)
        chosen = self.base / 'elsewhere'
        chosen.mkdir()
        (cfg_dir / 'install.json').write_text(
            '{"dataRoot": %s}' % str(chosen).replace('\\', '\\\\').join(['"', '"']),
            encoding='utf-8',
        )
        env = _patch_env(remove=(DATA_ROOT_ENV,), APPDATA=str(appdata))
        with env, self._frozen():
            self.assertEqual(sp.data_root(), chosen.resolve())

    def test_installed_layout_falls_back_to_localappdata(self):
        # Resources somewhere else entirely (not next to the exe): the
        # portable heuristic must not fire.
        other = self.base / 'installed-bin'
        other.mkdir()
        exe = str(other / 'Endfield-Studio.exe')
        appdata = self.base / 'appdata-empty'
        local = self.base / 'localappdata'
        env = _patch_env(remove=(DATA_ROOT_ENV,), APPDATA=str(appdata), LOCALAPPDATA=str(local))
        with env, self._frozen(exe=exe):
            expected = (local / 'Endfield-Studio' / 'data').resolve()
            self.assertEqual(sp.data_root(), expected)

    def test_installed_layout_inherits_legacy_localappdata_when_present(self):
        other = self.base / 'installed-bin-legacy'
        other.mkdir()
        exe = str(other / 'Endfield-Studio.exe')
        appdata = self.base / 'appdata-empty'
        local = self.base / 'localappdata-legacy'
        legacy = local / 'Endfield-EFF-Studio' / 'data'
        legacy.mkdir(parents=True)
        env = _patch_env(remove=(DATA_ROOT_ENV,), APPDATA=str(appdata), LOCALAPPDATA=str(local))
        with env, self._frozen(exe=exe):
            self.assertEqual(sp.data_root(), legacy.resolve())


class SplitRootConsumerTests(unittest.TestCase):
    """core.characters must preserve unified-root behavior for explicit callers."""

    def test_explicit_unified_root_backcompat(self):
        from studio.core.characters import mod_profile_path
        with tempfile.TemporaryDirectory() as tmp:
            unified = Path(tmp)
            path = mod_profile_path(unified, Path('some-mod'))
            self.assertEqual(path, unified.resolve() / 'work' / 'mod-profiles' / 'some-mod.json')

    def test_default_profile_path_uses_data_root(self):
        from studio.core.characters import mod_profile_path
        with tempfile.TemporaryDirectory() as tmp:
            with _patch_env(**{DATA_ROOT_ENV: tmp}):
                path = mod_profile_path(None, Path('some-mod'))
                self.assertEqual(path, Path(tmp).resolve() / 'work' / 'mod-profiles' / 'some-mod.json')


class AtomicWriteTests(unittest.TestCase):
    def test_save_settings_is_atomic_and_roundtrips(self):
        import json
        import studio.core.settings as core_settings
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'work' / 'gui-settings.json'
            core_settings.save_settings({'theme': 'dark', 'nested': {'a': [1, 2]}}, target)
            self.assertTrue(target.is_file())
            self.assertFalse(target.with_name(target.name + '.tmp').exists())
            loaded = core_settings.load_settings(target)
            self.assertEqual(loaded['theme'], 'dark')
            self.assertEqual(loaded['nested']['a'], [1, 2])
            # Encoding sanity: utf-8 without bom issues, non-ascii survives.
            core_settings.save_settings({'language': 'zh-CN', 'name': '梨诺'}, target)
            raw = json.loads(target.read_text(encoding='utf-8'))
            self.assertEqual(raw['name'], '梨诺')


if __name__ == '__main__':
    unittest.main()
