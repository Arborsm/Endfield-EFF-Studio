"""Command-list texture tracing and dispatch harvesting for EFMI parsing."""
from __future__ import annotations

import re  # noqa: F401  (used by moved parser blocks)

from studio.pipeline.efmi.expressions import eval_default_expression  # noqa: F401  (used by moved parser blocks)
from studio.pipeline.efmi.model import ComponentDef, DrawRange, IniSection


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
                        cm = re.fullmatch(r'\$(\w*(?:color|makeup|style|variant)\w*)\s*==\s*(-?\d+)', cond.strip(), re.IGNORECASE)
                        if cm:
                            color_match = ('$' + cm.group(1), int(cm.group(2)))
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



def is_non_lod0_branch(stack: list[str]) -> bool:
    for cond in stack:
        if 'lod_level' in cond.lower() and not re.search(r'\$lod_level\s*==\s*0\b', cond, re.IGNORECASE):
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
) -> None:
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
                    val = eval_default_expression(inner, defaults)
                    if val is True:
                        nested_ok = False
                        break
                else:
                    val = eval_default_expression(oc, defaults)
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
