"""Raw XXMI/CrossIB texture-override component parsing."""
from __future__ import annotations

import re
from dataclasses import replace
from itertools import product

from studio.pipeline.efmi.component_scan import resolve_section_name
from studio.pipeline.efmi.model import ComponentDef, DrawRange, IniSection
from studio.pipeline.efmi.visibility import default_condition_visible


def buffer_choice_blocks(lines, resources, switches, defaults):
    """Collect flat if/else selectors that only bind vertex or index streams."""
    blocks = {}
    names = {name.casefold(): name for name in (*defaults, *switches)}
    for start, raw in enumerate(lines):
        guard = re.fullmatch(r'if\s+(\$\w+)(?:\s*==\s*(-?\d+))?', raw.partition(';')[0].strip(), re.I)
        if not guard or guard[1].casefold() not in names:
            continue
        variable = names[guard[1].casefold()]
        arms = [{}]
        for end in range(start + 1, len(lines)):
            statement = lines[end].partition(';')[0].strip()
            if not statement:
                continue
            if statement.casefold() == 'else' and len(arms) == 1:
                arms.append({})
                continue
            if statement.casefold() == 'endif' and len(arms) == 2:
                values = switches.get(variable, {}).get('values') or [defaults.get(variable, 0)]
                cases = {}
                for value in values:
                    active = value == int(guard[2]) if guard[2] is not None else bool(value)
                    cases[value] = arms[0 if active else 1]
                # A computed buffer cannot supply static geometry. Only apply
                # this selector when each exported state has a file-backed arm.
                if all(cases.values()) and len({tuple(sorted(v)) for v in cases.values()}) == 1:
                    blocks[end] = variable, cases
                break
            bind = re.fullmatch(r'(vb[0-3]|ib)\s*=\s*(?:ref\s+)?(Resource[\w.-]+|vb0)', statement, re.I)
            if not bind:
                break
            if bind[1].lower() == 'vb3':
                continue
            res = resources.get(bind[2])
            if res and res.normalized_filename:
                arms[-1][bind[1].lower()] = bind[2]
    return blocks


def static_instance_lines(lines):
    """Fold simple branches differing only in instance count and first instance."""
    commands = [(i, s) for i, raw in enumerate(lines) if (s := raw.partition(';')[0].strip())]
    result = list(lines)
    indexed = re.compile(r'drawindexedinstanced\s*=\s*(\d+)\s*,[^,]+,\s*(\d+)\s*,\s*(-?\d+)\s*,[^,]+', re.I)
    for pos, (start, statement) in enumerate(commands[:-4]):
        if not re.fullmatch(r'if\s+.+', statement, re.I):
            continue
        (left, first), (middle, otherwise), (right, second), (end, close) = commands[pos+1:pos+5]
        if otherwise.casefold() != 'else' or close.casefold() != 'endif':
            continue
        a, b = indexed.fullmatch(first), indexed.fullmatch(second)
        if a and b and a.groups() == b.groups():
            for index in (start, middle, right, end):
                result[index] = ''
    return result


def collapse_instancing_pairs(draws):
    """Remove the instance-mode predicate only when both draws otherwise agree."""
    pending = {}
    result = []
    for draw in draws:
        modes = [c for c in draw.conditions if c in ('$instanced', '!($instanced)')]
        if len(modes) != 1:
            result.append(draw)
            continue
        mode = modes[0]
        plain = replace(draw, conditions=[c for c in draw.conditions if c != mode])
        key = (plain.first, plain.count, tuple(plain.conditions), plain.mesh_name)
        candidates = pending.setdefault(key, [])
        for j, (other_mode, index, other) in enumerate(candidates):
            if mode != other_mode and plain == other:
                result[index] = plain
                candidates.pop(j)
                break
        else:
            candidates.append((mode, len(result), plain))
            result.append(draw)
    return result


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
        # Newer EFMI/XXMI packages bind outfit textures through RabbitFX/EFMITTL
        # named slots instead of ps-t*:
        #   Resource\RabbitFx\Diffuse = ref Resource-<hash>-<count>-0-DiffuseMap
        # Without this the whole material/texture set of such mods is dropped.
        raw_named_tex_re = re.compile(
            r'^Resource\\(?:EFMITTL|RabbitFX)\\(Diffuse|LightMap|NormalMap|Mask|FXMap)'
            r'\s*=\s*(?:ref\s+)?(Resource\S+)',
            re.IGNORECASE,
        )

        run_command = re.compile(r'^run\s*=\s*(CommandList[^\s;]+)', re.I)
        skip_line_re = re.compile(r'^handling\s*=\s*skip$', re.I)
        alias_assign_re = re.compile(r'^(Resource[^\s=;]+)\s*=\s*(?:ref(?:erence)?\s+)?(Resource[^\s;]+)$', re.I)

        # Resolve init-time / default resource aliases (e.g. `[CommandListColorInitialize]`
        # binding `ResourceColorAtlasActive = ref Resource-2e5d9294-0-DiffuseMap` for neutral
        # recolor sliders) so direct `ps-t* = ResourceColorAtlasActive` resolves to the file-backed DDS.
        default_resource_aliases: dict[str, str] = {}
        for sec in sections:
            if not sec.name.casefold().startswith('commandlist'):
                continue
            is_init_sec = 'init' in sec.name.casefold()
            cond_stack: list[str] = []
            for raw in sec.lines:
                line = raw.partition(';')[0].strip()
                if not line:
                    continue
                low = line.lower()
                if low.startswith('if '):
                    cond_stack.append(line[3:].strip())
                    continue
                if low.startswith(('elif ', 'else if ')):
                    if cond_stack:
                        cond_stack[-1] = line.split(' ', 1)[1].strip()
                    continue
                if low == 'else':
                    if cond_stack:
                        cond_stack[-1] = ''
                    continue
                if low == 'endif':
                    if cond_stack:
                        cond_stack.pop()
                    continue
                in_init_guard = is_init_sec or any('_initialized' in c.lower() and '== 0' in c for c in cond_stack)
                if not in_init_guard:
                    continue
                am = alias_assign_re.match(line)
                if not am:
                    continue
                alias_name, target_name = am.group(1), am.group(2)
                alias_res = resources.get(alias_name)
                target_res = resources.get(target_name)
                if (target_res and target_res.normalized_filename
                        and alias_name != target_name
                        and (alias_res is None
                             or not alias_res.normalized_filename
                             or alias_res.normalized_filename == target_res.normalized_filename)):
                    default_resource_aliases.setdefault(alias_name, target_name)

        def _raw_section_match(section: IniSection) -> tuple[str | None, int | None] | None:
            """Identify a raw texture-override section that directly owns draws or skips an IB."""
            m = raw_section_re.fullmatch(section.name)
            if m:
                return m.group(1), int(m.group(2))
            m = raw_ib_re.fullmatch(section.name)
            if m:
                try:
                    return m.group(1), int(section.kv.get('match_index_count', ''))
                except ValueError:
                    return m.group(1), None
            # Hand-authored sections (e.g. TextureOverrideUpper_LOD0 or conditional-skip
            # cape overrides like TextureOverride_11) carry hash / match_index_count as keys.
            if (section.name.startswith('TextureOverride')
                    and 'VertexLimitRaise' not in section.name
                    and (any(raw_draw_probe_re.search(raw) for raw in section.lines)
                         or ('hash' in section.kv and 'match_index_count' in section.kv
                             and (any(run_command.match(line.strip()) for line in section.lines)
                                  or any(skip_line_re.match(line.partition(';')[0].strip()) for line in section.lines))))):
                try:
                    count = int(section.kv.get('match_index_count', ''))
                except ValueError:
                    count = None
                return section.kv.get('hash'), count
            return None

        def raw_texture_kind(resource_name: str, slot_tok: str = '') -> str | None:
            res_obj = resources.get(resource_name)
            fname = res_obj.normalized_filename if res_obj and res_obj.normalized_filename else ''
            for candidate in (resource_name, fname, slot_tok):
                lowered = candidate.lower()
                if not lowered:
                    continue
                if 'diffuse' in lowered or lowered.endswith(('_d', '-d', '_d.dds', '-d.dds')):
                    return 'Diffuse'
                if 'normal' in lowered or 'bc5_unorm' in lowered or lowered.endswith(('_n', '-n', '_n.dds', '-n.dds')):
                    return 'NormalMap'
                if 'lightmap' in lowered or 'bc7_unorm' in lowered or lowered.endswith(('_l', '_mor', '-mor', '_p.dds')):
                    return 'LightMap'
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
            skip_conditions: list[tuple[str, ...]] = []

            def _is_non_switch_guard(cond: str) -> bool:
                low = cond.strip().lower()
                if re.fullmatch(r'\(?\s*draw_type\s*==\s*\d+(?:\s*\|\|\s*draw_type\s*==\s*\d+)*\s*\)?', low):
                    return True
                if re.search(r'(?:\bvs\b|\bps\b|\$lod_level\b|\$pass\b)', low):
                    return True
                return False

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

                def _record_texture(kind: str | None, resource_name: str, slot_tok: str = '') -> None:
                    """Record one texture binding (ps-t* or Resource\\RabbitFX\\<kind>)."""
                    if not kind or resource_name not in resources or not resources[resource_name].normalized_filename:
                        return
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
                pending_mesh_name = sec.name
                pending_vertex_count: int | None = None
                try:
                    choices = {}
                    block_ends = buffer_choice_blocks(sec.lines, resources, key_swaps, defaults)
                    for line_no, raw in enumerate(static_instance_lines(sec.lines)):
                        stripped = raw.strip()
                        if not stripped:
                            continue
                        if stripped.startswith('if '):
                            condition_stack.append(stripped[3:].strip())
                            frame_stack.append([dict(current_raw_tex), dict(current_resources), {}, False, {}, False, dict(choices)])
                            continue
                        if stripped.startswith('elif '):
                            if condition_stack:
                                condition_stack[-1] = stripped[5:].strip()
                            if frame_stack:
                                current_raw_tex.clear()
                                current_raw_tex.update(frame_stack[-1][0])
                                current_resources.clear()
                                current_resources.update(frame_stack[-1][1])
                                choices = dict(frame_stack[-1][6])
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
                                choices = dict(frame_stack[-1][6])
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
                                choices = dict(frame_stack[-1][6])
                                frame_stack[-1][5] = False
                            continue
                        if stripped.startswith('endif'):
                            closing = condition_stack.pop() if condition_stack else ''
                            frame = frame_stack.pop() if frame_stack else None
                            if frame is not None:
                                saved_tex, saved_res, default_tex, had_draw, lod0_res, _is_lod1, choices = frame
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
                            if line_no in block_ends:
                                variable, cases = block_ends[line_no]
                                first = next(iter(cases.values()))
                                for slot in first:
                                    current_resources[slot] = first[slot]
                                    choices[slot] = (variable, {value: arm[slot] for value, arm in cases.items()})
                            continue

                        if skip_line_re.match(stripped.partition(';')[0].strip()):
                            user_conds = tuple(c for c in condition_stack if not _is_non_switch_guard(c))
                            skip_conditions.append(user_conds)
                            continue

                        bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource[^\s,]+)', stripped)
                        if bind:
                            bkey, bres = bind.group(1), bind.group(2)
                            choices.pop(bkey, None)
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

                        material = re.fullmatch(
                            r'Resource\\(?:RabbitFx|EFMITTL)\\(Diffuse|LightMap|NormalMap|Mask|FXMap)\s*=\s*(?:ref(?:erence)?\s+)?(Resource[^\s;]+)',
                            stripped, re.I,
                        )
                        if material:
                            kind = {'diffuse': 'Diffuse', 'lightmap': 'LightMap', 'normalmap': 'NormalMap',
                                    'mask': 'Mask', 'fxmap': 'FXMap'}[material[1].lower()]
                            _record_texture(kind, material[2])
                            continue
                        tex = raw_tex_re.match(stripped)
                        if tex:
                            slot_tok = tex.group(1)
                            resource_name = tex.group(2)
                            if slot_tok.lower().startswith('ps-t') and slot_tok[4:].isdigit() and int(slot_tok[4:]) >= 60:
                                continue
                            if resource_name not in resources or not resources[resource_name].normalized_filename:
                                resource_name = default_resource_aliases.get(resource_name, resource_name)
                            kind = raw_texture_kind(resource_name, slot_tok)
                            if kind is None and resource_name in default_resource_aliases:
                                alias_target = default_resource_aliases[resource_name]
                                kind = raw_texture_kind(alias_target, slot_tok)
                                if kind:
                                    resource_name = alias_target
                            if kind and resource_name in resources and resources[resource_name].normalized_filename:
                                # Check if this texture assignment is inside a toggle branch (e.g. `if $swapkey10 == 1` / `else`)
                                branch_visible = default_condition_visible(condition_stack[-1:], defaults) if condition_stack else True
                                if branch_visible or kind not in current_raw_tex:
                                    current_raw_tex[kind] = resource_name
                                if frame_stack and (branch_visible or kind not in frame_stack[-1][2]):
                                    frame_stack[-1][2][kind] = resource_name
                                if not any('$' in c for c in condition_stack) or (not comp.draws and skip_conditions):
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
                            comp.degenerate_draw_count += 1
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
                        domains = {variable: tuple(cases) for variable, cases in choices.values()}
                        for state in product(*domains.values()):
                            values = dict(zip(domains, state))
                            variant = {key: cases[values[variable]] for key, (variable, cases) in choices.items()}
                            guards = [f'{var} == {value}' for var, value in values.items() if len(domains[var]) > 1]
                            comp.draws.append(DrawRange(
                                component_id=cid,
                                count=count,
                                first=first,
                                conditions=conditions + guards,
                                mesh_name=pending_mesh_name,
                                commented_vertex_count=pending_vertex_count,
                                color_bindings=valid_cbs,
                                resources={**draw_res, **variant},
                                texture_refs=draw_tex,
                            ))
                finally:
                    call_stack.discard(sec.name)

            _walk_raw_section(section, [], {}, {}, [], set())
            comp.draws = collapse_instancing_pairs(comp.draws)
            if skip_conditions and () not in skip_conditions:
                # Every `handling = skip` in this section is gated on a switch condition;
                # in the complement states the game still draws the untouched vanilla mesh.
                unique_skips = sorted(set(skip_conditions))
                if len(unique_skips) == 1 and len(unique_skips[0]) == 1:
                    comp.vanilla_fallback_conditions = [f'!({unique_skips[0][0]})']
            # A matched native draw can call only state/texture helpers. Such
            # calls do not own replacement geometry or consume a skeleton slot.
            if (not comp.draws
                    and not skip_conditions
                    and not any(raw_draw_probe_re.search(raw) for raw in section.lines)
                    and not (raw_section_re.fullmatch(section.name) or raw_ib_re.fullmatch(section.name))):
                del components[cid]
