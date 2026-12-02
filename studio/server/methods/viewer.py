"""viewer.* methods: Format-3 package description, v-flipped textures, switches, and on-demand clips."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

from studio import platform_compat as pc
from studio.core.characters import list_characters
from studio.core.effres import EffresError, read_material_resource, read_mesh_resource_meta
from studio.core.warfarin_clips import (
    ensure_clip_downloaded,
    get_character_deco_clip,
    get_character_face_rig,
    list_character_clips,
    resolve_character_key,
)
from studio.server.context import ServerContext
from studio.server.rpc import invalid_params

_VAR_RE = re.compile(r'\$([A-Za-z0-9_]+)')
_VAR_EQ_RE = re.compile(r'\$([A-Za-z0-9_]+)\s*==\s*(-?\d+)')


def _natural_key(text: str) -> list:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r'(\d+)', text or '')]


def _friendly_part_name(part_name: str) -> str:
    clean = re.sub(r'^Part', '', part_name)
    clean = re.sub(r'^(?:C\d+_[0-9a-f]{6,10}-\d+-\d+|C\d+)_', '', clean)
    clean = re.sub(r'_copy(?=_|$)', '', clean)
    clean = re.sub(r'^CommandList', '', clean)
    return clean.strip(' _.') or part_name


def _friendly_component_label(target_asset: str, replace_key: str) -> str:
    raw = target_asset or replace_key
    m = re.match(r'^S_(?:actor|wpn|npc)_[a-z0-9]+_(.+?)(?:_lod\d+)?$', raw, re.I)
    if m:
        return m.group(1).replace('_', ' ').title()
    return raw


def _norm_pkg_name(name: str) -> str:
    """Normalized dedupe key for package folder names (matches efmi_scan normalization)."""
    return re.sub(r'[^a-z0-9一-鿿]+', '', name.lower().removesuffix('-eff'))

def parse_package_ini(path: Path) -> dict[str, dict[str, str]]:
    """Parse a package ini with upstream-style conditional stripping.

    Sections inside `if`/`endif` control blocks are skipped; duplicate-key tolerant,
    case-preserving.
    """
    sections: dict[str, dict[str, str]] = {}
    cur: str | None = None
    conditional_depth = 0
    for raw in path.read_text(encoding='utf-8', errors='replace').splitlines():
        s = raw.strip()
        if not s or s.startswith(';'):
            continue
        first = s.split(None, 1)[0].lower() if s else ''
        if first in ('if', 'ifdef', 'ifndef'):
            conditional_depth += 1
            continue
        if first == 'endif':
            conditional_depth = max(0, conditional_depth - 1)
            continue
        if first in ('elif', 'else'):
            continue
        if conditional_depth:
            continue
        m = re.fullmatch(r'\[(.+)\]', s)
        if m:
            cur = m.group(1)
            sections.setdefault(cur, {})
            continue
        if cur is not None and '=' in s:
            key, value = s.split('=', 1)
            sections[cur][key.strip()] = value.strip()
    return sections


def _parse_constants(fields: dict[str, str]) -> dict:
    constants = {}
    for raw_key, raw_value in fields.items():
        persist = False
        key = raw_key
        if key.lower().startswith('persist '):
            persist = True
            key = key.split(None, 1)[1].strip()
        if not key.startswith('$'):
            continue
        try:
            value: float | int = int(raw_value)
        except ValueError:
            try:
                value = float(raw_value)
            except ValueError:
                value = 0
        constants[key] = {'value': value, 'persist': persist}
    return constants


def _csv_ints(raw: str) -> list[int]:
    out = []
    for piece in raw.split(','):
        piece = piece.strip()
        if not piece:
            continue
        try:
            out.append(int(piece))
        except ValueError:
            pass
    return out


def _extract_actor(
    materials: dict,
    material_payloads: dict,
    replaces: dict,
    renders: dict | None = None,
    pkg_dir: Path | None = None,
) -> str:
    for payload in material_payloads.values():
        m = re.search(r'source=assets/beyond/arts/entity/actor/[^/]+/([^/]+)/', payload or '', re.I)
        if m:
            return m.group(1).lower()
    for mat in materials.values():
        m = re.search(r'assets/beyond/arts/entity/actor/[^/]+/([^/]+)/', mat.get('sourcePath') or '', re.I)
        if m:
            return m.group(1).lower()
    for rep in replaces.values():
        m = re.search(r'assets/beyond/arts/entity/actor/[^/]+/([^/]+)/', rep.get('targetPath') or '', re.I)
        if m:
            return m.group(1).lower()
        m2 = re.match(r'^S_actor_([a-z0-9]+)_', rep.get('targetAsset') or '', re.I)
        if m2:
            return m2.group(1).lower()
    for ren in (renders or {}).values():
        m = re.match(r'^S_actor_(?:lod_)?([a-z0-9]+)_', ren.get('asset') or '', re.I)
        if m:
            return m.group(1).lower()
    if pkg_dir is not None:
        m = re.match(r'^chr_\d+_([a-z0-9]+?)(?:ink|unmasked|past)?(?:_postmodel)?(?:\.eff)?$', pkg_dir.name, re.I)
        if m:
            return m.group(1).lower()
    return ''


def _parse_vec_csv(raw: str, expected: int) -> list[float] | None:
    parts = [p.strip() for p in raw.split(',')]
    if len(parts) < expected:
        return None
    try:
        return [float(parts[i]) for i in range(expected)]
    except ValueError:
        return None


def _extract_material_props(material_payloads: dict[str, str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for mat_key, payload in material_payloads.items():
        if not payload:
            continue
        props: dict = {}
        keywords: list[str] = []
        floats: dict[str, float] = {}
        colors: dict[str, list[float]] = {}
        tex_scales: dict[str, list[float]] = {}
        tex_offsets: dict[str, list[float]] = {}
        effmat_textures: dict[str, str] = {}

        # 1. Plain-text EFFMAT key=value baseline
        for raw_line in payload.splitlines():
            line = raw_line.strip()
            if not line or line.startswith((';', '#')) or '=' not in line:
                continue
            k, v = line.split('=', 1)
            k = k.strip()
            v = v.strip()
            if k == 'name':
                props['name'] = v
            elif k == 'source':
                props['source'] = v
            elif k == 'render_queue':
                try:
                    props['renderQueue'] = int(v)
                except ValueError:
                    pass
            elif k.startswith('float.'):
                try:
                    floats[k[6:]] = float(v)
                except ValueError:
                    pass
            elif k.startswith('value4.'):
                vec = _parse_vec_csv(v, 4)
                if vec is not None:
                    colors[k[7:]] = vec
            elif k.startswith('texture_scale.'):
                vec = _parse_vec_csv(v, 2)
                if vec is not None:
                    tex_scales[k[14:]] = vec
            elif k.startswith('texture_offset.'):
                vec = _parse_vec_csv(v, 2)
                if vec is not None:
                    tex_offsets[k[15:]] = vec
            elif k.startswith('texture.'):
                effmat_textures[k[8:]] = v

        # 2. Embedded Unity JSON dump (author-exported .eff packages)
        imp_m = re.search(r';EFF_MATERIAL_IMPORT=(\{.*?\})\s*?$', payload, re.S)
        if imp_m:
            try:
                doc = json.loads(imp_m.group(1))
                val = doc.get('value') or {}
                keywords = [kw for kw in (val.get('m_ValidKeywords') or []) if isinstance(kw, str)]
                saved = val.get('m_SavedProperties') or {}
                for row in saved.get('m_Floats') or []:
                    if isinstance(row, dict) and isinstance(row.get('first'), str):
                        try:
                            floats[row['first']] = float(row.get('second'))
                        except (TypeError, ValueError):
                            pass
                for row in saved.get('m_Colors') or []:
                    if isinstance(row, dict) and isinstance(row.get('first'), str) and isinstance(row.get('second'), dict):
                        c = row['second']
                        colors[row['first']] = [float(c.get('r', 1)), float(c.get('g', 1)), float(c.get('b', 1)), float(c.get('a', 1))]
            except Exception:
                pass

        if keywords:
            props['keywords'] = keywords
        if effmat_textures:
            props['effmatTextures'] = effmat_textures

        # The official exports include the shader's full property layout.
        # Body, face and hair in asset names can also denote cloth/fur geometry.
        if '_EnableOIT' in floats:
            props['shaderFamily'] = 'surface'
        elif '_SplitNormalMap' in tex_scales or '_LineMap' in effmat_textures:
            props['shaderFamily'] = 'hair'
        elif '_SDFLightmap' in tex_scales:
            props['shaderFamily'] = 'skin'
        elif '_MainTex' in effmat_textures and '_ProcedureAlpha' in floats and '_DisturbTex1' in effmat_textures:
            props['shaderFamily'] = 'mesh-effect'
            props['meshEffect'] = {
                'floats': floats,
                'colors': colors,
                'scales': tex_scales,
                'offsets': tex_offsets,
            }
        if '_UseCharacterFur' in floats:
            props['characterFur'] = floats['_UseCharacterFur'] > 0.5

        if '_AlphaClipThreshold' in floats:
            props['cutoff'] = floats['_AlphaClipThreshold']
        elif '_Cutoff' in floats:
            props['cutoff'] = floats['_Cutoff']

        if '_AlphaClip' in floats or '_EnableAlphaTest' in floats:
            # EFF cloth decals and cutout hair can set only _EnableAlphaTest.
            props['alphaClip'] = max(floats.get('_AlphaClip', 0), floats.get('_EnableAlphaTest', 0)) > 0.5
        if any('ALPHATEST' in kw.upper() for kw in keywords):
            props['alphaClip'] = True

        if '_BlendMode' in floats:
            props['blendMode'] = int(round(floats['_BlendMode']))
        if '_SrcBlend' in floats:
            props['srcBlend'] = int(round(floats['_SrcBlend']))
        if '_DstBlend' in floats:
            props['dstBlend'] = int(round(floats['_DstBlend']))
        if '_AlphaPremultiply' in floats:
            props['alphaPremultiply'] = floats['_AlphaPremultiply'] > 0.5
        if '_Cull' in floats:
            props['cull'] = int(round(floats['_Cull']))
        if '_ZWrite' in floats:
            props['depthWrite'] = floats['_ZWrite'] > 0.5
        if '_ZTest' in floats:
            props['zTest'] = int(round(floats['_ZTest']))
        if '_PreZStencilRefOption' in floats:
            props['preZStencilRef'] = int(round(floats['_PreZStencilRefOption']))
        if '_HairStencilRef' in floats:
            props['hairStencilRef'] = int(round(floats['_HairStencilRef']))
        if '_DrawUnderBrow' in floats:
            props['drawUnderBrow'] = floats['_DrawUnderBrow'] > 0.5
        if '_QueueOffset' in floats:
            props['queueOffset'] = int(round(floats['_QueueOffset']))
        if '_TransparentSortPriority' in floats:
            props['transparentSortPriority'] = int(round(floats['_TransparentSortPriority']))
        if '_ShadowOverIris' in floats:
            props['shadowOverIris'] = int(round(floats['_ShadowOverIris']))
        if '_DisableDrawUnderHair' in floats:
            props['disableDrawUnderHair'] = floats['_DisableDrawUnderHair'] > 0.5
        if '_EnablePreDepthPass' in floats:
            props['enablePreDepthPass'] = floats['_EnablePreDepthPass'] > 0.5

        if (
            (('_Surface' in floats and floats['_Surface'] > 0.5) or ('_SurfaceType' in floats and floats['_SurfaceType'] > 0.5))
            or floats.get('_BlendMode', 0.0) >= 3.5
            or (floats.get('_SrcBlend', 1.0) == 5.0 and floats.get('_DstBlend', 0.0) == 10.0)
            or any('ALPHABLEND' in kw.upper() or 'TRANSPARENT' in kw.upper() for kw in keywords)
        ):
            props['transparent'] = True

        mat_id_text = f"{mat_key} {props.get('name', '')} {props.get('source', '')}".lower()
        use_gray_alpha = floats.get('_UseGrayAsAlpha', 0.0) > 0.5
        if '_UseGrayAsAlpha' in floats:
            props['useGrayAsAlpha'] = use_gray_alpha
        if '_ShadowOverIris' in floats or use_gray_alpha or re.search(r'(?:eyeshadow|eyewhiteshadow|hairshadow|clothshadow)', mat_id_text):
            props['isShadowOverlay'] = True

        if '_BaseColor' in colors:
            props['baseColor'] = colors['_BaseColor']
        if '_AvatarCustomizeEnable' in floats:
            props['avatarCustomize'] = floats['_AvatarCustomizeEnable'] > 0.5
        for src_k, dst_k in (
            ('_CustomizeBaseColor', 'customizeBaseColor'),
            ('_CustomizeBaseTintColor', 'customizeBaseTintColor'),
            ('_CustomizeAddTintColor', 'customizeAddTintColor'),
            ('_HairBaseTintColor', 'hairBaseTintColor'),
            ('_HairAddTintColor', 'hairAddTintColor'),
        ):
            if src_k in colors:
                props[dst_k] = colors[src_k]

        # Gate emission strictly on _UseEmission when present (avoids glowing face with common_deco_white)
        if '_UseEmission' in floats:
            props['useEmission'] = floats['_UseEmission'] > 0.5
        elif any('EMISSION' in kw.upper() for kw in keywords):
            props['useEmission'] = True
        else:
            props['useEmission'] = False

        if '_EmissionColor' in colors:
            props['emissionColor'] = colors['_EmissionColor']
        if '_EmissionBrightness' in floats:
            props['emissionBrightness'] = floats['_EmissionBrightness']

        bool_map = (
            ('_UseDiffRampMap', 'useDiffRamp'),
            ('_UseSpecRampMap', 'useSpecRamp'),
            ('_UseShadowLutTex', 'useShadowLut'),
            ('_UseSDFLightmap', 'useSdf'),
            ('_UseLineMap', 'useLineMap'),
            ('_UseMatcap', 'useMatcap'),
            ('_SilkStockings', 'silkStockings'),
            ('_FurDyeEnable', 'furDyeEnable'),
            ('_FurDirMapEnable', 'furDirMapEnable'),
            ('_EnableOutline', 'enableOutline'),
            ('_EnableOutlineMask', 'enableOutlineMask'),
            ('_OutlineTransparent', 'outlineTransparent'),
            ('_EyeHighLight', 'eyeHighlight'),
        )
        for src_k, dst_k in bool_map:
            if src_k in floats:
                props[dst_k] = floats[src_k] > 0.5

        float_map = (
            ('_ShadowColorBrightness', 'shadowBrightness'),
            ('_ShadowColorSaturation', 'shadowSaturation'),
            ('_Specular', 'specular'),
            ('_SpecRampIridescentMode', 'specRampIridescence'),
            ('_MatcapNormalScale', 'eyeMatcapScale'),
            ('_SilkStockingsMinAffect', 'stockingMin'),
            ('_SilkStockingsMaxAffect', 'stockingMax'),
            ('_Metallic', 'metallic'),
            ('_BumpScale', 'bumpScale'),
            ('_Anisotropy', 'anisotropy'),
            ('_AnisotropyIntensity', 'anisotropyIntensity'),
            ('_AnisotropyValue', 'anisotropyValue'),
            ('_AnisotropyValue2', 'anisotropyValue2'),
            ('_AnisotropyRange2', 'anisotropyRange2'),
            ('_AnisotropyDirX', 'anisotropyDirectionX'),
            ('_AnisotropyEdgeFade', 'anisotropyEdgeFade'),
            ('_SpecBumpScale', 'specBumpScale'),
            ('_LineAmount', 'lineAmount'),
            ('_LineValue', 'lineValue'),
            ('_LineIntensity', 'lineIntensity'),
            ('_LineRange', 'lineRange'),
            ('_LineSaturation', 'lineSaturation'),
            ('_FurDyeIntensity', 'furDyeIntensity'),
            ('_OutlineWidth', 'outlineWidth'),
            ('_OutlineColorBrightness', 'outlineBrightness'),
            ('_OutlineColorSaturation', 'outlineSaturation'),
            ('_OutlineOffsetZ', 'outlineOffsetZ'),
        )
        for src_k, dst_k in float_map:
            if src_k in floats:
                props[dst_k] = floats[src_k]

        if '_LineMap' in tex_scales:
            props['lineMapScale'] = tex_scales['_LineMap']
        if '_LineMap' in tex_offsets:
            props['lineMapOffset'] = tex_offsets['_LineMap']
        if '_AnisotropyColor2' in colors:
            props['anisotropyColor2'] = colors['_AnisotropyColor2']

        if '_SDFRimColor' in colors:
            props['sdfRimColor'] = colors['_SDFRimColor']
        if '_SilkStockingsColor' in colors:
            props['stockingColor'] = colors['_SilkStockingsColor']
        if '_SilkStockingsDryColor' in colors:
            props['stockingDryColor'] = colors['_SilkStockingsDryColor']
        if '_MatcapColor' in colors:
            props['eyeMatcapColor'] = colors['_MatcapColor']
        if '_EyeHighLightColor' in colors:
            props['eyeHighlightColor'] = colors['_EyeHighLightColor']
        if '_EyeScatteringColor' in colors:
            props['eyeScatteringColor'] = colors['_EyeScatteringColor']

        if props:
            out[mat_key] = props
    return out


def _build_switch_groups(constants: dict, key_switches: list[dict], parts: dict, state_ini: dict | None) -> list[dict]:
    """Group switch variables from KeySwitch sections, Constants, and Part expressions."""
    by_var: dict[str, dict] = {}
    for var_raw, info in constants.items():
        var = var_raw.lstrip('$')
        default_val = info.get('value', 0)
        current_val = default_val
        if state_ini and var_raw in state_ini:
            try:
                current_val = int(state_ini[var_raw])
            except ValueError:
                pass
        by_var[var] = {
            'variable': f'${var}',
            'name': var,
            'label': var,
            'key': '',
            'type': 'cycle',
            'defaultValue': default_val,
            'currentValue': current_val,
            'values': [default_val],
            'valuePartCounts': {},
        }

    for ks in key_switches:
        var = (ks.get('variable') or '').lstrip('$')
        if not var:
            continue
        entry = by_var.setdefault(var, {
            'variable': f'${var}',
            'name': var,
            'label': var,
            'key': '',
            'type': ks.get('type') or 'cycle',
            'defaultValue': 0,
            'currentValue': 0,
            'values': [0, 1],
            'valuePartCounts': {},
        })
        if ks.get('label'):
            entry['label'] = ks['label']
        if ks.get('key'):
            entry['key'] = ks['key']
        vals = list(entry['values'])
        for v in ks.get('values') or []:
            if v not in vals:
                vals.append(v)
        entry['values'] = sorted(vals) if all(isinstance(v, (int, float)) for v in vals) else vals

    # Discover additional referenced values and affected part counts from [Part*] visible expressions
    for pinfo in parts.values():
        vis = pinfo.get('visible') or ''
        for vm in _VAR_EQ_RE.finditer(vis):
            var, val_s = vm.group(1), vm.group(2)
            try:
                val = int(val_s)
            except ValueError:
                continue
            entry = by_var.setdefault(var, {
                'variable': f'${var}',
                'name': var,
                'label': var,
                'key': '',
                'type': 'cycle',
                'defaultValue': 0,
                'currentValue': 0,
                'values': [0, 1],
                'valuePartCounts': {},
            })
            if val not in entry['values']:
                entry['values'].append(val)
                entry['values'] = sorted(entry['values'])
            counts = entry['valuePartCounts']
            counts[str(val)] = counts.get(str(val), 0) + 1

    groups = list(by_var.values())
    groups.sort(key=lambda g: _natural_key(g.get('label') or g.get('name') or ''))
    return groups


def _build_part_groups(parts: dict, replaces: dict) -> list[dict]:
    part_to_group: dict[str, tuple[str, str]] = {}
    for rep_key, rep in replaces.items():
        glabel = _friendly_component_label(rep.get('targetAsset') or '', rep_key)
        for p in rep.get('parts') or []:
            pname = re.sub(r'^Part', '', p.strip())
            part_to_group[pname] = (rep_key, glabel)

    grouped: dict[str, dict] = {}
    for pname in parts:
        gkey, glabel = part_to_group.get(pname, ('other', 'Other Parts'))
        grp = grouped.setdefault(gkey, {'key': gkey, 'label': glabel, 'parts': []})
        entry = {
            'name': pname,
            'displayName': _friendly_part_name(pname),
        }
        if 'defaultVisible' in parts[pname]:
            entry['defaultVisible'] = parts[pname]['defaultVisible']
        grp['parts'].append(entry)
    return list(grouped.values())


def resolve_package_ini(pkg_dir: Path) -> Path | None:
    """Locate the package INI at the package root.

    Library-archived packages keep their INI disabled as ``mod.ini.off`` until
    activation renames it back, so both names are accepted.
    """
    live = pkg_dir / 'mod.ini'
    if live.is_file():
        return live
    off = pkg_dir / 'mod.ini.off'
    if off.is_file():
        return off
    return None


def describe_package(pkg_dir: Path) -> dict:
    pkg_dir = Path(pkg_dir).resolve()
    ini_path = resolve_package_ini(pkg_dir)
    if ini_path is None:
        raise invalid_params(f'mod.ini not found in {pkg_dir}')
    sections = parse_package_ini(ini_path)

    mod = sections.get('Mod', {})
    textures = {}
    materials = {}
    meshes = {}
    skeletons = {}
    renders = {}
    parts = {}
    replaces = {}
    key_switches = []
    shape_controls = []

    for section, fields in sections.items():
        if section.startswith('Texture'):
            textures[section] = {
                'dds': fields.get('dds', ''),
                'path': fields.get('path', ''),
                'linear': fields.get('linear', 'true').lower() not in ('false', '0'),
                'filter': fields.get('filter', ''),
                'wrap': fields.get('wrap', ''),
                'aniso': fields.get('aniso', ''),
                'mipBias': fields.get('mip_bias', ''),
                'sourceAsset': fields.get('source.asset', ''),
            }
        elif section.startswith('Material'):
            bindings = {k[len('texture.'):]: v for k, v in fields.items() if k.startswith('texture.')}
            materials[section] = {
                'path': fields.get('path', ''),
                'sourcePath': fields.get('source.path', ''),
                'textureBindings': bindings,
            }
        elif section.startswith('Mesh'):
            meshes[section] = {'path': fields.get('path', '')}
        elif section.startswith('Skeleton'):
            skeletons[section] = {'path': fields.get('path', '')}
        elif section.startswith('Render'):
            mat_slots = []
            for idx in range(16):
                mk = fields.get(f'material.{idx}')
                if not mk:
                    break
                mat_slots.append(mk)
            renders[section] = {
                'asset': fields.get('asset', ''),
                'mesh': fields.get('mesh', ''),
                'material': fields.get('material.0', ''),
                'materials': mat_slots,
            }
        elif section.startswith('Part'):
            parts[section[len('Part'):]] = {
                'mesh': fields.get('mesh', ''),
                'visible': fields.get('visible', ''),
                'materialSlot': fields.get('material_slot', ''),
                'shapeBindings': {k[6:]: v for k, v in fields.items() if k.startswith('shape.')},
                'material': fields.get('material', ''),
            }
        elif section.startswith('Replace'):
            replaces[section[len('Replace'):]] = {
                'targetAsset': fields.get('target.asset', ''),
                'targetPath': fields.get('target.path', ''),
                'parts': [p.strip() for p in fields.get('parts', '').split(',') if p.strip()],
                'handling': fields.get('handling', ''),
            }
        elif section.startswith('KeySwitch'):
            variable = ''
            values: list[int] = []
            for key, value in fields.items():
                if key.startswith('$'):
                    variable = key
                    values = _csv_ints(value)
            key_switches.append({
                'section': section,
                'key': fields.get('key', ''),
                'type': fields.get('type', 'cycle'),
                'variable': variable,
                'values': values,
                'label': fields.get('label', ''),
            })
        elif section.startswith('ShapeControl') or re.fullmatch(r'Control\d+', section):
            shape_controls.append({
                'section': section,
                'variable': fields.get('variable') or next((k for k in fields if k.startswith('$')), ''),
                'label': fields.get('label', ''),
                'min': fields.get('min', '0'),
                'max': fields.get('max', '1'),
            })

    key_switches.sort(key=lambda ks: _natural_key(ks.get('label') or ks.get('section') or ''))

    mesh_meta = {}
    for mesh_key, mesh_info in meshes.items():
        rel = mesh_info.get('path') or ''
        if not rel:
            continue
        mesh_path = (pkg_dir / rel).resolve()
        try:
            mesh_path.relative_to(pkg_dir)
        except ValueError:
            continue
        if not mesh_path.is_file():
            mesh_meta[mesh_key] = {'error': 'missing', 'path': rel}
            continue
        try:
            meta = read_mesh_resource_meta(mesh_path)
            mesh_meta[mesh_key] = {
                'path': rel,
                'part': meta.part,
                'vertexCount': meta.vertex_count,
                'indexCount': meta.index_count,
                'shapeNames': meta.shape_names,
                'boneCount': len(meta.bone_paths),
                'authorOffset': meta.author_offset,
                'authorLength': meta.author_bytes,
                'authorHash': meta.author_hash,
                'material': meta.material,
            }
        except EffresError as exc:
            mesh_meta[mesh_key] = {'error': str(exc)[:120], 'path': rel}

    material_payloads = {}
    for mat_key, mat_info in materials.items():
        rel = mat_info.get('path') or ''
        if not rel:
            continue
        mat_path = (pkg_dir / rel).resolve()
        try:
            mat_path.relative_to(pkg_dir)
        except ValueError:
            continue
        if not mat_path.is_file():
            continue
        try:
            material_payloads[mat_key] = read_material_resource(mat_path).effmat_text
        except EffresError:
            pass

    state_ini = None
    state_path = pkg_dir / 'state.ini'
    if state_path.is_file():
        try:
            state_ini = {
                key.strip(): value.strip()
                for key, value in (
                    line.split('=', 1)
                    for line in state_path.read_text(encoding='utf-8', errors='replace').splitlines()
                    if '=' in line and not line.strip().startswith((';', '['))
                )
            }
        except Exception:
            state_ini = None

    constants = _parse_constants(sections.get('Constants', {}))
    for rep in replaces.values():
        lower_asset = (rep.get('targetAsset') or '').lower()
        if not lower_asset:
            continue
        if (
            'vfx' in lower_asset
            or 'toppotential' in lower_asset
            or '_skill_' in lower_asset
            or lower_asset.startswith('s_wpn_')
        ):
            for raw_part in rep.get('parts') or []:
                pname = re.sub(r'^Part', '', raw_part.strip())
                if pname in parts:
                    parts[pname]['defaultVisible'] = False
    actor = _extract_actor(materials, material_payloads, replaces, renders=renders, pkg_dir=pkg_dir)
    material_props = _extract_material_props(material_payloads)
    switch_groups = _build_switch_groups(constants, key_switches, parts, state_ini)
    part_groups = _build_part_groups(parts, replaces)

    # Synthesize LOD0 parts from official [Render*] sections when no [Part*] exists
    if not parts and renders:
        synth_groups: dict[str, dict] = {}
        has_actor_meshes = any(r['asset'].lower().startswith('s_actor_') for r in renders.values())
        for rkey, rinfo in renders.items():
            asset = rinfo.get('asset') or rkey
            # Layered fur uses names such as fur_01_lod0_20 and fur_01_lod1_8.
            # The number after the LOD is part of the mesh name.
            if re.search(r'_lod[1-9]\d*(?:_|$)', asset, re.I):
                continue
            pname = re.sub(r'^S_actor_(?:lod_)?[a-z0-9]+_', '', asset, flags=re.I)
            pname = re.sub(r'_lod0$', '', pname, flags=re.I) or asset
            lower_asset = asset.lower()
            effect = 'vfx' in lower_asset or 'toppotential' in lower_asset or '_skill_' in lower_asset
            # Character prefabs may carry weapons which the motion controller
            # shows only during a cue. A standalone prop can consist entirely of S_wpn meshes.
            weapon = has_actor_meshes and lower_asset.startswith('s_wpn_')
            default_visible = not (effect or weapon)
            parts[pname] = {
                'sourceAsset': asset,
                'mesh': rinfo.get('mesh') or '',
                'visible': '',
                'materialSlot': '0',
                'material': rinfo.get('material') or '',
                'materials': rinfo.get('materials') or [],
                'defaultVisible': default_visible,
            }
            if 'face' in lower_asset or 'iris' in lower_asset or 'brow' in lower_asset or 'eye' in lower_asset:
                gkey, glabel = ('face', 'Face & Eyes')
            elif 'hair' in lower_asset:
                gkey, glabel = ('hair', 'Hair')
            elif 'body' in lower_asset:
                gkey, glabel = ('body', 'Body')
            elif effect:
                gkey, glabel = ('vfx', 'Effects')
            else:
                gkey, glabel = ('cloth', 'Outfit')
            grp = synth_groups.setdefault(gkey, {'key': gkey, 'label': glabel, 'parts': []})
            grp['parts'].append({
                'name': pname,
                'displayName': pname.replace('_', ' ').title(),
                'defaultVisible': default_visible,
            })
        part_groups = list(synth_groups.values())

    return {
        'id': mod.get('id', pkg_dir.name),
        'format': mod.get('format', ''),
        'actor': actor,
        'keySwitchEnabled': mod.get('key_switch_enabled', '1').lower() not in ('0', 'false'),
        'constants': constants,
        'textures': textures,
        'materials': materials,
        'materialPayloads': material_payloads,
        'materialProps': material_props,
        'meshes': meshes,
        'skeletons': skeletons,
        'meshMeta': mesh_meta,
        'parts': parts,
        'partGroups': part_groups,
        'replaces': replaces,
        'keySwitches': key_switches,
        'switchGroups': switch_groups,
        'shapeControls': shape_controls,
        'stateIni': state_ini,
    }


def register(registry: dict) -> None:

    def viewer_describe(ctx: ServerContext, params):
        if not isinstance(params, dict):
            raise invalid_params('viewer.describe expects an object')
        raw_path = str(params.get('path') or '').strip()
        explicit_eco = str(params.get('ecosystem') or '').strip().lower()

        # Auto-dispatch BEM (.bem / BEM-ZIP) and EFMI source directories before EFF path
        if raw_path:
            candidate = Path(raw_path).resolve()
            from studio.ecosystems.bem.reader import classify_bem_file
            if explicit_eco == 'bem' or (candidate.is_file() and classify_bem_file(candidate) in ('bem', 'bem_zip')):
                from studio.ecosystems.bem.viewer import describe_bem_for_viewer
                if not candidate.is_file():
                    raise invalid_params(f'BEM package file not found: {candidate}')
                return describe_bem_for_viewer(ctx, candidate)
            if explicit_eco == 'efmi' or (candidate.is_dir() and resolve_package_ini(candidate) is None):
                from studio.core.mod_library.efmi_scan import _looks_like_efmi_character_mod
                if candidate.is_dir() and _looks_like_efmi_character_mod(candidate) is not None:
                    from studio.ecosystems.efmi.viewer import describe_efmi_for_viewer
                    return describe_efmi_for_viewer(ctx, candidate)

        def _emit_progress(stage: str, detail: str = '') -> None:
            try:
                ctx.notify('viewer.progress', {'stage': stage, 'detail': detail})
            except Exception:
                pass

        if params.get('npcAssembly'):
            npc_id = str(params['npcAssembly'])
            _emit_progress('unpack', npc_id)
            from studio.core.viewer_npcs import export_package
            pkg_dir = export_package(ctx.data_root, npc_id, ctx.settings().get('game_dir'))
        elif params.get('prefab'):
            from studio.core.viewer_index import export_package
            pkg_dir = export_package(
                ctx.data_root,
                str(params['prefab']),
                ctx.settings().get('game_dir'),
                on_stage=_emit_progress,
            )
        elif raw_path:
            pkg_dir = Path(raw_path)
        else:
            folder = str(params.get('folder') or '')
            in_mods = bool(params.get('inMods', True))
            if not folder or '/' in folder or '\\' in folder:
                raise invalid_params('viewer.describe requires "path" or a simple "folder"')
            from studio.server.methods.library import _plugin_dir
            plugin = _plugin_dir(ctx, params)
            pkg_dir = plugin / ('mods' if in_mods else 'mod_library') / folder
        pkg_dir = pkg_dir.resolve()
        if not pkg_dir.is_dir():
            raise invalid_params(f'package directory not found: {pkg_dir}')
        _emit_progress('describe', pkg_dir.name)
        model = describe_package(pkg_dir)
        model.setdefault('ecosystem', 'official' if (params.get('prefab') or params.get('npcAssembly') or pkg_dir.name.endswith('.eff')) else 'eff')
        model.setdefault('capabilities', {'animation': True, 'expressions': True, 'saveState': model['ecosystem'] == 'eff'})
        actor = str(model.get('actor') or '').strip()
        if actor:
            wf_key = resolve_character_key(actor)
            if wf_key:
                roster = {entry['internal'].casefold(): entry for entry in list_characters()}
                char_entry = roster.get(wf_key.casefold())
                if char_entry:
                    model['charId'] = char_entry['id']
                    model['charDisplay'] = char_entry['display_name']
        root_id = ctx.register_dynamic_root('viewer-pkg', pkg_dir)
        cache_dir = (ctx.data_root / 'work' / 'viewer-tex-v2').resolve()
        cache_dir.mkdir(parents=True, exist_ok=True)
        tex_cache_root_id = ctx.register_dynamic_root('viewer-texcache-v2', cache_dir)
        model['rootId'] = root_id
        model['packageDir'] = str(pkg_dir)
        model['texCacheDir'] = str(cache_dir)
        model['texCacheRootId'] = tex_cache_root_id
        model['toonTextures'] = _resolve_toon_textures(ctx, model)

        # Ability-entity companions (for example Ardelia's sheep) are separate
        # prefabs in the game data, not meshes inside the character postmodel.
        # When they have been exported with AnimeStudio into the local official
        # source cache, expose them as secondary package descriptions so the
        # viewer can reconstruct them through the same EFFMESH/EFFMAT path.
        companions = []
        actor = str(model.get('actor') or '').strip().lower()
        from studio.core.official_sources import find_official_character_source, find_official_companions
        resource_root = getattr(ctx, 'resource_root', None)
        if model['replaces'] and actor and re.fullmatch(r'[a-z0-9_]+', actor):
            base_key = resolve_character_key(actor)
            base_dir = find_official_character_source(
                ctx.data_root,
                internal=base_key or '',
                actor=actor,
                resource_root=resource_root,
            )
            if base_dir and base_dir != pkg_dir and (base_dir / 'mod.ini').is_file():
                model['officialBasePath'] = str(base_dir)
                base = describe_package(base_dir)
                by_asset = {part['sourceAsset'].casefold(): part for part in base['parts'].values()
                            if part.get('sourceAsset')}
                inherited_materials = {}
                for key, replacement in model['replaces'].items():
                    original = by_asset.get((replacement['targetAsset'] or key).casefold(), {})
                    slots = original.get('materials', [])
                    for entry in replacement['parts']:
                        name = entry.removeprefix('Part')
                        part = model['parts'].get(name)
                        if not part or part['material']:
                            continue
                        slot = str(part.get('materialSlot') or '0')
                        if slot.isdecimal() and int(slot) < len(slots) and slots[int(slot)]:
                            inherited_materials[name] = slots[int(slot)]
                if inherited_materials:
                    model['inheritedMaterials'] = inherited_materials
                replaced = {str(item['targetAsset'] or key).casefold()
                            for key, item in model['replaces'].items()}
                base['parts'] = {name: part for name, part in base['parts'].items()
                                 if part.get('sourceAsset') and part['sourceAsset'].casefold() not in replaced
                                 and part.get('defaultVisible')}
                if base['parts'] or inherited_materials:
                    base.update(rootId=ctx.register_dynamic_root('viewer-base', base_dir),
                                packageDir=str(base_dir), texCacheDir=str(cache_dir),
                                texCacheRootId=tex_cache_root_id)
                    base['toonTextures'] = _resolve_toon_textures(ctx, base)
                    model['baseParts'] = base
        if actor:
            seen = set()
            for comp_dir in find_official_companions(ctx.data_root, actor, resource_root=resource_root):
                if comp_dir in seen or comp_dir == pkg_dir:
                    continue
                seen.add(comp_dir)
                comp_model = describe_package(comp_dir)
                comp_root_id = ctx.register_dynamic_root('viewer-companion', comp_dir)
                comp_model['rootId'] = comp_root_id
                comp_model['packageDir'] = str(comp_dir)
                comp_model['texCacheDir'] = str(cache_dir)
                comp_model['texCacheRootId'] = tex_cache_root_id
                comp_model['toonTextures'] = _resolve_toon_textures(ctx, comp_model)
                companions.append(comp_model)
        if companions:
            model['companions'] = companions
        if not model.get('officialBasePath') and actor and re.fullmatch(r'[a-z0-9_]+', actor):
            base_key = resolve_character_key(actor)
            base_dir = find_official_character_source(
                ctx.data_root,
                internal=base_key or '',
                actor=actor,
                resource_root=resource_root,
            )
            if base_dir and base_dir != pkg_dir and (base_dir / 'mod.ini').is_file():
                model['officialBasePath'] = str(base_dir)
        return model

    def viewer_texture(ctx: ServerContext, params):
        """Transcode one package DDS to a vertically-flipped cached PNG and return its fs ref."""
        if not isinstance(params, dict):
            raise invalid_params('viewer.texture expects an object')
        pkg_dir_raw = str(params.get('packageDir') or '').strip()
        rel = str(params.get('dds') or '').strip()
        if not pkg_dir_raw or not rel:
            raise invalid_params('viewer.texture requires "packageDir" and "dds"')
        max_size = int(params.get('maxSize', 2048) or 0)
        flip_y = bool(params.get('flipY', True))
        pkg_dir = Path(pkg_dir_raw).resolve()
        src = (pkg_dir / rel).resolve()
        try:
            src.relative_to(pkg_dir)
        except ValueError:
            raise invalid_params('dds path escapes the package')
        if not src.is_file():
            raise invalid_params(f'dds not found: {rel}')

        stat = src.stat()
        key = hashlib.md5(
            f'v2|{src}|{stat.st_size}|{int(stat.st_mtime)}|{max_size}|{int(flip_y)}'.encode('utf-8'),
            usedforsecurity=False,
        ).hexdigest()[:20]
        cache_dir = (ctx.data_root / 'work' / 'viewer-tex-v2').resolve()
        cache_dir.mkdir(parents=True, exist_ok=True)
        out = cache_dir / f'{key}.png'
        if not out.is_file():
            import os
            import tempfile
            from studio.core.texture_optimizer import find_texconv
            texconv = find_texconv(ctx.data_root)
            if not texconv:
                raise invalid_params('texconv.exe not found; install shared tools from the deps page')
            with tempfile.TemporaryDirectory(dir=cache_dir) as tmp_dir:
                args = []
                if flip_y:
                    args.append('-vflip')
                args += ['-o', tmp_dir, '-ft', 'png', '-y', str(src)]
                # texconv.exe is a Windows PE: on Linux it runs through Wine.
                cp = pc.run_tool(texconv, args, timeout=120, capture=True)
                produced = Path(tmp_dir) / (src.stem + '.png')
                if cp.returncode != 0 or not produced.is_file():
                    raise invalid_params(f'texconv failed for {rel}: {(cp.stdout or "").strip()[-160:]}')
                tmp_out = cache_dir / f'{key}.{os.getpid()}.tmp.png'
                resized_ok = False
                if max_size > 0:
                    try:
                        from PIL import Image
                        with Image.open(produced) as im:
                            if max(im.size) > max_size:
                                scale = max_size / max(im.size)
                                nw = max(1, int(round(im.size[0] * scale)))
                                nh = max(1, int(round(im.size[1] * scale)))
                                im.resize((nw, nh), Image.Resampling.BILINEAR).save(tmp_out)
                                resized_ok = True
                    except ImportError:
                        pass
                if not resized_ok:
                    import shutil
                    shutil.copyfile(produced, tmp_out)
                tmp_out.replace(out)
                try:
                    from studio.core.cache_manager import trim_viewer_tex_cache
                    trim_viewer_tex_cache(cache_dir)
                except Exception:
                    pass
        root_id = ctx.register_dynamic_root('viewer-texcache-v2', cache_dir)
        return {'rootId': root_id, 'relativePath': out.name, 'cached': True}

    def viewer_clips(ctx: ServerContext, params):
        """List animation clips for a character (offline local game assets first, Warfarin fallback)."""
        if not isinstance(params, dict):
            raise invalid_params('viewer.clips expects an object')
        character = str(params.get('character') or '').strip()
        game_dir = ctx.settings().get('game_dir')
        result = None
        try:
            from studio.core.local_animations import list_local_character_clips
            local_res = list_local_character_clips(ctx.data_root, game_dir, character)
            if local_res is not None and local_res.get('matched'):
                result = local_res
        except Exception as exc:
            ctx.log_warning('viewer.clips', f'local animation load failed for {character!r}, falling back to Warfarin: {exc}')
            result = None
        if result is None:
            result = list_character_clips(ctx.data_root, ctx.resource_root, character)
        clips_dir = result.pop('clipsDir', None)
        root_key = 'local-clips' if result.get('offline') else 'warfarin-clips'
        root_id = ctx.register_dynamic_root(root_key, clips_dir) if clips_dir and clips_dir.is_dir() else None
        for c in result.get('clips') or []:
            c['rootId'] = root_id
        result['rootId'] = root_id
        return result

    def viewer_fetch_clip(ctx: ServerContext, params):
        """Decode local clip GLB on demand (or download Warfarin clip fallback) and return its studiofs ref."""
        if not isinstance(params, dict):
            raise invalid_params('viewer.fetchClip expects an object')
        character = str(params.get('character') or '').strip()
        clip_file = str(params.get('file') or '').strip()
        if not character or not clip_file:
            raise invalid_params('viewer.fetchClip requires "character" and "file"')
        game_dir = ctx.settings().get('game_dir')
        try:
            from studio.core.local_animations import ensure_local_character_clip
            local_hit = ensure_local_character_clip(ctx.data_root, game_dir, character, clip_file)
            if local_hit is not None:
                dest, chr_key = local_hit
                root_id = ctx.register_dynamic_root('local-clips', dest.parent)
                return {'rootId': root_id, 'relativePath': dest.name, 'file': dest.name, 'character': chr_key, 'offline': True}
        except Exception as exc:
            ctx.log_warning('viewer.fetchClip', f'local clip decode failed for {character!r}/{clip_file!r}, falling back to Warfarin: {exc}')
        chr_key = resolve_character_key(character) or character
        try:
            dest = ensure_clip_downloaded(ctx.data_root, ctx.resource_root, chr_key, clip_file)
        except Exception as exc:
            raise invalid_params(f'failed to fetch clip {clip_file}: {str(exc)[:140]}')
        root_id = ctx.register_dynamic_root('warfarin-clips', dest.parent)
        return {'rootId': root_id, 'relativePath': dest.name, 'file': dest.name, 'character': chr_key}

    def viewer_motion_asset(ctx: ServerContext, params):
        from studio.core.warfarin_clips import motion_asset, motion_textures
        try:
            path = motion_asset(ctx.data_root, params['kind'], params['file'])
        except (ValueError, KeyError, TypeError) as exc:
            raise invalid_params(str(exc))
        refs = {}
        if params['kind'] in ('props', 'effects', 'models'):
            for uri, tex in motion_textures(ctx.data_root, path).items():
                refs[uri] = {'rootId': ctx.register_dynamic_root('warfarin-motion', tex.parent), 'relativePath': tex.name}
        return {'rootId': ctx.register_dynamic_root('warfarin-motion', path.parent), 'relativePath': path.name, 'dependencies': refs}

    def viewer_potential(ctx: ServerContext, params):
        from studio.core.viewer_potential import potential_emitters
        emitters, directory = potential_emitters(ctx.data_root,str(params.get('character') or ''))
        root = ctx.register_dynamic_root('warfarin-potential', directory) if directory else None
        return {'rootId': root, 'emitters': emitters}

    def viewer_stage(ctx: ServerContext, params):
        from studio.core.warfarin_clips import studio_stage_asset
        path = studio_stage_asset(ctx.data_root)
        if path is None:
            return None
        return {'rootId': ctx.register_dynamic_root('warfarin-stage', path.parent), 'relativePath': path.name}

    def viewer_deco_clip(ctx: ServerContext, params):
        """Resolve/cache the companion animation paired with one character clip."""
        if not isinstance(params, dict):
            raise invalid_params('viewer.decoClip expects an object')
        character = str(params.get('character') or '').strip()
        clip_file = str(params.get('file') or '').strip()
        if not character or not clip_file:
            raise invalid_params('viewer.decoClip requires "character" and "file"')
        result = get_character_deco_clip(ctx.data_root, ctx.resource_root, character, clip_file)
        clip = result.get('clip')
        if isinstance(clip, dict) and clip.get('file'):
            chr_key = str(result.get('matched') or resolve_character_key(character) or character)
            try:
                dest = ensure_clip_downloaded(ctx.data_root, ctx.resource_root, chr_key, str(clip['file']))
                root_id = ctx.register_dynamic_root('warfarin-clips', dest.parent)
                clip['rootId'] = root_id
                clip['relativePath'] = dest.name
                clip['downloaded'] = True
            except Exception as exc:
                clip['error'] = str(exc)[:140]
                clip['downloaded'] = False
        return result

    def viewer_save_state(ctx: ServerContext, params):
        """Persist viewer variable state to the package's state.ini."""
        if not isinstance(params, dict):
            raise invalid_params('viewer.saveState expects an object')
        pkg_raw = str(params.get('packageDir') or '').strip()
        variables = params.get('variables')
        if not pkg_raw or not isinstance(variables, dict):
            raise invalid_params('viewer.saveState requires "packageDir" and "variables"')
        pkg_dir = Path(pkg_raw).resolve()
        if resolve_package_ini(pkg_dir) is None:
            raise invalid_params(f'mod.ini not found in {pkg_dir}')
        state_path = pkg_dir / 'state.ini'
        lines = []
        for k, v in sorted(variables.items(), key=lambda kv: _natural_key(kv[0])):
            name = k if str(k).startswith('$') else f'${k}'
            lines.append(f'{name}={v}')
        state_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        return {'ok': True, 'path': str(state_path), 'count': len(lines)}

    def viewer_save_preview(ctx: ServerContext, params):
        """Save a 4:3 JPEG cover image (preview.jpg) into a mod folder from a viewer canvas data URL."""
        if not isinstance(params, dict):
            raise invalid_params('viewer.savePreview expects an object')
        pkg_raw = str(params.get('packageDir') or '').strip()
        data_url = str(params.get('dataUrl') or '').strip()
        if not pkg_raw or not data_url:
            raise invalid_params('viewer.savePreview requires "packageDir" and "dataUrl"')
        target_path = Path(pkg_raw).resolve()
        pkg_dir = target_path.parent if target_path.is_file() else target_path
        if not pkg_dir.is_dir():
            raise invalid_params(f'mod directory not found: {pkg_dir}')
        # Never overwrite official unpacked character sources
        for protected in (ctx.data_root / 'inputs' / 'eff-character-sources', ctx.data_root / 'work' / 'viewer-official'):
            try:
                pkg_dir.relative_to(protected.resolve())
                raise invalid_params('cannot write preview.jpg into an official unpacked source directory')
            except ValueError:
                pass
        if ',' in data_url and data_url.startswith('data:'):
            b64_part = data_url.split(',', 1)[1]
        else:
            b64_part = data_url
        import base64
        import io as _io
        try:
            raw_bytes = base64.b64decode(b64_part)
        except Exception as exc:
            raise invalid_params(f'invalid image dataUrl: {exc}') from exc

        dest = pkg_dir / 'preview.jpg'
        for old in pkg_dir.glob('preview.*'):
            if old.name.lower() != 'preview.jpg':
                try:
                    old.unlink()
                except OSError:
                    pass
        try:
            from PIL import Image
            with Image.open(_io.BytesIO(raw_bytes)) as opened:
                img = opened.convert('RGB')
                w, h = img.size
                # Center-crop to 4:3 aspect ratio matching mod library cards (bias slightly upward to preserve head)
                target_ratio = 4.0 / 3.0
                if w / max(1, h) > target_ratio:
                    new_w = int(round(h * target_ratio))
                    left = max(0, (w - new_w) // 2)
                    img = img.crop((left, 0, left + new_w, h))
                else:
                    new_h = int(round(w / target_ratio))
                    top = max(0, int((h - new_h) * 0.25))
                    img = img.crop((0, top, w, min(h, top + new_h)))
                img.thumbnail((768, 576), Image.Resampling.LANCZOS)
                img.save(dest, format='JPEG', quality=90, optimize=True)
        except ImportError:
            dest.write_bytes(raw_bytes)
        except Exception as exc:
            raise invalid_params(f'failed to process preview image: {exc}') from exc

        # Clear stale cached thumbnails for this preview path
        thumb_dir = ctx.data_root / 'cache' / 'thumbnails'
        if thumb_dir.is_dir():
            digest = hashlib.md5(str(dest).encode('utf-8'), usedforsecurity=False).hexdigest()[:16]
            for old_t in thumb_dir.glob(f'{digest}_*'):
                try:
                    old_t.unlink()
                except OSError:
                    pass
        ctx.notify('mods.changed', {})
        return {'ok': True, 'path': str(dest), 'sizeKb': max(1, dest.stat().st_size // 1024)}

    def viewer_list_packages(ctx: ServerContext, params):
        """Enumerate EFF packages from the mod library and local exports."""
        packages: list[dict] = []
        seen_paths: set[str] = set()
        seen_names: set[str] = set()

        try:
            from studio.server.methods.library import _scan
            scan = _scan(ctx, None)
            for entry in scan.get('entries') or []:
                raw_path = str(entry.get('path') or '')
                resolved = str(Path(raw_path).resolve()) if raw_path else ''
                if resolved:
                    seen_paths.add(resolved.lower())
                folder_key = _norm_pkg_name(str(entry.get('folder_name') or ''))
                if folder_key:
                    seen_names.add(folder_key)
                active = bool(entry.get('active'))
                packages.append({
                    'name': entry.get('folder_name', ''),
                    'path': resolved or raw_path,
                    'source': 'mods' if active else 'library',
                    'ecosystem': 'eff',
                    'charDisplay': entry.get('char_display', ''),
                    'active': active,
                    'folderName': entry.get('folder_name', ''),
                    'inMods': bool(entry.get('in_mods')),
                    'sizeMb': float(entry.get('size_mb') or 0.0),
                    'switchCount': int(entry.get('switch_count') or 0),
                    'preview': entry.get('preview'),
                })
        except Exception:
            pass

        export_roots: list[Path] = [ctx.data_root / 'outputs' / 'exports']
        resource_root = getattr(ctx, 'resource_root', None)
        if resource_root and Path(resource_root) != ctx.data_root:
            export_roots.append(Path(resource_root) / 'outputs' / 'exports')

        from studio.core.mod_library.scanner import _build_char_token_map, _match_char_from_ini
        tokens = _build_char_token_map(Path(resource_root or ctx.data_root))
        for base in export_roots:
            if not base.is_dir():
                continue
            exp_root_id = ctx.register_dynamic_root('viewer-exports', base)
            for d in sorted(base.iterdir(), key=lambda p: p.name.lower()):
                if not d.is_dir() or not (d / 'mod.ini').is_file():
                    continue
                resolved = str(d.resolve())
                if resolved.lower() in seen_paths:
                    continue
                # A conversion export duplicates the library/mods entry once the
                # same package has been imported; keep the managed copy only.
                export_key = _norm_pkg_name(d.name)
                if export_key and export_key in seen_names:
                    continue
                seen_paths.add(resolved.lower())
                if export_key:
                    seen_names.add(export_key)
                preview = None
                for pname in ('preview.jpg', 'preview.png', 'preview.webp'):
                    if (d / pname).is_file():
                        preview = {'rootId': exp_root_id, 'relativePath': f'{d.name}/{pname}'}
                        break
                total_bytes = sum(f.stat().st_size for f in d.rglob('*') if f.is_file())
                packages.append({
                    'name': d.name,
                    'path': resolved,
                    'source': 'exports',
                    'ecosystem': 'eff',
                    'charDisplay': _match_char_from_ini(d / 'mod.ini', tokens)[1],
                    'active': False,
                    'sizeMb': round(total_bytes / (1024 * 1024), 2),
                    'switchCount': 0,
                    'preview': preview,
                })

        # Enumerate BEM packages from Better Endfield library and outputs/bem-exports
        try:
            from studio.ecosystems.bem.library import scan_bem_library
            bem_scan = scan_bem_library(ctx, force=False)
            for entry in bem_scan.get('entries') or []:
                bpath = str(entry.get('path') or '')
                if not bpath or bpath.lower() in seen_paths:
                    continue
                seen_paths.add(bpath.lower())
                packages.append({
                    'name': entry.get('name', ''),
                    'path': bpath,
                    'source': 'bem',
                    'ecosystem': 'bem',
                    'charDisplay': entry.get('char_display', ''),
                    'active': bool(entry.get('enabled')),
                    'sizeMb': float(entry.get('size_mb') or 0.0),
                    'switchCount': int(entry.get('switch_count') or 0),
                    'preview': entry.get('preview'),
                })
        except Exception:
            pass
        bem_export_dir = ctx.data_root / 'outputs' / 'bem-exports'
        if bem_export_dir.is_dir():
            from studio.ecosystems.bem.reader import BemFormatError, read_bem_summary
            for bf in sorted(bem_export_dir.glob('*.bem'), key=lambda p: p.name.lower()):
                resolved = str(bf.resolve())
                if resolved.lower() in seen_paths:
                    continue
                seen_paths.add(resolved.lower())
                try:
                    summ = read_bem_summary(bf)
                    packages.append({
                        'name': summ['name'],
                        'path': resolved,
                        'source': 'bem',
                        'ecosystem': 'bem',
                        'charDisplay': summ.get('character_id', ''),
                        'active': False,
                        'sizeMb': float(summ.get('size_mb') or 0.0),
                        'switchCount': len(summ.get('option_groups') or []),
                        'preview': None,
                    })
                except BemFormatError:
                    continue

        # Enumerate EFMI mods from XXMI Mods and local inputs/efmi-mods
        try:
            from studio.ecosystems.efmi.library import scan_efmi_library
            efmi_scan = scan_efmi_library(ctx, force=False)
            for entry in efmi_scan.get('entries') or []:
                epath = str(entry.get('path') or '')
                if not epath or epath.lower() in seen_paths:
                    continue
                seen_paths.add(epath.lower())
                packages.append({
                    'name': entry.get('name', ''),
                    'path': epath,
                    'source': 'efmi',
                    'ecosystem': 'efmi',
                    'charDisplay': entry.get('char_display', ''),
                    'active': bool(entry.get('enabled')),
                    'sizeMb': float(entry.get('size_mb') or 0.0),
                    'switchCount': int(entry.get('switch_count') or 0),
                    'preview': entry.get('preview'),
                })
        except Exception:
            pass

        order = {'mods': 0, 'bem': 1, 'efmi': 2, 'exports': 3, 'library': 4, 'official': 5}

        from studio.core.official_sources import iter_official_source_dirs
        from studio.core.viewer_index import (
            FACILITY_ORDER,
            MAJOR_POSTMODELS,
            PROP_ORDER,
            is_catalog_weapon,
            is_playable_operator,
            operator_sort_order,
            package_path,
            prefab_catalog,
            weapon_sort_order,
        )

        roster = {entry['internal'].casefold(): entry for entry in list_characters()}
        seen_official_stems: set[str] = set()
        for d in iter_official_source_dirs(ctx.data_root, resource_root=resource_root):
            if not d.name.startswith('chr_') and d.stem not in PROP_ORDER:
                continue
            resolved = str(d.resolve())
            stem_key = d.stem.casefold()
            if resolved.lower() in seen_paths or stem_key in seen_official_stems:
                continue
            seen_paths.add(resolved.lower())
            seen_official_stems.add(stem_key)
            m_actor = re.match(r'^chr_\d+_([a-z0-9]+?)_', d.name, re.I)
            char_disp = m_actor.group(1) if m_actor else d.name
            character = roster.get(d.stem.removesuffix('_postmodel').casefold())
            portrait = None
            if character:
                char_disp = character['display_name']
                icon_name = f"{character['id']}.png"
                if resource_root and (Path(resource_root) / 'assets' / 'character_icons' / icon_name).is_file():
                    portrait = ctx.roots.ref('resource', 'assets', 'character_icons', icon_name)
            packages.append({
                'name': d.name,
                'path': resolved,
                'source': 'official',
                'charDisplay': char_disp,
                'category': 'operator' if d.name.startswith('chr_') else 'prop',
                'active': False,
                'sizeMb': 0,
                'switchCount': 0,
                'preview': portrait,
            })

        locale_index = 2 if str((params or {}).get('language', '')).startswith('en') else 1
        local_major = set()
        operator_copies = []
        for item in packages:
            stem = Path(item['name']).stem
            if item['source'] == 'official' and stem in MAJOR_POSTMODELS:
                if is_playable_operator(stem):
                    operator_copies.append(item.copy())
                local_major.add(stem)
                order_index, *_ = MAJOR_POSTMODELS[stem]
                item.update(category='npc', catalogOrder=order_index, charDisplay=MAJOR_POSTMODELS[stem][locale_index])
        packages.extend(operator_copies)
        preview_dir = ctx.data_root / 'work' / 'viewer-previews' / 'weapon-icons'
        name_file = preview_dir.parent / 'weapon-names.json'
        enemy_file = preview_dir.parent / 'enemy-names.json'
        enemy_icons = preview_dir.parent / 'Texture2D'
        enemy_root = ctx.register_dynamic_root('viewer-enemy-icons', enemy_icons) if enemy_icons.is_dir() else None
        lang = 'en' if locale_index == 2 else 'zh'
        enemy_labels = json.loads(enemy_file.read_text(encoding='utf-8')).get(lang, {}) if enemy_file.is_file() else {}
        npc_file = preview_dir.parent / 'npc-characters.json'
        npc_characters = json.loads(npc_file.read_text(encoding='utf-8')) if npc_file.is_file() else {}
        names = {}
        language = str((params or {}).get('language') or 'zh')
        if name_file.is_file():
            translations = json.loads(name_file.read_text(encoding='utf-8'))
            names = translations.get('en' if language.startswith('en') else 'zh', {})
        preview_root = ctx.register_dynamic_root('viewer-official-icons', preview_dir) if preview_dir.is_dir() else None
        local_names = {p['name'].casefold() for p in packages if p['source'] == 'official'}
        # Generated pedestrian pieces are assembly inputs, not standalone
        # characters.  Enumerate assembled NPC templates from the local VFS;
        # generated part prefabs remain hidden from the card catalog.
        from studio.core.viewer_npcs import generic_npc_entries
        packages.extend(generic_npc_entries(ctx.data_root, ctx.settings().get('game_dir'), language))
        for prefab, category in prefab_catalog(ctx.data_root).items():
            stem = Path(prefab).stem
            if category == 'generic':
                continue
            if category == 'npc' and (stem not in MAJOR_POSTMODELS or stem in local_major):
                continue
            if category == 'weapon' and not is_catalog_weapon(stem):
                continue
            if category == 'prop' and stem + '.eff' in local_names:
                continue
            local_source_dirs = {
                'assets/beyond/dynamicassets/gameplay/actors/postmodels/characters',
                'assets/beyond/dynamicassets/gameplay/actors/postmodels/abilityentities',
            }
            if prefab.rsplit('/', 1)[0] in local_source_dirs and stem.casefold() + '.eff' in local_names:
                continue
            preview = None
            display = names.get(stem, stem.removesuffix('_postmodel'))
            if category == 'operator':
                character = roster.get(stem.removesuffix('_postmodel').casefold())
                if character:
                    display = character['display_name']
                    icon_name = f"{character['id']}.png"
                    if resource_root and (Path(resource_root) / 'assets' / 'character_icons' / icon_name).is_file():
                        preview = ctx.roots.ref('resource', 'assets', 'character_icons', icon_name)
                else:
                    m_op = re.match(r'^chr_\d+_([a-z0-9]+)$', stem.removesuffix('_postmodel'), re.I)
                    if m_op:
                        display = m_op.group(1).capitalize()
            if category == 'enemy':
                enemy_id = stem.removesuffix('_postmodel')
                display = enemy_labels.get(enemy_id) or enemy_id
                icon = f'adventure_{enemy_id}.png'
                if enemy_root and (enemy_icons / icon).is_file():
                    preview = {'rootId': enemy_root, 'relativePath': icon}
            if category == 'npc':
                template = 'npc_' + stem.removesuffix('_postmodel')
                character = roster.get(npc_characters.get(template, ''))
                if character:
                    display = character['display_name']
                    icon_name = f"{character['id']}.png"
                    if resource_root and (Path(resource_root) / 'assets/character_icons' / icon_name).is_file():
                        preview = ctx.roots.ref('resource', 'assets', 'character_icons', icon_name)
            if category == 'weapon' and preview_root and (preview_dir / (stem + '.png')).is_file():
                preview = {'rootId': preview_root, 'relativePath': stem + '.png'}
            packages.append({'source': 'official', 'category': category, 'name': stem,
                             'charDisplay': MAJOR_POSTMODELS[stem][locale_index] if category == 'npc' else display,
                             'catalogOrder': MAJOR_POSTMODELS[stem][0] if category == 'npc' else 0, 'active': False,
                             'path': str(package_path(ctx.data_root, prefab)), 'prefab': prefab, 'preview': preview})
        packages = [item for item in packages if item.get('category') != 'operator'
                    or is_playable_operator(Path(item['name']).stem)]
        for item in packages:
            if item.get('category') == 'operator':
                item['catalogOrder'] = operator_sort_order(Path(item['name']).stem)
            elif item.get('category') == 'prop':
                item['catalogOrder'] = PROP_ORDER.get(Path(item['name']).stem, len(PROP_ORDER))
            elif item.get('category') == 'facility':
                item['catalogOrder'] = FACILITY_ORDER.get(item['name'], len(FACILITY_ORDER))
        packages.sort(key=lambda item: (order.get(item['source'], 9),
                                        weapon_sort_order(item['name'])
                                        if item.get('category') == 'weapon' else item.get('catalogOrder', 0),
                                        item['name'].lower()))
        return {'packages': packages}

    def viewer_face_rig(ctx: ServerContext, params):
        """Return bone-driven facial expression rig data (offline local game assets first, Warfarin fallback)."""
        if not isinstance(params, dict):
            raise invalid_params('viewer.faceRig expects an object')
        character = str(params.get('character') or '').strip()
        if not character:
            return {'matched': None, 'face': None}
        try:
            from studio.core.local_animations import get_local_character_face_rig
            local_face = get_local_character_face_rig(ctx.data_root, ctx.settings().get('game_dir'), character)
            if local_face is not None:
                return local_face
        except Exception as exc:
            ctx.log_warning('viewer.faceRig', f'local face rig build failed for {character!r}, falling back to Warfarin: {exc}')
        return get_character_face_rig(ctx.data_root, ctx.resource_root, character)

    registry['viewer.describe'] = viewer_describe
    registry['viewer.texture'] = viewer_texture
    registry['viewer.motionAsset'] = viewer_motion_asset
    registry['viewer.potential'] = viewer_potential
    registry['viewer.stage'] = viewer_stage
    registry['viewer.clips'] = viewer_clips
    registry['viewer.fetchClip'] = viewer_fetch_clip
    registry['viewer.decoClip'] = viewer_deco_clip
    registry['viewer.saveState'] = viewer_save_state
    registry['viewer.savePreview'] = viewer_save_preview
    registry['viewer.listPackages'] = viewer_list_packages
    registry['viewer.faceRig'] = viewer_face_rig


def _resolve_toon_textures(ctx: ServerContext, model: dict) -> dict:
    """Map each material's toon/character-source texture slots to PNGs under official character sources."""
    payloads = model.get('materialPayloads') or {}
    actor = str(model.get('actor') or '')
    if not actor:
        for payload in payloads.values():
            m = re.search(r'source=assets/beyond/arts/entity/actor/[^/]+/([^/]+)/', payload or '', re.I)
            if m:
                actor = m.group(1)
                break
    if not actor:
        return {}
    from studio.core.official_sources import find_official_character_source
    resource_root = getattr(ctx, 'resource_root', None)
    base_key = resolve_character_key(actor) or ''
    src_dir = find_official_character_source(
        ctx.data_root,
        internal=base_key,
        actor=actor,
        resource_root=resource_root,
        require_textures=True,
    )
    if src_dir is None:
        return {}
    root_id = ctx.register_dynamic_root('viewer-charsrc', src_dir)
    interesting = {
        '_BaseMap', '_BumpMap', '_MetallicGlossMap', '_DiffRampMap', '_SpecRampMap',
        '_SDFLightmap', '_SDFMask', '_ShadowLutTex', '_HighlightMap', '_OutlineMask',
        '_EmissionMap', '_LineMap', '_SplitNormalMap', '_MatcapTex',
        '_FurDyeMap', '_FurDirMap', '_FurMap',
    }
    out: dict = {}
    for mat_key, payload in payloads.items():
        if not payload:
            continue
        slots: dict = {}
        # 1. Plain-text EFFMAT texture.<Slot>=Texture<asset>_<digits>
        for raw_line in payload.splitlines():
            s = raw_line.strip()
            if not s.startswith('texture.') or '=' not in s:
                continue
            k, v = s.split('=', 1)
            slot = k[8:].strip()
            if slot not in interesting:
                continue
            asset = re.sub(r'^Texture', '', v.strip())
            asset = re.sub(r'_\d+$', '', asset)
            if not asset:
                continue
            rel = f'textures/{asset}.png'
            if (src_dir / rel).is_file():
                slots[slot] = {'rootId': root_id, 'relativePath': rel, 'ref': asset}

        # 2. Embedded Unity EFF_MATERIAL_IMPORT texture patches
        if 'EFF_MATERIAL_IMPORT' in payload:
            m = re.search(r';EFF_MATERIAL_IMPORT=(\{.*?\})\s*?$', payload, re.S)
            if m:
                try:
                    doc = json.loads(m.group(1))
                except ValueError:
                    doc = None
                if doc:
                    value = doc.get('value') or {}
                    props = value.get('m_SavedProperties') or {}
                    texenvs = props.get('m_TexEnvs') or []
                    slot_names = {}
                    for idx, env in enumerate(texenvs):
                        first = env.get('first') if isinstance(env, dict) else None
                        if isinstance(first, str):
                            slot_names[idx] = first
                    patches = doc.get('texturePatches') or doc.get('patches') or []
                    if not patches:
                        for v in doc.values():
                            if isinstance(v, list) and v and isinstance(v[0], dict) and 'field' in v[0]:
                                patches = v
                                break
                    slot_assets = {}
                    for patch in patches:
                        field = str(patch.get('field', ''))
                        pm = re.match(r'\$\.m_SavedProperties\.m_TexEnvs\[(\d+)\]\.second\.m_Texture', field)
                        if pm and patch.get('asset'):
                            slot_assets[int(pm.group(1))] = str(patch['asset'])
                    for idx, asset in slot_assets.items():
                        slot = slot_names.get(idx, '')
                        if slot not in interesting:
                            continue
                        rel = f'textures/{asset}.png'
                        if (src_dir / rel).is_file():
                            slots[slot] = {'rootId': root_id, 'relativePath': rel, 'ref': asset}
        if slots:
            out[mat_key] = slots
    return out
