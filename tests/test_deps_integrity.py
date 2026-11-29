"""Dependency installation integrity and Blender support-file validation tests."""
from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import _bootstrap  # noqa: F401
from studio.deps.resolver import DependencyResolver


def _write_zip(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, 'w') as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def _blender_tree(root: Path) -> None:
    (root / 'blender.exe').write_bytes(b'exe')
    for rel in (
        '5.2/scripts/modules/addon_utils.py',
        '5.2/datafiles/fonts/Inter.woff2',
        '5.2/python/bin/python.exe',
        '5.2/python/DLLs/unicodedata.pyd',
    ):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'x')


class BlenderIntegrityTests(unittest.TestCase):
    def test_blender_python_smoke_prefers_fast_embedded_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            install = Path(tmp) / 'blender'
            install.mkdir()
            _blender_tree(install)
            exe = install / 'blender.exe'
            completed = SimpleNamespace(returncode=0, stdout='EFMI_BLENDER_PY_OK\n')
            with mock.patch('studio.deps.detection.subprocess.run', return_value=completed) as run:
                self.assertIsNone(DependencyResolver.blender_python_error(exe))
            cmd = run.call_args.args[0]
            self.assertEqual(Path(cmd[0]), install / '5.2' / 'python' / 'bin' / 'python.exe')
            self.assertNotEqual(Path(cmd[0]), exe)
            self.assertLessEqual(run.call_args.kwargs['timeout'], 8)

    def test_usable_blender_rejects_partial_portable_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            resolver = DependencyResolver(base, interactive=False, assume_yes=True, allow_download=False)
            install = base / 'blender'
            install.mkdir()
            _blender_tree(install)
            exe = install / 'blender.exe'
            with mock.patch.object(DependencyResolver, 'blender_version', return_value=(5, 2, 5)), \
                    mock.patch.object(DependencyResolver, 'blender_python_error', return_value=None):
                self.assertTrue(resolver.usable_blender(exe))
                (install / '5.2' / 'python' / 'DLLs' / 'unicodedata.pyd').unlink()
                self.assertFalse(resolver.usable_blender(exe))

    def test_install_archive_replaces_atomically_without_copying_staging_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            resolver = DependencyResolver(base, interactive=False, assume_yes=True, allow_download=False)
            install = base / 'dependencies' / 'blender'
            install.mkdir(parents=True)
            (install / 'old.txt').write_text('old', encoding='utf-8')
            archive = base / 'blender.zip'
            _write_zip(archive, {
                'blender-5.2.5-windows-x64/blender.exe': b'exe',
                'blender-5.2.5-windows-x64/5.2/python/DLLs/unicodedata.pyd': b'pyd',
            })

            resolver.install_archive('Blender', archive, install, 'blender.exe')

            self.assertFalse((install / 'old.txt').exists())
            self.assertEqual((install / 'blender.exe').read_bytes(), b'exe')
            self.assertEqual((install / '5.2' / 'python' / 'DLLs' / 'unicodedata.pyd').read_bytes(), b'pyd')
            self.assertFalse((install.parent / 'blender.extracting').exists())
            self.assertFalse(list(install.parent.glob('blender.replaced-*')))

    def test_install_archive_restores_previous_tree_when_rename_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            resolver = DependencyResolver(base, interactive=False, assume_yes=True, allow_download=False)
            install = base / 'dependencies' / 'blender'
            install.mkdir(parents=True)
            (install / 'old.txt').write_text('old', encoding='utf-8')
            archive = base / 'blender.zip'
            _write_zip(archive, {'pkg/blender.exe': b'exe'})

            original_rename = Path.rename

            def flaky_rename(self, target):
                if self.name == 'pkg':
                    raise OSError('simulated rename failure')
                return original_rename(self, target)

            with mock.patch.object(Path, 'rename', flaky_rename):
                with self.assertRaises(OSError):
                    resolver.install_archive('Blender', archive, install, 'blender.exe')

            self.assertEqual((install / 'old.txt').read_text(encoding='utf-8'), 'old')
            self.assertFalse((install / 'blender.exe').exists())
            self.assertFalse((install.parent / 'blender.extracting').exists())
            self.assertFalse(list(install.parent.glob('blender.replaced-*')))


if __name__ == '__main__':
    unittest.main()
