import os
import tempfile
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401


class GenerateEffSourceTest(unittest.TestCase):
    def test_default_workspace_resolves_without_NAME_error(self):
        """Regression: the implicit animestudio-workspace fallback used a bare
        ``DATA`` global that only exists inside convert.main(), so source
        generation crashed with `name 'DATA' is not defined` whenever a mod
        needed an official .eff source generated (workspace=None)."""
        from studio.cli.convert import generate_eff_source

        with tempfile.TemporaryDirectory() as td:
            os.environ['EFMI2EFF_DATA_ROOT'] = td
            target = Path(td) / 'target'
            try:
                generate_eff_source(
                    Path('x') / 'animestudio',
                    Path('x') / 'game',
                    'p.eff',
                    target,
                    Path(td) / 'work',
                    log=Path(td) / 'conv.log',
                    dry=True,
                )
            except NameError as exc:
                self.fail(f'generate_eff_source raised {exc}')
            self.assertEqual(target, Path(td) / 'target')


class ExposeDiskStudioPackageTest(unittest.TestCase):
    def test_frozen_studio_package_gains_disk_submodule_path(self):
        """Regression: inside the PyInstaller-frozen backend, ``studio`` is
        already in sys.modules with a bundle-internal __path__ that lacks
        ``pipeline/``. run_python_script/run_blender_script must extend that
        __path__ with the on-disk studio/ dir or `import studio.pipeline`
        dies with 'No module named 'studio.pipeline''."""
        import sys
        import types
        from studio.cli import convert

        frozen_pkg = types.ModuleType('studio')
        frozen_pkg.__path__ = ['/frozen/_internal/studio']
        real_pkg = sys.modules.get('studio')
        sys.modules['studio'] = frozen_pkg
        try:
            convert._expose_disk_studio_package()
            self.assertIn(str(convert.ROOT / 'studio'), list(frozen_pkg.__path__))
        finally:
            if real_pkg is not None:
                sys.modules['studio'] = real_pkg
            else:
                sys.modules.pop('studio', None)


if __name__ == '__main__':
    unittest.main()
