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


if __name__ == '__main__':
    unittest.main()
