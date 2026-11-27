import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import _bootstrap  # noqa: F401
import studio.version as version
from studio.i18n import set_language


class GuiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_constructs_offscreen(self):
        import convert_gui
        win = convert_gui.ConverterStudioWindow()
        try:
            self.assertIn(version.APP_VERSION, win.windowTitle())
            self.assertIsNotNone(win.home_page)
        finally:
            win.close()
            win.deleteLater()

    def test_update_and_changelog_dialogs_construct(self):
        from studio.gui.pages.home import ChangelogDialog, UpdateNoticeDialog
        old_language = set_language('zh-CN')
        changelog = ChangelogDialog(version.APP_VERSION, '### 测试\n- 更新日志')
        try:
            self.assertIn('更新日志', changelog.windowTitle())
        finally:
            changelog.close()
            changelog.deleteLater()
            set_language(old_language)

        update = UpdateNoticeDialog([{
            'key': 'studio',
            'name': 'Studio',
            'local_version': 'v1',
            'remote_version': 'v2',
            'notes': '### 修复\n- test',
            'url': '',
            'can_in_app_update': False,
            'action': '',
        }])
        try:
            self.assertTrue(update.windowTitle())
        finally:
            update.close()
            update.deleteLater()


if __name__ == '__main__':
    unittest.main()
