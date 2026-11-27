"""EFF Mod Library & EFMI Mods Scanner / Importer for Endfield EFF Studio.

Manages `<GameDir>/plugin/mods/` (active EFF mods) and `<GameDir>/plugin/mod_library/`
(dormant library mods with `mod.ini.off`), matching the exact mutex & ini-off semantics
of the bundled in-game `eff_mod_switcher.dll` plugin.
"""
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

SKIP_EFMI_DIR_TOKENS = (
    'disabled', 'rabbitfx', 'efmittl', 'orfix', 'texfx', 'shaderfixes',
    'buffervalues', 'crossib', 'hairlineskip', 'ibskip', 'core', 'libs',
    'lib', 'utils', 'tools', 'backups', 'backup', 'gui', 'textures', 'buffers',
)

SKIP_INI_TOKENS = (
    'disabled', 'rabbitfx', 'efmittl', 'orfix', 'texfx', 'ibskip',
    'hairoutlineskip', 'crossibclassifier', 'chestdrag', 'lenstransparency',
    'colorpanel', 'gui', 'detecthover', 'drawpublic', 'mouse', 'velo',
)


def _find_7z() -> str | None:
    for cand in (
        shutil.which('7z'),
        shutil.which('7za'),
        r'C:\Program Files\7-Zip\7z.exe',
        r'C:\Program Files (x86)\7-Zip\7z.exe',
    ):
        if cand and Path(cand).is_file():
            return str(cand)
    return None


def _build_char_token_map(root: Path) -> list[tuple[str, str, str]]:
    """Return list of (lowercase_token, char_id, display_name) sorted longest-first."""
    chars = list_characters(root)
    tokens: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for ch in chars:
        cid = str(ch.get('id') or '')
        disp = str(ch.get('display_name') or cid)
        internal = str(ch.get('internal') or '').lower()
        prefab = str(ch.get('prefab') or '').lower()
        cands = [internal] if internal else []
        if internal:
            m = re.match(r'^chr_\d+_([a-z0-9_]+)$', internal)
            if m:
                cands.append(f'actor_{m.group(1)}')
                cands.append(m.group(1))
        if prefab:
            stem = Path(prefab).stem
            cands.append(stem)
        for tok in cands:
            tok = tok.strip().lower()
            if len(tok) >= 3 and tok not in seen:
                seen.add(tok)
                tokens.append((tok, cid, disp))
    tokens.sort(key=lambda x: len(x[0]), reverse=True)
    return tokens


def _match_char_from_ini(ini_path: Path, token_map: list[tuple[str, str, str]]) -> tuple[str, str, int]:
    """Return (char_id, display_name, switch_count) parsed from a mod.ini / mod.ini.off."""
    try:
        txt = ini_path.read_text(encoding='utf-8', errors='ignore')
    except Exception:
        return 'other', '其他 / 未分组', 0

    switch_count = len(re.findall(r'^\[KeySwitch\d+\]', txt, re.M))
    target_votes: dict[str, int] = {}
    source_votes: dict[str, int] = {}
    disp_map: dict[str, str] = {}

    for raw in txt.splitlines():
        low = raw.strip().lower()
        if low.startswith(('target.path=', 'target.asset=')):
            bucket = target_votes
        elif low.startswith(('source.path=', 'source.asset=')):
            bucket = source_votes
        else:
            continue
        for tok, cid, disp in token_map:
            if tok in low:
                bucket[cid] = bucket.get(cid, 0) + 1
                disp_map[cid] = disp
                break

    chosen = target_votes or source_votes
    if chosen:
        best_cid = max(chosen.items(), key=lambda kv: kv[1])[0]
        return best_cid, disp_map.get(best_cid, best_cid), switch_count
    return 'other', '其他 / 未分组', switch_count


def _find_preview_in_dir(folder: Path) -> Path | None:
    for name in ('preview.jpg', 'preview.jpeg', 'preview.png', '1.jpg', '1.png', 'cover.jpg', 'cover.png'):
        p = folder / name
        if p.is_file():
            return p
    return None


def _dir_size_mb(folder: Path) -> float:
    total = 0
    for p in folder.rglob('*'):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return round(total / (1024 * 1024), 1)


def _find_mod_inis(folder: Path) -> tuple[list[Path], list[Path]]:
    live: list[Path] = []
    off: list[Path] = []
    for p in folder.rglob('*'):
        if p.is_file():
            low = p.name.lower()
            if low == 'mod.ini':
                live.append(p)
            elif low == 'mod.ini.off':
                off.append(p)
    live.sort(key=lambda x: (len(x.parts), str(x)))
    off.sort(key=lambda x: (len(x.parts), str(x)))
    return live, off


def set_folder_inis_live(folder: Path, make_live: bool) -> int:
    """Rename all mod.ini <-> mod.ini.off inside folder. Returns count renamed."""
    live, off = _find_mod_inis(folder)
    targets = off if make_live else live
    changed = 0
    for src in targets:
        dst = src.with_name('mod.ini' if make_live else 'mod.ini.off')
        if dst.exists() and dst != src:
            dst.unlink(missing_ok=True)
        src.rename(dst)
        changed += 1
    return changed


MANAGED_MARKER = '.eff_managed'


def _load_switcher_selected_folders(plugin_dir: Path) -> set[str]:
    """Read active folder names tracked by eff_mod_switcher_state.json (if present)."""
    out: set[str] = set()
    for name in ('eff_mod_switcher_state.json', 'eff_mod_switcher.json'):
        p = plugin_dir / name
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding='utf-8-sig', errors='ignore'))
            sel = data.get('selected') or data.get('selectedByChar') or {}
            if isinstance(sel, dict):
                for v in sel.values():
                    if isinstance(v, str) and v.strip():
                        out.add(v.strip())
        except Exception:
            pass
    return out


def scan_eff_library(root: Path, plugin_dir: Path) -> dict[str, Any]:
    """Scan `<plugin_dir>/mods` and `<plugin_dir>/mod_library` for EFF packages."""
    plugin_dir = Path(plugin_dir).resolve()
    mods_dir = plugin_dir / 'mods'
    lib_dir = plugin_dir / 'mod_library'
    token_map = _build_char_token_map(root)
    switcher_selected = _load_switcher_selected_folders(plugin_dir)

    entries: list[dict[str, Any]] = []
    for sub_dir, in_mods in ((mods_dir, True), (lib_dir, False)):
        if not sub_dir.is_dir():
            continue
        for ent in sorted(sub_dir.iterdir(), key=lambda p: p.name.lower()):
            if not ent.is_dir() or ent.name.startswith('.'):
                continue
            live, off = _find_mod_inis(ent)
            if not live and not off:
                continue
            ini_for_parse = live[0] if live else off[0]
            char_id, char_disp, sw_cnt = _match_char_from_ini(ini_for_parse, token_map)
            prev = _find_preview_in_dir(ent)
            is_managed = bool(in_mods and ((ent / MANAGED_MARKER).is_file() or (bool(live) and ent.name in switcher_selected)))
            entries.append({
                'folder_name': ent.name,
                'path': str(ent.resolve()),
                'in_mods': in_mods,
                'managed': is_managed,
                'live': bool(live),
                'active': bool(in_mods and live),
                'char_id': char_id,
                'char_display': char_disp,
                'switch_count': sw_cnt,
                'size_mb': _dir_size_mb(ent),
                'preview_path': str(prev.resolve()) if prev else '',
            })

    # Detect unmanaged folders sitting in plugin/mods/ and same-character conflicts
    in_mods_list = [e for e in entries if e['in_mods']]
    unmanaged_in_mods = [e for e in in_mods_list if not e['managed']]
    active_by_char: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        if e['active'] and e['char_id'] != 'other':
            active_by_char.setdefault(e['char_id'], []).append(e)
    conflicts = {cid: lst for cid, lst in active_by_char.items() if len(lst) > 1}

    entries.sort(key=lambda e: (not e['active'], e['char_display'], e['folder_name'].lower()))
    return {
        'plugin_dir': str(plugin_dir),
        'mods_dir': str(mods_dir),
        'library_dir': str(lib_dir),
        'entries': entries,
        'in_mods_count': len(in_mods_list),
        'unmanaged_in_mods_count': len(unmanaged_in_mods),
        'active_count': sum(1 for e in entries if e['active']),
        'library_count': sum(1 for e in entries if not e['in_mods']),
        'conflict_chars': list(conflicts.keys()),
        'conflict_count': sum(len(v) - 1 for v in conflicts.values()),
    }


def _unique_dest(parent: Path, name: str) -> Path:
    dst = parent / name
    if not dst.exists():
        return dst
    for n in range(2, 200):
        cand = parent / f'{name}_{n}'
        if not cand.exists():
            return cand
    raise RuntimeError(f'无法为 {name} 分配唯一目标目录名')


def _safe_extract_archive(archive_path: Path, target_dir: Path) -> None:
    ext = archive_path.suffix.lower()
    if ext == '.zip':
        with zipfile.ZipFile(archive_path) as zf:
            for member in zf.infolist():
                dest = (target_dir / member.filename).resolve()
                if target_dir.resolve() != dest and target_dir.resolve() not in dest.parents:
                    raise RuntimeError(f'压缩包路径不安全: {member.filename}')
                zf.extract(member, target_dir)
        return
    seven_z = _find_7z()
    if seven_z and ext in ('.7z', '.rar', '.tar', '.gz'):
        cp = subprocess.run(
            [seven_z, 'x', '-y', f'-o{target_dir}', str(archive_path)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
        )
        if cp.returncode != 0:
            raise RuntimeError(f'7z 解压失败 ({cp.returncode}): {(cp.stdout or "")[-400:]}')
        return
    raise RuntimeError(f'暂不支持的压缩格式 {ext}（原生支持 .zip；安装 7-Zip 后支持 .7z / .rar）')


def _discover_eff_packages_in_tree(base: Path) -> list[Path]:
    """Find EFF package root directories (directories containing mod.ini or mod.ini.off)."""
    roots: list[Path] = []
    for p in sorted(base.rglob('*')):
        if not p.is_file() or p.name.lower() not in ('mod.ini', 'mod.ini.off'):
            continue
        pkg_dir = p.parent
        # Verify it looks like an EFF package (Format 3 or target.path / [Mod]), not an EFMI mod
        try:
            txt = p.read_text(encoding='utf-8', errors='ignore')[:4096]
        except Exception:
            continue
        if '[Mod]' not in txt and 'target.path=' not in txt and 'format=' not in txt:
            continue
        if not any(r == pkg_dir or r in pkg_dir.parents for r in roots):
            roots.append(pkg_dir)
    return roots


def import_eff_source(src_path: Path, plugin_dir: Path, overwrite: bool = False) -> list[Path]:
    """Import an EFF mod folder or archive (.zip/.7z/.rar) into `<plugin_dir>/mod_library/`."""
    src = Path(src_path).resolve()
    lib_dir = (Path(plugin_dir).resolve() / 'mod_library')
    lib_dir.mkdir(parents=True, exist_ok=True)

    imported: list[Path] = []
    if src.is_file():
        with tempfile.TemporaryDirectory(prefix='eff_import_') as td:
            staging = Path(td)
            _safe_extract_archive(src, staging)
            pkgs = _discover_eff_packages_in_tree(staging)
            if not pkgs:
                raise RuntimeError(f'压缩包 {src.name} 中未找到有效的 EFF Mod（需含 EFF 格式的 mod.ini）')
            for pkg in pkgs:
                name = src.stem if pkg == staging else pkg.name
                dst = (lib_dir / name) if overwrite else _unique_dest(lib_dir, name)
                if overwrite and dst.exists():
                    shutil.rmtree(dst)
                shutil.copytree(pkg, dst)
                # Also grab sibling preview image if archive had preview beside single inner folder
                if not _find_preview_in_dir(dst) and pkg.parent != staging:
                    sib_prev = _find_preview_in_dir(pkg.parent)
                    if sib_prev:
                        shutil.copy2(sib_prev, dst / f'preview{sib_prev.suffix.lower()}')
                elif not _find_preview_in_dir(dst):
                    sib_prev = _find_preview_in_dir(staging)
                    if sib_prev:
                        shutil.copy2(sib_prev, dst / f'preview{sib_prev.suffix.lower()}')
                set_folder_inis_live(dst, make_live=False)
                imported.append(dst)
        return imported

    if src.is_dir():
        pkgs = _discover_eff_packages_in_tree(src)
        if not pkgs:
            raise RuntimeError(f'目录 {src.name} 中未找到有效的 EFF Mod（需含 EFF 格式的 mod.ini）')
        for pkg in pkgs:
            name = src.name if pkg == src else pkg.name
            dst = (lib_dir / name) if overwrite else _unique_dest(lib_dir, name)
            if overwrite and dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(pkg, dst)
            if not _find_preview_in_dir(dst) and pkg != src:
                sib_prev = _find_preview_in_dir(src)
                if sib_prev:
                    shutil.copy2(sib_prev, dst / f'preview{sib_prev.suffix.lower()}')
            set_folder_inis_live(dst, make_live=False)
            imported.append(dst)
        return imported

    raise RuntimeError(f'路径不存在: {src}')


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
        raise RuntimeError(f'未找到 Mod: {folder_name}')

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
        raise RuntimeError(f'mods 中未找到 {folder_name}')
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


EFF_RESERVED_KEYS = {'F9', 'F10', 'F11', 'F12', 'INSERT', 'INS', 'HOME', 'END', 'ESCAPE', 'ESC', 'ALT+F4'}
EFF_SPECIAL_KEYS = {
    'INSERT', 'DELETE', 'HOME', 'END', 'PAGEUP', 'PAGEDOWN',
    'LEFT', 'RIGHT', 'UP', 'DOWN', 'SPACE', 'ENTER', 'ESC',
    'TAB', 'BACKSPACE', 'CAPSLOCK', 'TILDE',
    'NUMPADPLUS', 'NUMPADMINUS', 'NUMPADMULTIPLY',
    'NUMPADDIVIDE', 'NUMPADDECIMAL',
}


def validate_eff_key_expr(raw: str) -> str | None:
    parts = [p.strip().upper() for p in re.split(r'[\s+]+', str(raw or '').strip()) if p.strip()]
    if not parts:
        return None
    mods = parts[:-1]
    if any(m not in {'CTRL', 'SHIFT', 'ALT'} for m in mods) or len(set(mods)) != len(mods):
        return None
    key = parts[-1]
    if not (
        re.fullmatch(r'[A-Z0-9]', key)
        or re.fullmatch(r'NUMPAD[0-9]', key)
        or key in EFF_SPECIAL_KEYS
        or re.fullmatch(r'F(?:[1-9]|1[0-9]|2[0-4])', key)
    ):
        return None
    ordered = [m for m in ('CTRL', 'SHIFT', 'ALT') if m in mods]
    return '+'.join(ordered + [key])


def load_eff_mod_switches(mod_dir: Path) -> dict[str, Any]:
    """Read [KeySwitchN] entries and key_switch_enabled directly from an EFF mod's mod.ini / mod.ini.off."""
    live, off = _find_mod_inis(Path(mod_dir))
    ini_path = live[0] if live else (off[0] if off else None)
    if ini_path is None:
        return {'ini_path': '', 'key_switch_enabled': True, 'switches': []}

    text = ini_path.read_text(encoding='utf-8', errors='replace')
    switches: list[dict[str, Any]] = []
    key_switch_enabled = True
    cur_sec = ''
    cur: dict[str, Any] | None = None

    def flush() -> None:
        nonlocal cur
        if cur is not None:
            switches.append(cur)
            cur = None

    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith('[') and s.endswith(']'):
            flush()
            cur_sec = s[1:-1].strip()
            if cur_sec.startswith('KeySwitch'):
                cur = {'section': cur_sec, 'key': '', 'label': cur_sec, 'type': 'cycle', 'variable': '', 'values': ''}
            continue
        if '=' not in s or s.startswith(';'):
            continue
        k, v = s.split('=', 1)
        k = k.strip()
        v = v.strip()
        if cur_sec == 'Mod' and k.lower() == 'key_switch_enabled':
            key_switch_enabled = v.lower() not in ('0', 'false')
        elif cur is not None:
            kl = k.lower()
            if kl == 'key':
                cur['key'] = v
            elif kl == 'label':
                cur['label'] = v
            elif kl == 'type':
                cur['type'] = v
            elif k.startswith('$'):
                cur['variable'] = k
                cur['values'] = v
    flush()
    return {
        'ini_path': str(ini_path),
        'key_switch_enabled': key_switch_enabled,
        'switches': switches,
    }


def save_eff_mod_switches(
    ini_path: Path,
    edits: dict[str, dict[str, str]],
    key_switch_enabled: bool | None = None,
) -> Path:
    """Safely update key= and label= inside [KeySwitchN] sections (and optional key_switch_enabled) in-place."""
    ini = Path(ini_path)
    if not ini.is_file():
        raise RuntimeError(f'INI 文件不存在: {ini}')
    raw_text = ini.read_text(encoding='utf-8', errors='replace')
    newline = '\r\n' if '\r\n' in raw_text else '\n'
    lines = raw_text.splitlines()

    # Validate keys before writing
    used_keys: set[str] = set()
    for sec, cfg in edits.items():
        k_raw = str(cfg.get('key') or '').strip()
        if k_raw:
            norm = validate_eff_key_expr(k_raw)
            if not norm:
                raise RuntimeError(f'{sec} 的按键无效: {k_raw}')
            if norm in EFF_RESERVED_KEYS:
                raise RuntimeError(f'{sec} 的按键 {norm} 与全局保留热键冲突，请换用其他组合键')
            if norm in used_keys:
                raise RuntimeError(f'热键 {norm} 在当前 Mod 中重复，请避免同 Mod 键位重复')
            used_keys.add(norm)
            cfg['key'] = norm

    out_lines: list[str] = []
    cur_sec = ''
    sec_has_label = False
    sec_has_key = False
    mod_has_kse = False

    def finalize_section() -> None:
        nonlocal sec_has_label, sec_has_key, mod_has_kse
        if cur_sec == 'Mod' and key_switch_enabled is not None and not mod_has_kse:
            out_lines.append(f'key_switch_enabled={1 if key_switch_enabled else 0}')
        elif cur_sec in edits:
            cfg = edits[cur_sec]
            if not sec_has_key and cfg.get('key'):
                out_lines.append(f"key={cfg['key']}")
            if not sec_has_label and cfg.get('label'):
                out_lines.append(f"label={cfg['label']}")
        sec_has_label = False
        sec_has_key = False
        mod_has_kse = False

    for line in lines:
        s = line.strip()
        if s.startswith('[') and s.endswith(']'):
            finalize_section()
            cur_sec = s[1:-1].strip()
            out_lines.append(line)
            continue
        if cur_sec == 'Mod' and key_switch_enabled is not None and s.lower().startswith('key_switch_enabled='):
            mod_has_kse = True
            out_lines.append(f'key_switch_enabled={1 if key_switch_enabled else 0}')
            continue
        if cur_sec in edits and '=' in s and not s.startswith(';'):
            k = s.split('=', 1)[0].strip().lower()
            cfg = edits[cur_sec]
            if k == 'key' and cfg.get('key'):
                sec_has_key = True
                out_lines.append(f"key={cfg['key']}")
                continue
            if k == 'label' and cfg.get('label') is not None:
                sec_has_label = True
                out_lines.append(f"label={cfg['label']}")
                continue
        out_lines.append(line)
    finalize_section()

    ini.write_text(newline.join(out_lines) + newline, encoding='utf-8')
    return ini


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
                if rc.lower() not in seen:
                    seen.add(rc.lower())
                    found.append(rc)
        except OSError:
            pass
    return found


def _looks_like_efmi_character_mod(folder: Path) -> Path | None:
    """Return main INI path if folder looks like an EFMI/XXMI character mod root."""
    inis = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == '.ini']
    if not inis:
        return None
    best_ini = None
    best_score = -1
    for ini in inis:
        low_name = ini.name.lower()
        if any(tok in low_name for tok in SKIP_INI_TOKENS):
            continue
        try:
            txt = ini.read_text(encoding='utf-8', errors='ignore')[:16384]
        except Exception:
            continue
        low = txt.lower()
        # Exclude EFF Format 3 packages
        if '[mod]' in low and 'target.path=' in low:
            continue
        score = 0
        if 'textureoverride' in low:
            score += 4
        if 'drawindexed' in low:
            score += 4
        if 'commandlist_draw_' in low or 'efmiv1' in low:
            score += 3
        if 'vb0' in low or 'ib =' in low or 'ib=' in low:
            score += 2
        if score >= 6 and score > best_score:
            best_score = score
            best_ini = ini
    return best_ini


def scan_efmi_mods_dir(efmi_mods_dir: Path, existing_library_folders: set[str] | None = None) -> list[dict[str, Any]]:
    """Recursively discover convertible EFMI/XXMI character mods inside an EFMI Mods directory."""
    base = Path(efmi_mods_dir).resolve()
    if not base.is_dir():
        return []
    existing_norm = {re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', n.lower().removesuffix('-eff')) for n in (existing_library_folders or set())}

    results: list[dict[str, Any]] = []
    visited_roots: list[Path] = []

    def walk(cur: Path, depth: int) -> None:
        if depth > 4:
            return
        name_low = cur.name.lower()
        if depth > 0 and (name_low.startswith('.') or any(tok in name_low for tok in SKIP_EFMI_DIR_TOKENS)):
            return
        if depth > 0:
            main_ini = _looks_like_efmi_character_mod(cur)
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
