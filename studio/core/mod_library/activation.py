"""Activate, deactivate, archive, and delete EFF library mods."""
from __future__ import annotations

from studio.i18n import tr
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from studio.core.characters import list_characters
from studio.core.mod_library.scanner import MANAGED_MARKER, scan_eff_library, set_folder_inis_live
from studio.core.mod_library.importer import _unique_dest

def archive_mods_to_library(
    root: Path,
    plugin_dir: Path,
    folder_names: list[str] | None = None,
    keep_one_per_char: bool = False,
) -> dict[str, Any]:
    """Move EFF mod folders from `plugin/mods/` into `plugin/mod_library/` (renaming mod.ini -> mod.ini.off)."""
    plugin_dir = Path(plugin_dir).resolve()
    mods_dir = plugin_dir / 'mods'
    lib_dir = plugin_dir / 'mod_library'
    lib_dir.mkdir(parents=True, exist_ok=True)

    info = scan_eff_library(root, plugin_dir)
    in_mods = [e for e in info['entries'] if e['in_mods']]
    if folder_names is not None:
        want = set(folder_names)
        targets = [e for e in in_mods if e['folder_name'] in want]
    elif keep_one_per_char:
        seen_chars: set[str] = set()
        targets = []
        for e in in_mods:
            cid = e['char_id']
            if cid != 'other' and e['active']:
                if cid not in seen_chars:
                    seen_chars.add(cid)
                    continue
            if not e['active'] or cid in seen_chars:
                targets.append(e)
    else:
        targets = in_mods

    moved: list[str] = []
    failed: list[tuple[str, str]] = []
    for e in targets:
        src = mods_dir / e['folder_name']
        if not src.is_dir():
            continue
        try:
            (src / MANAGED_MARKER).unlink(missing_ok=True)
            set_folder_inis_live(src, make_live=False)
            dst = _unique_dest(lib_dir, e['folder_name'])
            shutil.move(str(src), str(dst))
            moved.append(dst.name)
        except Exception as exc:
            failed.append((e['folder_name'], str(exc)))
    return {'moved': moved, 'failed': failed}


def activate_mod_in_library(root: Path, plugin_dir: Path, folder_name: str) -> dict[str, Any]:
    """Activate one mod (move from mod_library -> mods, rename mod.ini live, enforce per-char mutex)."""
    plugin_dir = Path(plugin_dir).resolve()
    mods_dir = plugin_dir / 'mods'
    lib_dir = plugin_dir / 'mod_library'
    mods_dir.mkdir(parents=True, exist_ok=True)
    lib_dir.mkdir(parents=True, exist_ok=True)

    info = scan_eff_library(root, plugin_dir)
    target = next((e for e in info['entries'] if e['folder_name'] == folder_name), None)
    if not target:
        raise RuntimeError(tr('library.errors.mod_not_found', folder=folder_name))

    # Disable & move other active mods of the same character into mod_library
    disabled: list[str] = []
    if target['char_id'] != 'other':
        for e in info['entries']:
            if e['folder_name'] == folder_name or not e['in_mods'] or e['char_id'] != target['char_id']:
                continue
            other_src = mods_dir / e['folder_name']
            if other_src.is_dir():
                (other_src / MANAGED_MARKER).unlink(missing_ok=True)
                set_folder_inis_live(other_src, make_live=False)
                try:
                    shutil.move(str(other_src), str(_unique_dest(lib_dir, e['folder_name'])))
                except Exception:
                    pass
                disabled.append(e['folder_name'])

    if not target['in_mods']:
        src = lib_dir / folder_name
        dst = _unique_dest(mods_dir, folder_name)
        shutil.move(str(src), str(dst))
        final_dir = dst
    else:
        final_dir = mods_dir / folder_name

    set_folder_inis_live(final_dir, make_live=True)
    try:
        (final_dir / MANAGED_MARKER).write_text('managed=1\n', encoding='utf-8')
    except Exception:
        pass
    return {'activated': final_dir.name, 'disabled': disabled}


def deactivate_mod_to_library(plugin_dir: Path, folder_name: str) -> str:
    plugin_dir = Path(plugin_dir).resolve()
    src = plugin_dir / 'mods' / folder_name
    lib_dir = plugin_dir / 'mod_library'
    lib_dir.mkdir(parents=True, exist_ok=True)
    if not src.is_dir():
        raise RuntimeError(tr('library.errors.mods_not_found', folder=folder_name))
    (src / MANAGED_MARKER).unlink(missing_ok=True)
    set_folder_inis_live(src, make_live=False)
    dst = _unique_dest(lib_dir, folder_name)
    shutil.move(str(src), str(dst))
    return dst.name


def delete_eff_mod(plugin_dir: Path, folder_name: str, in_mods: bool) -> None:
    sub = 'mods' if in_mods else 'mod_library'
    target = (Path(plugin_dir).resolve() / sub / folder_name)
    if target.is_dir():
        shutil.rmtree(target)
