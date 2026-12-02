"""Runtime installation-layout helpers shared by source and frozen builds.

Three kinds of roots exist (see docs/studio-tauri-rewrite-plan.md section 6):

- ``resource_root()``: read-only program resources (``studio/`` scripts,
  ``locales/``, ``config/``, ``assets/``, bundled docs and plugin files).
- ``data_root()``: writable user data (``dependencies/``, ``inputs/``,
  ``outputs/``, ``work/``). Large download caches live here.
- game plugin directories: resolved from user settings/game detection and
  never derived here.

In a source checkout both roots are the repository root. In frozen portable
layouts they are both the directory containing the executable. Only an
installed layout (or an explicit override) separates them.

Cross-process propagation: every entry point that spawns children (CLI, GUI,
backend) must export ``EFMI2EFF_DATA_ROOT`` before spawning, because Python
interpreters embedded in Blender cannot re-derive the frozen layout.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from studio import platform_compat as _host

DATA_ROOT_ENV = 'EFMI2EFF_DATA_ROOT'
ALT_DATA_ROOT_ENV = 'ENDFIELD_STUDIO_DATA_ROOT'

_LAUNCHER_CONFIG_DIR = 'Endfield-Studio'
_LEGACY_LAUNCHER_CONFIG_DIR = 'Endfield-EFF-Studio'
_LAUNCHER_CONFIG_NAME = 'install.json'


def _source_root() -> Path:
    return Path(__file__).resolve().parents[1]


def is_frozen() -> bool:
    return getattr(sys, 'frozen', False)


def resource_root() -> Path:
    """Return the read-only program resource root for the current layout."""
    if is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        for candidate in (exe_dir, exe_dir / '_internal'):
            if (candidate / 'studio' / 'pipeline' / 'blender' / 'bone_slots.py').is_file():
                return candidate
            # Transitional compatibility with pre-restructure release layouts.
            if (candidate / 'tools' / 'build_bone_slot_map.py').is_file():
                return candidate
        return exe_dir
    return _source_root()


def app_root() -> Path:
    """Backwards-compatible alias for :func:`resource_root`.

    New code must pick ``resource_root()`` or ``data_root()`` explicitly;
    this alias only survives so legacy resource lookups keep working during
    the migration.
    """
    return resource_root()


def _launcher_config_path() -> Path | None:
    # APPDATA on Windows, XDG_CONFIG_HOME (~/.config) elsewhere.
    return _host.launcher_config_path(_LAUNCHER_CONFIG_DIR, _LAUNCHER_CONFIG_NAME)


def _legacy_launcher_config_path() -> Path | None:
    roaming = os.environ.get('APPDATA')
    if not roaming:
        return None
    return Path(roaming) / _LEGACY_LAUNCHER_CONFIG_DIR / _LAUNCHER_CONFIG_NAME


DEPS_DIR_ENV = 'EFMI2EFF_DEPS_DIR'
ALT_DEPS_DIR_ENV = 'ENDFIELD_STUDIO_DEPS_DIR'


def resolve_deps_dir(fallback_root: Path | None = None) -> Path:
    """Effective dependencies directory (blender/animestudio/addon/index caches).

    Resolution order: ``ENDFIELD_STUDIO_DEPS_DIR`` / ``EFMI2EFF_DEPS_DIR`` env var,
    then the ``dependencies_dir`` key in gui-settings.json (users who already have
    the multi-GB toolchain elsewhere can point Studio at it), finally
    ``<fallback_root or data_root>/dependencies``.
    """
    raw = os.environ.get(ALT_DEPS_DIR_ENV) or os.environ.get(DEPS_DIR_ENV)
    if raw and raw.strip():
        return Path(raw.strip()).expanduser().resolve()
    try:
        settings_file = data_root() / 'work' / 'gui-settings.json'
        if settings_file.is_file():
            data = json.loads(settings_file.read_text(encoding='utf-8-sig'))
            custom = str(data.get('dependencies_dir') or '').strip()
            if custom:
                return Path(custom).expanduser().resolve()
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    base = Path(fallback_root).resolve() if fallback_root else data_root()
    return (base / 'dependencies').resolve()


def read_launcher_config() -> dict:
    """Read the small fixed launcher config, falling back to the legacy config dir."""
    for path in (_launcher_config_path(), _legacy_launcher_config_path()):
        if path is None or not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding='utf-8-sig'))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError, TypeError):
            continue
    return {}


def write_launcher_config(config: dict) -> Path:
    """Persist the launcher config atomically next to its final location."""
    path = _launcher_config_path()
    if path is None:
        raise RuntimeError('no launcher config location is available')
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)
    return path


def data_root() -> Path:
    """Return the writable user-data root.

    Resolution order:

    1. ``EFMI2EFF_DATA_ROOT`` environment variable (also set by ``--data-root``).
    2. Source checkout: the repository root (identical to resource root).
    3. Installed layout: ``dataRoot`` from the launcher config (the installer
       writes it, so it must win over the portable heuristic below — an NSIS
       install under Program Files has resources next to the exe but no
       write permission there).
    4. Frozen portable layout: program resources live next to the exe, so the
       exe directory is the data root as before.
    5. Fallback: ``%LOCALAPPDATA%/Endfield-Studio/data`` (auto-inheriting
       ``%LOCALAPPDATA%/Endfield-EFF-Studio/data`` if it exists while the new
       location does not).
    """
    override = (os.environ.get(ALT_DATA_ROOT_ENV) or os.environ.get(DATA_ROOT_ENV, '')).strip()
    if override:
        return Path(override).expanduser().resolve()
    if not is_frozen():
        return _source_root()
    exe_dir = Path(sys.executable).resolve().parent
    configured = read_launcher_config().get('dataRoot')
    if isinstance(configured, str) and configured.strip():
        return Path(configured).expanduser().resolve()
    # Portable: program resources physically sit next to the executable
    # (data historically did too). Detect the marker files directly instead
    # of comparing against resource_root(), whose own last-resort fallback
    # would make every layout look portable.
    markers = ('studio', 'pipeline', 'blender', 'bone_slots.py')
    legacy_markers = ('tools', 'build_bone_slot_map.py')
    for candidate in (exe_dir, exe_dir / '_internal'):
        if candidate.joinpath(*markers).is_file() or candidate.joinpath(*legacy_markers).is_file():
            return exe_dir
    base = _host.local_app_data_dir()
    preferred = (base / _LAUNCHER_CONFIG_DIR / 'data').resolve()
    legacy = (base / _LEGACY_LAUNCHER_CONFIG_DIR / 'data').resolve()
    if not preferred.exists() and legacy.exists():
        return legacy
    return preferred


def resource_file(*parts: str) -> Path:
    """Return a file inside the read-only resource tree."""
    return resource_root().joinpath(*parts)


def data_file(*parts: str) -> Path:
    """Return a file inside the writable data tree."""
    return data_root().joinpath(*parts)


def runtime_file(*parts: str) -> Path:
    """Legacy alias for :func:`resource_file`."""
    return resource_file(*parts)


def export_data_root_env() -> Path:
    """Resolve the data root and export it for child processes.

    Blender/CLI children cannot always re-derive the frozen layout, so every
    entry point must call this before spawning them.
    """
    root = data_root()
    os.environ[DATA_ROOT_ENV] = str(root)
    return root
