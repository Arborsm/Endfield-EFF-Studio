"""Single source of truth for unpacked official EFF packages.

Historically the converter/mod-viewer looked under ``inputs/eff-character-sources``
while the official model viewer exported into ``work/viewer-official/<sha256>``.
That split caused duplicate ~200 MB unpacks of the same character and prevented
mod base-parts / toon-texture completion from finding characters already unpacked
by the official viewer.

Canonical layout:
- Character postmodels and character ability entities (e.g. ``chr_*``,
  ``abilityentity_*``, or any prefab under ``actors/postmodels/characters/`` or
  ``actors/postmodels/abilityentities/``, plus ``eny_0134_jsspsi_postmodel``)
  live under ``<data_root>/inputs/eff-character-sources/<stem>.eff``.
- Non-character prefabs (weapons, props, generic enemies, facilities) live
  under ``<data_root>/work/viewer-official/<sha256[:20]>/<stem>.eff``.

Lookups always check the canonical location first and transparently fall back
to any legacy ``work/viewer-official/<hash>/<stem>.eff`` copy so previously
unpacked assets are immediately reusable without re-unpacking.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

CHARACTER_PREFAB_PREFIXES = (
    'assets/beyond/dynamicassets/gameplay/actors/postmodels/characters/',
    'assets/beyond/dynamicassets/gameplay/actors/postmodels/abilityentities/',
)
CHARACTER_ENEMY_STEMS = frozenset({'eny_0134_jsspsi_postmodel'})

# Exclude low-LOD variants and transient combat/ultimate projectile clones from
# persistent companion entity discovery (e.g. keep ardelia_sheep_postmodel while
# skipping ardelia_sheep_low_postmodel, ardelia_ult_sheep_postmodel, zhuangfy_ult_mirror).
_NON_COMPANION_ABILITY_TOKENS = (
    '_low_postmodel',
    '_ult_',
    '_ult_postmodel',
    '_ultimate_',
    '_skill',
    '_combskill',
    '_combo',
    '_attack',
    '_arrow',
    '_rune',
    '_sword',
    '_ink',
    '_phantom',
    '_missile',
    '_placeholder',
    '_test',
)


def is_companion_ability_stem(stem: str) -> bool:
    """Return True when an ``abilityentity_*`` stem is a persistent character companion."""
    low = str(stem or '').strip().lower()
    if low.endswith('.eff'):
        low = low[:-4]
    if not low.startswith('abilityentity_') or not low.endswith('_postmodel'):
        return False
    return not any(tok in low for tok in _NON_COMPANION_ABILITY_TOKENS)


def legacy_hashed_package_path(root: Path, prefab: str) -> Path:
    digest = hashlib.sha256(prefab.encode('utf-8')).hexdigest()[:20]
    return Path(root) / 'work' / 'viewer-official' / digest / (Path(prefab).stem + '.eff')


def is_character_source_prefab(prefab: str) -> bool:
    norm = str(prefab or '').replace('\\', '/').lower()
    stem = Path(norm).stem
    if norm.startswith(CHARACTER_PREFAB_PREFIXES):
        return True
    if stem.startswith(('chr_', 'abilityentity_')) or stem in CHARACTER_ENEMY_STEMS:
        return True
    return False


def canonical_package_path(root: Path, prefab: str) -> Path:
    """Return the unified disk location for an unpacked official prefab."""
    root = Path(root)
    stem = Path(prefab).stem
    if is_character_source_prefab(prefab):
        return root / 'inputs' / 'eff-character-sources' / f'{stem}.eff'
    return legacy_hashed_package_path(root, prefab)


def is_valid_official_package(path: Path | None) -> bool:
    return bool(path and path.is_dir() and (path / 'mod.ini').is_file())


def iter_official_source_dirs(
    data_root: Path,
    resource_root: Path | None = None,
) -> list[Path]:
    """Yield unique existing official ``*.eff`` directories across canonical and legacy caches."""
    found: list[Path] = []
    seen: set[str] = set()

    def _add(candidate: Path) -> None:
        if not is_valid_official_package(candidate):
            return
        resolved = candidate.resolve()
        key = str(resolved).casefold()
        if key not in seen:
            seen.add(key)
            found.append(resolved)

    roots = [Path(data_root) / 'inputs' / 'eff-character-sources']
    if resource_root and Path(resource_root).resolve() != Path(data_root).resolve():
        roots.append(Path(resource_root) / 'inputs' / 'eff-character-sources')

    for base in roots:
        if not base.is_dir():
            continue
        try:
            children = sorted(base.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for child in children:
            if child.is_dir() and child.name.lower().endswith('.eff'):
                _add(child)

    legacy_root = Path(data_root) / 'work' / 'viewer-official'
    if legacy_root.is_dir():
        try:
            buckets = sorted(legacy_root.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            buckets = []
        for bucket in buckets:
            if not bucket.is_dir():
                continue
            try:
                for child in sorted(bucket.iterdir(), key=lambda p: p.name.lower()):
                    if child.is_dir() and child.name.lower().endswith('.eff'):
                        _add(child)
            except OSError:
                continue

    return found


def find_official_character_source(
    data_root: Path,
    *,
    internal: str = '',
    actor: str = '',
    resource_root: Path | None = None,
    require_textures: bool = False,
) -> Path | None:
    """Locate an unpacked official character package across canonical and legacy caches."""
    internal_clean = str(internal or '').strip()
    actor_clean = str(actor or '').strip().lower()

    def _ok(path: Path) -> bool:
        if require_textures:
            return path.is_dir() and (path / 'textures').is_dir()
        return is_valid_official_package(path)

    bases = [Path(data_root) / 'inputs' / 'eff-character-sources']
    if resource_root and Path(resource_root).resolve() != Path(data_root).resolve():
        bases.append(Path(resource_root) / 'inputs' / 'eff-character-sources')

    # 1. Exact stem match in canonical directory
    stems: list[str] = []
    if internal_clean:
        stems.append(internal_clean if internal_clean.endswith('_postmodel') else f'{internal_clean}_postmodel')
        stems.append(internal_clean)

    for base in bases:
        if not base.is_dir():
            continue
        for stem in stems:
            cand = base / f'{stem}.eff'
            if _ok(cand):
                return cand.resolve()

    # 2. Exact stem match in legacy work/viewer-official/<hash>/<stem>.eff
    legacy_root = Path(data_root) / 'work' / 'viewer-official'
    if legacy_root.is_dir() and stems:
        for stem in stems:
            for cand in sorted(legacy_root.glob(f'*/{stem}.eff')):
                if _ok(cand):
                    return cand.resolve()

    # 3. Actor glob fallback across canonical then legacy directories
    if actor_clean:
        patterns = (
            f'chr_*_{actor_clean}_postmodel.eff',
            f'chr_*_{actor_clean}*_postmodel.eff',
            f'chr_*_{actor_clean}*.eff',
        )
        for base in bases:
            if not base.is_dir():
                continue
            for pat in patterns:
                for cand in sorted(base.glob(pat)):
                    if _ok(cand):
                        return cand.resolve()
        if legacy_root.is_dir():
            for pat in patterns:
                for cand in sorted(legacy_root.glob(f'*/{pat}')):
                    if _ok(cand):
                        return cand.resolve()

    return None


def find_official_companions(
    data_root: Path,
    actor: str,
    *,
    resource_root: Path | None = None,
) -> list[Path]:
    """Find ability-entity companion packages across canonical and legacy caches."""
    actor_clean = str(actor or '').strip().lower()
    if not actor_clean:
        return []
    patterns = (
        f'abilityentity_chr_*_{actor_clean}_*_postmodel.eff',
        f'abilityentity_*_{actor_clean}_*_postmodel.eff',
    )
    bases = [Path(data_root) / 'inputs' / 'eff-character-sources']
    if resource_root and Path(resource_root).resolve() != Path(data_root).resolve():
        bases.append(Path(resource_root) / 'inputs' / 'eff-character-sources')

    results: list[Path] = []
    seen_names: set[str] = set()
    for base in bases:
        if not base.is_dir():
            continue
        for pat in patterns:
            for cand in sorted(base.glob(pat)):
                if (
                    is_valid_official_package(cand)
                    and is_companion_ability_stem(cand.stem)
                    and cand.name.casefold() not in seen_names
                ):
                    seen_names.add(cand.name.casefold())
                    results.append(cand.resolve())

    legacy_root = Path(data_root) / 'work' / 'viewer-official'
    if legacy_root.is_dir():
        for pat in patterns:
            for cand in sorted(legacy_root.glob(f'*/{pat}')):
                if (
                    is_valid_official_package(cand)
                    and is_companion_ability_stem(cand.stem)
                    and cand.name.casefold() not in seen_names
                ):
                    seen_names.add(cand.name.casefold())
                    results.append(cand.resolve())
    return results
