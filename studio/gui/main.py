"""EFMI / XXMI -> EFF Studio GUI entry point and compatibility facade.

The implementation is split into focused modules under ``studio.gui``. This
module preserves the historical import surface and starts the application when
run directly.
"""
from studio.gui.common import *  # noqa: F401,F403

import sys
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from studio.gui.constants import *  # noqa: F401,F403,E402
from studio.gui.settings import SETTINGS_PATH, load_settings, save_settings  # noqa: F401,E402
from studio.gui.ui_helpers import disable_smooth_scroll, set_path_text  # noqa: F401,E402
from studio.gui.keymap import EFF_SPECIAL_KEYS, format_eff_key_display, qt_key_event_to_eff, resolve_default_eff_keys, validate_eff_key  # noqa: F401,E402
from studio.gui.media import load_avatar, make_monogram_pixmap  # noqa: F401,E402
from studio.gui.progress import format_index_progress_text, kill_process_tree, parse_progress_line  # noqa: F401,E402
from studio.gui.workers import EnvProbeWorker, ModInspectWorker, ProcessStreamWorker, UpdateCheckWorker  # noqa: F401,E402
from studio.gui.widgets.cards import StatusBadge, StudioCard  # noqa: F401,E402
from studio.gui.widgets.buttons import GoldCTAButton  # noqa: F401,E402
from studio.gui.widgets.hotkey import HotkeyRecorderButton  # noqa: F401,E402
from studio.gui.widgets.character_picker import CharacterPickerDialog, CharacterTile  # noqa: F401,E402
from studio.gui.widgets.drop_zone import DropZoneCard  # noqa: F401,E402
from studio.gui.log_format import _MiniLogHighlighter, _log_line_level  # noqa: F401,E402
from studio.gui.pages.workspace import WorkspacePage  # noqa: F401,E402
from studio.gui.pages.queue import QueuePage  # noqa: F401,E402
from studio.gui.pages.mod_profile import ModProfilePage, SwitchRowWidget  # noqa: F401,E402
from studio.gui.pages.deps import DependencyCard, DepsPage  # noqa: F401,E402
from studio.gui.pages.logs import LogPage  # noqa: F401,E402
from studio.gui.main_window import ConverterStudioWindow  # noqa: F401,E402
from studio.i18n import set_language  # noqa: E402

def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setFont(QFont('Microsoft YaHei UI', 10))
    icon_file = ROOT / 'assets' / 'app_icon.svg'
    if not icon_file.is_file():
        icon_file = ROOT / 'assets' / 'app_icon.ico'
    if icon_file.is_file():
        app.setWindowIcon(QIcon(str(icon_file)))

    saved = load_settings()
    set_language(saved.get('language', 'system'), saved.get('language'))
    theme_mode = saved.get('theme', 'dark')
    if theme_mode == 'light':
        setTheme(Theme.LIGHT)
    elif theme_mode == 'auto':
        setTheme(Theme.AUTO)
    else:
        setTheme(Theme.DARK)
    setThemeColor(ACCENT_COLOR)

    window = ConverterStudioWindow()
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
