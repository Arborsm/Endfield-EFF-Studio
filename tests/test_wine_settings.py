"""Wine prefix setting: persistence, environment propagation and status.

The conversion tools run through Wine, and some of them (.NET-based helpers,
AnimeStudio's installer path) only work in a prefix that has .NET installed.
The GUI therefore exposes ``wine_prefix``; these tests cover the setting being
persisted, applied to the backend environment (so jobs inherit it) and reported
back with .NET detection.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _bootstrap  # noqa: F401  (repo root on sys.path)

from studio.core import settings as core_settings
from studio.deps import wine as wine_module
from studio.server.context import ServerContext
from studio.server.methods import build_registry


class ApplyWineEnvironmentTests(unittest.TestCase):
    def setUp(self) -> None:
        core_settings._APPLIED_ENV.clear()
        self.addCleanup(core_settings._APPLIED_ENV.clear)

    def test_settings_set_and_clear_the_environment(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('EFMI_WINE_PREFIX', None)
            os.environ.pop('EFMI_WINE', None)
            core_settings.apply_wine_environment({'wine_prefix': '/tmp/prefix a'})
            self.assertEqual(os.environ['EFMI_WINE_PREFIX'], '/tmp/prefix a')
            core_settings.apply_wine_environment({'wine_prefix': '/tmp/prefix a',
                                                 'wine_binary': '/usr/bin/wine-stable'})
            self.assertEqual(os.environ['EFMI_WINE'], '/usr/bin/wine-stable')
            self.assertEqual(os.environ['EFMI_WINE_PREFIX'], '/tmp/prefix a')
            core_settings.apply_wine_environment({})
            self.assertNotIn('EFMI_WINE_PREFIX', os.environ)
            self.assertNotIn('EFMI_WINE', os.environ)

    def test_explicit_launcher_environment_is_preserved(self) -> None:
        with mock.patch.dict(os.environ, {'EFMI_WINE_PREFIX': '/launcher/prefix'}, clear=False):
            core_settings.apply_wine_environment({})
            self.assertEqual(os.environ['EFMI_WINE_PREFIX'], '/launcher/prefix')

    def test_expands_home(self) -> None:
        with mock.patch.dict(os.environ, {'HOME': '/home/tester'}, clear=False):
            core_settings._APPLIED_ENV.clear()
            core_settings.apply_wine_environment({'wine_prefix': '~/Games/endfield'})
            self.assertEqual(os.environ['EFMI_WINE_PREFIX'], '/home/tester/Games/endfield')


class WineStatusTests(unittest.TestCase):
    def _prefix(self, base: Path, *, dotnet: bool = False, mono: bool = False, core: bool = False) -> Path:
        prefix = base / 'prefix'
        (prefix / 'drive_c').mkdir(parents=True)
        if dotnet:
            framework = prefix / 'drive_c' / 'windows' / 'Microsoft.NET' / 'Framework64' / 'v4.0.30319'
            framework.mkdir(parents=True)
            (framework / 'mscorlib.dll').write_bytes(b'MZ')
        if mono:
            (prefix / 'drive_c' / 'windows' / 'mono' / 'mono-2.0').mkdir(parents=True)
        if core:
            (prefix / 'drive_c' / 'Program Files' / 'dotnet' / 'shared' / 'Microsoft.NETCore.App').mkdir(parents=True)
        return prefix

    def test_reports_dotnet_framework(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = self._prefix(Path(td), dotnet=True)
            with mock.patch.object(wine_module.pc, 'find_wine', return_value=Path('/usr/bin/wine-stable')):
                status = wine_module.wine_status(prefix)
        self.assertTrue(status['valid'])
        self.assertEqual(status['dotnetFramework'], 'v4.0.30319')
        self.assertTrue(status['hasDotnet'])
        self.assertTrue(status['dotnetRecommended'])
        self.assertEqual(status['wine'], '/usr/bin/wine-stable')

    def test_reports_missing_dotnet(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = self._prefix(Path(td))
            with mock.patch.object(wine_module.pc, 'find_wine', return_value=None):
                status = wine_module.wine_status(prefix)
        self.assertTrue(status['valid'])
        self.assertFalse(status['hasDotnet'])
        self.assertIn('no .NET', wine_module.describe(status))

    def test_reports_mono_and_core(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = self._prefix(Path(td), mono=True, core=True)
            status = wine_module.wine_status(prefix)
        self.assertTrue(status['dotnetMono'])
        self.assertTrue(status['dotnetCore'])
        self.assertTrue(status['dotnetRecommended'])

    def test_invalid_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            status = wine_module.wine_status(Path(td) / 'missing')
        self.assertFalse(status['valid'])
        self.assertIn('invalid', wine_module.describe(status))


class SettingsRpcTests(unittest.TestCase):
    def setUp(self) -> None:
        core_settings._APPLIED_ENV.clear()
        self.addCleanup(core_settings._APPLIED_ENV.clear)
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.data = Path(self._td.name)
        os.environ.pop('EFMI_WINE_PREFIX', None)
        os.environ.pop('EFMI_WINE', None)
        self.env = mock.patch.dict(os.environ, {
            'EFMI2EFF_DATA_ROOT': str(self.data),
        }, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.ctx = ServerContext(Path(__file__).resolve().parents[1], self.data, io.BytesIO())
        self.registry = build_registry()

    def test_set_persists_and_exports(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = Path(td) / 'prefix'
            (prefix / 'drive_c').mkdir(parents=True)
            result = self.registry['settings.set'](self.ctx, {'patch': {'wine_prefix': str(prefix)}})
            self.assertNotIn('unknownKeys', result)
            self.assertEqual(self.registry['settings.get'](self.ctx, {})['settings']['wine_prefix'], str(prefix))
            self.assertEqual(os.environ.get('EFMI_WINE_PREFIX'), str(prefix))
            self.registry['settings.set'](self.ctx, {'patch': {'wine_prefix': None}})
            self.assertNotIn('wine_prefix', self.registry['settings.get'](self.ctx, {})['settings'])
            self.assertNotIn('EFMI_WINE_PREFIX', os.environ)

    def test_status_uses_configured_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = Path(td) / 'prefix'
            framework = prefix / 'drive_c' / 'windows' / 'Microsoft.NET' / 'Framework64' / 'v4.0.30319'
            framework.mkdir(parents=True)
            (framework / 'mscorlib.dll').write_bytes(b'MZ')
            self.registry['settings.set'](self.ctx, {'patch': {'wine_prefix': str(prefix)}})
            with mock.patch.object(wine_module.pc, 'find_wine', return_value=None):
                result = self.registry['deps.wineStatus'](self.ctx, {})
        status = result['wine']
        self.assertTrue(status['valid'])
        self.assertEqual(status['configured'], str(prefix))
        self.assertEqual(status['dotnetFramework'], 'v4.0.30319')
        self.assertEqual(status['source'], 'EFMI_WINE_PREFIX')
        self.assertTrue(status['summary'])

    def test_status_can_preview_a_prefix_without_saving(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prefix = Path(td) / 'prefix'
            (prefix / 'drive_c').mkdir(parents=True)
            result = self.registry['deps.wineStatus'](self.ctx, {'prefix': str(prefix)})
        self.assertEqual(result['wine']['prefix'], str(prefix.resolve()))
        self.assertEqual(result['wine']['configured'], '')


if __name__ == '__main__':
    unittest.main()
