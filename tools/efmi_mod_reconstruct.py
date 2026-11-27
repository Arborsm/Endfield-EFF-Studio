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


@dataclass
class IniSection:
    name: str
    kv: dict[str, str] = field(default_factory=dict)
    lines: list[str] = field(default_factory=list)


@dataclass
class ResourceDef:
    name: str
    filename: str | None = None
    stride: int | None = None
    format: str | None = None
    type: str | None = None

    @property
    def normalized_filename(self) -> str | None:
        return self.filename.replace('\\', '/') if self.filename else None


@dataclass
class DrawRange:
    component_id: int
    count: int
    first: int
    conditions: list[str]
    mesh_name: str
    commented_vertex_count: int | None
    ttl: bool = False
    ttl_alpha: float | None = None
    ttl_mask_channel: int | None = None
    color_bindings: list[dict] = field(default_factory=list)
    resources: dict[str, str] = field(default_factory=dict)
    texture_refs: dict[str, str] = field(default_factory=dict)

    @property
    def triangle_count(self) -> int:
        return self.count // 3


@dataclass
class ComponentDef:
    component_id: int
    hash: str | None = None
    match_index_count: int | None = None
    match_first_index: int | None = None
    match_first_vertex: int | None = None
    bone_index_offset: int = 0
    resources: dict[str, str] = field(default_factory=dict)
    texture_refs: dict[str, str] = field(default_factory=dict)
    draws: list[DrawRange] = field(default_factory=list)


@dataclass
class ParsedMod:
    root: Path
    ini_path: Path
    pre_kv: dict[str, str]
    sections: list[IniSection]
    resources: dict[str, ResourceDef]
    components: dict[int, ComponentDef]
    defaults: dict[str, int]
    key_swaps: dict[str, dict]

    def section(self, name: str) -> IniSection | None:
        for section in self.sections:
            if section.name == name:
                return section
        return None


def parse_ini(path: Path) -> tuple[dict[str, str], list[IniSection]]:
    pre_kv: dict[str, str] = {}
    sections: list[IniSection] = []
    current: IniSection | None = None
    for raw in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if raw.startswith('[') and raw.rstrip().endswith(']'):
            current = IniSection(raw.strip()[1:-1])
            sections.append(current)
            continue
        if current is not None:
            current.lines.append(raw)
        stripped = raw.strip()
        if not stripped or stripped.startswith(';') or '=' not in stripped:
            continue
        key, value = stripped.split('=', 1)
        if current is None:
            pre_kv[key.strip()] = value.strip()
        else:
            # INI command lists may intentionally repeat keys. Resource sections do not;
            # for repeated keys preserve the first value because draw parsing uses raw lines.
            current.kv.setdefault(key.strip(), value.strip())
    return pre_kv, sections


def eval_default_expression(expr: str, values: dict[str, int]) -> int | bool | None:
    """Evaluate an EFMI scalar expression using default variable values."""
    source = re.sub(r'\$(\w+)', lambda m: f'v_{m.group(1)}', expr)
    source = source.replace('&&', ' and ').replace('||', ' or ')
    source = re.sub(r'(?<![=!<>])!(?!=)', ' not ', source)
    try:
        tree = ast.parse(source, mode='eval')
    except SyntaxError:
        return None

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, (int, float, bool)) else None
        if isinstance(node, ast.Name):
            if node.id.startswith('v_'):
                return values.get('$' + node.id[2:], 0)
            return values.get('$' + node.id, 0)
        if isinstance(node, ast.UnaryOp):
            value = walk(node.operand)
            if value is None:
                return None
            if isinstance(node.op, ast.Not):
                return not bool(value)
            if isinstance(node.op, ast.USub):
                return -value
            if isinstance(node.op, ast.UAdd):
                return +value
            return None
        if isinstance(node, ast.BoolOp):
            vals = [walk(v) for v in node.values]
            if any(v is None for v in vals):
                return None
            return all(vals) if isinstance(node.op, ast.And) else any(vals)
        if isinstance(node, ast.BinOp):
            left, right = walk(node.left), walk(node.right)
            if left is None or right is None:
                return None
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Mod):
                return left % right
            return None
        if isinstance(node, ast.Compare):
            left = walk(node.left)
            if left is None:
                return None
            for op, comparator in zip(node.ops, node.comparators):
                right = walk(comparator)
                if right is None:
                    return None
                ok = (
                    left == right if isinstance(op, ast.Eq) else
                    left != right if isinstance(op, ast.NotEq) else
                    left < right if isinstance(op, ast.Lt) else
                    left <= right if isinstance(op, ast.LtE) else
                    left > right if isinstance(op, ast.Gt) else
                    left >= right if isinstance(op, ast.GtE) else
                    None
                )
                if ok is None or not ok:
                    return ok
                left = right
            return True
        return None

    return walk(tree)


def apply_command_defaults(sections: list[IniSection], section_name: str, defaults: dict[str, int]) -> None:
    """Apply simple variable assignments in a command section for default state."""
    section = next((s for s in sections if s.name == section_name), None)
    if section is None:
        return
    frames: list[dict[str, bool]] = []
    active = True
    for raw in section.lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith(';'):
            continue
        if stripped.startswith('if '):
            parent = active
            condition = eval_default_expression(stripped[3:].strip(), defaults)
            current = parent and bool(condition)
            frames.append({'parent': parent, 'taken': current})
            active = current
            continue
        if stripped.startswith('elif ') and frames:
            frame = frames[-1]
            condition = eval_default_expression(stripped[5:].strip(), defaults)
            active = frame['parent'] and not frame['taken'] and bool(condition)
            frame['taken'] = frame['taken'] or active
            continue
        if stripped == 'else' and frames:
            frame = frames[-1]
            active = frame['parent'] and not frame['taken']
            frame['taken'] = True
            continue
        if stripped.startswith('endif') and frames:
            active = frames.pop()['parent']
            continue
        if not active or stripped.startswith('post '):
            continue
        assign = re.fullmatch(r'(\$\w+)\s*=\s*(.+)', stripped)
        if assign:
            value = eval_default_expression(assign.group(2), defaults)
            if value is not None:
                try:
                    defaults[assign.group(1)] = int(float(value))
                except (TypeError, ValueError, OverflowError):
                    pass


def parse_mod(root: Path, ini_name: str | None = None) -> ParsedMod:
    if ini_name:
        ini_path = root / ini_name
    elif (root / 'mod.ini').is_file():
        ini_path = root / 'mod.ini'
    elif (root / 'zhuangfangyi.ini').is_file():
        ini_path = root / 'zhuangfangyi.ini'
    else:
        candidates = sorted(root.glob('*.ini'))
        # XXMI archives often ship auxiliary IB-skip files plus a parallel LOD
        # override INI.  This converter publishes the high-quality rebuilt
        # mesh to every official LOD target, so the non-LOD gameplay INI is
        # the authoritative input here.
        primary = [p for p in candidates if 'ibskip' not in p.stem.lower()]
        non_lod = [p for p in primary if 'lod' not in p.stem.lower()]
        if len(non_lod) == 1:
            ini_path = non_lod[0]
        elif len(primary) == 1:
            ini_path = primary[0]
        elif len(candidates) == 1:
            ini_path = candidates[0]
        else:
            names = ', '.join(p.name for p in candidates)
            raise ValueError(f'{root}: cannot choose primary EFMI ini automatically; found {names}')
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

    resources: dict[str, ResourceDef] = {}
    for section in sections:
        if not section.name.startswith('Resource'):
            continue
        resources[section.name] = ResourceDef(
            name=section.name,
            filename=section.kv.get('filename'),
            stride=int(section.kv['stride']) if section.kv.get('stride', '').isdigit() else None,
            format=section.kv.get('format'),
            type=section.kv.get('type'),
        )

    key_swaps: dict[str, dict] = {}
    for section in sections:
        if not section.name.startswith('Key'):
            continue
        variables = [key for key in section.kv if key.startswith('$')]
        for variable in variables:
            raw_values = section.kv.get(variable, '')
            values = []
            for item in raw_values.split(','):
                item = item.strip()
                if not item:
                    continue
                try:
                    values.append(int(float(item)))
                except ValueError:
                    pass
            key_swaps[variable] = {
                'section': section.name,
                'key': section.kv.get('key', ''),
                'type': section.kv.get('type', ''),
                'condition': section.kv.get('condition', ''),
                'values': values,
            }

    defaults: dict[str, int] = {}
    global_re = re.compile(r'global\s+(?:persist\s+)?(\$\w+)\s*=\s*(-?\d+)')
    for key, value in pre_kv.items():
        if key.startswith('global persist $') or key.startswith('global $'):
            name = key.rsplit(' ', 1)[-1]
            try:
                defaults[name] = int(float(value))
            except ValueError:
                pass
    for section in sections:
        if section.name != 'Constants':
            continue
        for raw in section.lines:
            pm = global_re.search(raw.strip())
            if pm:
                defaults[pm.group(1)] = int(pm.group(2))
    apply_command_defaults(sections, 'CommandListProcessToggles', defaults)

    components: dict[int, ComponentDef] = {}
    for section in sections:
        m = re.fullmatch(r'TextureOverride_EntryPoint_Component(\d+)', section.name)
        if not m:
            continue
        cid = int(m.group(1))
        comp = components.setdefault(cid, ComponentDef(cid))
        comp.hash = section.kv.get('hash')
        for attr, key in [
            ('match_index_count', 'match_index_count'),
            ('match_first_index', 'match_first_index'),
            ('match_first_vertex', 'match_first_vertex'),
        ]:
            try:
                setattr(comp, attr, int(section.kv.get(key, '0')))
            except ValueError:
                pass

    mesh_comment_re = re.compile(r';\s*\[mesh:([^\]]+)\]\s*\[vertex_count:(\d+)\]')
    draw_re = re.compile(r'drawindexed\s*=\s*(\d+)\s*,\s*(\d+)\s*,\s*0')
    texture_bind_re = re.compile(
        r'Resource\\(?:EFMITTL|RabbitFx)\\(Diffuse|LightMap|NormalMap|Mask|FXMap)\s*=\s*ref\s*(Resource[^\s]+)',
        re.IGNORECASE,
    )
    texture_kind_names = {
        'diffuse': 'Diffuse',
        'lightmap': 'LightMap',
        'normalmap': 'NormalMap',
        'mask': 'Mask',
        'fxmap': 'FXMap',
    }
    ttl_value_re = re.compile(r'^\$\\EFMITTL\\(first|count)\s*=\s*(\d+)\s*$', re.IGNORECASE)
    ttl_run_re = re.compile(r'^run\s*=\s*CommandList\\EFMITTL\\Draw\s*$', re.IGNORECASE)
    external_invocations: list[tuple[str, int, list[str], dict[str, str], dict[str, str]]] = []

    for section in sections:
        m = re.fullmatch(r'CommandList_Draw_Component(\d+)', section.name)
        if not m:
            continue
        cid = int(m.group(1))
        comp = components.setdefault(cid, ComponentDef(cid))

        condition_stack: list[str] = []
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

            # Mesh resource bindings are stateful within a draw command list.  Keep
            # the first binding as the component default for backwards compatibility,
            # but also track the current state so a component can deliberately borrow
            # another component's buffers for an individual draw.  Bindings inside
            # lod_level branches do not overwrite the LOD0 state once present.
            bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource_\S+)', stripped)
            if bind:
                key, resource_name = bind.group(1), bind.group(2)
                if key not in comp.resources:
                    comp.resources[key] = resource_name
                in_lod_branch = any('lod_level' in condition for condition in condition_stack)
                if key not in current_resources or not in_lod_branch:
                    current_resources[key] = resource_name

            tex = texture_bind_re.search(stripped)
            if tex:
                kind = texture_kind_names.get(tex.group(1).lower(), tex.group(1))
                resource_name = tex.group(2)
                color_match = None
                for condition in reversed(condition_stack):
                    cm = re.fullmatch(r'\$(\w*color\w*)\s*==\s*(-?\d+)', condition.strip(), re.IGNORECASE)
                    if cm:
                        color_match = ('$' + cm.group(1), int(cm.group(2)))
                        break
                default_color_value = defaults.get(color_match[0], 0) if color_match is not None else None
                if color_match is None or color_match[1] == default_color_value:
                    if kind not in comp.texture_refs:
                        comp.texture_refs[kind] = resource_name
                    current_texture_refs[kind] = resource_name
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
                continue
            if stripped.startswith('elif '):
                if condition_stack:
                    condition_stack[-1] = stripped[5:].strip()
                continue
            if stripped.startswith('endif'):
                if condition_stack:
                    condition_stack.pop()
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
                    external_invocations.append((
                        run.group(1),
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
                count, first = int(dm.group(1)), int(dm.group(2))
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

    section_map = {section.name: section for section in sections}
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
                in_lod_branch = any('lod_level' in condition for condition in local_conditions)
                if key not in target_resources or not in_lod_branch:
                    target_resources[key] = resource_name
                continue
            tex = texture_bind_re.search(stripped)
            if tex:
                kind = texture_kind_names.get(tex.group(1).lower(), tex.group(1))
                target_texture_refs[kind] = tex.group(2)
                continue
            if stripped.startswith('if '):
                local_conditions.append(stripped[3:].strip())
                continue
            if stripped.startswith('elif '):
                if local_conditions:
                    local_conditions[-1] = stripped[5:].strip()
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
                count, first = int(dm.group(1)), int(dm.group(2))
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

    if not components:
        # Raw XXMI texture overrides do not have EFMI's generated component
        # command lists or merged skeleton.  Each override owns one replacement
        # object; blend indices are local to the matched official mesh palette.
        # Give each object a large deterministic slot base so the rest of the
        # pipeline can keep treating vertex groups as global numeric slots.
        raw_section_re = re.compile(r'TextureOverride_([0-9A-Fa-f]{8})_(\d+)(?:_\d+)?')
        raw_draw_re = re.compile(r'drawindexedinstanced\s*=\s*(\d+)\s*,\s*INSTANCE_COUNT\s*,\s*(\d+)\s*,', re.IGNORECASE)
        raw_tex_re = re.compile(r'^ps-t\d+\s*=\s*(Resource\S+)', re.IGNORECASE)

        def raw_texture_kind(resource_name: str) -> str | None:
            lowered = resource_name.lower()
            if 'diffusemap' in lowered:
                return 'Diffuse'
            if 'lightmap' in lowered:
                return 'LightMap'
            if 'normalmap' in lowered:
                return 'NormalMap'
            if 'mask' in lowered:
                return 'Mask'
            if 'fxmap' in lowered:
                return 'FXMap'
            return None

        for section in sections:
            raw_match = raw_section_re.fullmatch(section.name)
            if not raw_match:
                continue
            cid = len(components)
            comp = ComponentDef(
                cid,
                hash=raw_match.group(1),
                match_index_count=int(raw_match.group(2)),
                bone_index_offset=cid * 4096,
            )
            components[cid] = comp
            try:
                comp.match_first_index = int(section.kv.get('match_first_index', '0'))
                comp.match_first_vertex = int(section.kv.get('match_first_vertex', '0'))
            except ValueError:
                pass

            condition_stack: list[str] = []
            pending_mesh_name = section.name
            pending_vertex_count: int | None = None
            color_bindings: list[dict] = []
            seen_raw_draws: set[tuple] = set()
            for raw in section.lines:
                stripped = raw.strip()
                if not stripped:
                    continue
                if stripped.startswith('if '):
                    condition_stack.append(stripped[3:].strip())
                    continue
                if stripped.startswith('elif '):
                    if condition_stack:
                        condition_stack[-1] = stripped[5:].strip()
                    continue
                if stripped.startswith('endif'):
                    if condition_stack:
                        condition_stack.pop()
                    continue

                bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource_\S+)', stripped)
                if bind:
                    comp.resources.setdefault(bind.group(1), bind.group(2))
                    continue

                tex = raw_tex_re.match(stripped)
                if tex:
                    resource_name = tex.group(1)
                    kind = raw_texture_kind(resource_name)
                    if kind:
                        comp.texture_refs.setdefault(kind, resource_name)
                        if kind == 'Diffuse':
                            for condition in reversed(condition_stack):
                                cm = re.fullmatch(r'\$(\w*color\w*)\s*==\s*(-?\d+)', condition.strip(), re.IGNORECASE)
                                if cm:
                                    binding = {'variable': '$' + cm.group(1), 'value': int(cm.group(2)), 'resource': resource_name}
                                    if binding not in color_bindings:
                                        color_bindings.append(binding)
                    continue

                mm = mesh_comment_re.search(stripped)
                if mm:
                    pending_mesh_name = mm.group(1)
                    pending_vertex_count = int(mm.group(2))
                    continue
                if stripped.startswith(';'):
                    continue
                dm = raw_draw_re.search(stripped)
                if not dm:
                    continue
                count, first = int(dm.group(1)), int(dm.group(2))
                if count <= 3:
                    continue
                conditions = list(condition_stack)
                key = (count, first, tuple(conditions))
                if key in seen_raw_draws:
                    continue
                seen_raw_draws.add(key)
                comp.draws.append(DrawRange(
                    component_id=cid,
                    count=count,
                    first=first,
                    conditions=conditions,
                    mesh_name=pending_mesh_name,
                    commented_vertex_count=pending_vertex_count,
                    color_bindings=list(color_bindings),
                    resources=dict(comp.resources),
                    texture_refs=dict(comp.texture_refs),
                ))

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

    return ParsedMod(root=root, ini_path=ini_path, pre_kv=pre_kv, sections=sections,
                     resources=resources, components=components, defaults=defaults,
                     key_swaps=key_swaps)


def resource_path(root: Path, resource: ResourceDef) -> Path:
    if not resource.normalized_filename:
        raise ValueError(f'{resource.name} has no filename')
    return root / resource.normalized_filename


def read_structured(path: Path, stride: int) -> np.ndarray:
    data = np.fromfile(path, dtype=np.uint8)
    if len(data) % stride:
        raise ValueError(f'{path}: {len(data)} bytes is not divisible by stride {stride}')
    return data.reshape((-1, stride))


def decode_positions(path: Path, stride: int) -> tuple[np.ndarray, np.ndarray]:
    rows = read_structured(path, stride)
    if stride != 16:
        raise ValueError(f'{path}: expected Position stride 16, got {stride}')
    pos = rows[:, :12].copy().view('<f4').reshape((-1, 3))
    encoded = rows[:, 12:16].copy().view('<u4').ravel()
    return pos.astype(np.float32), encoded


def decode_texcoords(path: Path, stride: int) -> tuple[np.ndarray, dict[int, np.ndarray]]:
    rows = read_structured(path, stride)
    uv = rows[:, :8].copy().view('<f4').reshape((-1, 2)).astype(np.float32)
    # EFMI Tools imports DirectX-style UVs into Blender with V flipped.
    uv[:, 1] = 1.0 - uv[:, 1]
    extra: dict[int, np.ndarray] = {}
    if stride == 12:
        # Verified against official Endfield hair meshes: the four trailing
        # bytes are signed normalized UV2 XYZW.  Most character shaders only
        # use XY; ZW are still preserved for the upstream 4-component writer.
        uv2 = rows[:, 8:12].astype(np.int8).astype(np.float32) / 127.0
        extra[2] = uv2
    return uv, extra


def decode_indices(path: Path, resource: ResourceDef | None = None) -> np.ndarray:
    """Decode an EFMI index buffer.

    XXMI/EFMI mods use either R16_UINT (reported as stride 6 for a triangle) or
    R32_UINT (stride 12). The zhuangfangyi prototype happened to use R32, but
    Liino uses R16, so the dtype must come from the resource declaration rather
    than being hardcoded.
    """
    if resource is not None:
        if resource.format == 'DXGI_FORMAT_R16_UINT' or resource.stride == 6:
            return np.fromfile(path, dtype='<u2')
        if resource.format == 'DXGI_FORMAT_R32_UINT' or resource.stride == 12:
            return np.fromfile(path, dtype='<u4')
    size = path.stat().st_size
    if size % 4 == 0 and size % 6 != 0:
        return np.fromfile(path, dtype='<u4')
    if size % 6 == 0:
        return np.fromfile(path, dtype='<u2')
    return np.fromfile(path, dtype='<u4')


def decode_normals_10_10_10_2(encoded: np.ndarray) -> np.ndarray:
    encoded = encoded.astype(np.uint32, copy=False)
    x = encoded & 0x3FF
    y = (encoded >> 10) & 0x3FF

    def sign_extend(v: np.ndarray) -> np.ndarray:
        v = v.astype(np.int32)
        return np.where(v >= 512, v - 1024, v).astype(np.float32) / 511.0

    xx = sign_extend(x)
    yy = sign_extend(y)
    z = 1.0 - np.abs(xx) - np.abs(yy)
    mask = z < 0.0
    old_x = xx.copy()
    xx[mask] = (1.0 - np.abs(yy[mask])) * np.sign(old_x[mask])
    yy[mask] = (1.0 - np.abs(old_x[mask])) * np.sign(yy[mask])
    normals = np.stack([xx, yy, z], axis=1).astype(np.float32)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True).clip(1e-8)
    return normals


def decode_blend(path: Path, stride: int) -> tuple[np.ndarray, np.ndarray, str]:
    rows = read_structured(path, stride)
    if stride == 16:
        weights = rows[:, :8].copy().view('<u2').reshape((-1, 4)).astype(np.float32) / 65535.0
        indices = rows[:, 8:].copy().view('<u2').reshape((-1, 4)).astype(np.uint16)
        return weights, indices, 'u16norm4+u16index4'
    if stride == 12:
        # Raw XXMI captures commonly use four normalized u16 weights followed
        # by four u8 local bone-palette indices.
        weights = rows[:, :8].copy().view('<u2').reshape((-1, 4)).astype(np.float32) / 65535.0
        indices = rows[:, 8:12].astype(np.uint16)
        return weights, indices, 'u16norm4+u8index4'
    if stride == 8:
        # This compact buffer occurs only on the tiny rigid accessory in this mod.
        # Its first u16 values are exactly inside that component's merged-skeleton
        # range. Treat it as single-bone rigid skinning and mark it inferred.
        indices = np.zeros((len(rows), 4), dtype=np.uint16)
        indices[:, 0] = rows[:, :2].copy().view('<u2').ravel()
        weights = np.zeros((len(rows), 4), dtype=np.float32)
        weights[:, 0] = 1.0
        return weights, indices, 'inferred-rigid-u16index'
    raise ValueError(f'{path}: unsupported Blend stride {stride}')


def load_mesh_buffers(root: Path, parsed: ParsedMod, resource_names: dict[str, str]) -> dict[str, np.ndarray | str]:
    def res(key: str) -> ResourceDef:
        return parsed.resources[resource_names[key]]

    ib = decode_indices(resource_path(root, res('ib')), res('ib'))
    pos, encoded = decode_positions(resource_path(root, res('vb0')), res('vb0').stride or 16)
    normals = decode_normals_10_10_10_2(encoded)
    uv, extra_uvs = decode_texcoords(resource_path(root, res('vb1')), res('vb1').stride or 8)
    weights, blend_indices, blend_mode = decode_blend(resource_path(root, res('vb2')), res('vb2').stride or 16)

    vertex_counts = {len(pos), len(uv), len(weights), len(blend_indices)}
    if len(vertex_counts) != 1:
        raise ValueError(f'vertex stream length mismatch: {vertex_counts}')

    return {
        'ib': ib,
        'positions': pos,
        'normals': normals,
        'uv': uv,
        'extra_uvs': extra_uvs,
        'weights': weights,
        'blend_indices': blend_indices,
        'blend_mode': blend_mode,
    }


def compact_range(positions: np.ndarray, uv: np.ndarray, normals: np.ndarray,
                  weights: np.ndarray, blend_indices: np.ndarray,
                  ib: np.ndarray, first: int, count: int,
                  extra_uvs: dict[int, np.ndarray] | None = None):
    if first < 0 or count < 0 or first + count > len(ib):
        raise ValueError(f'draw range {first}+{count} outside IB length {len(ib)}')
    range_indices = ib[first:first + count]
    if count % 3:
        raise ValueError(f'draw range {first}+{count} is not divisible by 3')
    if len(range_indices) == 0:
        raise ValueError('empty draw range')
    src_ids, inverse = np.unique(range_indices, return_inverse=True)
    faces = inverse.reshape((-1, 3)).astype(np.uint32)
    result = {
        'src_ids': src_ids.astype(np.uint32),
        'faces': faces,
        'positions': positions[src_ids],
        'uv': uv[src_ids],
        'normals': normals[src_ids],
        'weights': weights[src_ids],
        'blend_indices': blend_indices[src_ids],
    }
    if extra_uvs:
        result['extra_uvs'] = {
            channel: values[src_ids]
            for channel, values in extra_uvs.items()
        }
    return result


def default_condition_visible(conditions: Iterable[str], defaults: dict[str, int]) -> bool:
    """Evaluate simple default-state visibility for EFMI draw conditions.

    Unknown variables and non-simple expressions are treated as visible rather
    than guessed. Bare `$flag` means non-zero; `!$flag` means zero.
    """
    def atom_visible(atom: str) -> bool | None:
        atom = atom.strip()
        m = re.fullmatch(r'(!)?\$(\w+)', atom)
        if m:
            value = defaults.get('$' + m.group(2))
            if value is None:
                return None
            return (value == 0) if m.group(1) else (value != 0)
        m = re.fullmatch(r'\$(\w+)\s*(==|!=|>=|<=|>|<)\s*(-?\d+)', atom)
        if not m:
            return None
        value = defaults.get('$' + m.group(1))
        if value is None:
            return None
        expected = int(m.group(3))
        return {
            '==': value == expected,
            '!=': value != expected,
            '>=': value >= expected,
            '<=': value <= expected,
            '>': value > expected,
            '<': value < expected,
        }[m.group(2)]

    for condition in conditions:
        for atom in re.split(r'\s*&&\s*', condition):
            visible = atom_visible(atom)
            if visible is False:
                return False
    return True


def parsed_mod_summary(parsed: ParsedMod) -> dict:
    return {
        'root': str(parsed.root),
        'ini': str(parsed.ini_path),
        'defaults': parsed.defaults,
        'key_swaps': parsed.key_swaps,
        'components': {
            str(cid): {
                'hash': comp.hash,
                'match_index_count': comp.match_index_count,
                'resources': comp.resources,
                'texture_refs': comp.texture_refs,
                'draws': [
                    {
                        'mesh_name': d.mesh_name,
                        'count': d.count,
                        'first': d.first,
                        'triangles': d.triangle_count,
                        'conditions': d.conditions,
                        'commented_vertex_count': d.commented_vertex_count,
                        'ttl': d.ttl,
                    }
                    for d in comp.draws
                ],
            }
            for cid, comp in sorted(parsed.components.items())
        },
    }


def write_summary(parsed: ParsedMod, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(parsed_mod_summary(parsed), indent=2, ensure_ascii=False), encoding='utf-8')
