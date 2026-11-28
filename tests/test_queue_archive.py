"""Batch queue archive (.zip) support regression test (offscreen Qt)."""
from __future__ import annotations

import os
import sys
import unittest
import zipfile
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
if sys.platform == 'win32':
    os.environ.setdefault('QT_QPA_FONTDIR', r'C:\Windows\Fonts')

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class TestQueueArchive(unittest.TestCase):
    def test_zip_archive_adds_row_and_dedupes(self):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        _ = app

        src = Path('inputs/efmi-mods/zhuangfangyi-summer-1.1')
        if not src.is_dir():
            self.skipTest('sample mod inputs not present locally')
        tmp = Path('work/queue-archive-test')
        tmp.mkdir(parents=True, exist_ok=True)
        zpath = tmp / 'zfg-test-pack.zip'
        if zpath.exists():
            zpath.unlink()
        with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(src.rglob('*')):
                if f.is_file() and f.stat().st_size < 5_000_000:
                    zf.write(f, f.relative_to(src.parent))

        from studio.i18n import set_language
        set_language('en-US')
        from studio.core.characters import list_characters
        from studio.gui.pages.queue import QueuePage

        page = QueuePage(list_characters(Path('.').resolve()))
        page.add_mod(str(zpath))
        self.assertEqual(len(page._items), 1)
        self.assertIn('dropped-efmi', page._items[-1]['mod_dir'])
        page.add_mod(str(zpath))
        self.assertEqual(len(page._items), 1, 'duplicate archive must not duplicate rows')

        bad = tmp / 'empty-pack.zip'
        with zipfile.ZipFile(bad, 'w') as zf:
            zf.writestr('readme.txt', 'nothing here')
        page.add_mod(str(bad))
        self.assertEqual(len(page._items), 1, 'unknown archive must not add rows')


if __name__ == '__main__':
    unittest.main()
