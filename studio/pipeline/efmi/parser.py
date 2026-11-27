"""Utilities for reconstructing this hand-authored EFMI mod package.

This is not a generic EFMI importer. It intentionally separates INI parsing
and binary decoding so the Blender-specific code stays small.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import ast
import json
import re
from typing import Iterable

import numpy as np

from studio.paths import app_root

# Compatibility re-exports: callers historically imported all parser helpers from
# this module. The implementation now lives in focused modules.
from studio.pipeline.efmi.model import (  # noqa: E402,F401
    ComponentDef,
    DrawRange,
    IniSection,
    ParsedMod,
    ResourceDef,
)
from studio.pipeline.efmi.ini_parser import _choose_primary_ini, parse_ini  # noqa: E402,F401
from studio.pipeline.efmi.expressions import (  # noqa: E402,F401
    apply_command_defaults,
    eval_default_expression,
)
from studio.pipeline.efmi.resources import collect_resources, read_structured, resource_path  # noqa: E402,F401
from studio.pipeline.efmi.buffers import (  # noqa: E402,F401
    compact_range,
    decode_blend,
    decode_indices,
    decode_normals_10_10_10_2,
    decode_positions,
    decode_texcoords,
    load_mesh_buffers,
)
from studio.pipeline.efmi.visibility import default_condition_visible  # noqa: E402,F401
from studio.pipeline.efmi.summary import parsed_mod_summary, write_summary  # noqa: E402,F401
from studio.pipeline.efmi.texture_heuristics import TextureKindInference  # noqa: E402,F401
from studio.pipeline.efmi.key_swaps import collect_key_swaps  # noqa: E402,F401
from studio.pipeline.efmi.toggles import collect_defaults_and_toggle_aliases  # noqa: E402,F401
from studio.pipeline.efmi.component_scan import discover_component_entrypoints  # noqa: E402,F401
from studio.pipeline.efmi.raw_crossib import parse_raw_crossib_components  # noqa: E402,F401
from studio.pipeline.efmi.command_parser import TextureHelperTracer, harvest_variable_dispatch_textures  # noqa: E402,F401
from studio.pipeline.efmi.postprocess import (  # noqa: E402,F401
    apply_ib_skip_components,
    filter_non_color_pass_draws,
    harvest_fallback_component_textures,
    resolve_skeleton_layout,
)


def parse_mod(root: Path, ini_name: str | None = None) -> ParsedMod:
    if ini_name:
        ini_path = root / ini_name
    elif (root / 'mod.ini').is_file():
        ini_path = root / 'mod.ini'
    elif (root / 'zhuangfangyi.ini').is_file():
        ini_path = root / 'zhuangfangyi.ini'
    else:
        candidates = sorted(root.glob('*.ini'))
        if not candidates:
            raise ValueError(f'{root}: no .ini file found')
        ini_path = _choose_primary_ini(root, candidates)
    pre_kv, sections = parse_ini(ini_path)
    ttl_alpha_globals: dict[str, float] = {}
    for raw in ini_path.read_text(encoding='utf-8', errors='replace').splitlines():
        match = re.fullmatch(r'global\s+(?:persist\s+)?(\$ttl_alpha_\w+)\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))', raw.strip())
        if match:
            ttl_alpha_globals[match.group(1)] = float(match.group(2))

    def resolve_ttl_alpha(value: str) -> float | None:
        value = value.strip()
        try:
            return float(value)
        except ValueError:
            return ttl_alpha_globals.get(value)

    resources = collect_resources(sections)

    key_swaps = collect_key_swaps(sections)

    defaults, toggle_aliases = collect_defaults_and_toggle_aliases(pre_kv, sections)

    components, draw_section_to_cids = discover_component_entrypoints(sections)

    mesh_comment_re = re.compile(r';\s*\[mesh:([^\]]+)\]\s*\[vertex_count:(\d+)\]')
    alpha_draw_comment_re = re.compile(r';\s*Draw\s+Component\s+\d+\s+(.+)', re.IGNORECASE)
    draw_re = re.compile(
        r'(?:drawindexed\s*=\s*(\d+)\s*,\s*(\d+)\s*,\s*0|drawindexedinstanced\s*=\s*(\d+)\s*,\s*[^,\s]+\s*,\s*(\d+)\s*,)',
        re.IGNORECASE,
    )
    texture_bind_re = re.compile(
        r'Resource\\(?:EFMITTL|RabbitFx)\\(Diffuse|LightMap|NormalMap|Mask|FXMap)\s*=\s*ref\s*(Resource[^\s]+)',
        re.IGNORECASE,
    )
    ps_tex_bind_re = re.compile(r'^ps-t(?:\d+|\[[^\]]+\])\s*=\s*(?:ref\s+)?(Resource[^\s]+)', re.IGNORECASE)
    texture_kind_names = {
        'diffuse': 'Diffuse',
        'lightmap': 'LightMap',
        'normalmap': 'NormalMap',
        'mask': 'Mask',
        'fxmap': 'FXMap',
    }

    texture_inference = TextureKindInference(root, resources)
    _dds_dims = texture_inference.dds_dims
    _sample_dds_rgb_stats = texture_inference.sample_dds_rgb_stats
    infer_texture_kind = texture_inference.infer_texture_kind

    def _is_non_lod0_branch(stack: list[str]) -> bool:
        for cond in stack:
            if 'lod_level' in cond.lower() and not re.search(r'\$lod_level\s*==\s*0\b', cond, re.IGNORECASE):
                return True
        return False

    section_map = {section.name: section for section in sections}

    var_dispatch_textures, var_dispatch_all = harvest_variable_dispatch_textures(
        sections, resources, defaults, infer_texture_kind,
    )

    ttl_value_re = re.compile(r'^\$\\EFMITTL\\(first|count)\s*=\s*(\d+)\s*$', re.IGNORECASE)
    ttl_run_re = re.compile(r'^run\s*=\s*CommandList\\EFMITTL\\Draw\s*$', re.IGNORECASE)
    texture_helper_tracer = TextureHelperTracer(
        section_map, draw_re, ttl_run_re, texture_bind_re, texture_kind_names,
        resources, defaults, infer_texture_kind,
    )
    _extract_slot_format_hints = texture_helper_tracer.extract_slot_format_hints
    _trace_texture_helper = texture_helper_tracer._trace_texture_helper
    external_invocations: list[tuple[str, int, list[str], dict[str, str], dict[str, str]]] = []

    for section in sections:
        cids_for_section: list[int] = []
        if section.name in draw_section_to_cids:
            cids_for_section = list(draw_section_to_cids[section.name])
        else:
            m = re.fullmatch(r'CommandList_Draw_Component(\d+)', section.name)
            if m:
                cids_for_section = [int(m.group(1))]
        if not cids_for_section:
            continue
        # If multiple components share one pass-through draw section (e.g. CommandList_Draw_Native
        # running `drawindexed = INDEX_COUNT, FIRST_INDEX, 0`), propagate cpu_posed to every caller.
        if any(
            re.match(r'^(?:draw\s*=\s*from_caller|drawindexed(?:instanced)?\s*=\s*(?:INDEX_COUNT\b|auto\b))', raw.strip(), re.IGNORECASE)
            for raw in section.lines
        ):
            for pass_cid in cids_for_section:
                components.setdefault(pass_cid, ComponentDef(pass_cid)).cpu_posed = True
        cid = cids_for_section[0]
        comp = components.setdefault(cid, ComponentDef(cid))

        condition_stack: list[str] = []
        tex_stack: list[tuple[dict[str, str], dict[str, str]]] = []
        pending_mesh_name = f'Component{cid}'
        pending_vertex_count: int | None = None
        pending_color_bindings: list[dict] = []
        pending_ttl_first: int | None = None
        pending_ttl_count: int | None = None
        pending_ttl_alpha: float | None = None
        pending_ttl_mask_channel: int | None = None
        current_resources: dict[str, str] = {}
        current_texture_refs: dict[str, str] = {}
        seen_draws: set[tuple] = set()

        for raw in section.lines:
            stripped = raw.strip()
            if not stripped:
                continue

            mm = mesh_comment_re.search(stripped)
            if mm:
                pending_mesh_name = mm.group(1)
                pending_vertex_count = int(mm.group(2))
                pending_color_bindings = []
                continue
            am = alpha_draw_comment_re.match(stripped)
            if am:
                pending_mesh_name = am.group(1).strip()
                pending_vertex_count = None
                pending_color_bindings = []
                continue

            # Mesh resource bindings are stateful within a draw command list.  Keep
            # the first binding as the component default for backwards compatibility,
            # but also track the current state so a component can deliberately borrow
            # another component's buffers for an individual draw.  Only non-LOD0
            # branches (e.g. $lod_level == 1) are prevented from overwriting LOD0 state;
            # $lod_level == 0 branches MUST update current_resources when switching
            # buffers mid-section.
            bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource_\S+)', stripped)
            if bind:
                key, resource_name = bind.group(1), bind.group(2)
                if key not in comp.resources:
                    comp.resources[key] = resource_name
                if key not in current_resources or not _is_non_lod0_branch(condition_stack):
                    current_resources[key] = resource_name

            # `draw = from_caller` or `drawindexed = INDEX_COUNT, FIRST_INDEX, 0` marks a
            # pass-through component (vanilla mesh redrawn unchanged, e.g. CPU-posed brow or
            # native face). Never treat such components as hidden replacements.
            if re.match(r'^(?:draw\s*=\s*from_caller|drawindexed(?:instanced)?\s*=\s*(?:INDEX_COUNT\b|auto\b))', stripped, re.IGNORECASE):
                comp.cpu_posed = True

            # Track dispatch variable assignments (e.g. `$outfit_draw = 1`, `$hair_draw = 1`)
            # used to select per-draw textures in [TextureOverride_Texture*] sections.
            disp_assign = re.fullmatch(r'(\$\w*draw\w*)\s*=\s*(\d+)', stripped, re.IGNORECASE)
            if disp_assign:
                dvar, dval = disp_assign.group(1), int(disp_assign.group(2))
                if dval == 0:
                    pass
                else:
                    matched_tex = dict(var_dispatch_all.get(dvar, {}))
                    matched_tex.update(var_dispatch_textures.get((dvar, dval), {}))
                    if matched_tex:
                        for mk, mv in matched_tex.items():
                            current_texture_refs[mk] = mv
                            if mk not in comp.texture_refs:
                                comp.texture_refs[mk] = mv
                continue

            if re.fullmatch(r'run\s*=\s*CommandList_RestoreNativeTextures', stripped, re.IGNORECASE):
                current_texture_refs = {}
                continue

            tex = texture_bind_re.search(stripped)
            ps_tex = ps_tex_bind_re.match(stripped) if not tex else None
            if tex or ps_tex:
                if tex:
                    kind = texture_kind_names.get(tex.group(1).lower(), tex.group(1))
                    resource_name = tex.group(2)
                else:
                    resource_name = ps_tex.group(1)
                    slot_m = re.match(r'^(ps-t(?:\d+|\[[^\]]+\]))', stripped, re.IGNORECASE)
                    slot_tok = slot_m.group(1).lower() if slot_m else ''
                    if slot_tok.startswith('ps-t') and slot_tok[4:].isdigit() and int(slot_tok[4:]) >= 60:
                        kind = None
                    else:
                        hints = _extract_slot_format_hints(condition_stack)
                        kind = infer_texture_kind(resource_name, format_hint=hints.get(slot_tok))
                        if kind is None and '[' in slot_tok:
                            kind = infer_texture_kind(slot_tok)
                if kind and resource_name in resources and resources[resource_name].normalized_filename:
                    color_match = None
                    for condition in reversed(condition_stack):
                        cm = re.fullmatch(r'\$(\w*color\w*)\s*==\s*(-?\d+)', condition.strip(), re.IGNORECASE)
                        if cm:
                            color_match = ('$' + cm.group(1), int(cm.group(2)))
                            break
                    default_color_value = defaults.get(color_match[0], 0) if color_match is not None else None
                    if color_match is None or color_match[1] == default_color_value:
                        in_toggle_branch = any(
                            ('$' in c) and not re.search(r'\$(?:lod_level|slot_pass|efmi_guard_\w+_pass|velo_\w+_pass|\w*color\w*)\b', c, re.IGNORECASE)
                            for c in condition_stack
                        )
                        if kind not in comp.texture_refs and not in_toggle_branch:
                            comp.texture_refs[kind] = resource_name
                        current_texture_refs[kind] = resource_name
                        if color_match is not None and tex_stack:
                            tex_stack[-1][1][kind] = resource_name
                    if kind == 'Diffuse' and color_match is not None:
                        binding = {
                            'variable': color_match[0],
                            'value': color_match[1],
                            'resource': resource_name,
                        }
                        if binding not in pending_color_bindings:
                            pending_color_bindings.append(binding)

            if stripped.startswith('if '):
                condition_stack.append(stripped[3:].strip())
                tex_stack.append((dict(current_texture_refs), {}))
                continue
            if stripped.startswith('elif '):
                if condition_stack:
                    condition_stack[-1] = stripped[5:].strip()
                if tex_stack:
                    current_texture_refs = dict(tex_stack[-1][0])
                continue
            if stripped.startswith('else if '):
                if condition_stack:
                    condition_stack[-1] = stripped[8:].strip()
                if tex_stack:
                    current_texture_refs = dict(tex_stack[-1][0])
                continue
            if stripped == 'else':
                if condition_stack:
                    condition_stack[-1] = f'!({condition_stack[-1]})'
                if tex_stack:
                    current_texture_refs = dict(tex_stack[-1][0])
                continue
            if stripped.startswith('endif'):
                if condition_stack:
                    condition_stack.pop()
                if tex_stack:
                    # Preserve texture bindings set inside shader-pass guards like `if ps != 1718.2`
                    # or default branches of `if $color == 0 ... elif $color == 1 ... endif`, while
                    # restoring branch-local state for unrelated branches.
                    saved_tex, color_default_tex = tex_stack.pop()
                    if color_default_tex:
                        merged = dict(saved_tex)
                        merged.update(color_default_tex)
                        current_texture_refs = merged
                    elif not current_texture_refs:
                        current_texture_refs = saved_tex
                continue

            ttl_value = ttl_value_re.match(stripped)
            if ttl_value:
                if ttl_value.group(1).lower() == 'first':
                    pending_ttl_first = int(ttl_value.group(2))
                else:
                    pending_ttl_count = int(ttl_value.group(2))
                continue

            if stripped.startswith(r'$\EFMITTL\alpha') and '=' in stripped:
                pending_ttl_alpha = resolve_ttl_alpha(stripped.split('=', 1)[1])
                continue
            if stripped.startswith(r'$\EFMITTL\mask_channel') and '=' in stripped:
                try:
                    pending_ttl_mask_channel = int(stripped.split('=', 1)[1].strip())
                except ValueError:
                    pass
                continue

            is_ttl_draw = stripped.startswith(';') and 'EFMI TTL:' in stripped
            if ttl_run_re.match(stripped):
                if pending_ttl_first is None or pending_ttl_count is None:
                    continue
                count, first = pending_ttl_count, pending_ttl_first
                ttl_alpha = pending_ttl_alpha
                ttl_mask_channel = pending_ttl_mask_channel
                pending_ttl_count = None
                pending_ttl_first = None
                pending_ttl_alpha = None
                pending_ttl_mask_channel = None
                is_ttl_draw = True
            else:
                ttl_alpha = None
                ttl_mask_channel = None
                run = re.fullmatch(r'run\s*=\s*(\S+)', stripped)
                if run:
                    helper_name = run.group(1)
                    helper_tex: dict[str, str] = {}
                    helper_colors: list[dict] = []
                    _trace_texture_helper(helper_name, helper_tex, helper_colors)
                    if helper_tex:
                        for hk, hv in helper_tex.items():
                            current_texture_refs[hk] = hv
                            comp.texture_refs.setdefault(hk, hv)
                    if helper_colors:
                        for hb in helper_colors:
                            if hb not in pending_color_bindings:
                                pending_color_bindings.append(hb)
                    external_invocations.append((
                        helper_name,
                        cid,
                        list(condition_stack),
                        dict(current_resources),
                        dict(current_texture_refs),
                    ))
                    continue
                if stripped.startswith(';') and not is_ttl_draw:
                    continue
                dm = draw_re.search(stripped)
                if not dm:
                    continue
                count = int(dm.group(1) or dm.group(3))
                first = int(dm.group(2) or dm.group(4))
            if count <= 3:
                continue
            conditions = list(condition_stack)
            draw_resources = dict(current_resources)
            draw_textures = dict(current_texture_refs)
            key = (
                count,
                first,
                tuple(conditions),
                is_ttl_draw,
                ttl_alpha,
                ttl_mask_channel,
                tuple(sorted(draw_resources.items())),
                tuple(sorted(draw_textures.items())),
            )
            if key in seen_draws:
                continue
            seen_draws.add(key)
            comp.draws.append(DrawRange(
                component_id=cid,
                count=count,
                first=first,
                conditions=conditions,
                mesh_name=pending_mesh_name,
                commented_vertex_count=pending_vertex_count,
                ttl=is_ttl_draw,
                ttl_alpha=ttl_alpha,
                ttl_mask_channel=ttl_mask_channel,
                color_bindings=list(pending_color_bindings),
                resources=draw_resources,
                texture_refs=draw_textures,
            ))

    external_draw_seen: set[tuple] = set()

    def append_external_draws(
        section_name: str,
        prefix_conditions: list[str],
        caller_component: int,
        inherited_resources: dict[str, str],
        inherited_textures: dict[str, str],
    ) -> None:
        target = section_map.get(section_name)
        if target is None or re.fullmatch(r'CommandList_Draw_Component\d+', target.name):
            return
        has_draw = any(
            draw_re.search(raw.strip()) or ttl_run_re.match(raw.strip())
            for raw in target.lines
        )
        if not has_draw:
            return

        target_component = caller_component
        target_comp = components.setdefault(target_component, ComponentDef(target_component))
        target_resources = dict(inherited_resources)
        target_texture_refs = dict(inherited_textures)
        for key, value in target_resources.items():
            target_comp.resources.setdefault(key, value)

        pending_name = target.name
        pending_vertex_count: int | None = None
        local_conditions: list[str] = []
        pending_ttl_first: int | None = None
        pending_ttl_count: int | None = None
        pending_ttl_alpha: float | None = None
        pending_ttl_mask_channel: int | None = None

        for raw in target.lines:
            stripped = raw.strip()
            if not stripped:
                continue
            mm = mesh_comment_re.search(stripped)
            if mm:
                pending_name = mm.group(1)
                pending_vertex_count = int(mm.group(2))
                continue
            bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource_\S+)', stripped)
            if bind:
                key, resource_name = bind.group(1), bind.group(2)
                target_comp.resources.setdefault(key, resource_name)
                if key not in target_resources or not _is_non_lod0_branch(local_conditions):
                    target_resources[key] = resource_name
                continue
            tex = texture_bind_re.search(stripped)
            if tex:
                kind = texture_kind_names.get(tex.group(1).lower(), tex.group(1))
                target_texture_refs[kind] = tex.group(2)
                continue
            ps_tex = ps_tex_bind_re.match(stripped)
            if ps_tex:
                slot_m = re.match(r'^(ps-t(?:\d+|\[[^\]]+\]))', stripped, re.IGNORECASE)
                slot_tok = slot_m.group(1).lower() if slot_m else ''
                is_high_slot = slot_tok.startswith('ps-t') and slot_tok[4:].isdigit() and int(slot_tok[4:]) >= 60
                if not is_high_slot:
                    hints = _extract_slot_format_hints(local_conditions)
                    kind = infer_texture_kind(ps_tex.group(1), format_hint=hints.get(slot_tok))
                    if kind is None and '[' in slot_tok:
                        kind = infer_texture_kind(slot_tok)
                    if kind and ps_tex.group(1) in resources and resources[ps_tex.group(1)].normalized_filename:
                        target_texture_refs[kind] = ps_tex.group(1)
                continue
            if stripped.startswith('if '):
                local_conditions.append(stripped[3:].strip())
                continue
            if stripped.startswith('elif '):
                if local_conditions:
                    local_conditions[-1] = stripped[5:].strip()
                continue
            if stripped.startswith('else if '):
                if local_conditions:
                    local_conditions[-1] = stripped[8:].strip()
                continue
            if stripped == 'else':
                if local_conditions:
                    local_conditions[-1] = f'!({local_conditions[-1]})'
                continue
            if stripped.startswith('endif'):
                if local_conditions:
                    local_conditions.pop()
                continue

            ttl_value = ttl_value_re.match(stripped)
            if ttl_value:
                if ttl_value.group(1).lower() == 'first':
                    pending_ttl_first = int(ttl_value.group(2))
                else:
                    pending_ttl_count = int(ttl_value.group(2))
                continue

            if stripped.startswith(r'$\EFMITTL\alpha') and '=' in stripped:
                pending_ttl_alpha = resolve_ttl_alpha(stripped.split('=', 1)[1])
                continue
            if stripped.startswith(r'$\EFMITTL\mask_channel') and '=' in stripped:
                try:
                    pending_ttl_mask_channel = int(stripped.split('=', 1)[1].strip())
                except ValueError:
                    pass
                continue

            is_ttl_draw = stripped.startswith(';') and 'EFMI TTL:' in stripped
            if ttl_run_re.match(stripped):
                if pending_ttl_first is None or pending_ttl_count is None:
                    continue
                count, first = pending_ttl_count, pending_ttl_first
                ttl_alpha = pending_ttl_alpha
                ttl_mask_channel = pending_ttl_mask_channel
                pending_ttl_count = None
                pending_ttl_first = None
                pending_ttl_alpha = None
                pending_ttl_mask_channel = None
                is_ttl_draw = True
            else:
                if stripped.startswith(';') and not is_ttl_draw:
                    continue
                dm = draw_re.search(stripped)
                if not dm:
                    continue
                count = int(dm.group(1) or dm.group(3))
                first = int(dm.group(2) or dm.group(4))
            if count <= 3:
                continue

            conditions = prefix_conditions + local_conditions
            draw_resources = dict(target_resources)
            draw_textures = dict(target_texture_refs)
            key = (
                target_component,
                count,
                first,
                tuple(conditions),
                is_ttl_draw,
                tuple(sorted(draw_resources.items())),
                tuple(sorted(draw_textures.items())),
            )
            if key in external_draw_seen:
                continue
            external_draw_seen.add(key)
            target_comp.draws.append(DrawRange(
                component_id=target_component,
                count=count,
                first=first,
                conditions=conditions,
                mesh_name=pending_name,
                commented_vertex_count=pending_vertex_count,
                ttl=is_ttl_draw,
                resources=draw_resources,
                texture_refs=draw_textures,
            ))

    for section_name, cid, conditions, inherited_resources, inherited_textures in external_invocations:
        append_external_draws(section_name, conditions, cid, inherited_resources, inherited_textures)

    # Raw XXMI / CrossIB texture overrides do not have EFMI's generated
    # component command lists or merged skeleton. Parsing lives in raw_crossib.py.
    parse_raw_crossib_components(
        sections, resources, components, section_map, key_swaps, defaults, _trace_texture_helper,
    )

    texture_begin_re = re.compile(r'^CommandList.*TexturesBeginC(\d+)$')
    for section in sections:
        match = texture_begin_re.fullmatch(section.name)
        if not match:
            continue
        comp = components.setdefault(int(match.group(1)), ComponentDef(int(match.group(1))))
        for raw in section.lines:
            tex = texture_bind_re.search(raw.strip())
            if tex:
                kind = texture_kind_names.get(tex.group(1).lower(), tex.group(1))
                comp.texture_refs.setdefault(kind, tex.group(2))

    harvest_fallback_component_textures(
        sections, resources, components, root, infer_texture_kind, _dds_dims, _sample_dds_rgb_stats,
    )

    apply_ib_skip_components(root, ini_path, sections, components)

    has_merged_skeleton = resolve_skeleton_layout(sections, components)

    filter_non_color_pass_draws(components)

    return ParsedMod(root=root, ini_path=ini_path, pre_kv=pre_kv, sections=sections,
                     resources=resources, components=components, defaults=defaults,
                     key_swaps=key_swaps, has_merged_skeleton=has_merged_skeleton,
                     toggle_aliases=toggle_aliases)
