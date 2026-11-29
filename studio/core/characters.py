"""Three-layer character registry & per-mod profile manager.

Layer 1 (Character Registry):
    Pure official character definitions (id, display_name, internal chr_xxxx,
    prefab path, official .eff package path, aliases). Loaded from
    ``config/characters.json`` and augmented automatically by scanning
    ``inputs/eff-character-sources/chr_*_postmodel.eff``.

Layer 2 (Pipeline Defaults):
    Universal conversion defaults (materials, switches, color switches,
    auto TTL transparent donor detection, LOD 0..3). Never duplicated per
    character.

Layer 3 (Per-Mod Profile):
    Mod-specific overrides (switch key/label overrides, explicit TTL donor,
    experimental cloth weight transfer rules) stored per mod so one mod's
    workarounds never pollute other mods of the same character.
"""
from __future__ import annotations

import json

from studio.i18n import tr
import re
import struct
from pathlib import Path
from typing import Any

from studio.i18n import current_language
from studio.paths import data_root as _default_data_root
from studio.paths import resource_root as _default_resource_root


def _split_roots(root: Path | None) -> tuple[Path, Path]:
    """Resolve ``(resource_root, data_root)`` for legacy unified-root callers.

    Passing an explicit root preserves the historical unified-layout behavior
    (both roots identical); omitting it uses the real split roots.
    """
    if root is None:
        return _default_resource_root(), _default_data_root()
    unified = Path(root).resolve()
    return unified, unified


PIPELINE_DEFAULTS: dict[str, Any] = {
    'efmi_materials': True,
    'ttl_transparent': True,
    'switches': True,
    'color_switches': True,
    'lods': '0,1,2,3',
    'physics': 'off',
}


def _official_path_for(root: Path, internal: str, configured: str | None = None) -> Path:
    if configured:
        p = Path(configured)
        return p if p.is_absolute() else (root / p).resolve()
    return (root / 'inputs' / 'eff-character-sources' / f'{internal}_postmodel.eff').resolve()


def _prefab_for(internal: str, configured: str | None = None) -> str:
    if configured:
        return configured
    return f'assets/beyond/dynamicassets/gameplay/actors/postmodels/characters/{internal}_postmodel.prefab'


def localized_display_name(item: dict[str, Any], language: str | None = None) -> str:
    """Return the localized character display name with display_name compatibility fallback."""
    names = item.get('display_names') if isinstance(item, dict) else None
    if isinstance(names, dict):
        lang = language or current_language()
        value = names.get(lang) or names.get('zh-CN') or names.get('en-US')
        if value:
            return str(value)
    return str(item.get('display_name') or item.get('id') or '')


def list_characters(root: Path | None = None) -> list[dict[str, Any]]:
    """Return the complete character roster from characters.json + local .eff sources."""
    res_root, data_root = _split_roots(root)
    by_internal: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []

    catalog_path = res_root / 'config' / 'characters.json'
    if catalog_path.is_file():
        try:
            raw = json.loads(catalog_path.read_text(encoding='utf-8-sig'))
            entries = raw.get('characters', raw) if isinstance(raw, dict) else raw
            for item in entries or []:
                internal = str(item.get('internal') or '').strip()
                prefab = str(item.get('prefab') or '').strip()
                if not internal and prefab:
                    internal = Path(prefab).stem.replace('_postmodel', '')
                cid = str(item.get('id') or item.get('character') or internal).strip()
                if not internal:
                    internal = cid
                off_path = _official_path_for(data_root, internal, item.get('official_package'))
                entry = {
                    'id': cid,
                    'display_name': localized_display_name(item),
                    'internal': internal,
                    'prefab': _prefab_for(internal, prefab),
                    'official_package': str(off_path),
                    'has_source': (off_path / 'mod.ini').is_file(),
                    'aliases': list(dict.fromkeys([cid.lower(), internal.lower(), *(str(a).lower() for a in (item.get('aliases') or []))])),
                }
                by_internal[internal.lower()] = entry
                ordered.append(entry)
        except Exception:
            pass

    # Merge any legacy standalone config/<name>.json files if present
    cfg_dir = res_root / 'config'
    if cfg_dir.is_dir():
        for path in sorted(cfg_dir.glob('*.json')):
            if path.name.lower() == 'characters.json':
                continue
            try:
                data = json.loads(path.read_text(encoding='utf-8-sig'))
            except Exception:
                continue
            if not isinstance(data, dict) or not (data.get('prefab') or data.get('official_package')):
                continue
            prefab = str(data.get('prefab') or '')
            internal = Path(prefab).stem.replace('_postmodel', '') if prefab else str(data.get('character') or path.stem)
            if internal.lower() in by_internal:
                continue
            cid = str(data.get('character') or path.stem)
            off_path = _official_path_for(data_root, internal, data.get('official_package'))
            entry = {
                'id': cid,
                'display_name': localized_display_name(data),
                'internal': internal,
                'prefab': _prefab_for(internal, prefab),
                'official_package': str(off_path),
                'has_source': (off_path / 'mod.ini').is_file(),
                'aliases': [cid.lower(), internal.lower()],
            }
            by_internal[internal.lower()] = entry
            ordered.append(entry)

    # Auto-discover any extra local chr_*_postmodel.eff packages
    src_dir = data_root / 'inputs' / 'eff-character-sources'
    if src_dir.is_dir():
        for eff_dir in sorted(src_dir.glob('chr_*_postmodel.eff')):
            if not eff_dir.is_dir():
                continue
            internal = eff_dir.name[:-len('_postmodel.eff')]
            if internal.lower() in by_internal:
                by_internal[internal.lower()]['has_source'] = (eff_dir / 'mod.ini').is_file()
                continue
            parts = internal.split('_', 2)
            short = parts[2] if len(parts) >= 3 else internal
            entry = {
                'id': short,
                'display_name': short,
                'internal': internal,
                'prefab': _prefab_for(internal),
                'official_package': str(eff_dir.resolve()),
                'has_source': (eff_dir / 'mod.ini').is_file(),
                'aliases': [short.lower(), internal.lower()],
            }
            by_internal[internal.lower()] = entry
            ordered.append(entry)

    return ordered


def resolve_character(root: Path | None, name_or_path: str | None) -> dict[str, Any]:
    """Resolve a character identifier, alias, internal code, or legacy JSON path."""
    if not name_or_path:
        return {}
    res_root, data_root = _split_roots(root)
    raw = str(name_or_path).strip()

    # Direct existing JSON file (legacy or custom character config)
    p = Path(raw)
    if p.suffix.lower() == '.json':
        candidate = p if p.is_absolute() else (Path.cwd() / p).resolve()
        if not candidate.is_file():
            candidate = (res_root / p).resolve()
        if candidate.is_file():
            data = json.loads(candidate.read_text(encoding='utf-8-sig'))
            prefab = str(data.get('prefab') or '')
            internal = str(data.get('internal') or (Path(prefab).stem.replace('_postmodel', '') if prefab else candidate.stem))
            out = dict(data)
            out.setdefault('id', data.get('character') or candidate.stem)
            out.setdefault('internal', internal)
            out.setdefault('prefab', _prefab_for(internal, prefab))
            out['official_package'] = str(_official_path_for(data_root, internal, data.get('official_package')))
            return out
        # Fallback: legacy path like config/zhuangfangyi.json -> lookup stem in registry
        raw = p.stem

    needle = raw.lower()
    roster = list_characters(root)
    for entry in roster:
        if needle in (entry['id'].lower(), entry['internal'].lower(), entry['display_name'].lower()):
            return dict(entry)
    for entry in roster:
        if needle in entry.get('aliases', []):
            return dict(entry)
    raise FileNotFoundError(f'Unknown character {name_or_path!r}; not found in config/characters.json or local .eff sources')


def mod_stem(mod_dir: Path) -> str:
    return re.sub(r'\s+', '_', Path(mod_dir).resolve().name).strip('_') or 'mod'


def mod_profile_path(root: Path | None, mod_dir: Path) -> Path:
    _, data_root = _split_roots(root)
    return data_root / 'work' / 'mod-profiles' / f'{mod_stem(mod_dir)}.json'


def load_mod_profile(root: Path | None, mod_dir: Path, explicit_profile: str | None = None) -> tuple[dict[str, Any], Path | None]:
    """Load per-mod overrides (never shared across different mods of the same character).

    Search order:
    1. Explicit ``--profile`` JSON path
    2. ``<mod_dir>/efmi2eff.json`` (travels with the mod)
    3. ``work/mod-profiles/<mod_stem>.json`` (GUI-saved per-mod overrides)
    4. ``config/mod-profiles/<mod_stem>.json`` (repo-shipped sample mod profiles)
    """
    res_root, data_root = _split_roots(root)
    mod_dir = Path(mod_dir).resolve()
    candidates: list[Path] = []
    if explicit_profile:
        ep = Path(explicit_profile).expanduser()
        candidates.append(ep if ep.is_absolute() else (Path.cwd() / ep).resolve())
    candidates.extend([
        mod_dir / 'efmi2eff.json',
        mod_profile_path(root, mod_dir),
        res_root / 'config' / 'mod-profiles' / f'{mod_stem(mod_dir)}.json',
    ])
    merged: dict[str, Any] = {}
    chosen: Path | None = None
    # Merge lowest-priority shipped profile first, then user/mod-local overrides on top
    for path in reversed(candidates):
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding='utf-8-sig'))
                if isinstance(data, dict):
                    merged.update(data)
                    chosen = path
            except Exception:
                continue
    return merged, chosen


def save_mod_profile(root: Path | None, mod_dir: Path, profile: dict[str, Any]) -> Path:
    path = mod_profile_path(root, mod_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)
    return path


def _read_varint_str(f) -> str:
    value = 0
    shift = 0
    while True:
        b = f.read(1)
        if not b:
            raise ValueError('EOF')
        byte = b[0]
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            break
        shift += 7
        if shift > 28:
            raise ValueError('bad varint')
    return f.read(value).decode('utf-8', 'replace')


def _official_lod0_index_counts(eff_dir: Path) -> set[int]:
    """Fast seek-based index-count fingerprint for an unpacked official .eff source."""
    counts: set[int] = set()
    meshes_dir = eff_dir / 'meshes'
    if not meshes_dir.is_dir():
        return counts
    for mp in meshes_dir.glob('*_lod0*.mesh'):
        try:
            with mp.open('rb') as f:
                if f.read(8) != b'EFFMESH\x00':
                    continue
                f.seek(4, 1)  # version
                _read_varint_str(f)  # coordinate
                _read_varint_str(f)  # source
                _read_varint_str(f)  # name
                f.seek(4, 1)  # vertex_count
                # Skip 12 float arrays: vertices, normals, tangents, colors, uv0..uv7
                for _ in range(12):
                    raw = f.read(4)
                    if len(raw) < 4:
                        raise ValueError('EOF')
                    n = struct.unpack('<i', raw)[0]
                    if n > 0:
                        f.seek(n * 4, 1)
                raw = f.read(4)
                if len(raw) < 4:
                    continue
                icount = struct.unpack('<i', raw)[0]
                if icount >= 100:
                    counts.add(int(icount))
                if icount > 0:
                    f.seek(icount * 4, 1)
                raw = f.read(4)
                if len(raw) == 4:
                    sub_cnt = struct.unpack('<i', raw)[0]
                    for _ in range(max(0, sub_cnt)):
                        rec = f.read(24)
                        if len(rec) < 24:
                            break
                        sub_icount = struct.unpack('<i5I', rec)[2]
                        if sub_icount >= 100:
                            counts.add(int(sub_icount))
        except Exception:
            continue
    return counts


_FINGERPRINT_CACHE: dict[str, set[int]] = {}


def auto_detect_character(root: Path | None, mod_dir: Path, parsed: Any = None) -> tuple[str | None, str]:
    """Detect the target character for a mod by index-count fingerprint or folder/INI keywords.

    Returns ``(character_id, reason)``.
    """
    mod_dir = Path(mod_dir).resolve()
    roster = list_characters(root)

    # 1. Exact index-count fingerprint match against local official .eff sources
    mod_counts: set[int] = set()
    if parsed is not None:
        for comp in getattr(parsed, 'components', {}).values():
            mc = getattr(comp, 'match_index_count', 0) or 0
            if mc >= 100:
                mod_counts.add(int(mc))
    else:
        for ini in list(mod_dir.glob('*.ini'))[:4]:
            try:
                txt = ini.read_text(encoding='utf-8', errors='replace')
            except Exception:
                continue
            for m in re.finditer(r'match_index_count\s*=\s*(\d+)', txt, re.IGNORECASE):
                val = int(m.group(1))
                if val >= 100:
                    mod_counts.add(val)

    if mod_counts:
        best_id: str | None = None
        best_hits = 0
        for entry in roster:
            if not entry.get('has_source'):
                continue
            eff_str = entry['official_package']
            fp = _FINGERPRINT_CACHE.get(eff_str)
            if fp is None:
                fp = _official_lod0_index_counts(Path(eff_str))
                _FINGERPRINT_CACHE[eff_str] = fp
            hits = len(mod_counts & fp)
            if hits > best_hits:
                best_hits = hits
                best_id = entry['id']
        if best_id and best_hits >= 2:
            return best_id, tr('characters.detect.mesh_fingerprint', count=best_hits)

    # 2. Keyword match against folder name + INI filenames
    haystack = mod_dir.name.lower()
    for ini in list(mod_dir.glob('*.ini'))[:5]:
        haystack += ' ' + ini.stem.lower()
    # Prefer longest matching alias to avoid short collisions
    best_alias: tuple[int, str, str] | None = None
    for entry in roster:
        for alias in entry.get('aliases', []):
            if len(alias) < 2:
                continue
            if alias in haystack:
                score = len(alias)
                if best_alias is None or score > best_alias[0]:
                    best_alias = (score, entry['id'], alias)
    if best_alias:
        return best_alias[1], tr('characters.detect.name_match', alias=best_alias[2])
    return None, ''
