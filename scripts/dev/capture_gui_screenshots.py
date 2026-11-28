"""Capture English UI screenshots of the Studio pages for documentation.

Runs the real main window offscreen, lets the environment probe finish, loads a
sample mod into the workspace, then grabs each page as a PNG under
docs/screenshots/. Local-only utility; inputs are not committed.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
# The offscreen QPA plugin has no access to the Windows font database; point
# its freetype font database at the system fonts or every glyph renders as tofu.
if sys.platform == 'win32':
    os.environ.setdefault('QT_QPA_FONTDIR', r'C:\Windows\Fonts')
os.environ['EFMI2EFF_LANG'] = 'en-US'

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))

OUT_DIR = ROOT / 'docs' / 'screenshots'
SAMPLE_MOD = ROOT / 'inputs' / 'efmi-mods' / 'zhuangfangyi-summer-1.1'


def pump(app, seconds: float) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)


def wait_worker(app, getter, timeout: float = 45.0) -> bool:
    """Wait until the worker has started and finished."""
    deadline = time.time() + timeout
    started = False
    while time.time() < deadline:
        app.processEvents()
        worker = getter()
        if worker is not None and worker.isRunning():
            started = True
        elif started:
            return True
        time.sleep(0.05)
    return False


def grab(widget, name: str) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    widget.grab().save(str(path), 'PNG')
    print('CAPTURED', path.relative_to(ROOT), path.stat().st_size)
    return path


def main() -> int:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFont

    app = QApplication(sys.argv)
    app.setFont(QFont('Segoe UI', 10))

    from qfluentwidgets import Theme, setTheme, setThemeColor
    setTheme(Theme.DARK)
    setThemeColor('#d97706')

    from studio.i18n import set_language
    set_language('en-US')

    import convert_gui
    win = convert_gui.ConverterStudioWindow()
    # Keep the canvas clean: no auto update popup / changelog popup during capture.
    win._start_update_check = lambda *a, **k: None
    win._show_version_changelog_if_needed = lambda *a, **k: None
    win.resize(1280, 820)
    win.show()
    pump(app, 0.8)

    # Let the real environment probe finish so Home/Deps show real statuses.
    wait_worker(app, lambda: win._env_worker, timeout=60.0)
    pump(app, 0.5)

    # Load the sample mod into the workspace and wait for inspection.
    if SAMPLE_MOD.is_dir():
        win.workspace_page.set_mod_dir(str(SAMPLE_MOD))
        pump(app, 0.3)
        wait_worker(app, lambda: win._inspect_worker, timeout=60.0)
        pump(app, 0.5)
        try:
            mods_root = ROOT / 'inputs' / 'efmi-mods'
            queued = 0
            for extra in sorted(mods_root.iterdir()):
                if extra.is_dir() and queued < 4:
                    win._on_add_to_queue(str(extra), None)  # None -> per-mod auto-detection
                    queued += 1
        except Exception as exc:
            print('queue add skipped:', exc)
        pump(app, 4.2)  # let the success InfoBars fade out

    pages = [
        ('01-home.png', win.home_page),
        ('02-workspace.png', win.workspace_page),
        ('03-batch-queue.png', win.queue_page),
        ('04-mod-library.png', win.library_page),
        ('05-dependencies.png', win.deps_page),
        ('06-logs.png', win.log_page),
    ]
    for name, page in pages:
        win.switchTo(page)
        pump(app, 0.6)
        grab(win, name)

    # Character picker dialog.
    try:
        from studio.gui.widgets.character_picker import CharacterPickerDialog
        picker = CharacterPickerDialog(win.characters, win.workspace_page.selected_char_id, win)
        picker.show()
        pump(app, 0.5)
        grab(picker, '07-character-picker.png')
        picker.close()
        picker.deleteLater()
    except Exception as exc:
        print('character picker skipped:', exc)

    # Changelog dialog.
    try:
        from studio.gui.pages.home import ChangelogDialog
        from studio.version import APP_VERSION
        notes = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8-sig')
        from studio.core.changelog import extract_version_notes
        dlg = ChangelogDialog(APP_VERSION, extract_version_notes(notes, APP_VERSION), win)
        dlg.show()
        pump(app, 0.5)
        grab(dlg, '08-changelog-dialog.png')
        dlg.close()
        dlg.deleteLater()
    except Exception as exc:
        print('changelog dialog skipped:', exc)

    win.close()
    win.deleteLater()
    pump(app, 0.3)
    print('SCREENSHOTS_DONE')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
