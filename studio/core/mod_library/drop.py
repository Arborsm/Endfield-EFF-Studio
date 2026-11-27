"""Drag-and-drop payload classification and temporary extraction."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from studio.core.characters import list_characters
from studio.core.mod_library.efmi_scan import _looks_like_efmi_character_mod, scan_efmi_mods_dir
from studio.core.mod_library.importer import _discover_eff_packages_in_tree, _safe_extract_archive

def classify_and_prepare_drop(src_path: Path, staging_root: Path) -> tuple[str, list[Path]]:
    """Classify a dropped folder or archive (.zip/.7z/.rar) as ('eff', [...]), ('efmi', [...]), or ('unknown', []).

    For EFMI archives, extracts into `<staging_root>/<stem>` so the converter can run directly on the folder.
    """
    src = Path(src_path).resolve()
    if src.is_dir():
        eff_pkgs = _discover_eff_packages_in_tree(src)
        if eff_pkgs:
            return 'eff', [src]
        if _looks_like_efmi_character_mod(src) is not None:
            return 'efmi', [src]
        nested_efmi = scan_efmi_mods_dir(src)
        if nested_efmi:
            return 'efmi', [Path(x['path']) for x in nested_efmi]
        return 'unknown', []

    if src.is_file() and src.suffix.lower() in ('.zip', '.7z', '.rar'):
        with tempfile.TemporaryDirectory(prefix='drop_probe_') as td:
            probe_dir = Path(td)
            _safe_extract_archive(src, probe_dir)
            eff_pkgs = _discover_eff_packages_in_tree(probe_dir)
            if eff_pkgs:
                return 'eff', [src]
            efmi_mods = scan_efmi_mods_dir(probe_dir)
            if not efmi_mods and _looks_like_efmi_character_mod(probe_dir) is not None:
                efmi_mods = [{'path': str(probe_dir)}]
            if efmi_mods:
                dest_root = (Path(staging_root).resolve() / src.stem)
                if dest_root.exists():
                    shutil.rmtree(dest_root, ignore_errors=True)
                dest_root.mkdir(parents=True, exist_ok=True)
                shutil.copytree(probe_dir, dest_root, dirs_exist_ok=True)
                if _looks_like_efmi_character_mod(dest_root) is not None:
                    return 'efmi', [dest_root]
                found = scan_efmi_mods_dir(dest_root)
                return ('efmi', [Path(x['path']) for x in found]) if found else ('unknown', [])
    return 'unknown', []
