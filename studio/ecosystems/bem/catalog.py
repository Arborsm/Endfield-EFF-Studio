"""BEM character catalog loading and EFMI identity/texture matching.

Merges base ``catalog/*.json`` with newer versioned ``profiles/*/catalog/*.json``
so characters added in newer game revisions (e.g. 1.6.3) are resolved alongside
the 1.5.3 baseline.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def discover_catalog_dirs(data_root: Path, resource_root: Path | None = None, explicit: Path | None = None) -> list[Path]:
    dirs: list[Path] = []
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if (p / 'catalog').is_dir():
            dirs.append(p / 'catalog')
        elif p.is_dir():
            dirs.append(p)
        for prof in sorted((p / 'profiles').glob('*/catalog')) if (p / 'profiles').is_dir() else []:
            if prof.is_dir():
                dirs.append(prof)

    roots = [Path(data_root).resolve()]
    if resource_root and Path(resource_root).resolve() != roots[0]:
        roots.append(Path(resource_root).resolve())
    for root in roots:
        for base in (
            root / 'dependencies' / 'bem-tools',
            root / 'work' / 'better-endfield' / 'tools' / 'CustomModel',
        ):
            if (base / 'catalog').is_dir():
                dirs.append((base / 'catalog').resolve())
            if (base / 'profiles').is_dir():
                for prof in sorted((base / 'profiles').glob('*/catalog')):
                    if prof.is_dir():
                        dirs.append(prof.resolve())

    dedup: list[Path] = []
    seen: set[str] = set()
    for d in dirs:
        k = str(d).lower()
        if k not in seen and any(d.glob('*.json')):
            seen.add(k)
            dedup.append(d)
    return dedup


def load_catalogs(data_root: Path, resource_root: Path | None = None, explicit: Path | None = None) -> list[dict[str, Any]]:
    """Load all verified Windows BEM character catalogs, preferring newer profiles per character."""
    by_char: dict[str, dict[str, Any]] = {}
    for cdir in discover_catalog_dirs(data_root, resource_root, explicit):
        for p in sorted(cdir.glob('*.json')):
            try:
                doc = json.loads(p.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError, TypeError):
                continue
            if not isinstance(doc, dict):
                continue
            if doc.get('schema') != 1 or doc.get('kind') != 'bem-character-catalog':
                continue
            if doc.get('platform') != 'windows-x64':
                continue
            cid = str(doc.get('character_id') or '').strip()
            if not cid:
                continue
            doc['_source_path'] = str(p)
            # Keep the entry with more mapped entries or newer revision.
            prev = by_char.get(cid)
            if prev is None or len(doc.get('entries') or {}) >= len(prev.get('entries') or {}):
                by_char[cid] = doc
    return list(by_char.values())


def match_efmi_mod_to_catalog(
    parsed: Any,
    catalogs: list[dict[str, Any]],
    *,
    preferred_character: str | None = None,
) -> tuple[dict[str, Any], dict[int, dict[str, Any]], list[dict[str, Any]]]:
    """Match an EFMI ``ParsedMod`` against BEM character catalogs.

    Returns ``(catalog, matched_by_efmi_cid, skipped_components)``.
    Unlike upstream ``component_auto.py`` (which fails if even one decorative
    component is unmapped), this matcher picks the best-scoring verified catalog
    and reports unmapped extra components cleanly in ``skipped_components``
    (matching the survey §4.1 Liino 16/18 finding).
    """
    comp_entries: list[dict[str, Any]] = []
    for cid, comp in sorted(parsed.components.items()):
        h = str(getattr(comp, 'hash', '') or '').strip().lower()
        cnt = getattr(comp, 'match_index_count', None)
        comp_entries.append({
            'efmi_cid': int(cid),
            'hash': h,
            'match_index_count': int(cnt) if cnt is not None else None,
        })
    if not comp_entries:
        raise ValueError('SOURCE_IDENTITY: EFMI mod has no ComponentN entry points')

    pref = str(preferred_character or '').strip().casefold()
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for cat in catalogs:
        entries_map = cat.get('entries') or {}
        if not entries_map:
            continue
        cid_str = str(cat.get('character_id') or '').casefold()
        name_str = str(cat.get('name') or '').casefold()
        pref_bonus = 1 if (pref and (pref == cid_str or pref in cid_str or pref == name_str)) else 0
        hits = 0
        for e in comp_entries:
            if e['hash'] and e['hash'] in entries_map:
                native_id = entries_map[e['hash']]
                native = (cat.get('components') or {}).get(str(native_id))
                if native and (e['match_index_count'] is None or e['match_index_count'] == native.get('original_index_count')):
                    hits += 1
        if hits > 0:
            scored.append((pref_bonus, hits, cat))

    if not scored:
        raise ValueError(
            f'CHARACTER_CATALOG: no BEM catalog matched this mod ({len(catalogs)} catalogs loaded; '
            f'{len(comp_entries)} source components).'
        )

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    if len(scored) > 1 and scored[0][:2] == scored[1][:2] and scored[0][0] == 0:
        names = ', '.join(str(r[2].get('character_id')) for r in scored[:3])
        raise ValueError(f'CHARACTER_CATALOG: ambiguous catalog match ({names}); specify --character explicitly')

    catalog = scored[0][2]
    entries_map = catalog.get('entries') or {}
    native_comps = catalog.get('components') or {}

    matched: dict[int, dict[str, Any]] = {}
    used_native: set[int] = set()
    skipped: list[dict[str, Any]] = []

    for e in comp_entries:
        efmi_cid = e['efmi_cid']
        h = e['hash']
        if not h or h not in entries_map:
            skipped.append({
                'efmi_cid': efmi_cid,
                'hash': h,
                'match_index_count': e['match_index_count'],
                'reason': 'SKIPPED_UNMAPPED_COMPONENTS',
            })
            continue
        native_id = int(entries_map[h])
        native = native_comps.get(str(native_id))
        if native is None:
            skipped.append({
                'efmi_cid': efmi_cid,
                'hash': h,
                'match_index_count': e['match_index_count'],
                'reason': 'NATIVE_COMPONENT_MISSING',
            })
            continue
        if e['match_index_count'] is not None and e['match_index_count'] != native.get('original_index_count'):
            skipped.append({
                'efmi_cid': efmi_cid,
                'hash': h,
                'match_index_count': e['match_index_count'],
                'expected_index_count': native.get('original_index_count'),
                'reason': 'INDEX_COUNT_MISMATCH',
            })
            continue
        if native_id in used_native:
            skipped.append({
                'efmi_cid': efmi_cid,
                'hash': h,
                'native_id': native_id,
                'reason': 'DUPLICATE_NATIVE_TARGET',
            })
            continue
        used_native.add(native_id)
        entry_copy = dict(native)
        entry_copy['id'] = native_id
        entry_copy['efmi_cid'] = efmi_cid
        entry_copy['hash'] = h
        matched[efmi_cid] = entry_copy

    return catalog, matched, skipped
