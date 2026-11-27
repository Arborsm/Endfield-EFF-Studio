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
    # CPU-posed components cannot have their vertex buffers modded (EFMIv1
    # framework limitation); their draw command list uses `draw = from_caller`
    # so the vanilla mesh is redrawn as-is with only texture overrides. Such
    # components must NOT be treated as hidden replacements.
    cpu_posed: bool = False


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


def _choose_primary_ini(root: Path, candidates: list[Path]) -> Path:
    """Select the primary character EFMI/XXMI INI even when helper INIs sit beside it."""
    active = [p for p in candidates if not p.name.lower().startswith('disabled')]
    if not active:
        active = list(candidates)
    if len(active) == 1:
        return active[0]

    helper_tokens = (
        'ibskip', 'outline', 'classifier', 'chestdrag', 'rabbitfx', 'deltatime',
        'colorpanel', 'lenstransparency', 'oilskin', 'fresnel', 'shaderregex',
        'matcap', 'nofade', 'draw_image', 'ps skip', 'ps_skip', 'ui_', 'button_',
        'hideoriginal', 'hiderequested', 'detecthover', 'drawpublic', 'alphaisolation',
        'cutout', 'sharedstate', 'translucency', 'bug', 'backup',
    )

    scored: list[tuple[int, int, Path]] = []
    for path in active:
        stem = path.stem.lower()
        try:
            text = path.read_text(encoding='utf-8', errors='replace')
        except Exception:
            text = ''
        low = text.lower()
        score = 0
        if '[textureoverride_entrypoint_component' in low or '[textureoverride_entrypoint_lod0.' in low or '[textureoverride_component' in low:
            score += 120
        if '[commandlist_draw_component' in low or '[commandlist_draw_lod0.' in low:
            score += 80
        if '[commandlistinitializemergedskeleton]' in low:
            score += 50
        if ('drawindexed' in low) and ('match_index_count' in low):
            score += 45
        if '[textureoverride_lod0.' in low or re.search(r'\[textureoverride_[0-9a-f]{8}_\d+', low):
            score += 35
        if 'ibskip' in stem or 'lod' in stem:
            score -= 60
        if any(tok in stem for tok in helper_tokens):
            score -= 55
        if 'mod' == stem or 'main' == stem:
            score += 10
        scored.append((score, len(text), path))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best_score, best_size, best_path = scored[0]
    second_score, second_size, _ = scored[1]
    if best_score >= 45 and (best_score - second_score >= 25 or best_size >= second_size * 2):
        return best_path

    # Fallback to legacy filename filter if content scoring was inconclusive
    primary = [p for p in active if 'ibskip' not in p.stem.lower()]
    non_lod = [p for p in primary if 'lod' not in p.stem.lower()]
    if len(non_lod) == 1:
        return non_lod[0]
    if len(primary) == 1:
        return primary[0]
    if best_score > second_score and best_score > 0:
        return best_path
    names = ', '.join(p.name for p in candidates)
    raise ValueError(f'{root}: cannot choose primary EFMI ini automatically; found {names}')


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
    draw_section_to_cid: dict[str, int] = {}
    comp_id_assign_re = re.compile(r'^\$\\EFMIv1\\component_id\s*=\s*(\d+)', re.IGNORECASE)
    callback_draw_re = re.compile(r'^CommandList\\EFMIv1\\Callback_Component_DrawCustom\s*=\s*(?:ref\s+)?(\S+)', re.IGNORECASE)

    for section in sections:
        cid: int | None = None
        m = re.fullmatch(r'TextureOverride_(?:EntryPoint_)?Component(\d+)(?:_LOD0)?', section.name)
        if m:
            cid = int(m.group(1))
            # Honor explicit $\EFMIv1\component_id = N when it differs from the section number
            # (e.g. EntryPoint_Component12 setting component_id = 11 for merged skeleton range 11).
            for raw in section.lines:
                cm = comp_id_assign_re.match(raw.strip())
                if cm:
                    cid = int(cm.group(1))
                    break
        else:
            m_lod0 = re.fullmatch(r'TextureOverride_EntryPoint_LOD0\.([0-9A-Fa-f]{8})_(\d+)_(\d+)', section.name)
            if m_lod0:
                for raw in section.lines:
                    cm = comp_id_assign_re.match(raw.strip())
                    if cm:
                        cid = int(cm.group(1))
                        break
        if cid is None:
            continue
        comp = components.setdefault(cid, ComponentDef(cid))
        comp.hash = section.kv.get('hash') or comp.hash
        for attr, key in [
            ('match_index_count', 'match_index_count'),
            ('match_first_index', 'match_first_index'),
            ('match_first_vertex', 'match_first_vertex'),
        ]:
            if key in section.kv:
                try:
                    setattr(comp, attr, int(section.kv[key]))
                except ValueError:
                    pass
        for raw in section.lines:
            cbm = callback_draw_re.match(raw.strip())
            if cbm:
                draw_section_to_cid[cbm.group(1)] = cid
            else:
                rm = re.match(r'^run\s*=\s*(CommandList_Draw_\S+)', raw.strip(), re.IGNORECASE)
                if rm:
                    draw_section_to_cid[rm.group(1)] = cid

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
    ps_tex_bind_re = re.compile(r'^ps-t\d+\s*=\s*(?:ref\s+)?(Resource[^\s]+)', re.IGNORECASE)
    texture_kind_names = {
        'diffuse': 'Diffuse',
        'lightmap': 'LightMap',
        'normalmap': 'NormalMap',
        'mask': 'Mask',
        'fxmap': 'FXMap',
    }

    def infer_texture_kind(resource_name: str, format_hint: str | None = None) -> str | None:
        low = resource_name.lower()
        if any(tok in low for tok in ('backup', 'saved', 'slotbackup', 'togglepanel', 'linogui', 'slothover', 'background', 'button')):
            return None
        if 'diffuse' in low or 'albedo' in low or low.endswith(('_d', '-d', '_d1', '_d2')):
            return 'Diffuse'
        if 'normal' in low or low.endswith(('_n', '-n', '_n1', '_n2', '_hn')):
            return 'NormalMap'
        if 'lightmap' in low or low.endswith(('_l', '_p', '_mor', '-mor', '_m1', '_m2')):
            return 'LightMap'
        if 'fxmap' in low:
            return 'FXMap'
        if 'mask' in low:
            return 'Mask'
        if format_hint:
            fh = format_hint.upper()
            if 'SRGB' in fh:
                return 'Diffuse'
            if 'BC5_' in fh:
                return 'NormalMap'
            if 'BC7_UNORM' in fh:
                return 'LightMap'
        res_obj = resources.get(resource_name)
        fname = (res_obj.normalized_filename or '').lower() if res_obj else ''
        if fname:
            if any(bad in fname for bad in ('togglepanel', 'slothover', '/res/', 'background', 'button', 'logo')):
                return None
            if any(tok in fname for tok in ('bc7-srgb', 'bc7_srgb', 'bc3-srgb', 'bc3_srgb', 'bc1-srgb', 'albedo', '_d.dds', 'diffuse', 'skin.dds')):
                return 'Diffuse'
            if any(tok in fname for tok in ('bc5-linear', 'bc5_linear', 'bc5-unorm', 'normal', '_n.dds', '_hn.dds')):
                return 'NormalMap'
            if any(tok in fname for tok in ('bc7-linear', 'bc7_linear', 'lightmap', '_mor.dds', '_p.dds', '_l.dds')):
                # Avoid mistaking multi-component shared LUT/ramp/hairline linear textures for LightMap
                comp_m = re.search(r'components-([\d-]+)', fname)
                if comp_m and len(comp_m.group(1).split('-')) >= 4:
                    return None
                return 'LightMap'
            # Peek actual DDS DXGI header when filename lacks format tags
            fpath = root / res_obj.normalized_filename
            if fpath.is_file() and fpath.suffix.lower() == '.dds':
                try:
                    hdr = fpath.open('rb').read(148)
                    if len(hdr) >= 128 and hdr[:4] == b'DDS ':
                        fourcc = hdr[84:88]
                        if fourcc in (b'ATI2', b'BC5U', b'BC5S'):
                            return 'NormalMap'
                        if fourcc == b'DX10' and len(hdr) >= 148:
                            dxgi_fmt = int.from_bytes(hdr[128:132], 'little')
                            if dxgi_fmt in (29, 72, 75, 78, 99):
                                return 'Diffuse'
                            if dxgi_fmt in (83, 84):
                                return 'NormalMap'
                            if dxgi_fmt == 98:
                                comp_m = re.search(r'components-([\d-]+)', fname)
                                if not (comp_m and len(comp_m.group(1).split('-')) >= 4):
                                    return 'LightMap'
                except Exception:
                    pass
        return None

    def _is_non_lod0_branch(stack: list[str]) -> bool:
        for cond in stack:
            if 'lod_level' in cond.lower() and not re.search(r'\$lod_level\s*==\s*0\b', cond, re.IGNORECASE):
                return True
        return False

    section_map = {section.name: section for section in sections}

    def _extract_slot_format_hints(cond_stack: list[str]) -> dict[str, str]:
        hints: dict[str, str] = {}
        for cond in cond_stack:
            for fm in re.finditer(r'(ps-t\d+)->Format\s*==\s*(DXGI_FORMAT_[A-Z0-9_]+)', cond, re.IGNORECASE):
                hints[fm.group(1).lower()] = fm.group(2).upper()
        return hints

    def _trace_texture_helper(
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
        sec = section_map.get(helper_name)
        if sec is None or re.fullmatch(r'CommandList_Draw_Component\d+', sec.name):
            return
        if any(draw_re.search(raw.strip()) or ttl_run_re.match(raw.strip()) for raw in sec.lines):
            return
        visited.add(helper_name)
        h_conds: list[str] = []
        aliases: dict[str, str] = {}
        alias_colors: dict[str, list[dict]] = {}
        alias_re = re.compile(r'^(Resource\w+)\s*=\s*(?:ref|reference)\s+(Resource[^\s]+)', re.IGNORECASE)
        ps_assign_re = re.compile(r'^(ps-t\d+)\s*=\s*(?:(?:ref|reference)\s+)?(Resource[^\s]+)', re.IGNORECASE)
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
                    default_val = defaults.get(color_match[0], 0) if color_match is not None else None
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
                _trace_texture_helper(rm.group(1), out_textures, out_color_bindings, visited)
                continue
            tx = texture_bind_re.search(st)
            if tx:
                kind = texture_kind_names.get(tx.group(1).lower(), tx.group(1))
                res_name = aliases.get(tx.group(2), tx.group(2))
                if res_name in resources and resources[res_name].normalized_filename:
                    out_textures.setdefault(kind, res_name)
                continue
            pm = ps_assign_re.match(st)
            if pm:
                slot_name = pm.group(1).lower()
                raw_res = pm.group(2)
                slot_num = int(slot_name[4:])
                if slot_num >= 60:
                    continue
                resolved = aliases.get(raw_res, raw_res)
                if resolved not in resources or not resources[resolved].normalized_filename:
                    continue
                hints = _extract_slot_format_hints(h_conds)
                kind = infer_texture_kind(resolved, format_hint=hints.get(slot_name))
                if kind is None and raw_res != resolved:
                    kind = infer_texture_kind(raw_res, format_hint=hints.get(slot_name))
                if kind in ('Diffuse', 'NormalMap', 'LightMap'):
                    out_textures.setdefault(kind, resolved)
                    if kind == 'Diffuse' and raw_res in alias_colors:
                        for b in alias_colors[raw_res]:
                            if b not in out_color_bindings:
                                out_color_bindings.append(b)

    ttl_value_re = re.compile(r'^\$\\EFMITTL\\(first|count)\s*=\s*(\d+)\s*$', re.IGNORECASE)
    ttl_run_re = re.compile(r'^run\s*=\s*CommandList\\EFMITTL\\Draw\s*$', re.IGNORECASE)
    external_invocations: list[tuple[str, int, list[str], dict[str, str], dict[str, str]]] = []

    for section in sections:
        cid_draw: int | None = None
        if section.name in draw_section_to_cid:
            cid_draw = draw_section_to_cid[section.name]
        else:
            m = re.fullmatch(r'CommandList_Draw_Component(\d+)', section.name)
            if m:
                cid_draw = int(m.group(1))
        if cid_draw is None:
            continue
        cid = cid_draw
        comp = components.setdefault(cid, ComponentDef(cid))

        condition_stack: list[str] = []
        tex_stack: list[dict[str, str]] = []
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

            # `draw = from_caller` marks a CPU-posed pass-through component:
            # the vanilla mesh is redrawn unchanged and only textures are modded.
            if re.match(r'^draw\s*=\s*from_caller\s*$', stripped, re.IGNORECASE):
                comp.cpu_posed = True

            tex = texture_bind_re.search(stripped)
            ps_tex = ps_tex_bind_re.match(stripped) if not tex else None
            if tex or ps_tex:
                if tex:
                    kind = texture_kind_names.get(tex.group(1).lower(), tex.group(1))
                    resource_name = tex.group(2)
                else:
                    resource_name = ps_tex.group(1)
                    slot_m = re.match(r'^(ps-t\d+)', stripped, re.IGNORECASE)
                    slot_num = int(slot_m.group(1)[4:]) if slot_m else 0
                    if slot_num >= 60:
                        kind = None
                    else:
                        hints = _extract_slot_format_hints(condition_stack)
                        kind = infer_texture_kind(resource_name, format_hint=hints.get(slot_m.group(1).lower() if slot_m else ''))
                if kind and resource_name in resources and resources[resource_name].normalized_filename:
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
                tex_stack.append(dict(current_texture_refs))
                continue
            if stripped.startswith('elif '):
                if condition_stack:
                    condition_stack[-1] = stripped[5:].strip()
                if tex_stack:
                    current_texture_refs = dict(tex_stack[-1])
                continue
            if stripped.startswith('else if '):
                if condition_stack:
                    condition_stack[-1] = stripped[8:].strip()
                if tex_stack:
                    current_texture_refs = dict(tex_stack[-1])
                continue
            if stripped == 'else':
                if condition_stack:
                    condition_stack[-1] = f'!({condition_stack[-1]})'
                if tex_stack:
                    current_texture_refs = dict(tex_stack[-1])
                continue
            if stripped.startswith('endif'):
                if condition_stack:
                    condition_stack.pop()
                if tex_stack:
                    # Preserve texture bindings set inside shader-pass guards like `if ps != 1718.2`
                    # or `if $color == 0`, while restoring branch-local state for unrelated branches.
                    saved_tex = tex_stack.pop()
                    if not current_texture_refs:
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
                slot_m = re.match(r'^(ps-t\d+)', stripped, re.IGNORECASE)
                slot_num = int(slot_m.group(1)[4:]) if slot_m else 0
                if slot_num < 60:
                    hints = _extract_slot_format_hints(local_conditions)
                    kind = infer_texture_kind(ps_tex.group(1), format_hint=hints.get(slot_m.group(1).lower() if slot_m else ''))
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

    if not components:
        # Raw XXMI / CrossIB texture overrides do not have EFMI's generated
        # component command lists or merged skeleton.  Each override owns one
        # replacement object; blend indices are local to the matched official
        # mesh palette.  Give each object a large deterministic slot base so
        # the rest of the pipeline can keep treating vertex groups as global
        # numeric slots.
        raw_section_re = re.compile(r'TextureOverride_(?:LOD0\.)?([0-9A-Fa-f]{8})_(\d+)(?:_\d+)?')
        raw_draw_re = re.compile(r'(?:drawindexedinstanced\s*=\s*(\d+)\s*,\s*[^,\s]+\s*,\s*(\d+)\s*,|drawindexed\s*=\s*(\d+)\s*,\s*(\d+)\s*,\s*0)', re.IGNORECASE)
        raw_tex_re = re.compile(r'^ps-t\d+\s*=\s*(?:ref\s+)?(Resource\S+)', re.IGNORECASE)

        def raw_texture_kind(resource_name: str) -> str | None:
            lowered = resource_name.lower()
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
            raw_tex_stack: list[dict[str, str]] = []
            current_raw_tex: dict[str, str] = {}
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
                    raw_tex_stack.append(dict(current_raw_tex))
                    continue
                if stripped.startswith('elif '):
                    if condition_stack:
                        condition_stack[-1] = stripped[5:].strip()
                    if raw_tex_stack:
                        current_raw_tex = dict(raw_tex_stack[-1])
                    continue
                if stripped.startswith('else if '):
                    if condition_stack:
                        condition_stack[-1] = stripped[8:].strip()
                    if raw_tex_stack:
                        current_raw_tex = dict(raw_tex_stack[-1])
                    continue
                if stripped == 'else':
                    if condition_stack:
                        condition_stack[-1] = f'!({condition_stack[-1]})'
                    if raw_tex_stack:
                        current_raw_tex = dict(raw_tex_stack[-1])
                    continue
                if stripped.startswith('endif'):
                    closing = condition_stack.pop() if condition_stack else ''
                    saved = raw_tex_stack.pop() if raw_tex_stack else {}
                    # Keep textures bound inside shader-pass guards (if vs == 202 / if ps == 1718.2)
                    # within the enclosing switch branch, but restore across switch variable blocks
                    # like `if $hair == 1` so sibling draws (`if $hair == 0`) never inherit them!
                    if not re.search(r'\b(?:vs|ps)\s*[!=]=', closing, re.IGNORECASE):
                        current_raw_tex = saved
                    continue

                bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource_\S+)', stripped)
                if bind:
                    comp.resources.setdefault(bind.group(1), bind.group(2))
                    continue

                run_raw = re.fullmatch(r'run\s*=\s*(\S+)', stripped)
                if run_raw:
                    h_tex: dict[str, str] = {}
                    h_cols: list[dict] = []
                    _trace_texture_helper(run_raw.group(1), h_tex, h_cols)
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
                    resource_name = tex.group(1)
                    kind = raw_texture_kind(resource_name)
                    if kind and resource_name in resources and resources[resource_name].normalized_filename:
                        current_raw_tex[kind] = resource_name
                        if not any('$' in c for c in condition_stack):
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
                count = int(dm.group(1) or dm.group(3))
                first = int(dm.group(2) or dm.group(4))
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
                    texture_refs=dict(current_raw_tex),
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

    # Fallback: harvest component-scoped [TextureOverride_Texture*] (`this = Resource_Texture*`)
    # whose filename names target components (e.g. `Textures/Components-0-8 t=... BC7-sRGB.dds`).
    this_tex_re = re.compile(r'^this\s*=\s*(?:ref\s+)?(Resource[^\s]+)', re.IGNORECASE)
    comp_ids_in_name_re = re.compile(r'components-([\d-]+)', re.IGNORECASE)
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
            if kind not in ('Diffuse', 'NormalMap', 'LightMap'):
                continue
            for cid in cids:
                comp = components.get(cid)
                if comp is None:
                    continue
                if kind not in comp.texture_refs:
                    comp.texture_refs[kind] = res_name
                for d in comp.draws:
                    if kind not in d.texture_refs:
                        d.texture_refs[kind] = res_name

    # Also parse sibling IBSkip*.ini `handling = skip` overrides (e.g. hiding vanilla
    # cloth sub-meshes in Raw XXMI mods) as empty-draw components so the exporter hides them.
    existing_match_counts = {c.match_index_count for c in components.values() if c.match_index_count}
    for sib in sorted(root.glob('*.ini')):
        if sib == ini_path or sib.name.lower().startswith('disabled'):
            continue
        if 'ibskip' not in sib.stem.lower():
            continue
        try:
            _, sib_sections = parse_ini(sib)
        except Exception:
            continue
        for ssec in sib_sections:
            if not ssec.name.lower().startswith('textureoverride'):
                continue
            if str(ssec.kv.get('handling', '')).strip().lower() != 'skip':
                continue
            mc_raw = ssec.kv.get('match_index_count', '')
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
        # Format may be written with or without the DXGI_FORMAT_ prefix
        # (newer XXMI/EFMI tools emit the short form, e.g. "R32_UINT").
        fmt = (resource.format or '').upper()
        fmt_short = fmt.removeprefix('DXGI_FORMAT_')
        # Stride is declared either per-index (2/4 bytes) or per-triangle
        # (6/12 bytes) depending on the exporting tool generation.
        if fmt_short == 'R16_UINT' or resource.stride in (2, 6):
            return np.fromfile(path, dtype='<u2')
        if fmt_short == 'R32_UINT' or resource.stride in (4, 12):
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
    if stride == 4:
        # Rigid single-bone skinning used by small rigid parts (e.g. iris/eye
        # meshes in EFMIv1 captures): one little-endian u32 bone index per
        # vertex, weights omitted because they are uniformly 1.0.
        indices = np.zeros((len(rows), 4), dtype=np.uint16)
        indices[:, 0] = rows.copy().view('<u4').ravel().astype(np.uint16)
        weights = np.zeros((len(rows), 4), dtype=np.float32)
        weights[:, 0] = 1.0
        return weights, indices, 'u32index-rigid'
    raise ValueError(f'{path}: unsupported Blend stride {stride}')


def load_mesh_buffers(root: Path, parsed: ParsedMod, resource_names: dict[str, str]) -> dict[str, np.ndarray | str]:
    # Shape-keyed mods (EFMIv1 ShapeKeys system, e.g. Rossi writing) bind vb0/vb3
    # to runtime pooled RW buffers (``Pool_ShapeKeyedPositionsRW[...]``) instead of
    # the static resource. The pool is initialised from the component's base VB0,
    # which is the correct bind-pose input for a static reconstruction; the
    # runtime shape-key deformation itself is out of scope for now.
    cid_hint = None
    for name in resource_names.values():
        m = re.match(r'Resource_Component(\d+)_', str(name or ''))
        if m:
            cid_hint = m.group(1)
            break

    def res(key: str) -> ResourceDef:
        name = str(resource_names.get(key, '') or '')
        rd = parsed.resources.get(name) if name else None
        if rd is not None and 'Pool_' not in name:
            return rd
        if cid_hint is not None and key in ('vb0', 'vb3'):
            fallback = parsed.resources.get(f'Resource_Component{cid_hint}_{key.upper()}')
            if fallback is not None:
                return fallback
        if rd is not None:
            return rd
        raise KeyError(name or key)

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
