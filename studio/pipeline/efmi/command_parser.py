"""Command-list texture tracing and dispatch harvesting for EFMI parsing."""
from __future__ import annotations

import re  # noqa: F401  (used by moved parser blocks)

from studio.pipeline.efmi.expressions import eval_condition_default, eval_default_expression  # noqa: F401  (used by moved parser blocks)
from studio.pipeline.efmi.model import ComponentDef, DrawRange, IniSection
from studio.pipeline.efmi.component_scan import resolve_section_name


_COLOR_CONDITION_RE = re.compile(r'\$(\w*(?:color|makeup|style|variant)\w*)\s*==\s*(-?\d+)', re.IGNORECASE)
_COLOR_CONDITION_NEGATED_RE = re.compile(
    r'!\(\s*\$(\w*(?:color|makeup|style|variant)\w*)\s*==\s*(-?\d+)\s*\)', re.IGNORECASE)


def color_condition(condition: str, defaults: dict[str, int]) -> tuple[str, int] | None:
    """Return ``($variable, value)`` for a colour-variant condition.

    Handles both the non-default branch (``$color == 0``) and the ``else`` branch
    (``!($color == 0)``), which selects the default value. Recording both sides
    is required to export a colour variant at all: the EFF exporter needs the
    default texture (value 1) plus at least one alternative (value 0).
    """
    text = str(condition or '').strip()
    while (text.startswith('(') and text.endswith(')')
           and text.count('(') == text.count(')')):
        text = text[1:-1].strip()
    match = _COLOR_CONDITION_RE.fullmatch(text)
    if match:
        return '$' + match.group(1), int(match.group(2))
    match = _COLOR_CONDITION_NEGATED_RE.fullmatch(text)
    if match:
        variable = '$' + match.group(1)
        excluded = int(match.group(2))
        value = defaults.get(variable)
        if value is None:
            return None
        value = int(value)
        return (variable, value) if value != excluded else None
    return None


def extract_slot_format_hints(cond_stack: list[str]) -> dict[str, str]:
    hints: dict[str, str] = {}
    for cond in cond_stack:
        for fm in re.finditer(r'(ps-t\d+)->Format\s*==\s*(DXGI_FORMAT_[A-Z0-9_]+)', cond, re.IGNORECASE):
            hints[fm.group(1).lower()] = fm.group(2).upper()
    return hints


class TextureHelperTracer:
    def __init__(self, section_map, draw_re, ttl_run_re, texture_bind_re, texture_kind_names, resources, defaults, infer_texture_kind):
        self.section_map = section_map
        self.draw_re = draw_re
        self.ttl_run_re = ttl_run_re
        self.texture_bind_re = texture_bind_re
        self.texture_kind_names = texture_kind_names
        self.resources = resources
        self.defaults = defaults
        self.infer_texture_kind = infer_texture_kind

    @staticmethod
    def extract_slot_format_hints(cond_stack: list[str]) -> dict[str, str]:
        return extract_slot_format_hints(cond_stack)

    def _trace_texture_helper(
        self,
        helper_name: str,
        out_textures: dict[str, str],
        out_color_bindings: list[dict],
        visited: set[str] | None = None,
    ) -> None:
        if visited is None:
            visited = set()
        if helper_name in visited or len(visited) > 8:
            return
        low_name = helper_name.lower()
        if any(skip in low_name for skip in ('efmiv1\\', 'rabbitfx\\', 'efmittl\\', 'restore', 'exit', 'customshader_', 'mergedskeleton', 'clear')):
            return
        sec = self.section_map.get(helper_name)
        if sec is None or re.fullmatch(r'CommandList_Draw_Component\d+', sec.name):
            return
        if any(self.draw_re.search(raw.strip()) or self.ttl_run_re.match(raw.strip()) for raw in sec.lines):
            return
        visited.add(helper_name)
        h_conds: list[str] = []
        aliases: dict[str, str] = {}
        alias_colors: dict[str, list[dict]] = {}
        alias_re = re.compile(r'^(Resource\w+)\s*=\s*(?:ref|reference)\s+(Resource[^\s]+)', re.IGNORECASE)
        ps_assign_re = re.compile(r'^(ps-t(?:\d+|\[[^\]]+\]))\s*=\s*(?:(?:ref|reference)\s+)?(Resource[^\s]+)', re.IGNORECASE)
        for raw in sec.lines:
            st = raw.strip()
            if not st or st.startswith(';'):
                continue
            if st.startswith('if '):
                h_conds.append(st[3:].strip())
                continue
            if st.startswith('elif '):
                if h_conds:
                    h_conds[-1] = st[5:].strip()
                continue
            if st.startswith('else if '):
                if h_conds:
                    h_conds[-1] = st[8:].strip()
                continue
            if st == 'else':
                if h_conds:
                    h_conds[-1] = f'!({h_conds[-1]})'
                continue
            if st.startswith('endif'):
                if h_conds:
                    h_conds.pop()
                continue
            # Track resource alias indirections (e.g. ResourceSelectedC1Diffuse = ref Resource_Texture_xxx)
            am = alias_re.match(st)
            if am:
                alias_name, target_res = am.group(1), am.group(2)
                if not target_res.lower().startswith('ps-t') and 'backup' not in alias_name.lower() and 'saved' not in alias_name.lower():
                    color_match = None
                    for cond in reversed(h_conds):
                        color_match = color_condition(cond, self.defaults)
                        if color_match is not None:
                            break
                    default_val = self.defaults.get(color_match[0], 0) if color_match is not None else None
                    if color_match is None or color_match[1] == default_val or alias_name not in aliases:
                        aliases[alias_name] = target_res
                    if color_match is not None:
                        b = {'variable': color_match[0], 'value': color_match[1], 'resource': target_res}
                        alias_colors.setdefault(alias_name, [])
                        if b not in alias_colors[alias_name]:
                            alias_colors[alias_name].append(b)
                continue
            rm = re.fullmatch(r'run\s*=\s*(\S+)', st)
            if rm:
                self._trace_texture_helper(rm.group(1), out_textures, out_color_bindings, visited)
                continue
            tx = self.texture_bind_re.search(st)
            if tx:
                kind = self.texture_kind_names.get(tx.group(1).lower(), tx.group(1))
                res_name = aliases.get(tx.group(2), tx.group(2))
                if res_name in self.resources and self.resources[res_name].normalized_filename:
                    out_textures.setdefault(kind, res_name)
                continue
            pm = ps_assign_re.match(st)
            if pm:
                slot_name = pm.group(1).lower()
                raw_res = pm.group(2)
                if slot_name.startswith('ps-t') and slot_name[4:].isdigit() and int(slot_name[4:]) >= 60:
                    continue
                resolved = aliases.get(raw_res, raw_res)
                if resolved not in self.resources or not self.resources[resolved].normalized_filename:
                    continue
                hints = self.extract_slot_format_hints(h_conds)
                kind = self.infer_texture_kind(resolved, format_hint=hints.get(slot_name))
                if kind is None and raw_res != resolved:
                    kind = self.infer_texture_kind(raw_res, format_hint=hints.get(slot_name))
                if kind is None and '[' in slot_name:
                    kind = self.infer_texture_kind(slot_name)
                if kind in ('Diffuse', 'NormalMap', 'LightMap'):
                    out_textures.setdefault(kind, resolved)
                    if kind == 'Diffuse' and raw_res in alias_colors:
                        for b in alias_colors[raw_res]:
                            if b not in out_color_bindings:
                                out_color_bindings.append(b)



_VAR_ASSIGN_RE = re.compile(r'^\$(\w+)\s*=\s*(-?\d+)\s*$')
_VAR_TOKEN_RE = re.compile(r'\$(\w+)')


def _substitute_draw_vars(line: str, variables: dict[str, int]) -> str:
    """Replace `$name` tokens inside a drawindexed line with tracked int assignments.

    Hand-authored mods (e.g. `drawindexedinstanced = $count,1,0,0,0` with a separate
    `$count = 81654` line) hide the draw counts behind variables. Unknown variables
    are left untouched so the draw regex simply fails to match them.
    """
    return _VAR_TOKEN_RE.sub(
        lambda m: str(variables[m.group(1)]) if m.group(1) in variables else m.group(0),
        line,
    )


def collect_component_draws(
    sections,
    draw_section_to_cids,
    components,
    mesh_comment_re,
    alpha_draw_comment_re,
    draw_re,
    texture_bind_re,
    ps_tex_bind_re,
    texture_kind_names,
    resources,
    defaults,
    infer_texture_kind,
    resolve_ttl_alpha,
    ttl_value_re,
    ttl_run_re,
    trace_texture_helper,
    var_dispatch_textures,
    var_dispatch_all,
    material_sites=None,
):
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
        variables: dict[str, int] = {}
        seen_draws: set[tuple] = set()

        for line_index, raw in enumerate(section.lines):
            stripped = raw.strip()
            if not stripped:
                continue

            var_assign = _VAR_ASSIGN_RE.match(stripped)
            if var_assign:
                variables[var_assign.group(1)] = int(var_assign.group(2))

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
            bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource[^\s,]+)', stripped)
            if bind:
                key, resource_name = bind.group(1), bind.group(2)
                if key not in comp.resources:
                    comp.resources[key] = resource_name
                if key not in current_resources or not is_non_lod0_branch(condition_stack):
                    current_resources[key] = resource_name

            # `draw = from_caller` or `drawindexed = INDEX_COUNT, FIRST_INDEX, 0` marks a
            # pass-through component (vanilla mesh redrawn unchanged, e.g. CPU-posed brow or
            # native face). Never treat such components as hidden replacements.
            if re.match(r'^(?:draw\s*=\s*from_caller|drawindexed(?:instanced)?\s*=\s*(?:INDEX_COUNT\b|auto\b))', stripped, re.IGNORECASE):
                comp.cpu_posed = True
                pass_stack = tuple(condition_stack)
                if pass_stack not in comp.pass_through_conditions:
                    comp.pass_through_conditions.append(pass_stack)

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
                        hints = extract_slot_format_hints(condition_stack)
                        kind = infer_texture_kind(resource_name, format_hint=hints.get(slot_tok))
                        if kind is None and '[' in slot_tok:
                            kind = infer_texture_kind(slot_tok)
                if kind and resource_name in resources and resources[resource_name].normalized_filename:
                    color_match = None
                    for condition in reversed(condition_stack):
                        color_match = color_condition(condition, defaults)
                        if color_match is not None:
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
                    trace_texture_helper(helper_name, helper_tex, helper_colors)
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
                dm = draw_re.search(_substitute_draw_vars(stripped, variables))
                if not dm:
                    continue
                count = int(dm.group(1) or dm.group(3))
                first = int(dm.group(2) or dm.group(4))
            if count <= 3:
                comp.degenerate_draw_count += 1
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
            draw = DrawRange(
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
            )
            selection = material_sites.get((id(section), line_index)) if material_sites else None
            comp.draws.extend(selection.draws(draw) if selection else [draw])

    return external_invocations


def is_non_lod0_branch(stack: list[str]) -> bool:
    """A branch is non-LOD0 when it can only execute at a reduced LOD.

    Handles both `$lod_level` (XXMI) and `$lod_detected` (EFMI Coral-Coast-style)
    guards, including the negated `!($lod_detected == 0)` form produced by `else`:
    that branch only runs for reduced-LOD draws, so buffer bindings inside it (e.g.
    `vb2 = Resource_ComponentN_VB2_LOD`) must not overwrite the LOD0 state.
    """
    for cond in stack:
        text = cond.strip()
        if 'lod_level' not in text.lower() and 'lod_detected' not in text.lower():
            continue
        negated = False
        inner = text
        wrap = re.fullmatch(r'!\((.+)\)', inner)
        if wrap:
            inner = wrap.group(1).strip()
            negated = True
        positive_zero = re.search(r'\$lod_(?:level|detected)\s*==\s*0\b', inner, re.IGNORECASE)
        if positive_zero and not negated:
            continue  # explicit LOD0 branch
        return True
    return False


def replay_external_draws(
    external_invocations,
    section_map,
    draw_re,
    ttl_run_re,
    ttl_value_re,
    mesh_comment_re,
    texture_bind_re,
    ps_tex_bind_re,
    texture_kind_names,
    resources,
    components,
    infer_texture_kind,
    resolve_ttl_alpha,
    material_sites=None,
) -> None:
    external_draw_seen: set[tuple] = set()

    def append_external_draws(
        section_name: str,
        prefix_conditions: list[str],
        caller_component: int,
        inherited_resources: dict[str, str],
        inherited_textures: dict[str, str],
        depth: int = 0,
        inherited_variables: dict[str, int] | None = None,
        inherited_runtime_slots: dict[str, str] | None = None,
    ) -> None:
        if depth >= 8:
            return
        target = resolve_section_name(section_map, section_name)
        if target is None or re.fullmatch(r'CommandList_Draw_Component\d+', target.name):
            return
        has_draw = any(
            draw_re.search(raw.strip())
            or 'drawindexed' in raw.lower()
            or re.match(r'\s*run\s*=', raw)
            or ttl_run_re.match(raw.strip())
            for raw in target.lines
        )
        if not has_draw:
            return

        target_component = caller_component
        target_comp = components.setdefault(target_component, ComponentDef(target_component))
        target_resources = dict(inherited_resources)
        target_texture_refs = dict(inherited_textures)
        runtime_slots = dict(inherited_runtime_slots or {})
        slot_branches = []
        for key, value in target_resources.items():
            target_comp.resources.setdefault(key, value)

        pending_name = target.name
        pending_vertex_count: int | None = None
        local_conditions: list[str] = []
        pending_ttl_first: int | None = None
        pending_ttl_count: int | None = None
        pending_ttl_alpha: float | None = None
        pending_ttl_mask_channel: int | None = None
        local_variables: dict[str, int] = dict(inherited_variables or {})

        for line_index, raw in enumerate(target.lines):
            stripped = raw.strip()
            if not stripped:
                continue
            statement = stripped.partition(';')[0].strip().lower()
            if statement.startswith('if '):
                slot_branches.append((dict(runtime_slots), [], False))
            elif slot_branches and (statement == 'else' or statement.startswith(('elif ', 'else if '))):
                before, exits, _ = slot_branches[-1]
                exits.append(runtime_slots)
                runtime_slots = dict(before)
                slot_branches[-1] = before, exits, statement == 'else'
            elif slot_branches and statement == 'endif':
                before, exits, has_else = slot_branches.pop()
                if not has_else:
                    exits.append(before)
                runtime_slots = {k: v for k, v in runtime_slots.items()
                                 if all(path.get(k) == v for path in exits)}
            slot_write = re.match(r'^(ps-t\d+)\s*=', statement)
            if slot_write:
                slot = slot_write[1]
                runtime_slots.pop(slot, None)
                assignment = ps_tex_bind_re.match(stripped.partition(';')[0].strip())
                if assignment and int(slot[4:]) < 60:
                    resource = resources.get(assignment[1])
                    if resource and not resource.filename and (resource.type or '').casefold() == 'texture2d':
                        runtime_slots[slot] = assignment[1]
            var_assign = _VAR_ASSIGN_RE.match(stripped)
            if var_assign:
                local_variables[var_assign.group(1)] = int(var_assign.group(2))
            mm = mesh_comment_re.search(stripped)
            if mm:
                pending_name = mm.group(1)
                pending_vertex_count = int(mm.group(2))
                continue
            bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource[^\s,]+)', stripped)
            if bind:
                key, resource_name = bind.group(1), bind.group(2)
                target_comp.resources.setdefault(key, resource_name)
                if key not in target_resources or not is_non_lod0_branch(local_conditions):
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
                    hints = extract_slot_format_hints(local_conditions)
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

            # Nested `run = <helper>` inside a replayed section (e.g. Pieces lists that
            # delegate to ClothDraw/CutDraw with the previously-bound buffers). The
            # caller's bind/condition state carries into the helper.
            nested_run = re.fullmatch(r'run\s*=\s*(\S+)', stripped)
            if nested_run and not ttl_run_re.match(stripped):
                nested_name = nested_run.group(1)
                if resolve_section_name(section_map, nested_name) is not None:
                    append_external_draws(
                        nested_name,
                        prefix_conditions + local_conditions,
                        target_component,
                        dict(target_resources),
                        dict(target_texture_refs),
                        depth + 1,
                        local_variables,
                        runtime_slots,
                    )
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
                dm = draw_re.search(_substitute_draw_vars(stripped, local_variables))
                if not dm:
                    continue
                count = int(dm.group(1) or dm.group(3))
                first = int(dm.group(2) or dm.group(4))
            if count <= 3:
                target_comp.degenerate_draw_count += 1
                continue

            conditions = prefix_conditions + local_conditions
            if not is_ttl_draw or not ttl_run_re.match(stripped):
                ttl_alpha = None
                ttl_mask_channel = None
            draw_resources = dict(target_resources)
            draw_textures = dict(target_texture_refs)
            key = (
                target_component,
                count,
                first,
                tuple(conditions),
                is_ttl_draw,
                ttl_alpha,
                ttl_mask_channel,
                tuple(sorted(draw_resources.items())),
                tuple(sorted(draw_textures.items())),
                tuple(sorted(runtime_slots.items())),
            )
            if key in external_draw_seen:
                continue
            external_draw_seen.add(key)
            draw = DrawRange(
                component_id=target_component,
                count=count,
                first=first,
                conditions=conditions,
                mesh_name=pending_name,
                commented_vertex_count=pending_vertex_count,
                ttl=is_ttl_draw,
                ttl_alpha=ttl_alpha,
                ttl_mask_channel=ttl_mask_channel,
                resources=draw_resources,
                texture_refs=draw_textures,
                runtime_texture_slots=dict(runtime_slots),
            )
            selection = material_sites.get((id(target), line_index)) if material_sites else None
            target_comp.draws.extend(selection.draws(draw) if selection else [draw])

    for section_name, cid, conditions, inherited_resources, inherited_textures in external_invocations:
        append_external_draws(section_name, conditions, cid, inherited_resources, inherited_textures)



def harvest_variable_dispatch_textures(sections: list[IniSection], resources: dict, defaults: dict[str, int], infer_texture_kind) -> tuple[dict, dict]:
    # Harvest variable-dispatched [TextureOverride_Texture*] sections (e.g. 48EDE2 where
    # CommandList_Draw_C9 sets `$outfit_draw = 1..8` and [TextureOverride_Texture_*] maps
    # `if $outfit_draw == N` -> `this = Resource_*`).
    var_dispatch_textures: dict[tuple[str, int], dict[str, str]] = {}
    var_dispatch_all: dict[str, dict[str, str]] = {}
    _this_re_early = re.compile(r'^this\s*=\s*(?:ref\s+)?(Resource[^\s]+)', re.IGNORECASE)
    for sec in sections:
        if not sec.name.lower().startswith('textureoverride_texture'):
            continue
        t_conds: list[str] = []
        for raw in sec.lines:
            st = raw.strip()
            if not st or st.startswith(';'):
                continue
            if st.startswith('if '):
                t_conds.append(st[3:].strip())
                continue
            if st.startswith('elif '):
                if t_conds:
                    t_conds[-1] = st[5:].strip()
                continue
            if st.startswith('else if '):
                if t_conds:
                    t_conds[-1] = st[8:].strip()
                continue
            if st == 'else':
                if t_conds:
                    t_conds[-1] = f'!({t_conds[-1]})'
                continue
            if st.startswith('endif'):
                if t_conds:
                    t_conds.pop()
                continue
            tm = _this_re_early.match(st)
            if not tm:
                continue
            res_name = tm.group(1)
            res_obj = resources.get(res_name)
            if not res_obj or not res_obj.normalized_filename:
                continue
            kind = infer_texture_kind(res_name)
            if kind not in ('Diffuse', 'NormalMap', 'LightMap', 'Emissive'):
                continue
            # Look for dispatch variable tests (e.g. `$outfit_draw == 1`, `$outfit_draw == 8 || ...`,
            # or bare `$outfit_draw` / `$hair_draw` with `$mod_enabled`).
            dispatch_targets: list[tuple[str, int]] = []
            dispatch_bare_vars: list[str] = []
            other_conds: list[str] = []
            for cond in t_conds:
                eq_matches = re.findall(r'(\$\w*draw\w*)\s*==\s*(\d+)', cond, re.IGNORECASE)
                if eq_matches:
                    for vname, vval in eq_matches:
                        dispatch_targets.append((vname, int(vval)))
                    continue
                bare_m = re.findall(r'(\$\w*draw\w*)\b', cond, re.IGNORECASE)
                if bare_m and '==' not in cond and '!=' not in cond:
                    for vname in bare_m:
                        dispatch_bare_vars.append(vname)
                    continue
                other_conds.append(cond)
            if not dispatch_targets and not dispatch_bare_vars:
                continue
            # Evaluate any nested toggle conditions (like `$hosiery_mode == 1` / `else`) against defaults.
            nested_ok = True
            for oc in other_conds:
                if oc.startswith('!(') and oc.endswith(')'):
                    inner = oc[2:-1].strip()
                    val = eval_condition_default(inner, defaults)
                    if val is True:
                        nested_ok = False
                        break
                else:
                    val = eval_condition_default(oc, defaults)
                    if val is False:
                        nested_ok = False
                        break
            if not nested_ok:
                continue
            if dispatch_targets:
                for key_disp in dispatch_targets:
                    var_dispatch_textures.setdefault(key_disp, {}).setdefault(kind, res_name)
            elif dispatch_bare_vars:
                for vname in dispatch_bare_vars:
                    var_dispatch_all.setdefault(vname, {}).setdefault(kind, res_name)
    return var_dispatch_textures, var_dispatch_all


_SHADER_PREDICATE_RE = re.compile(r'^\s*(?:ps|vs)\s*==\s*\S+\s*$', re.IGNORECASE)
_SHADER_PREDICATE_NEGATED_RE = re.compile(
    r'^\s*!\s*\(\s*(?:ps|vs)\s*==\s*\S+\s*\)\s*$', re.IGNORECASE)


def _shader_terms(conditions: list[str]) -> tuple[list[str], tuple[str, ...]]:
    """Split draw conditions into shader-predicate terms and the rest."""
    shader: list[str] = []
    rest: list[str] = []
    for condition in conditions or ():
        text = str(condition).strip()
        if _SHADER_PREDICATE_RE.match(text) or _SHADER_PREDICATE_NEGATED_RE.match(text):
            shader.append(text)
        else:
            rest.append(text)
    return shader, tuple(sorted(rest))


def drop_shader_variant_draws(components: dict) -> int:
    """Drop custom-shader draws when their plain fallback draws the same range.

    EFMI mods commonly write::

        if ps == 1718.1
            run = CustomShaderC5Part6      ; depth prepass + blended overlay
        else
            drawindexed = 7764, 17559, 0
        endif

    Only one branch runs in 3dmigoto, but the converter exports both geometry
    copies; in EFF they overlap and z-fight.  EFF has no shader-hash predicate,
    so keep the plain fallback draw and drop the custom-shader copy.  The
    remaining conditions must match exactly (apart from the shader term).
    """
    dropped = 0
    for component in components.values():
        groups: dict[tuple[int, int], list] = {}
        for draw in component.draws:
            groups.setdefault((int(draw.first), int(draw.count)), []).append(draw)
        drop_ids: set[int] = set()
        for draws in groups.values():
            if len(draws) < 2:
                continue
            variants = []
            for draw in draws:
                shader, rest = _shader_terms(draw.conditions)
                variants.append((draw, shader, rest))
            for draw, shader, rest in variants:
                positive = [term for term in shader
                            if not _SHADER_PREDICATE_NEGATED_RE.match(term)]
                if not positive:
                    continue
                if any(_SHADER_PREDICATE_NEGATED_RE.match(term)
                       and other_rest == rest
                       for other, other_shader, other_rest in variants
                       if other is not draw
                       for term in other_shader):
                    drop_ids.add(id(draw))
        if drop_ids:
            component.draws = [draw for draw in component.draws if id(draw) not in drop_ids]
            dropped += len(drop_ids)
    return dropped
