"""Persistent Studio GUI settings."""
from studio.gui.common import *  # noqa: F401,F403

SETTINGS_PATH = ROOT / 'work' / 'gui-settings.json'


def load_settings() -> dict[str, Any]:
    try:
        if SETTINGS_PATH.is_file():
            return json.loads(SETTINGS_PATH.read_text(encoding='utf-8-sig'))
    except Exception:
        pass
    return {}


def save_settings(data: dict[str, Any]) -> None:
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_PATH.with_name(SETTINGS_PATH.name + '.tmp')
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(SETTINGS_PATH)
    except Exception:
        pass
