"""Regression tests for official EFF source generation and frozen studio package paths."""
import os
from pathlib import Path
import tempfile
import unittest

import _bootstrap  # noqa: F401


class GenerateEffSourceTest(unittest.TestCase):
    def test_default_workspace_resolves_without_name_error(self):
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

    def test_nested_pipeline_packages_resolve_from_disk_before_frozen_bundle(self):
        """Regression: PyInstaller may contain studio.pipeline.efmi while still
        lacking helper modules imported only by loose pipeline scripts.  The
        exposed disk tree must win for nested packages, not just ``studio``."""
        import importlib
        import sys
        import types
        from studio.cli import convert

        sentinel = object()
        module_names = (
            'studio',
            'studio.pipeline',
            'studio.pipeline.efmi',
            'studio.pipeline.efmi.boss_palettes',
        )
        saved_modules = {name: sys.modules.get(name, sentinel) for name in module_names}
        old_root = convert.ROOT
        test_root = None

        class FrozenLoader:
            def create_module(self, spec):
                return None

            def exec_module(self, module):
                module.__path__ = ['/frozen/studio/pipeline']

        class FrozenFinder:
            def find_spec(self, fullname, path=None, target=None):
                if fullname != 'studio.pipeline':
                    return None
                return importlib.machinery.ModuleSpec(fullname, FrozenLoader(), is_package=True)

        frozen_finder = FrozenFinder()
        try:
            with tempfile.TemporaryDirectory() as td:
                test_root = Path(td).resolve()
                studio_dir = test_root / 'studio'
                pipeline_dir = studio_dir / 'pipeline'
                efmi_dir = pipeline_dir / 'efmi'
                efmi_dir.mkdir(parents=True)
                for package_dir in (studio_dir, pipeline_dir, efmi_dir):
                    (package_dir / '__init__.py').write_text('', encoding='utf-8')
                (efmi_dir / 'boss_palettes.py').write_text("marker = 'disk'\n", encoding='utf-8')

                convert.ROOT = test_root
                for name in module_names:
                    sys.modules.pop(name, None)
                frozen_studio = types.ModuleType('studio')
                frozen_studio.__path__ = ['/frozen/studio']
                frozen_efmi = types.ModuleType('studio.pipeline.efmi')
                frozen_efmi.__path__ = ['/frozen/studio/pipeline/efmi']
                sys.modules['studio'] = frozen_studio
                sys.modules['studio.pipeline.efmi'] = frozen_efmi
                sys.meta_path.insert(0, frozen_finder)
                try:
                    convert._expose_disk_studio_package()
                    self.assertIn(str(efmi_dir), list(frozen_efmi.__path__))
                    pipeline = importlib.import_module('studio.pipeline')
                    self.assertEqual(Path(pipeline.__file__).resolve(), (pipeline_dir / '__init__.py').resolve())
                    leaf = importlib.import_module('studio.pipeline.efmi.boss_palettes')
                    self.assertEqual(leaf.marker, 'disk')
                finally:
                    if frozen_finder in sys.meta_path:
                        sys.meta_path.remove(frozen_finder)
        finally:
            convert.ROOT = old_root
            sys.meta_path[:] = [
                finder for finder in sys.meta_path
                if not isinstance(finder, convert._StudioDiskFirstFinder)
            ]
            if test_root is not None:
                root_value = str(test_root)
                while root_value in sys.path:
                    sys.path.remove(root_value)
            for name, old_module in saved_modules.items():
                if old_module is sentinel:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = old_module


if __name__ == '__main__':
    unittest.main()
