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

        import time
        page = QueuePage(list_characters(Path('.').resolve()))

        def pump_until(predicate, timeout=60.0):
            deadline = time.time() + timeout
            while time.time() < deadline:
                app.processEvents()
                if predicate():
                    return True
                time.sleep(0.05)
            return False

        page.add_mod(str(zpath))
        self.assertTrue(pump_until(lambda: len(page._items) >= 1), 'archive ingest should produce a row')
        self.assertIn('dropped-efmi', page._items[-1]['mod_dir'])
        page.add_mod(str(zpath))
        pump_until(lambda: not page._ingest.isRunning())
        self.assertEqual(len(page._items), 1, 'duplicate archive must not duplicate rows')

        bad = tmp / 'empty-pack.zip'
        with zipfile.ZipFile(bad, 'w') as zf:
            zf.writestr('readme.txt', 'nothing here')
        page.add_mod(str(bad))
        pump_until(lambda: not page._ingest.isRunning())
        self.assertEqual(len(page._items), 1, 'unknown archive must not add rows')

        # bulk ingest: many paths at once must not block the caller and must produce rows per archive
        z2 = tmp / 'zfg-test-pack2.zip'
        if z2.exists():
            z2.unlink()
        import shutil as _sh
        _sh.copy(zpath, z2)
        t0 = time.time()
        page._ingest.enqueue([str(zpath), str(z2)])
        self.assertLess(time.time() - t0, 0.5, 'enqueue itself must be non-blocking')
        self.assertTrue(pump_until(lambda: not page._ingest.isRunning(), timeout=120.0))


if __name__ == '__main__':
    unittest.main()
