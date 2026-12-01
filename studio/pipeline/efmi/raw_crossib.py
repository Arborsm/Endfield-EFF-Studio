"""Raw XXMI/CrossIB texture-override component parsing."""
from __future__ import annotations

import re

from studio.pipeline.efmi.component_scan import resolve_section_name
from studio.pipeline.efmi.model import ComponentDef, DrawRange, IniSection
from studio.pipeline.efmi.visibility import default_condition_visible


def parse_raw_crossib_components(
    sections: list[IniSection],
    resources: dict,
    components: dict[int, ComponentDef],
    section_map: dict[str, IniSection],
    key_swaps: dict[str, dict],
    defaults: dict[str, int],
    trace_texture_helper,
) -> None:
    mesh_comment_re = re.compile(r';\s*\[mesh:([^\]]+)\]\s*\[vertex_count:(\d+)\]')
    if not components:
        # Raw XXMI / CrossIB texture overrides do not have EFMI's generated
        # component command lists or merged skeleton.  Each override owns one
        # replacement object; blend indices are local to the matched official
        # mesh palette.  Give each object a large deterministic slot base so
        # the rest of the pipeline can keep treating vertex groups as global
        # numeric slots.
        raw_section_re = re.compile(r'TextureOverride_(?:LOD0\.)?([0-9A-Fa-f]{8})_(\d+)(?:_\d+)?')
        raw_ib_re = re.compile(r'TextureOverride_IB_([0-9A-Fa-f]{8})_\S+', re.IGNORECASE)
        raw_draw_probe_re = re.compile(r'drawindexed', re.IGNORECASE)
        raw_draw_re = re.compile(r'(?:drawindexedinstanced\s*=\s*(\d+)\s*,\s*[^,\s]+\s*,\s*(\d+)\s*,|drawindexed\s*=\s*(\d+)\s*,\s*(\d+)\s*,\s*0)', re.IGNORECASE)
        raw_tex_re = re.compile(r'^(ps-t(?:\d+|\[[^\]]+\]))\s*=\s*(?:ref\s+)?(Resource\S+)', re.IGNORECASE)

        run_command = re.compile(r'^run\s*=\s*(CommandList[^\s;]+)', re.I)

        def _raw_section_match(section: IniSection) -> tuple[str | None, int | None] | None:
            """Identify a raw texture-override section that directly owns draws."""
            m = raw_section_re.fullmatch(section.name)
            if m:
                return m.group(1), int(m.group(2))
            m = raw_ib_re.fullmatch(section.name)
            if m:
                try:
                    return m.group(1), int(section.kv.get('match_index_count', ''))
                except ValueError:
                    return m.group(1), None
            # Hand-authored sections (e.g. TextureOverrideUpper_LOD0) carry their
            # hash / match_index_count as keys instead of encoding them in the name.
            if (section.name.startswith('TextureOverride')
                    and 'VertexLimitRaise' not in section.name
                    and (any(raw_draw_probe_re.search(raw) for raw in section.lines)
                         or ('hash' in section.kv and 'match_index_count' in section.kv
                             and any(run_command.match(line.strip()) for line in section.lines)))):
                try:
                    count = int(section.kv.get('match_index_count', ''))
                except ValueError:
                    count = None
                return section.kv.get('hash'), count
            return None

        def raw_texture_kind(resource_name: str, slot_tok: str = '') -> str | None:
            for candidate in (resource_name, slot_tok):
                lowered = candidate.lower()
                if not lowered:
                    continue
                if 'diffuse' in lowered or lowered.endswith(('_d', '-d')):
                    return 'Diffuse'
                if 'lightmap' in lowered or lowered.endswith(('_l', '_mor', '-mor')):
                    return 'LightMap'
                if 'normal' in lowered or lowered.endswith(('_n', '-n')):
                    return 'NormalMap'
                if 'mask' in lowered:
                    return 'Mask'
                if 'fxmap' in lowered:
                    return 'FXMap'
            return None

        def _is_raw_skip_helper(name: str) -> bool:
            low = name.lower()
            return any(tok in low for tok in (
                'efmiv1\\', 'rabbitfx\\', 'efmittl\\', 'customshader_',
                'snapshotinitialtextures', 'restoreinitialtextures',
                'clearrabbitfx', 'mergedskeleton',
            ))

        for section in sections:
            raw_match = _raw_section_match(section)
            if raw_match is None:
                continue
            raw_hash, raw_count = raw_match
            cid = len(components)
            comp = ComponentDef(
                cid,
                hash=raw_hash,
                match_index_count=raw_count,
                bone_index_offset=cid * 4096,
            )
            components[cid] = comp
            try:
                comp.match_first_index = int(section.kv.get('match_first_index', '0'))
                comp.match_first_vertex = int(section.kv.get('match_first_vertex', '0'))
            except ValueError:
                pass

            seen_raw_draws: set[tuple] = set()

            def _walk_raw_section(
                sec: IniSection,
                condition_stack: list[str],
                current_resources: dict[str, str],
                current_raw_tex: dict[str, str],
                color_bindings: list[dict],
                call_stack: set[str],
            ) -> None:
                if sec.name in call_stack or len(call_stack) > 8:
                    return
                call_stack.add(sec.name)
                # Each frame: [saved_tex, saved_res, branch_default_tex, branch_had_draw, branch_lod0_res, branch_is_lod1]
                frame_stack: list[list] = []
                pending_mesh_name = sec.name
                pending_vertex_count: int | None = None
                try:
                    for raw in sec.lines:
                        stripped = raw.strip()
                        if not stripped:
                            continue
                        if stripped.startswith('if '):
                            condition_stack.append(stripped[3:].strip())
                            frame_stack.append([dict(current_raw_tex), dict(current_resources), {}, False, {}, False])
                            continue
                        if stripped.startswith('elif '):
                            if condition_stack:
                                condition_stack[-1] = stripped[5:].strip()
                            if frame_stack:
                                current_raw_tex.clear()
                                current_raw_tex.update(frame_stack[-1][0])
                                current_resources.clear()
                                current_resources.update(frame_stack[-1][1])
                                frame_stack[-1][5] = False
                            continue
                        if stripped.startswith('else if '):
                            if condition_stack:
                                condition_stack[-1] = stripped[8:].strip()
                            if frame_stack:
                                current_raw_tex.clear()
                                current_raw_tex.update(frame_stack[-1][0])
                                current_resources.clear()
                                current_resources.update(frame_stack[-1][1])
                                frame_stack[-1][5] = False
                            continue
                        if stripped == 'else':
                            if condition_stack:
                                condition_stack[-1] = f'!({condition_stack[-1]})'
                            if frame_stack:
                                current_raw_tex.clear()
                                current_raw_tex.update(frame_stack[-1][0])
                                current_resources.clear()
                                current_resources.update(frame_stack[-1][1])
                                frame_stack[-1][5] = False
                            continue
                        if stripped.startswith('endif'):
                            closing = condition_stack.pop() if condition_stack else ''
                            frame = frame_stack.pop() if frame_stack else None
                            if frame is not None:
                                saved_tex, saved_res, default_tex, had_draw, lod0_res, _is_lod1 = frame
                                # Texture-only conditional block (e.g. `if $swapkey10 == 1 ... else ... endif`
                                # before a draw): preserve the default branch's texture binding!
                                if default_tex and not had_draw:
                                    merged = dict(saved_tex)
                                    merged.update(default_tex)
                                    current_raw_tex.clear()
                                    current_raw_tex.update(merged)
                                elif not re.search(r'\b(?:vs|ps)\s*[!=]=', closing, re.IGNORECASE):
                                    current_raw_tex.clear()
                                    current_raw_tex.update(saved_tex)
                                # Buffer-selection block before a shared draw (e.g. `if $active1 == 1 vb0=LOD0... else vb0=LOD1... endif`):
                                # keep the LOD0 buffer selection instead of rolling back to outer component's buffers!
                                if not had_draw and lod0_res:
                                    merged_res = dict(saved_res)
                                    merged_res.update(lod0_res)
                                    current_resources.clear()
                                    current_resources.update(merged_res)
                                else:
                                    current_resources.clear()
                                    current_resources.update(saved_res)
                            continue

                        bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource[^\s,]+)', stripped)
                        if bind:
                            bkey, bres = bind.group(1), bind.group(2)
                            comp.resources.setdefault(bkey, bres)
                            if 'LOD1.' in bres:
                                if frame_stack:
                                    frame_stack[-1][5] = True
                                continue
                            current_resources[bkey] = bres
                            if frame_stack and 'LOD0.' in bres:
                                frame_stack[-1][4][bkey] = bres
                            continue

                        run_raw = re.fullmatch(r'run\s*=\s*(\S+)', stripped)
                        if run_raw:
                            target_name = run_raw.group(1)
                            if 'restoreinitialtextures' in target_name.lower():
                                current_raw_tex.clear()
                                color_bindings.clear()
                                continue
                            if _is_raw_skip_helper(target_name):
                                continue
                            target_sec = resolve_section_name(section_map, target_name)
                            if target_sec is not None:
                                has_sub_draws = any(
                                    raw_draw_re.search(l.strip()) or re.fullmatch(r'run\s*=\s*CommandList\S+', l.strip(), re.IGNORECASE)
                                    for l in target_sec.lines
                                )
                                if has_sub_draws:
                                    if frame_stack:
                                        frame_stack[-1][3] = True
                                    _walk_raw_section(
                                        target_sec,
                                        condition_stack,
                                        current_resources,
                                        current_raw_tex,
                                        color_bindings,
                                        call_stack,
                                    )
                                    continue
                            h_tex: dict[str, str] = {}
                            h_cols: list[dict] = []
                            if trace_texture_helper is not None:
                                trace_texture_helper(target_name, h_tex, h_cols)
                            if h_tex:
                                for hk, hv in h_tex.items():
                                    current_raw_tex[hk] = hv
                                    if not any('$' in c for c in condition_stack):
                                        comp.texture_refs.setdefault(hk, hv)
                            if h_cols:
                                for hb in h_cols:
                                    if hb not in color_bindings:
                                        color_bindings.append(hb)
                            continue

                        tex = raw_tex_re.match(stripped)
                        if tex:
                            slot_tok = tex.group(1)
                            resource_name = tex.group(2)
                            if slot_tok.lower().startswith('ps-t') and slot_tok[4:].isdigit() and int(slot_tok[4:]) >= 60:
                                continue
                            kind = raw_texture_kind(resource_name, slot_tok)
                            if kind and resource_name in resources and resources[resource_name].normalized_filename:
                                # Check if this texture assignment is inside a toggle branch (e.g. `if $swapkey10 == 1` / `else`)
                                branch_visible = default_condition_visible(condition_stack[-1:], defaults) if condition_stack else True
                                if branch_visible or kind not in current_raw_tex:
                                    current_raw_tex[kind] = resource_name
                                if frame_stack and (branch_visible or kind not in frame_stack[-1][2]):
                                    frame_stack[-1][2][kind] = resource_name
                                if not any('$' in c for c in condition_stack):
                                    comp.texture_refs.setdefault(kind, resource_name)
                                if kind == 'Diffuse' and condition_stack:
                                    top_c = condition_stack[-1].strip()
                                    cm = re.fullmatch(r'\$(\w+)\s*==\s*(-?\d+)', top_c, re.IGNORECASE)
                                    cm_neg = re.fullmatch(r'!\(\s*\$(\w+)\s*==\s*(-?\d+)\s*\)', top_c, re.IGNORECASE) if not cm else None
                                    if cm:
                                        vname = '$' + cm.group(1)
                                        vval = int(cm.group(2))
                                        if 'color' in vname.lower() or vname in key_swaps:
                                            binding = {'variable': vname, 'value': vval, 'resource': resource_name}
                                            if binding not in color_bindings:
                                                color_bindings.append(binding)
                                    elif cm_neg:
                                        vname = '$' + cm_neg.group(1)
                                        excluded = int(cm_neg.group(2))
                                        ks_vals = (key_swaps.get(vname) or {}).get('values') or [0, 1]
                                        alt_vals = [v for v in ks_vals if v != excluded]
                                        if alt_vals:
                                            binding = {'variable': vname, 'value': alt_vals[0], 'resource': resource_name}
                                            if binding not in color_bindings:
                                                color_bindings.append(binding)
                            continue

                        mm = mesh_comment_re.search(stripped)
                        if mm:
                            pending_mesh_name = mm.group(1)
                            pending_vertex_count = int(mm.group(2))
                            continue
                        if stripped.startswith(';'):
                            c_txt = stripped.lstrip(';').strip()
                            if c_txt and not c_txt.startswith(('---', 'CrossIB', 'MARK:', 'EFMI')):
                                pending_mesh_name = c_txt[:36]
                            continue
                        dm = raw_draw_re.search(stripped)
                        if not dm:
                            continue
                        count = int(dm.group(1) or dm.group(3))
                        first = int(dm.group(2) or dm.group(4))
                        if count <= 3:
                            continue
                        if frame_stack:
                            if any(f[5] for f in frame_stack):
                                continue
                            frame_stack[-1][3] = True
                        draw_res = dict(current_resources) if current_resources else dict(comp.resources)
                        # Skip LOD1 fallback buffers inside LOD0 components
                        if any('LOD1.' in str(v) for v in draw_res.values()):
                            continue
                        conditions = list(condition_stack)
                        draw_tex = dict(current_raw_tex)
                        key = (count, first, tuple(conditions), tuple(sorted(draw_res.items())), tuple(sorted(draw_tex.items())))
                        if key in seen_raw_draws:
                            continue
                        seen_raw_draws.add(key)
                        # Filter color_bindings to only variables that actually bind multiple distinct Diffuse textures
                        cb_vars: dict[str, set[str]] = {}
                        for b in color_bindings:
                            cb_vars.setdefault(b['variable'], set()).add(b['resource'])
                        valid_cbs = [b for b in color_bindings if len(cb_vars.get(b['variable'], ())) >= 2]
                        comp.draws.append(DrawRange(
                            component_id=cid,
                            count=count,
                            first=first,
                            conditions=conditions,
                            mesh_name=pending_mesh_name,
                            commented_vertex_count=pending_vertex_count,
                            color_bindings=valid_cbs,
                            resources=draw_res,
                            texture_refs=draw_tex,
                        ))
                finally:
                    call_stack.discard(sec.name)

            _walk_raw_section(section, [], {}, {}, [], set())
            # A matched native draw can call only state/texture helpers. Such
            # calls do not own replacement geometry or consume a skeleton slot.
            if not comp.draws and not any(raw_draw_probe_re.search(raw) for raw in section.lines) and not (
                raw_section_re.fullmatch(section.name) or raw_ib_re.fullmatch(section.name)
            ):
                del components[cid]
