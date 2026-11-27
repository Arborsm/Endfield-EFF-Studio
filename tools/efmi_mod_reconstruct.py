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
    has_merged_skeleton: bool = False
    toggle_aliases: dict[str, list] = field(default_factory=dict)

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
    global_re = re.compile(r'global\s+(?:persist\s+)?(\$[\\\w]+)\s*=\s*(-?\d+)')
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

    # Extract boolean toggle aliases (single-var AND compound &&/||/!=) from [CommandListProcessToggles]
    # e.g. `$FlJxMa0DgA = ($swapvar_toggle_5 == 0)` -> {'$FlJxMa0DgA': ['$swapvar_toggle_5', 0]}
    # and compound `$gHf6Z9x5AQ = ($swapvar_toggle_0 == -1) && ($swapvar_toggle_7 == -1)`
    # collapses all random-hash aliases sharing the same source vars into one clean switch variable.
    toggle_aliases: dict[str, list] = {}
    pt_sec = next((s for s in sections if s.name == 'CommandListProcessToggles'), None)
    if pt_sec is not None:
        alias_eq_re = re.compile(r'^(\$[\\\w]+)\s*=\s*\(?\s*(\$[\\\w]+)\s*==\s*(-?\d+)\s*\)?$')
        assign_re = re.compile(r'^(\$[\\\w]+)\s*=\s*(.+)$')
        cmp_re = re.compile(r'(\$[\\\w]+)\s*(==|!=)\s*(-?\d+)')

        def _eval_toggle_rhs(expr: str) -> bool | None:
            # Evaluate simple && / || combinations of ($var == N) and ($var != N) against defaults
            or_terms = [t.strip() for t in expr.split('||')]
            any_true = False
            for ot in or_terms:
                and_terms = [a.strip() for a in ot.split('&&')]
                all_true = True
                for at in and_terms:
                    at = at.strip('() ')
                    cm = cmp_re.fullmatch(at)
                    if not cm:
                        return None
                    vname, op, rhs_v = cm.group(1), cm.group(2), int(cm.group(3))
                    cur_v = int(defaults.get(vname, 0))
                    ok = (cur_v == rhs_v) if op == '==' else (cur_v != rhs_v)
                    if not ok:
                        all_true = False
                        break
                if all_true:
                    any_true = True
                    break
            return any_true

        compound_entries: list[tuple[str, tuple[str, ...], str, bool]] = []
        for raw in pt_sec.lines:
            s = raw.strip()
            if not s or s.startswith(';'):
                continue
            am = alias_eq_re.fullmatch(s)
            if am:
                alias_var, src_var, target_val = am.group(1), am.group(2), int(am.group(3))
                toggle_aliases[alias_var] = [src_var, target_val]
                defaults[alias_var] = 1 if int(defaults.get(src_var, 0)) == target_val else 0
                continue
            gm = assign_re.fullmatch(s)
            if gm:
                alias_var, rhs = gm.group(1), gm.group(2).strip()
                if ('&&' in rhs or '||' in rhs or '!=' in rhs) and '$' in rhs:
                    ev = _eval_toggle_rhs(rhs)
                    if ev is not None:
                        defaults[alias_var] = 1 if ev else 0
                        vars_used = tuple(sorted(set(re.findall(r'\$[\\\w]+', rhs))))
                        rhs_norm = re.sub(r'\s+', '', rhs)
                        compound_entries.append((alias_var, vars_used, rhs_norm, ev))

        # Group compound aliases by their involved source variables
        by_var_group: dict[tuple[str, ...], dict[str, tuple[list[str], bool]]] = {}
        for alias_var, vars_used, rhs_norm, ev in compound_entries:
            grp = by_var_group.setdefault(vars_used, {})
            entry = grp.setdefault(rhs_norm, ([], ev))
            entry[0].append(alias_var)

        for vars_used, expr_map in by_var_group.items():
            clean_parts = [re.sub(r'^swapvar_', '', v.lstrip('$').rsplit('\\', 1)[-1], flags=re.IGNORECASE) for v in vars_used]
            if len(vars_used) == 1:
                synth_var = f'$swapvar_{clean_parts[0]}_alt'
            else:
                synth_var = '$swapvar_' + '_x_'.join(clean_parts)
            if len(expr_map) >= 2:
                # Multiple mutually exclusive combinations -> single multi-state switch (0..K-1)
                default_state = 0
                for state_idx, (rhs_norm, (aliases, ev)) in enumerate(expr_map.items()):
                    if ev:
                        default_state = state_idx
                    for a in aliases:
                        toggle_aliases[a] = [synth_var, state_idx]
                defaults[synth_var] = default_state
            else:
                # Single compound condition -> single on/off switch (0/1)
                rhs_norm, (aliases, ev) = next(iter(expr_map.items()))
                for a in aliases:
                    toggle_aliases[a] = [synth_var, 1]
                defaults[synth_var] = 1 if ev else 0

    components: dict[int, ComponentDef] = {}
    draw_section_to_cids: dict[str, list[int]] = {}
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
                lst = draw_section_to_cids.setdefault(cbm.group(1), [])
                if cid not in lst:
                    lst.append(cid)
            else:
                rm = re.match(r'^run\s*=\s*(CommandList_Draw_\S+)', raw.strip(), re.IGNORECASE)
                if rm:
                    lst = draw_section_to_cids.setdefault(rm.group(1), [])
                    if cid not in lst:
                        lst.append(cid)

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

    _texconv_bin: list[Path | None] = []
    _srgb_stats_cache: dict[str, tuple[float, float, float, float] | None] = {}

    def _dds_dims(path: Path) -> tuple[int, int]:
        try:
            hdr = path.open('rb').read(20)
            if len(hdr) >= 20 and hdr[:4] == b'DDS ':
                h = int.from_bytes(hdr[12:16], 'little')
                w = int.from_bytes(hdr[16:20], 'little')
                return w, h
        except Exception:
            pass
        return 0, 0

    def _get_texconv() -> Path | None:
        if not _texconv_bin:
            found: Path | None = None
            try:
                from dependency_manager import DependencyResolver
                td = DependencyResolver(Path(__file__).resolve().parents[1], interactive=False, assume_yes=False, allow_download=False).find_eff_native_tools()
                if td and (td / 'nativepack' / 'texconv.exe').is_file():
                    found = (td / 'nativepack' / 'texconv.exe').resolve()
            except Exception:
                found = None
            _texconv_bin.append(found)
        return _texconv_bin[0]

    def _sample_dds_rgb_stats(path: Path) -> tuple[float, float, float, float] | None:
        """Return (rgb_mean_max, nonzero_ratio, alpha_mean, trans_alpha_ratio) without PIL."""
        key = str(path)
        if key in _srgb_stats_cache:
            return _srgb_stats_cache[key]
        res_stats: tuple[float, float, float, float] | None = None
        tc = _get_texconv()
        if tc is not None and path.is_file():
            import subprocess, tempfile
            try:
                with tempfile.TemporaryDirectory() as td:
                    subprocess.run(
                        [str(tc), '-ft', 'dds', '-f', 'R8G8B8A8_UNORM', '-dx10', '-m', '1', '-w', '32', '-h', '32', '-y', '-nologo', '-o', td, str(path)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
                    )
                    out_dds = Path(td) / (path.stem + '.dds')
                    if out_dds.is_file():
                        raw = out_dds.read_bytes()
                        if len(raw) >= 148 + 32 * 32 * 4 and raw[:4] == b'DDS ':
                            hdr_len = 148 if raw[84:88] == b'DX10' else 128
                            im = np.frombuffer(raw[hdr_len:hdr_len + 32 * 32 * 4], dtype=np.uint8).reshape((32, 32, 4)).astype(np.float32) / 255.0
                            rgb = im[..., :3]
                            alpha = im[..., 3]
                            rgb_mean_max = float(rgb.mean(axis=(0, 1)).max())
                            nonzero_ratio = float((rgb.max(axis=-1) > 0.02).mean())
                            alpha_mean = float(alpha.mean())
                            trans_alpha_ratio = float((alpha < 0.05).mean())
                            res_stats = (rgb_mean_max, nonzero_ratio, alpha_mean, trans_alpha_ratio)
            except Exception:
                res_stats = None
        _srgb_stats_cache[key] = res_stats
        return res_stats

    def _classify_srgb_dds(fpath: Path) -> str | None:
        """Separate Endfield BC7-sRGB `_BaseMap`, `_EmissionMap` (pure black), and transparent overlays (e.g. `9750205d` face expression atlas)."""
        low_fn = fpath.name.lower()
        if '9750205d' in low_fn:
            # Global Endfield shared 2x2 face expression overlay atlas (blush + gloom shadow).
            return None
        if fpath.is_file() and fpath.suffix.lower() == '.dds':
            stats = _sample_dds_rgb_stats(fpath)
            if stats is not None:
                rgb_mean_max, nonzero_ratio, alpha_mean, trans_alpha_ratio = stats
                if rgb_mean_max < 0.03 and nonzero_ratio < 0.12:
                    return 'Emissive'
                # Sparse transparent overlay/expression atlas (e.g. >65% fully transparent pixels,
                # low mean alpha) is NOT an opaque diffuse albedo `_BaseMap`.
                if trans_alpha_ratio > 0.65 and alpha_mean < 0.30:
                    return None
        return 'Diffuse'

    def infer_texture_kind(resource_name: str, format_hint: str | None = None) -> str | None:
        low = resource_name.lower()
        if any(tok in low for tok in ('backup', 'saved', 'slotbackup', 'togglepanel', 'linogui', 'slothover', 'background', 'button', '9750205d')):
            return None
        if 'noemission' in low or 'emissive' in low or 'emission' in low:
            return 'Emissive'
        if 'diffuse' in low or 'albedo' in low or low.endswith(('_d', '-d', '_d1', '_d2')):
            return 'Diffuse'
        if 'normal' in low or low.endswith(('_n', '-n', '_n1', '_n2', '_hn')):
            return 'NormalMap'
        if 'lightmap' in low or low.endswith(('_l', '_p', '_mor', '-mor', '_m1', '_m2')):
            return 'LightMap'
        if 'fxmap' in low:
            return 'FXMap'
        res_obj = resources.get(resource_name)
        fname = (res_obj.normalized_filename or '').lower() if res_obj else ''
        if 'mask' in low:
            if any(tok in fname for tok in ('bc7_linear', 'bc7-linear')) and 'hair_mask' not in low:
                return 'LightMap'
            return 'Mask'
        fpath = (root / res_obj.normalized_filename) if (res_obj and res_obj.normalized_filename) else None
        if format_hint:
            fh = format_hint.upper()
            if 'SRGB' in fh:
                return _classify_srgb_dds(fpath) if fpath else 'Diffuse'
            if 'BC5_' in fh:
                return 'NormalMap'
            if 'BC7_UNORM' in fh:
                return 'LightMap'
        if fname:
            if any(bad in fname for bad in ('togglepanel', 'slothover', '/res/', 'background', 'button', 'logo')):
                return None
            if any(tok in fname for tok in ('albedo', '_d.dds', 'diffuse', 'skin.dds')):
                return 'Diffuse'
            if any(tok in fname for tok in ('bc7-srgb', 'bc7_srgb', 'bc3-srgb', 'bc3_srgb', 'bc1-srgb')):
                return _classify_srgb_dds(fpath) if fpath else 'Diffuse'
            if any(tok in fname for tok in ('bc5-linear', 'bc5_linear', 'bc5-unorm', 'normal', '_n.dds', '_hn.dds')):
                return 'NormalMap'
            if any(tok in fname for tok in ('bc7-linear', 'bc7_linear', 'lightmap', '_mor.dds', '_p.dds', '_l.dds')):
                # Avoid mistaking multi-component shared LUT/ramp/hairline linear textures for LightMap
                comp_m = re.search(r'components-([\d-]+)', fname)
                if comp_m and len(comp_m.group(1).split('-')) >= 4:
                    return None
                return 'LightMap'
            # Peek actual DDS DXGI header when filename lacks format tags
            if fpath and fpath.is_file() and fpath.suffix.lower() == '.dds':
                try:
                    hdr = fpath.open('rb').read(148)
                    if len(hdr) >= 128 and hdr[:4] == b'DDS ':
                        fourcc = hdr[84:88]
                        if fourcc in (b'ATI2', b'BC5U', b'BC5S'):
                            return 'NormalMap'
                        if fourcc == b'DX10' and len(hdr) >= 148:
                            dxgi_fmt = int.from_bytes(hdr[128:132], 'little')
                            if dxgi_fmt in (29, 72, 75, 78, 99):
                                return _classify_srgb_dds(fpath)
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
                if slot_name.startswith('ps-t') and slot_name[4:].isdigit() and int(slot_name[4:]) >= 60:
                    continue
                resolved = aliases.get(raw_res, raw_res)
                if resolved not in resources or not resources[resolved].normalized_filename:
                    continue
                hints = _extract_slot_format_hints(h_conds)
                kind = infer_texture_kind(resolved, format_hint=hints.get(slot_name))
                if kind is None and raw_res != resolved:
                    kind = infer_texture_kind(raw_res, format_hint=hints.get(slot_name))
                if kind is None and '[' in slot_name:
                    kind = infer_texture_kind(slot_name)
                if kind in ('Diffuse', 'NormalMap', 'LightMap'):
                    out_textures.setdefault(kind, resolved)
                    if kind == 'Diffuse' and raw_res in alias_colors:
                        for b in alias_colors[raw_res]:
                            if b not in out_color_bindings:
                                out_color_bindings.append(b)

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

    ttl_value_re = re.compile(r'^\$\\EFMITTL\\(first|count)\s*=\s*(\d+)\s*$', re.IGNORECASE)
    ttl_run_re = re.compile(r'^run\s*=\s*CommandList\\EFMITTL\\Draw\s*$', re.IGNORECASE)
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

    if not components:
        # Raw XXMI / CrossIB texture overrides do not have EFMI's generated
        # component command lists or merged skeleton.  Each override owns one
        # replacement object; blend indices are local to the matched official
        # mesh palette.  Give each object a large deterministic slot base so
        # the rest of the pipeline can keep treating vertex groups as global
        # numeric slots.
        raw_section_re = re.compile(r'TextureOverride_(?:LOD0\.)?([0-9A-Fa-f]{8})_(\d+)(?:_\d+)?')
        raw_draw_re = re.compile(r'(?:drawindexedinstanced\s*=\s*(\d+)\s*,\s*[^,\s]+\s*,\s*(\d+)\s*,|drawindexed\s*=\s*(\d+)\s*,\s*(\d+)\s*,\s*0)', re.IGNORECASE)
        raw_tex_re = re.compile(r'^(ps-t(?:\d+|\[[^\]]+\]))\s*=\s*(?:ref\s+)?(Resource\S+)', re.IGNORECASE)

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

                        bind = re.match(r'^(ib|vb0|vb1|vb2|vb3)\s*=\s*(?:ref\s+)?(Resource_\S+)', stripped)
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
                            target_sec = section_map.get(target_name)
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
                            _trace_texture_helper(target_name, h_tex, h_cols)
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
            w, h = _dds_dims(fpath)
            area = w * h
            nonzero_ratio = 1.0
            if kind == 'Diffuse' and fpath.suffix.lower() == '.dds':
                stats = _sample_dds_rgb_stats(fpath)
                if stats is not None:
                    _, nonzero_ratio, _, _ = stats
            elif kind == 'LightMap' and fpath.suffix.lower() == '.dds':
                # Skip tiny linear LUT/SDF masks (<512x512) and all-zero black masks
                if area and area < 512 * 512:
                    continue
                stats = _sample_dds_rgb_stats(fpath)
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

    # Non-merged-skeleton EFMI mods (without [CommandListInitializeMergedSkeleton]) use
    # per-component local bone indices (stride 12 u8 or stride 4 rigid u32) starting at 0.
    # Assign disjoint deterministic global slot bases (cid * 4096) so later components never
    # collide with or overwrite earlier components' bone slots in build_bone_slot_map / apply_bone_names.
    has_merged_skeleton = any(s.name == 'CommandListInitializeMergedSkeleton' for s in sections)
    if not has_merged_skeleton:
        for cid, comp in components.items():
            comp.bone_index_offset = cid * 4096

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

    return ParsedMod(root=root, ini_path=ini_path, pre_kv=pre_kv, sections=sections,
                     resources=resources, components=components, defaults=defaults,
                     key_swaps=key_swaps, has_merged_skeleton=has_merged_skeleton,
                     toggle_aliases=toggle_aliases)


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
    if first < 0 or count < 0 or first >= len(ib):
        raise ValueError(f'draw range {first}+{count} outside IB length {len(ib)}')
    if first + count > len(ib):
        # D3D11 pads out-of-bounds IB tail reads with 0 (degenerate triangles).
        # Clamp minor tail overruns to the remaining complete triangles instead of
        # dropping the entire draw range.
        clamped = ((len(ib) - first) // 3) * 3
        if clamped < 3:
            raise ValueError(f'draw range {first}+{count} outside IB length {len(ib)}')
        count = clamped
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

    Unknown variables, runtime render-pass guards (`$slot_pass`, `$efmi_guard_*_pass`,
    `$lod_level`, `vs`, `ps`), and non-simple expressions are treated as visible rather
    than guessed. Bare `$flag` means non-zero; `!$flag` means zero.
    """
    runtime_pass_var_re = re.compile(r'^\$(?:slot_pass|efmi_guard_\w+_pass|velo_\w+_pass|lod_level)$', re.IGNORECASE)

    def atom_visible(atom: str) -> bool | None:
        atom = atom.strip()
        neg = False
        if atom.startswith('!(') and atom.endswith(')'):
            neg = True
            atom = atom[2:-1].strip()
        m = re.fullmatch(r'(!)?(\$[\\\w]+)', atom)
        if m:
            var_name = m.group(2)
            if runtime_pass_var_re.fullmatch(var_name):
                return None
            value = defaults.get(var_name)
            if value is None:
                return None
            is_neg = bool(m.group(1)) ^ neg
            return (value == 0) if is_neg else (value != 0)
        m = re.fullmatch(r'(\$[\\\w]+)\s*(==|!=|>=|<=|>|<)\s*(-?\d+)', atom)
        if not m:
            return None
        var_name = m.group(1)
        if runtime_pass_var_re.fullmatch(var_name):
            return None
        value = defaults.get(var_name)
        if value is None:
            return None
        expected = int(m.group(3))
        res = {
            '==': value == expected,
            '!=': value != expected,
            '>=': value >= expected,
            '<=': value <= expected,
            '>': value > expected,
            '<': value < expected,
        }[m.group(2)]
        return (not res) if neg else res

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
