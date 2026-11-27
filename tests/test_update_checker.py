import unittest

import _bootstrap  # noqa: F401
import studio.core.update_checker as uc


class UpdateCheckerTests(unittest.TestCase):
    def test_version_comparison(self):
        self.assertTrue(uc.is_newer_version('1.0.0', 'v1.0.1'))
        self.assertFalse(uc.is_newer_version('v1.0.1', '1.0.0'))
        self.assertFalse(uc.is_newer_version('1.0.0', '1.0.0'))


if __name__ == '__main__':
    unittest.main()
