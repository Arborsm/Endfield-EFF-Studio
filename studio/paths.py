"""Runtime installation-layout helpers shared by source and frozen builds.

Three kinds of roots exist (see docs/studio-tauri-rewrite-plan.md section 6):

- ``resource_root()``: read-only program resources (``studio/`` scripts,
  ``locales/``, ``config/``, ``assets/``, bundled docs and plugin files).
- ``data_root()``: writable user data (``dependencies/``, ``inputs/``,
  ``outputs/``, ``work/``). Large download caches live here.
- game plugin directories: resolved from user settings/game detection and
  never derived here.

In a source checkout both roots are the repository root. Frozen builds keep
resources next to the executable, but writable data is fixed to the per-user
application-data directory (``%APPDATA%`` on Windows). Environment/CLI
overrides remain internal development and child-process propagation hooks;
they are not a user-facing data-root migration mechanism.

Cross-process propagation: every entry point that spawns children (CLI, GUI,
backend) must export ``EFMI2EFF_DATA_ROOT`` before spawning, because Python
interpreters embedded in Blender cannot re-derive the frozen layout.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from studio import platform_compat as _host

DATA_ROOT_ENV = 'EFMI2EFF_DATA_ROOT'
ALT_DATA_ROOT_ENV = 'ENDFIELD_STUDIO_DATA_ROOT'

_APP_DATA_DIR = 'Endfield-Studio'
_LEGACY_APP_DATA_DIR = 'Endfield-EFF-Studio'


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



DEPS_DIR_ENV = 'EFMI2EFF_DEPS_DIR'
ALT_DEPS_DIR_ENV = 'ENDFIELD_STUDIO_DEPS_DIR'


def resolve_deps_dir(fallback_root: Path | None = None) -> Path:
    """Effective dependencies directory (blender/animestudio/addon/index caches).

    Resolution order: ``ENDFIELD_STUDIO_DEPS_DIR`` / ``EFMI2EFF_DEPS_DIR``
    non-persistent environment override, then ``<fallback_root or data_root>/dependencies``.
    Per-component paths are configured separately in the persistent settings;
    there is no persisted whole-dependencies-directory override.
    """
    raw = os.environ.get(ALT_DEPS_DIR_ENV) or os.environ.get(DEPS_DIR_ENV)
    if raw and raw.strip():
        return Path(raw.strip()).expanduser().resolve()
    base = Path(fallback_root).resolve() if fallback_root else data_root()
    return (base / 'dependencies').resolve()



def _default_data_base() -> Path:
    """Per-user application-data base used by fresh frozen installations."""
    roaming = (os.environ.get('APPDATA') or '').strip()
    if roaming:
        return Path(roaming)
    if _host.NATIVE_WINDOWS:
        return Path.home() / 'AppData' / 'Roaming'
    # There is no roaming-profile concept on Linux; XDG data is the closest
    # user-owned application-data location.
    return _host.local_app_data_dir()


def data_root() -> Path:
    """Return the writable user-data root.

    Resolution order:

    1. ``EFMI2EFF_DATA_ROOT`` environment variable (also set by ``--data-root``).
       This is retained for development, tests and child-process propagation.
    2. Source checkout: the repository root (identical to resource root).
    3. Frozen layouts: ``%APPDATA%/Endfield-Studio/data`` on Windows (XDG data
       elsewhere). Program resources may still live next to the exe, but
       writable user data no longer does.
    4. If the fresh location does not exist yet, inherit the legacy roaming
       ``Endfield-EFF-Studio`` data directory. Data physically inside a
       portable program directory or in a historical launcher config is
       intentionally not adopted as a custom data root.
    """
    override = (os.environ.get(ALT_DATA_ROOT_ENV) or os.environ.get(DATA_ROOT_ENV, '')).strip()
    if override:
        return Path(override).expanduser().resolve()
    if not is_frozen():
        return _source_root()

    roaming_base = _default_data_base()
    preferred = (roaming_base / _APP_DATA_DIR / 'data').resolve()
    legacy = (roaming_base / _LEGACY_APP_DATA_DIR / 'data').resolve()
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
