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
from studio.pipeline.efmi.visibility import collect_dynamic_variables, default_condition_visible  # noqa: E402,F401
from studio.pipeline.efmi.summary import parsed_mod_summary, write_summary  # noqa: E402,F401
from studio.pipeline.efmi.texture_heuristics import TextureKindInference  # noqa: E402,F401
from studio.pipeline.efmi.key_swaps import collect_key_swaps  # noqa: E402,F401
from studio.pipeline.efmi.toggles import collect_defaults_and_toggle_aliases  # noqa: E402,F401
from studio.pipeline.efmi.component_scan import build_section_map, discover_component_entrypoints  # noqa: E402,F401
from studio.pipeline.efmi.raw_crossib import parse_raw_crossib_components  # noqa: E402,F401
from studio.pipeline.efmi.command_parser import (  # noqa: E402,F401
    TextureHelperTracer,
    drop_shader_variant_draws,
    harvest_variable_dispatch_textures,
    replay_external_draws,
    collect_component_draws,
)
from studio.pipeline.efmi.postprocess import (  # noqa: E402,F401
    apply_ib_skip_components,
    filter_non_color_pass_draws,
    harvest_fallback_component_textures,
    resolve_skeleton_layout,
)


def _collect_secondary_ini_sections(root: Path, ini_path: Path) -> list[IniSection]:
    """Sections from every other *.ini in the mod tree.

    3dmigoto loads all ini files of a mod into one namespace, so `run =`
    targets, Resource sections and key/toggle constants may live in sibling
    files (e.g. Kay's Main/Main.ini + Main/Resources.ini). Filenames inside a
    secondary ini are relative to that ini's directory, so they are rewritten
    to be root-relative.
    """
    extra: list[IniSection] = []
    ini_path = ini_path.resolve()
    for path in sorted(root.rglob('*.ini')):
        if path.resolve() == ini_path:
            continue
        if path.stem.lower().startswith(('disabled', 'backup')):
            continue
        try:
            _pk, secs = parse_ini(path)
        except Exception:
            continue
        try:
            rel_dir = path.parent.relative_to(root)
        except ValueError:
            rel_dir = None
        if rel_dir is not None and rel_dir.parts:
            prefix = rel_dir.as_posix() + '/'
            for sec in secs:
                fname = sec.kv.get('filename')
                if fname and not re.match(r'^(?:[a-zA-Z]:[\\/]|[\\/])', fname.strip()):
                    sec.kv['filename'] = prefix + fname.replace('\\', '/')
        extra.extend(secs)
    return extra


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
    secondary_sections = _collect_secondary_ini_sections(root, ini_path)
    # Secondary first so the primary ini wins same-name collisions.
    all_sections = secondary_sections + sections
    primary_names = {section.name for section in sections}
    draw_sections = sections + [s for s in secondary_sections if s.name not in primary_names]
    ttl_alpha_globals: dict[str, float] = {}
    for section in all_sections:
        if section.name.casefold() != 'constants':
            continue
        for raw in section.lines:
            match = re.fullmatch(r'global\s+(?:(?:persist|locked)\s+)*(\$\w+)\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))', raw.partition(';')[0].strip(), re.I)
            if match:
                ttl_alpha_globals[match.group(1).lower()] = float(match.group(2))

    def resolve_ttl_alpha(value: str) -> float | None:
        value = value.partition(';')[0].strip().lower()
        if not re.fullmatch(r'(?:\$\w+|[\d.()+*/%\s-])+', value) or any(
            name not in ttl_alpha_globals for name in re.findall(r'\$\w+', value)
        ):
            return None
        try:
            result = eval_default_expression(value, ttl_alpha_globals)
            return float(result) if result is not None else None
        except (ArithmeticError, ValueError):
            return None

    resources = collect_resources(all_sections)

    # `post <Resource> = copy_desc <Source>` creates a runtime alias whose data
    # comes from the source buffer file (e.g. Fadmin's Position = copy_desc
    # Position_0). Copy the source's file binding so buffer decoding resolves it.
    copy_desc_re = re.compile(r'^post\s+(\S+)\s*=\s*copy_desc\s+(\S+)', re.IGNORECASE)
    for section in all_sections:
        for raw in section.lines:
            cdm = copy_desc_re.match(raw.strip())
            if not cdm:
                continue
            src = resources.get(cdm.group(2))
            if src is None or not src.filename:
                continue
            dst = resources.get(cdm.group(1))
            if dst is None:
                resources[cdm.group(1)] = ResourceDef(
                    name=cdm.group(1), filename=src.filename,
                    stride=src.stride, format=src.format, type=src.type,
                )
            elif not dst.filename:
                dst.filename = src.filename
                if dst.stride is None:
                    dst.stride = src.stride

    key_swaps = collect_key_swaps(all_sections)

    defaults, toggle_aliases = collect_defaults_and_toggle_aliases(pre_kv, all_sections)
    from studio.pipeline.efmi.resources import resolve_present_resource_aliases
    resolve_present_resource_aliases(all_sections, resources, defaults)
    # A panel state with no visible parts still belongs in the switch cycle.
    for alias in toggle_aliases.values():
        if len(alias) != 3:
            continue
        variable, _, domain = alias
        key_swaps.setdefault(variable, {
            'section': '', 'key': '', 'type': 'cycle', 'condition': '', 'values': domain,
        })

    components, draw_section_to_cids = discover_component_entrypoints(all_sections)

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

    section_map = build_section_map(all_sections)

    var_dispatch_textures, var_dispatch_all = harvest_variable_dispatch_textures(
        all_sections, resources, defaults, infer_texture_kind,
    )

    ttl_value_re = re.compile(r'^\$\\EFMITTL\\(first|count)\s*=\s*(\d+)\s*$', re.IGNORECASE)
    ttl_run_re = re.compile(r'^run\s*=\s*CommandList\\EFMITTL\\Draw\s*$', re.IGNORECASE)
    texture_helper_tracer = TextureHelperTracer(
        section_map, draw_re, ttl_run_re, texture_bind_re, texture_kind_names,
        resources, defaults, infer_texture_kind,
    )
    _extract_slot_format_hints = texture_helper_tracer.extract_slot_format_hints
    _trace_texture_helper = texture_helper_tracer._trace_texture_helper
    from studio.pipeline.efmi.material_setters import material_draw_sites
    material_sites = material_draw_sites(all_sections, section_map, resources, defaults, key_swaps)
    external_invocations = collect_component_draws(
        draw_sections, draw_section_to_cids, components,
        mesh_comment_re, alpha_draw_comment_re, draw_re, texture_bind_re, ps_tex_bind_re,
        texture_kind_names, resources, defaults, infer_texture_kind, resolve_ttl_alpha,
        ttl_value_re, ttl_run_re, _trace_texture_helper,
        var_dispatch_textures, var_dispatch_all, material_sites,
    )

    replay_external_draws(
        external_invocations, section_map, draw_re, ttl_run_re, ttl_value_re,
        mesh_comment_re, texture_bind_re, ps_tex_bind_re, texture_kind_names,
        resources, components, infer_texture_kind, resolve_ttl_alpha, material_sites,
    )

    # Raw XXMI / CrossIB texture overrides do not have EFMI's generated
    # component command lists or merged skeleton. Parsing lives in raw_crossib.py.
    parse_raw_crossib_components(
        sections, resources, components, section_map, key_swaps, defaults, _trace_texture_helper,
    )

    texture_begin_re = re.compile(r'^CommandList.*TexturesBeginC(\d+)$')
    for section in all_sections:
        match = texture_begin_re.fullmatch(section.name)
        if not match:
            continue
        comp = components.setdefault(int(match.group(1)), ComponentDef(int(match.group(1))))
        for raw in section.lines:
            tex = texture_bind_re.search(raw.strip())
            if tex:
                kind = texture_kind_names.get(tex.group(1).lower(), tex.group(1))
                comp.texture_refs.setdefault(kind, tex.group(2))

    from studio.pipeline.efmi.material_setters import harvest_component_id_texture_overrides
    harvest_component_id_texture_overrides(
        all_sections, section_map, resources, components, infer_texture_kind, defaults, key_swaps,
        draw_sections=draw_sections, draw_section_to_cids=draw_section_to_cids,
    )

    harvest_fallback_component_textures(
        all_sections, resources, components, root, infer_texture_kind, _dds_dims, _sample_dds_rgb_stats,
    )

    apply_ib_skip_components(root, ini_path, sections, components)

    has_merged_skeleton = resolve_skeleton_layout(all_sections, components)

    filter_non_color_pass_draws(components)

    dropped_shader_variants = drop_shader_variant_draws(components)
    if dropped_shader_variants:
        print('SHADER_VARIANT_DRAWS_DROPPED', dropped_shader_variants,
              '(custom-shader branch shares its geometry with the plain draw)')

    from studio.pipeline.efmi.derived_vars import (
        collect_derived_aliases,
        expand_component_derived_conditions,
    )
    derived_aliases = collect_derived_aliases(all_sections, defaults, key_swaps)
    expanded_derived = expand_component_derived_conditions(components, derived_aliases)
    if derived_aliases:
        print('DERIVED_CONDITION_ALIASES', sorted(derived_aliases), 'draws_rewritten=%d' % expanded_derived)

    dynamic_variables = collect_dynamic_variables(all_sections)

    from studio.pipeline.efmi.panel_cycles import panel_cycle_domains
    panel_domains = {name.casefold(): limits for name, limits in panel_cycle_domains(all_sections).items()}
    draw_variables = {name for component in components.values() for draw in component.draws
                      for condition in draw.conditions for name in re.findall(r'\$[\\\w]+', condition)}
    for name in sorted(draw_variables):
        if name.casefold() in panel_domains:
            first, last = panel_domains[name.casefold()]
            key_swaps.setdefault(name, {'section': '', 'key': '', 'type': 'cycle',
                                        'condition': '', 'values': list(range(first, last + 1))})
    return ParsedMod(root=root, ini_path=ini_path, pre_kv=pre_kv, sections=sections,
                     resources=resources, components=components, defaults=defaults,
                     key_swaps=key_swaps, has_merged_skeleton=has_merged_skeleton,
                     toggle_aliases=toggle_aliases, derived_aliases=derived_aliases,
                     all_sections=all_sections, dynamic_variables=dynamic_variables)
