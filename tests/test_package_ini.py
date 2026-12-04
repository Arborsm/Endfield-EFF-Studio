"""Package INIs are normalized to LF so switch labels carry no stray CR."""
import tempfile
from pathlib import Path
import unittest

from studio.pipeline.efmi.package_ini import normalize_package_ini


class PackageIniTests(unittest.TestCase):
    def test_crlf_and_double_cr_are_normalized(self):
        with tempfile.TemporaryDirectory() as td:
            package = Path(td)
            (package / 'mod.ini').write_bytes(
                b'[KeySwitch1]\r\nkey=0\r\ntype=cycle\r\nlabel=arm_style\r\r\n'
            )
            (package / 'state.ini').write_bytes(b'[Values]\r\n$switch=1\r\n')
            report = normalize_package_ini(package)
            self.assertEqual(sorted(report['normalized']), ['mod.ini', 'state.ini'])
            self.assertEqual(
                (package / 'mod.ini').read_bytes(),
                b'[KeySwitch1]\nkey=0\ntype=cycle\nlabel=arm_style\n',
            )
            self.assertEqual((package / 'state.ini').read_bytes(),
                             b'[Values]\n$switch=1\n')

    def test_lf_files_are_left_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            package = Path(td)
            payload = b'[KeySwitch1]\nlabel=belts\n'
            (package / 'mod.ini').write_bytes(payload)
            report = normalize_package_ini(package)
            self.assertEqual(report['normalized'], [])
            self.assertEqual((package / 'mod.ini').read_bytes(), payload)

    def test_disabled_package_is_normalized_too(self):
        with tempfile.TemporaryDirectory() as td:
            package = Path(td)
            (package / 'mod.ini.off').write_bytes(b'[KeySwitch1]\r\nlabel=x\r\n')
            normalize_package_ini(package)
            self.assertEqual((package / 'mod.ini.off').read_bytes(),
                             b'[KeySwitch1]\nlabel=x\n')


if __name__ == '__main__':
    unittest.main()
