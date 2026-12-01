"""EFMI/XXMI source-mod directory discovery and scanning."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from studio import platform_compat as pc
from studio.core.characters import list_characters
from studio.core.mod_library.scanner import SKIP_EFMI_DIR_TOKENS, SKIP_INI_TOKENS


def _wine_xxmi_mod_dirs() -> list[Path]:
    """XXMI/EFMI mod directories inside Wine prefixes (Linux/macOS hosts).

    The launcher is a Windows program, so its config and mod folders live in a
    prefix and the configured ``importer_folder`` is a Windows path that has to
    be translated back to the host.
    """
    import json

    results: list[Path] = []
    for _label, prefix in pc.wine_prefix_roots():
        users = prefix / 'drive_c' / 'users'
        try:
            user_dirs = sorted(child for child in users.iterdir() if child.is_dir())
        except OSError:
            continue
        for user in user_dirs:
            if user.name.lower() in ('public', 'default', 'default user', 'all users'):
                continue
            for appdata in (user / 'AppData' / 'Roaming', user / 'AppData' / 'Local'):
                for launcher in (appdata / 'XXMI Launcher', appdata / 'XXMI', appdata / 'EFMI'):
                    results.extend([
                        launcher / 'EFMI' / 'Mods',
                        launcher / 'Mods',
                        launcher / 'Resources' / 'Packages' / 'EFMI' / 'Mods',
                    ])
                    config_file = launcher / 'XXMI Launcher Config.json'
                    if not config_file.is_file():
                        continue
                    try:
                        config = json.loads(config_file.read_text(encoding='utf-8-sig', errors='ignore'))
                        importer = ((config.get('Importers') or {}).get('EFMI') or {}).get('Importer') or {}
                        configured = str(importer.get('importer_folder') or '').strip()
                    except Exception:
                        continue
                    if not configured:
                        continue
                    translated = pc.to_host_path(configured, prefix=prefix)
                    if translated is not None:
                        results.append(translated / 'Mods')
    return results

def detect_efmi_mods_dirs(root: Path | None = None) -> list[str]:
    """Auto-detect common EFMI / XXMI Launcher Mods directories via XXMI config, registry, and standard paths."""
    import json
    cands: list[Path] = []
    env_dir = os.environ.get('EFMI_MODS_DIR')
    if env_dir:
        cands.append(Path(env_dir).expanduser())

    # 1. Inspect XXMI Launcher Config.json (reads user's custom EFMI importer_folder directly)
    xxmi_roots: list[Path] = []
    for env_base in ('APPDATA', 'LOCALAPPDATA', 'USERPROFILE'):
        val = os.environ.get(env_base)
        if val:
            xxmi_roots.extend([
                Path(val) / 'XXMI Launcher',
                Path(val) / 'XXMI',
            ])
    if not pc.NATIVE_WINDOWS:
        cands.extend(_wine_xxmi_mod_dirs())
    if os.name == 'nt':
        try:
            import winreg
            for hive, sub in (
                (winreg.HKEY_CURRENT_USER, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
                (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
                (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
            ):
                try:
                    with winreg.OpenKey(hive, sub) as ukey:
                        idx = 0
                        while True:
                            try:
                                cn = winreg.EnumKey(ukey, idx)
                                idx += 1
                            except OSError:
                                break
                            try:
                                with winreg.OpenKey(ukey, cn) as ckey:
                                    disp = str(winreg.QueryValueEx(ckey, 'DisplayName')[0])
                                    if 'xxmi' in disp.lower() or 'efmi' in disp.lower():
                                        loc = str(winreg.QueryValueEx(ckey, 'InstallLocation')[0]).strip().strip('"')
                                        if loc:
                                            xxmi_roots.append(Path(loc))
                            except OSError:
                                pass
                except OSError:
                    pass
        except Exception:
            pass

    for xr in xxmi_roots:
        cfg_file = xr / 'XXMI Launcher Config.json'
        if cfg_file.is_file():
            try:
                cfg = json.loads(cfg_file.read_text(encoding='utf-8-sig', errors='ignore'))
                efmi_imp = ((cfg.get('Importers') or {}).get('EFMI') or {}).get('Importer') or {}
                imp_folder = str(efmi_imp.get('importer_folder') or '').strip()
                if imp_folder:
                    p = Path(imp_folder)
                    cands.append(p / 'Mods' if p.is_absolute() else (xr / p / 'Mods'))
            except Exception:
                pass
        cands.extend([
            xr / 'EFMI' / 'Mods',
            xr / 'Resources' / 'Packages' / 'EFMI' / 'Mods',
        ])

    for env_base in ('APPDATA', 'LOCALAPPDATA', 'USERPROFILE'):
        val = os.environ.get(env_base)
        if val:
            cands.append(Path(val) / 'EFMI' / 'Mods')

    for drv in 'CDEFGHIJKLMNOPQRSTUVWXYZ':
        if not Path(f'{drv}:/').exists():
            continue
        for rel in (
            'XXMI Launcher/EFMI/Mods',
            'Games/XXMI Launcher/EFMI/Mods',
            'Games/EFMI/Mods',
            'EFMI/Mods',
            'Software/XXMI Launcher/EFMI/Mods',
            'Tools/XXMI Launcher/EFMI/Mods',
        ):
            cands.append(Path(f'{drv}:/{rel}'))
    if root is not None:
        cands.append(Path(root) / 'inputs' / 'efmi-mods')

    found: list[str] = []
    seen: set[str] = set()
    for c in cands:
        try:
            if c.is_dir():
                rc = str(c.resolve())
                key = rc.lower() if pc.NATIVE_WINDOWS else rc
                if key not in seen:
                    seen.add(key)
                    found.append(rc)
        except OSError:
            pass
    return found


def _looks_like_efmi_character_mod(folder: Path) -> Path | None:
    """Return main INI path if folder looks like an EFMI/XXMI character mod root."""
    return _classify_efmi_folder(folder)[0]


def _classify_efmi_folder(folder: Path) -> tuple[Path | None, bool]:
    """Return (main INI path, matched-via-primary-pass) for an EFMI character mod folder."""
    try:
        inis = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == '.ini']
    except OSError:
        return None, False
    if not inis:
        return None, False

    def score_ini(ini: Path) -> int:
        try:
            txt = ini.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            return -1
        low = txt.lower()
        # Exclude EFF Format 3 packages
        if '[mod]' in low and 'target.path=' in low:
            return -1
        score = 0
        if 'textureoverride' in low:
            score += 4
        if 'drawindexed' in low:
            score += 4
        if 'commandlist_draw_' in low or 'efmiv1' in low:
            score += 3
        if 'vb0' in low or 'ib =' in low or 'ib=' in low:
            score += 2
        return score

    def best_of(candidates: list[Path]) -> Path | None:
        best_ini = None
        best_score = -1
        for ini in candidates:
            score = score_ini(ini)
            if score >= 6 and score > best_score:
                best_score = score
                best_ini = ini
        return best_ini

    primary = [p for p in inis if not any(tok in p.name.lower() for tok in SKIP_INI_TOKENS)]
    found = best_of(primary)
    if found is not None:
        return found, True
    # Some single-INI mods ship their main script under an auxiliary-looking
    # name (for example `mod_rabbitfx.ini` from the RabbitFX template). Only
    # fall back to token-skipped names when no regular INI qualified.
    return best_of([p for p in inis if p not in primary]), False


def scan_efmi_mods_dir(efmi_mods_dir: Path, existing_library_folders: set[str] | None = None, include_disabled: bool = False) -> list[dict[str, Any]]:
    """Recursively discover convertible EFMI/XXMI character mods inside an EFMI Mods directory."""
    base = Path(efmi_mods_dir).resolve()
    if not base.is_dir():
        return []
    existing_norm = {re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', n.lower().removesuffix('-eff')) for n in (existing_library_folders or set())}

    skip_tokens = tuple(t for t in SKIP_EFMI_DIR_TOKENS if t != 'disabled') if include_disabled else SKIP_EFMI_DIR_TOKENS

    results: list[dict[str, Any]] = []
    visited_roots: list[Path] = []

    def walk(cur: Path, depth: int) -> None:
        if depth > 4:
            return
        name_low = cur.name.lower()
        main_ini: Path | None = None
        primary_hit = False
        if depth > 0:
            main_ini, primary_hit = _classify_efmi_folder(cur)
        # Directory-name tokens are only a noise filter for descending. A folder
        # whose own INI positively scores as a character mod in the primary pass
        # is real content regardless of its name (e.g. "GUI_Animation" mods);
        # the token skip still wins for folders that only match through the
        # auxiliary-INI fallback (RabbitFX/ShaderFixes utility dirs).
        if depth > 0 and (name_low.startswith('.') or (any(tok in name_low for tok in skip_tokens) and not primary_hit)):
            return
        if depth > 0:
            if main_ini is not None:
                if not any(r == cur or r in cur.parents for r in visited_roots):
                    visited_roots.append(cur)
                    norm_name = re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', cur.name.lower())
                    already = norm_name in existing_norm or any(
                        norm_name and (norm_name in ex or ex in norm_name) for ex in existing_norm if len(ex) >= 5
                    )
                    results.append({
                        'name': cur.name,
                        'path': str(cur),
                        'ini': main_ini.name,
                        'already_in_library': already,
                    })
                return
        try:
            children = sorted((p for p in cur.iterdir() if p.is_dir()), key=lambda p: p.name.lower())
        except OSError:
            return
        for child in children:
            walk(child, depth + 1)

    walk(base, 0)
    return results
