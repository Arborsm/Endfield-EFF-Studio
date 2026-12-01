"""Final component post-processing stages for parsed EFMI mods."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from studio.pipeline.efmi.ini_parser import parse_ini
from studio.pipeline.efmi.model import ComponentDef, IniSection, ResourceDef


def harvest_fallback_component_textures(
    sections: list[IniSection],
    resources: dict[str, ResourceDef],
    components: dict[int, ComponentDef],
    root: Path,
    infer_texture_kind: Callable[[str], str | None],
    dds_dims: Callable[[Path], tuple[int, int]],
    sample_dds_rgb_stats: Callable[[Path], tuple[float, float, float, float] | None],
) -> None:
    # Fallback: harvest component-scoped [TextureOverride_Texture*] (`this = Resource_Texture*`)
    # whose filename names target components (e.g. `Textures/Components-0-8 t=... BC7-sRGB.dds`).
    # Crucially, Endfield's `_EmissiveTex` is ALSO BC7-sRGB and is typically 90-100% pure black
    # (and often sorts before the real 4K `_BaseMap`!). Sample unnamed sRGB fallback textures
    # via texconv (tiny 32x32 decode) to separate `_EmissiveTex` from `_BaseMap`, and rank
    # multiple candidates per (component, kind) by resolution and nonzero coverage so the true
    # albedo/lightmap always wins over small masks/LUTs/emissive maps.
    this_tex_re = re.compile(r'^this\s*=\s*(?:ref\s+)?(Resource[^\s]+)', re.IGNORECASE)
    comp_ids_in_name_re = re.compile(r'components-([\d-]+)', re.IGNORECASE)

    fallback_candidates: dict[tuple[int, str], list[tuple[tuple, str]]] = {}
    for section in sections:
        if not section.name.lower().startswith('textureoverride_texture'):
            continue
        for raw in section.lines:
            tm = this_tex_re.match(raw.strip())
            if not tm:
                continue
            res_name = tm.group(1)
            res_obj = resources.get(res_name)
            if not res_obj or not res_obj.normalized_filename:
                continue
            cm = comp_ids_in_name_re.search(res_obj.normalized_filename)
            if not cm:
                continue
            cids = [int(tok) for tok in cm.group(1).split('-') if tok.isdigit()]
            if not cids or len(cids) >= 4:
                continue
            kind = infer_texture_kind(res_name)
            if kind not in ('Diffuse', 'NormalMap', 'LightMap', 'Emissive'):
                continue
            fpath = root / res_obj.normalized_filename
            w, h = dds_dims(fpath)
            area = w * h
            nonzero_ratio = 1.0
            if kind == 'Diffuse' and fpath.suffix.lower() == '.dds':
                stats = sample_dds_rgb_stats(fpath)
                if stats is not None:
                    _, nonzero_ratio, _, _ = stats
            elif kind == 'LightMap' and fpath.suffix.lower() == '.dds':
                # Skip tiny linear LUT/SDF masks (<512x512) and all-zero black masks
                if area and area < 512 * 512:
                    continue
                stats = sample_dds_rgb_stats(fpath)
                if stats is not None:
                    rgb_mean_max, nonzero_ratio, _, _ = stats
                    if rgb_mean_max < 0.005 and nonzero_ratio < 0.01:
                        continue
            score = (area, round(nonzero_ratio, 3), -len(cids))
            for cid in cids:
                if cid in components:
                    fallback_candidates.setdefault((cid, kind), []).append((score, res_name))

    for (cid, kind), cand_list in fallback_candidates.items():
        comp = components.get(cid)
        if comp is None:
            continue
        cand_list.sort(key=lambda item: item[0], reverse=True)
        best_res = cand_list[0][1]
        if kind not in comp.texture_refs:
            comp.texture_refs[kind] = best_res
        for d in comp.draws:
            if kind not in d.texture_refs:
                d.texture_refs[kind] = best_res


def apply_ib_skip_components(root: Path, ini_path: Path, sections: list[IniSection], components: dict[int, ComponentDef]) -> None:
    # Parse `handling = skip` IB-skip overrides both inside the primary INI (e.g.
    # `[TextureOverride_IB_8a76f261_27039_0]` in TangTang Seaside Breeze) AND in sibling
    # `IBSkip*.ini` files, registering them as empty-draw components so the exporter hides them.
    existing_match_counts = {c.match_index_count for c in components.values() if c.match_index_count}
    skip_section_sources: list[IniSection] = [
        sec for sec in sections
        if sec.name.lower().startswith('textureoverride_ib_')
    ]
    for sib in sorted(root.glob('*.ini')):
        if sib == ini_path or sib.name.lower().startswith('disabled'):
            continue
        if 'ibskip' not in sib.stem.lower():
            continue
        try:
            _, sib_sections = parse_ini(sib)
            skip_section_sources.extend(sib_sections)
        except Exception:
            continue
    for ssec in skip_section_sources:
        if not ssec.name.lower().startswith('textureoverride'):
            continue
        has_skip = str(ssec.kv.get('handling', '')).strip().lower() == 'skip' or any(
            re.fullmatch(r'handling\s*=\s*skip', raw.strip(), re.IGNORECASE) for raw in ssec.lines
        )
        if not has_skip:
            # `this = null` (or 0) is the short form used by newer XXMI mods:
            # it replaces the matched resource with nothing, i.e. hides it.
            has_skip = str(ssec.kv.get('this', '')).strip().lower() in ('null', '0') or any(
                re.fullmatch(r'this\s*=\s*(?:null|0)\b', raw.partition(';')[0].strip(), re.IGNORECASE)
                for raw in ssec.lines
            )
        if not has_skip:
            continue
        mc_raw = ssec.kv.get('match_index_count', '')
        if not mc_raw.isdigit():
            m_ib = re.search(r'_([0-9A-Fa-f]{8})_(\d+)_(\d+)$', ssec.name)
            if m_ib:
                mc_raw = m_ib.group(2)
        if not mc_raw.isdigit():
            continue
        mc = int(mc_raw)
        if mc in existing_match_counts:
            continue
        existing_match_counts.add(mc)
        next_cid = (max(components) + 1) if components else 0
        components[next_cid] = ComponentDef(
            next_cid,
            hash=ssec.kv.get('hash'),
            match_index_count=mc,
            match_first_index=int(ssec.kv['match_first_index']) if ssec.kv.get('match_first_index', '').isdigit() else 0,
            bone_index_offset=next_cid * 4096,
        )


def resolve_skeleton_layout(sections: list[IniSection], components: dict[int, ComponentDef]) -> bool:
    # Non-merged-skeleton EFMI mods (without [CommandListInitializeMergedSkeleton]) use
    # per-component local bone indices (stride 12 u8 or stride 4 rigid u32) starting at 0.
    # Assign disjoint deterministic global slot bases (cid * 4096) so later components never
    # collide with or overwrite earlier components' bone slots in bone_slots / bone_names.
    has_merged_skeleton = any(s.name == 'CommandListInitializeMergedSkeleton' for s in sections)
    if not has_merged_skeleton:
        for cid, comp in components.items():
            comp.bone_index_offset = cid * 4096
    return has_merged_skeleton


def filter_non_color_pass_draws(components: dict[int, ComponentDef]) -> None:
    # Filter out VELO CrossIB provider non-color-pass draws (e.g. `vs == 200 || vs == 201 ||
    # vs == 204 || vs == 205`, `$slot_pass == 200 || ...`, `$efmi_guard_*_pass == 200 || ...`).
    # In Endfield EFMI CrossIB, passes 200/201/204/205 are shadow/depth/outline/effect passes
    # executed on the provider component while the main color pass (202/203) is borrowed and
    # drawn by the consumer component with the consumer's material/shader. Exporting both
    # duplicates identical geometry onto both components, causing severe z-fighting.
    def _is_non_color_pass_condition(cond: str) -> bool:
        if '!=' in cond:
            return False
        if not re.search(r'(?:\bvs\b|\$\w*pass\b)\s*==\s*20[0145]\b', cond, re.IGNORECASE):
            return False
        if re.search(r'\b20[23]\b', cond):
            return False
        return True

    for comp in components.values():
        if comp.draws:
            comp.draws = [
                d for d in comp.draws
                if not any(_is_non_color_pass_condition(c) for c in d.conditions)
            ]
