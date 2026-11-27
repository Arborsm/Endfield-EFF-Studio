"""Generic reconstructed-EFMI -> EFF Format 3 export.

The scene must contain both reconstructed objects (with ``efmi_component`` and
``eiem_vertex_group_bone_paths_json``) and one imported official EFF package.
A bone-slot map produced by ``studio/pipeline/blender/bone_slots.py`` supplies the
Component -> official Mesh binding targets.
"""
import bpy, sys, shutil, json, re, struct, hashlib, subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from studio.pipeline.blender.runtime import ensure_eff_addon
from studio.deps.resolver import DependencyResolver

ensure_eff_addon()

ROOT=Path(__file__).resolve().parents[4]
argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
if len(argv)<2: raise SystemExit('usage: studio/pipeline/blender/export/entry.py -- <bone_slot_map.json> <output_dir> [--report path] [--lods 0] [--efmi-materials] [--ttl-transparent]')
map_path=Path(argv[0]).resolve(); out=Path(argv[1]).resolve()
report_path=None; lod_levels=[0]; use_efmi_materials='--efmi-materials' in argv
use_ttl_transparent='--ttl-transparent' in argv
use_efmi_switches='--efmi-switches' in argv
use_efmi_color_switches=use_efmi_switches and '--no-color-switches' not in argv
ttl_material_token=None
switch_overrides={}
for i,a in enumerate(argv):
    if a=='--report' and i+1<len(argv): report_path=Path(argv[i+1]).resolve()
    if a=='--lods' and i+1<len(argv): lod_levels=[int(x) for x in argv[i+1].split(',') if x.strip()]
    if a=='--ttl-material-token' and i+1<len(argv): ttl_material_token=argv[i+1]
    if a=='--switch-overrides' and i+1<len(argv):
        try:
            switch_overrides=json.loads(Path(argv[i+1]).read_text(encoding='utf-8-sig'))
        except Exception as exc:
            print('WARNING failed to read switch overrides:',exc)
slot_map=json.loads(map_path.read_text(encoding='utf-8-sig'))
components={int(k):v for k,v in slot_map['components'].items()}

import EFF_Blender.eiem_blender_addon as addon

arm=next((o for o in bpy.data.objects if o.type=='ARMATURE'),None)
if not arm: raise RuntimeError('missing armature')
all_reconstructed=[o for o in bpy.data.objects if o.type=='MESH' and 'efmi_component' in o]
all_reconstructed=sorted(all_reconstructed,key=lambda o:(int(o['efmi_component']),o.name))
if not all_reconstructed: raise RuntimeError('no reconstructed EFMI objects')

try:
    key_swaps=json.loads(bpy.context.scene.get('efmi_key_swaps_json','{}') or '{}')
except Exception:
    key_swaps={}
try:
    efmi_defaults=json.loads(bpy.context.scene.get('efmi_defaults_json','{}') or '{}')
except Exception:
    efmi_defaults={}
try:
    efmi_resources=json.loads(bpy.context.scene.get('efmi_resources_json','{}') or '{}')
except Exception:
    efmi_resources={}
try:
    toggle_aliases=json.loads(bpy.context.scene.get('efmi_toggle_aliases_json','{}') or '{}')
except Exception:
    toggle_aliases={}

_RUNTIME_NON_TOGGLE_RE=re.compile(
    r'^\$(?:lod_level|slot_pass|efmi_guard_\w+_pass|velo_\w+_pass|mod_enabled|object_detected|active\d*|gui_\w+|menu\w*|ssmtdrag_\w+|outfit_draw|hair_draw|face_skin_draw|window_\w+|hover\w*|hold\w*|drag|slot\w*|dt|ts|cpx|cpy|ww|wh|mx|my|ui_scale|ui_px|inputmode|nav\w*)$',
    re.IGNORECASE,
)

def simple_swapkey_condition(obj):
    text=str(obj.get('efmi_conditions','')).strip()
    if not text: return None
    parts=[p.strip() for p in text.split('&&') if p.strip()]
    def _is_non_user_guard(expr):
        low=expr.lower()
        if '\\efmittl\\' in low or '$ttl_' in low:
            return True
        if re.search(r'(?:\bvs\b|\bps\b|\$slot_pass\b|\$efmi_guard_\w+_pass\b|\$velo_\w+_pass\b|\$lod_level\b)', low):
            return True
        return False
    user_parts=[p for p in parts if not _is_non_user_guard(p)]
    if len(user_parts)!=1: return None
    expr=user_parts[0].strip()
    neg=False
    if expr.startswith('!(') and expr.endswith(')'):
        neg=True
        expr=expr[2:-1].strip()
    elif expr.startswith('(') and expr.endswith(')'):
        expr=expr[1:-1].strip()
    m=re.fullmatch(r'(\$[\\\w]+)\s*(==|!=)\s*(-?\d+)',expr)
    if m:
        var,op,val=m.group(1),m.group(2),int(m.group(3))
        if _RUNTIME_NON_TOGGLE_RE.fullmatch(var): return None
        if (op=='==' and not neg) or (op=='!=' and neg):
            return var,val
        if val in (0,1):
            return var,(1-val)
        return None
    m_bool=re.fullmatch(r'(!)?(\$[\\\w]+)',expr)
    if m_bool:
        is_neg=bool(m_bool.group(1)) ^ neg
        var=m_bool.group(2)
        if _RUNTIME_NON_TOGGLE_RE.fullmatch(var): return None
        if not is_neg and var in toggle_aliases:
            alias=toggle_aliases[var]
            if isinstance(alias,(list,tuple)) and len(alias)==2:
                return str(alias[0]),int(alias[1])
        return var,(0 if is_neg else 1)
    return None

if use_efmi_color_switches:
    use_efmi_switches=True

# Determine which UI-driven toggle variables (variables without a [Key*] section in INI)
# represent genuine user-toggleable outfit components vs static per-component wrappers.
def _is_static_component_wrapper(var_name, objs_for_var, comp_obj_counts):
    if var_name in key_swaps:
        return False
    low=var_name.lower()
    # Auto-generated EFMIv1 static wrappers like `$draw_component_0_component_0_deffba8c_velo_sync`
    # or `$draw_component_1_db438d56` (no part suffix, single draw on component) are not outfit toggles.
    if low.endswith('_velo_sync'):
        return True
    if re.fullmatch(r'\$draw_(?:component_|c)\d+_(?:component_\d+_)?[0-9a-f]{8}(?:_\d{3})?', low):
        if len(objs_for_var)==1 and comp_obj_counts.get(int(objs_for_var[0]['efmi_component']),0)<=1:
            return True
    return False

switchable={}
if use_efmi_switches:
    comp_obj_counts={}
    for obj in all_reconstructed:
        cid_o=int(obj['efmi_component'])
        comp_obj_counts[cid_o]=comp_obj_counts.get(cid_o,0)+1
    cand_by_var={}
    cand_cond={}
    for obj in all_reconstructed:
        condition=simple_swapkey_condition(obj)
        if condition:
            cand_cond[obj.name]=condition
            cand_by_var.setdefault(condition[0],[]).append(obj)
    for obj in all_reconstructed:
        cond=cand_cond.get(obj.name)
        if not cond: continue
        var=cond[0]
        if var in key_swaps or not _is_static_component_wrapper(var, cand_by_var.get(var,[]), comp_obj_counts):
            switchable[obj.name]=cond

reconstructed=[]
for obj in all_reconstructed:
    if not obj.get('hidden_by_default_key_state',False):
        reconstructed.append(obj)
    elif use_efmi_switches and obj.name in switchable:
        reconstructed.append(obj)
mapped_cids=set(components)
all_recon_cids={int(o['efmi_component']) for o in all_reconstructed}
missing_map=sorted(all_recon_cids-mapped_cids)
skipped_unmapped_components=[]
if missing_map:
    skipped_unmapped_components=list(missing_map)
    reconstructed=[o for o in reconstructed if int(o['efmi_component']) in mapped_cids]
    print('SKIPPED_UNMAPPED_COMPONENTS',skipped_unmapped_components)
    if not reconstructed:
        raise RuntimeError('components missing from slot map (no mapped components remain): '+str(missing_map))
recon_cids={int(o['efmi_component']) for o in reconstructed}

def target_token(obj):
    entry=components[int(obj['efmi_component'])]
    return Path(entry['mesh']).stem

def find_official(token):
    candidates=[o for o in bpy.data.objects if o.type=='MESH' and 'efmi_component' not in o and token.lower() in o.name.lower()]
    if len(candidates)!=1:
        raise RuntimeError('official token %s candidates=%s'%(token,[o.name for o in candidates]))
    return candidates[0]

def material_slot_for_object(obj,entry):
    """Renderer/material slot represented by this one-draw reconstructed object."""
    submeshes=entry.get('official_submeshes') or []
    first=int(obj.get('efmi_draw_first',-1)); count=int(obj.get('efmi_draw_count',-1))
    if len(submeshes)>1:
        for slot,sub in enumerate(submeshes):
            try:
                if int(sub[1])==first and int(sub[2])==count:
                    return slot
            except (TypeError,ValueError,IndexError):
                pass
    try:
        return int(entry.get('material_slot',0))
    except Exception:
        return 0

_TEXCONV_PATH=None
_TEXCONV_SEARCHED=False
_TRANSCODED_CACHE={}
_TRANSCODED_REPORT=[]

def _find_texconv():
    global _TEXCONV_PATH,_TEXCONV_SEARCHED
    if not _TEXCONV_SEARCHED:
        _TEXCONV_SEARCHED=True
        try:
            tools_dir=DependencyResolver(ROOT,interactive=False,assume_yes=False,allow_download=False).find_eff_native_tools()
            if tools_dir and (tools_dir/'nativepack'/'texconv.exe').is_file():
                _TEXCONV_PATH=(tools_dir/'nativepack'/'texconv.exe').resolve()
        except Exception:
            _TEXCONV_PATH=None
    return _TEXCONV_PATH

def _dds_is_eff_supported(path: Path) -> tuple[bool, str]:
    """Return (supported, format_tag) matching EFF_Blender's RGBA8/BC5/BC7 requirement."""
    if path.suffix.lower()!='.dds':
        return True,'non-dds'
    try:
        hdr=path.open('rb').read(148)
    except Exception:
        return True,'unreadable'
    if len(hdr)<128 or hdr[:4]!=b'DDS ':
        return True,'non-dds'
    pf_flags,fourcc,rgb_bits,r_mask,g_mask,b_mask,a_mask=struct.unpack_from('<I4sIIIII',hdr,80)
    if fourcc==b'DX10' and len(hdr)>=148:
        dxgi_fmt=struct.unpack_from('<I',hdr,128)[0]
        # RGBA8 (28,29), BC5 (83,84), BC7 (98,99)
        if dxgi_fmt in (28,29,83,84,98,99):
            return True,f'DXGI_{dxgi_fmt}'
        return False,f'DXGI_{dxgi_fmt}'
    if fourcc in (b'ATI2',b'BC5U',b'BC5S'):
        return True,fourcc.decode('ascii','replace')
    if (pf_flags&0x40) and (pf_flags&0x1) and rgb_bits==32 and r_mask==0x000000FF and g_mask==0x0000FF00 and b_mask==0x00FF0000 and a_mask==0xFF000000:
        return True,'RGBA8'
    tag=fourcc.decode('ascii','replace').strip('\x00') if (pf_flags&0x4) else f'RGB{rgb_bits}'
    return False,tag or 'legacy_dds'

def ensure_eff_supported_texture(path: Path, prop: str) -> tuple[str, str | None]:
    supported,fmt_tag=_dds_is_eff_supported(path)
    if supported:
        return str(path),None
    is_srgb=(prop=='_BaseMap')
    target_fmt='BC7_UNORM_SRGB' if is_srgb else 'BC7_UNORM'
    cache_key=(str(path),target_fmt)
    if cache_key in _TRANSCODED_CACHE:
        return _TRANSCODED_CACHE[cache_key],f'transcoded {path.name} ({fmt_tag} -> {target_fmt})'
    texconv=_find_texconv()
    if texconv is None:
        return str(path),f'unsupported DDS {fmt_tag} and texconv.exe not found'
    cache_dir=(out.parent/'.eff_transcoded_dds').resolve()
    cache_dir.mkdir(parents=True,exist_ok=True)
    digest=hashlib.sha1(f'{path}|{path.stat().st_size}|{path.stat().st_mtime_ns}|{target_fmt}'.encode('utf-8')).hexdigest()[:10]
    tmp_dir=cache_dir/f'tmp_{digest}'
    tmp_dir.mkdir(parents=True,exist_ok=True)
    dest=cache_dir/f'{path.stem}_{digest}.dds'
    if not dest.is_file():
        cmd=[str(texconv),'-f',target_fmt,'-dx10','-y','-nologo','-o',str(tmp_dir),str(path)]
        cp=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        produced=tmp_dir/(path.stem+'.dds')
        if cp.returncode!=0 or not produced.is_file():
            shutil.rmtree(tmp_dir,ignore_errors=True)
            return str(path),f'texconv failed for {path.name} ({fmt_tag}): {(cp.stdout or "").strip()[-160:]}'
        shutil.move(str(produced),str(dest))
    shutil.rmtree(tmp_dir,ignore_errors=True)
    _TRANSCODED_CACHE[cache_key]=str(dest)
    _TRANSCODED_REPORT.append({'source':str(path),'source_format':fmt_tag,'target_format':target_fmt,'output':str(dest)})
    print('TRANSCODED_DDS',path.name,fmt_tag,'->',target_fmt)
    return str(dest),f'transcoded {path.name} ({fmt_tag} -> {target_fmt})'

def material_texture_overrides(entry,source_mat,mod_root):
    """Map parsed EFMI texture resources onto cloned EFF material slots."""
    spec={}; warnings=[]
    textures=entry.get('textures') or {}
    for kind,info in textures.items():
        rel=str((info or {}).get('path',''))
        if not rel:
            warnings.append(f'{kind}: resource has no filename')
            continue
        path=(Path(mod_root)/rel).resolve()
        if not path.is_file():
            warnings.append(f'{kind}: missing texture file {path}')
            continue
        if kind=='Diffuse':
            if 'eiem_texture._BaseMap' not in source_mat:
                warnings.append(f'{kind}: source material has no _BaseMap; skipped {path.name}')
                continue
            prop='_BaseMap'
        elif kind=='Emissive':
            if 'eiem_texture._EmissionMap' in source_mat:
                prop='_EmissionMap'
            elif 'eiem_texture._EmissiveTex' in source_mat:
                prop='_EmissiveTex'
            else:
                warnings.append(f'{kind}: source material has no _EmissionMap/_EmissiveTex; skipped {path.name}')
                continue
        elif kind=='NormalMap':
            if 'eiem_texture._BumpMap' in source_mat:
                prop='_BumpMap'
            elif 'eiem_texture._SplitNormalMap' in source_mat:
                prop='_SplitNormalMap'
            else:
                warnings.append(f'{kind}: source material has no normal texture slot; skipped {path.name}')
                continue
        elif kind=='LightMap':
            if 'eiem_texture._MetallicGlossMap' not in source_mat:
                warnings.append(f'{kind}: source material has no _MetallicGlossMap; skipped {path.name}')
                continue
            prop='_MetallicGlossMap'
        else:
            warnings.append(f'{kind}: no proven EFF texture slot mapping; skipped {path.name}')
            continue
        final_path,note=ensure_eff_supported_texture(path,prop)
        if note:
            warnings.append(note)
        spec[prop]=final_path
    return spec,warnings

def json_prop(owner,key,default):
    try:
        value=json.loads(owner.get(key,''))
    except Exception:
        return default
    return value

def normalized_donors(values):
    try:
        return addon._unique_source_donors(values)
    except AttributeError:
        donors=[]
        for value in values or []:
            if isinstance(value,(list,tuple)) and len(value)==3:
                donor=(str(value[0]),str(value[1]),int(value[2]))
                if donor[0] and donor[1] and donor[2]>=0 and donor not in donors:
                    donors.append(donor)
        return donors

def official_slot_donor(off,local_index):
    paths=json_prop(off,'eiem_bone_paths_json',[])
    candidates=json_prop(off,'eiem_bone_source_candidates_json',[])
    if isinstance(candidates,list) and 0<=local_index<len(candidates):
        donors=normalized_donors(candidates[local_index])
        if donors: return donors
    sources=json_prop(off,'eiem_bone_sources_json',[])
    if isinstance(sources,list) and 0<=local_index<len(sources):
        donors=normalized_donors([sources[local_index]])
        if donors: return donors
    target_path=str(off.data.get('eiem_target_path',off.data.get('eiem_source','')))
    target_asset=str(off.data.get('eiem_target_asset',off.data.get('eiem_asset',off.name)))
    if target_path and target_asset:
        return [(target_path,target_asset,int(local_index))]
    return []

official_by_component={cid:find_official(Path(entry['mesh']).stem) for cid,entry in components.items()}
slot_component={}
slot_donors={}
for cid,entry in components.items():
    off=official_by_component[cid]
    for global_slot,info in entry.get('slots',{}).items():
        slot=str(global_slot)
        slot_component[slot]=cid
        donors=official_slot_donor(off,int(info.get('local_index',0)))
        if donors:
            slot_donors[slot]=donors

def object_bone_source_catalog(obj):
    """Bone-source donors for this object, preserving EFMI merged-slot origin."""
    try:
        catalog=dict(addon._source_candidates_for_object(obj,arm) or {})
    except Exception:
        catalog={}
    group_slots=json_prop(obj,'efmi_vertex_group_bone_slots_json',{})
    group_paths=json_prop(obj,'eiem_vertex_group_bone_paths_json',{})
    if not isinstance(group_slots,dict): group_slots={}
    if not isinstance(group_paths,dict): group_paths={}
    for group in obj.vertex_groups:
        slot=group_slots.get(group.name)
        path=group_paths.get(group.name)
        donors=slot_donors.get(str(slot)) if slot is not None else None
        if path and donors:
            catalog[str(path)]=donors
    return catalog

copy_data_keys=('eiem_section','eiem_source','eiem_asset','eiem_target_path','eiem_target_asset','eiem_coordinate_space')
bindings=[]; bound=[]; material_reports=[]
mod_root=Path(slot_map.get('mod_root',''))
if not mod_root.is_absolute(): mod_root=(ROOT/mod_root).resolve()

def find_auto_ttl_donor():
    """Automatically locate a native transparent cloth material on the imported character."""
    candidates=[]
    excluded=('hairt','hairshadow','eyeshadow','iris','brow','vfx','face','eye')
    for obj in sorted(bpy.data.objects,key=lambda o:o.name.lower()):
        if obj.type!='MESH' or 'efmi_component' in obj: continue
        low=obj.name.lower()
        if 'lod0' not in low or 'cloth' not in low: continue
        if any(bad in low for bad in excluded): continue
        for slot in obj.material_slots:
            mat=slot.material
            if mat is None: continue
            if str(mat.get('eiem_float._SurfaceType','0')).strip() in ('1','1.0'):
                bm=str(mat.get('eiem_float._BlendMode','0')).strip()
                score=(0 if bm in ('4','4.0') else 1, low)
                candidates.append((score,obj,mat))
    if not candidates:
        return None,None
    candidates.sort(key=lambda x:x[0])
    return candidates[0][1],candidates[0][2]

ttl_source_mat=None
auto_ttl_donor_info=None
if ttl_material_token:
    ttl_source_obj=find_official(ttl_material_token)
    ttl_source_mat=next((s.material for s in ttl_source_obj.material_slots if s.material),None)
    if ttl_source_mat is None:
        raise RuntimeError('TTL material token %s has no material'%ttl_material_token)
elif use_ttl_transparent and any(o.get('efmi_ttl_draw') for o in reconstructed):
    auto_obj,auto_mat=find_auto_ttl_donor()
    if auto_mat is not None:
        ttl_source_mat=auto_mat
        auto_ttl_donor_info={'object':auto_obj.name,'material':auto_mat.name}
        print('AUTO_TTL_DONOR',auto_obj.name,auto_mat.name)
ttl_objects=sorted((o for o in reconstructed if o.get('efmi_ttl_draw')),
                   key=lambda o:(int(o.get('efmi_component',0)),int(o.get('efmi_draw_first',0)),int(o.get('efmi_draw_count',0)),o.name))
ttl_groups={}
for obj in ttl_objects:
    key=(int(obj.get('efmi_component',0)),int(obj.get('efmi_draw_count',0)))
    ttl_groups.setdefault(key,[]).append(obj)
ttl_ordered_groups=sorted(ttl_groups.values(),key=lambda objs:(min(int(o.get('efmi_draw_first',0)) for o in objs),min(o.name for o in objs)))
ttl_layer_order={}
for layer,objs in enumerate(ttl_ordered_groups,1):
    for obj in objs:
        ttl_layer_order[obj.name]=layer
def transfer_author_channels(ef, off):
    if len(ef.data.vertices) == 0 or len(off.data.vertices) == 0:
        return None
    ef_uv = ef.data.uv_layers.get('UV0')
    off_uv = off.data.uv_layers.get('UV0')
    if ef_uv is None or off_uv is None:
        return None

    def first_uvs(mesh, layer):
        result = {}
        for loop in mesh.loops:
            if loop.vertex_index not in result:
                uv = layer.data[loop.index].uv
                result[loop.vertex_index] = (round(uv.x, 5), round(uv.y, 5))
        return result

    off_uvs = first_uvs(off.data, off_uv)
    ef_uvs = first_uvs(ef.data, ef_uv)
    exact = {}
    positional = {}
    for index, vertex in enumerate(off.data.vertices):
        pos = tuple(round(x, 5) for x in vertex.co)
        key = (pos, off_uvs.get(index, (0.0, 0.0)))
        exact.setdefault(key, []).append(index)
        positional.setdefault(pos, []).append(index)

    matches = []
    exact_count = 0
    for index, vertex in enumerate(ef.data.vertices):
        pos = tuple(round(x, 5) for x in vertex.co)
        key = (pos, ef_uvs.get(index, (0.0, 0.0)))
        candidates = exact.get(key, [])
        chosen = candidates[0] if len(candidates) == 1 else None
        if chosen is not None:
            exact_count += 1
        else:
            candidates = positional.get(pos, [])
            if candidates:
                chosen = candidates[0]
        matches.append(chosen)

    coverage = exact_count / len(ef.data.vertices)
    if coverage < 0.8:
        return {'coverage': coverage, 'applied': False}

    def point_values(mesh, name, data_type):
        attribute = mesh.attributes.get(name)
        if attribute is None or attribute.domain != 'POINT' or attribute.data_type != data_type:
            return None
        if data_type == 'FLOAT_VECTOR':
            return [tuple(item.vector) for item in attribute.data]
        return [item.value for item in attribute.data]

    def write_points(mesh, name, data_type, values):
        attribute = mesh.attributes.get(name)
        if attribute is not None and (attribute.domain != 'POINT' or attribute.data_type != data_type):
            mesh.attributes.remove(attribute)
            attribute = None
        if attribute is None:
            attribute = mesh.attributes.new(name=name, type=data_type, domain='POINT')
        if data_type == 'FLOAT_VECTOR':
            for index, value in enumerate(values):
                attribute.data[index].vector = value
        else:
            for index, value in enumerate(values):
                attribute.data[index].value = value

    transferred = []
    for name, data_type in (('Tangent', 'FLOAT_VECTOR'), ('TangentSign', 'FLOAT'), ('SourceNormal', 'FLOAT_VECTOR')):
        source_values = point_values(off.data, name, data_type)
        if source_values is None:
            continue
        values = []
        for index, vertex in enumerate(ef.data.vertices):
            source_index = matches[index]
            if source_index is None:
                if data_type == 'FLOAT_VECTOR':
                    fallback = tuple(vertex.normal) if name == 'SourceNormal' else (0.0, 0.0, 0.0)
                    values.append(fallback)
                else:
                    values.append(1.0)
            else:
                values.append(source_values[source_index])
        write_points(ef.data, name, data_type, values)
        transferred.append(name)

    source_normals = point_values(off.data, 'SourceNormal', 'FLOAT_VECTOR')
    if source_normals is not None:
        normals = []
        for index, vertex in enumerate(ef.data.vertices):
            source_index = matches[index]
            normals.append(source_normals[source_index] if source_index is not None else tuple(vertex.normal))
        ef.data.normals_split_custom_set_from_vertices(normals)
    return {'coverage': coverage, 'applied': bool(transferred), 'attributes': transferred}

channel_transfer_reports=[]
for ef in reconstructed:
    token=target_token(ef)
    off=find_official(token)
    transfer_result=transfer_author_channels(ef,off)
    if transfer_result:
        transfer_result=dict(transfer_result)
        transfer_result['object']=ef.name
        channel_transfer_reports.append(transfer_result)
    cid=int(ef['efmi_component'])
    entry=components[cid]
    uv_metadata={
        key: ef.data[key]
        for key in ('author_uv_dimensions_json', 'eiem_uv_dimensions_json', 'author_uv_slots_json')
        if key in ef.data
    }
    for key in list(ef.data.keys()):
        if key.startswith('eiem_') or key.startswith('author_'):
            del ef.data[key]
    for key, value in uv_metadata.items():
        ef.data[key]=value
    for key in copy_data_keys:
        if key in off.data: ef.data[key]=off.data[key]
    if ef.data.uv_layers: ef.data.uv_layers[0].name='UV0'

    group_path_map=ef.get('eiem_vertex_group_bone_paths_json')
    for key in list(ef.keys()):
        if key.startswith('eiem_'):
            del ef[key]
    for key in off.keys():
        if key.startswith('eiem_'):
            ef[key]=off[key]
    if group_path_map:
        ef['eiem_vertex_group_bone_paths_json']=group_path_map

    while len(ef.data.materials): ef.data.materials.pop(index=0)
    for slot in off.material_slots: ef.data.materials.append(slot.material)
    material_slot=material_slot_for_object(ef,entry)
    if material_slot>=len(ef.data.materials):
        raise RuntimeError('%s: official material slot %d outside copied materials (%d)'%(ef.name,material_slot,len(ef.data.materials)))
    source_mat=ef.data.materials[material_slot]
    material_spec={}; material_warnings=[]
    ttl_transparent=use_ttl_transparent and bool(ef.get('efmi_ttl_draw'))
    base_mat=ttl_source_mat if ttl_transparent and ttl_source_mat is not None else source_mat
    if use_efmi_materials and base_mat is not None:
        material_entry=entry
        draw_textures_json=ef.get('efmi_texture_overrides_json')
        if draw_textures_json:
            try:
                draw_textures=json.loads(draw_textures_json)
            except Exception:
                draw_textures=None
            if isinstance(draw_textures,dict):
                material_entry=dict(entry)
                material_entry['textures']=draw_textures
        material_spec,material_warnings=material_texture_overrides(material_entry,base_mat,mod_root)
        # On custom hair meshes replacing a dual-pass hair_01 + hairt_01 official renderer,
        # official M_actor_*_hair_01 has _DrawUnderBrow=1 + official _HairBrowMask (wrong UVs for
        # custom hair), which causes eyebrows/face stencil to cut straight through custom bangs.
        # Disable _DrawUnderBrow on modified custom hair so bangs render cleanly in front of the brow.
        is_custom_hair_underbrow=(
            str(base_mat.get('eiem_float._DrawUnderBrow','0')).strip() in ('1','1.0')
            and (
                bool(material_spec)
                or len(ef.data.polygons)!=len(off.data.polygons)
                or float((transfer_result or {}).get('coverage',0.0))<0.90
            )
        )
        if material_spec or ttl_transparent or is_custom_hair_underbrow:
            clone=base_mat.copy()
            clone.name=base_mat.name+'_EFMI_C'+str(cid)+'_'+re.sub(r'[^A-Za-z0-9_]+','_',ef.name)[:28]
            for prop,path in material_spec.items():
                clone['eiem_texture.'+prop]=path
            if is_custom_hair_underbrow:
                clone['eiem_float._DrawUnderBrow']='0'
                material_warnings.append('disabled _DrawUnderBrow on custom hair to prevent brow/forehead bangs cut-through')
            if ttl_transparent:
                layer=ttl_layer_order.get(ef.name,1)
                clone['eiem_render_queue']=str(3000+layer)
                clone['eiem_float._characterRenderQueue']=str(2000+layer)
                if ttl_source_mat is None:
                    for key,value in {
                        '_SurfaceType':'1','_BlendMode':'0','_SrcBlend':'5','_DstBlend':'10',
                        '_AlphaPremultiply':'0','_AlphaSrcBlend':'1','_AlphaDstBlend':'10','_Cull':'2',
                        '_ZWrite':'1','_TransparentDepthWrite':'1','_EnableOutline':'0',
                        '_OutlineTransparent':'1','_QueueOffset':'15','_TransparentSortPriority':'-15',
                        '_UseShadowLutTex':'1','_ShadowColorInput':'1','_EnableAlphaTest':'0',
                        '_UseEmission':'0',
                    }.items():
                        clone['eiem_float.'+key]=value
                    ttl_alpha=ef.get('efmi_ttl_alpha')
                    if ttl_alpha is not None:
                        clone['eiem_float._VFXColorAlpha']=str(float(ttl_alpha))
                    material_warnings.append('TTL transparent material approximation applied')
                else:
                    clone['eiem_float._EnableAlphaTest']='0'
                    clone['eiem_float._EnableOutline']='0'
                    material_warnings.append('TTL transparent donor material used: '+ttl_source_mat.name)
            ef.data.materials[material_slot]=clone
    for poly in ef.data.polygons: poly.material_index=material_slot
    used_mat=ef.data.materials[material_slot]
    material_reports.append({
        'object':ef.name,'component':cid,'material_slot':material_slot,
        'source_material':source_mat.name if source_mat else None,
        'exported_material':used_mat.name if used_mat else None,
        'texture_overrides':material_spec,'ttl_transparent':ttl_transparent,'warnings':material_warnings,
    })

    mod=ef.modifiers.get('EFF Armature') or ef.modifiers.new('EFF Armature','ARMATURE')
    mod.object=arm
    is_switch_member=use_efmi_switches and ef.name in switchable
    ef.hide_render=False if is_switch_member else bool(ef.get('hidden_by_default_key_state',False))
    try: ef.hide_set(False)
    except Exception: pass
    bound.append(ef)
    bindings.append({'efmi_object':ef.name,'component':cid,'target_token':token,'official_object':off.name,'target_path':str(ef.data.get('eiem_target_path','')),'target_asset':str(ef.data.get('eiem_target_asset','')),'vertices':len(ef.data.vertices),'triangles':len(ef.data.loop_triangles) if ef.data.loop_triangles else len(ef.data.polygons),'vertex_groups':len(ef.vertex_groups),'hidden_by_default':ef.hide_render,'material_slot':material_slot,'materials':[s.material.name if s.material else None for s in ef.material_slots]})

def efmi_resource_path(resource_name, prop='_BaseMap'):
    info=efmi_resources.get(resource_name) or {}
    rel=str(info.get('normalized_filename') or info.get('filename') or '')
    if not rel: return None
    path=(mod_root/rel).resolve()
    if not path.is_file(): return None
    final_path,_=ensure_eff_supported_texture(path,prop)
    return final_path


colour_variant_reports=[]
if use_efmi_color_switches:
    additions=[]
    for obj in list(bound):
        color_bindings=json_prop(obj,'efmi_color_bindings_json',[])
        if not isinstance(color_bindings,list) or not color_bindings: continue
        variables={str(x.get('variable','')) for x in color_bindings if isinstance(x,dict)}
        variables.discard('')
        if len(variables)!=1:
            material_reports.append({'object':obj.name,'warnings':['ambiguous EFMI colour variables: '+','.join(sorted(variables))]})
            continue
        variable=next(iter(variables))
        by_value={}
        for item in color_bindings:
            try: value=int(item.get('value'))
            except Exception: continue
            if value not in by_value: by_value[value]=str(item.get('resource',''))
        if 0 not in by_value or len(by_value)<2: continue
        obj['efmi_colour_variable']=variable
        obj['efmi_colour_option']=0
        cid=int(obj['efmi_component']); entry=components[cid]
        material_slot=material_slot_for_object(obj,entry)
        base_tex_path=efmi_resource_path(by_value[0])
        if base_tex_path and material_slot<len(obj.data.materials) and obj.data.materials[material_slot] is not None:
            obj.data.materials[material_slot]['eiem_texture._BaseMap']=base_tex_path
        for value,resource in sorted(by_value.items()):
            if value==0: continue
            texture_path=efmi_resource_path(resource)
            if not texture_path:
                material_reports.append({'object':obj.name,'warnings':['missing colour texture resource '+resource]})
                continue
            dup=obj.copy()
            dup.data=obj.data.copy()
            base_name=obj.name+'__'+variable.lstrip('$')+str(value)
            dup.name=base_name[:60]
            link_collection=obj.users_collection[0] if obj.users_collection else bpy.context.scene.collection
            link_collection.objects.link(dup)
            dup['efmi_colour_variable']=variable
            dup['efmi_colour_option']=value
            if obj.name in switchable:
                switchable[dup.name]=switchable[obj.name]
            source=dup.data.materials[material_slot] if material_slot<len(dup.data.materials) else None
            if source is not None:
                clone=source.copy()
                clone.name=(source.name+'_'+variable.lstrip('$')+str(value))[:60]
                clone['eiem_texture._BaseMap']=texture_path
                dup.data.materials[material_slot]=clone
            dup.hide_render=False
            try: dup.hide_set(False)
            except Exception: pass
            additions.append(dup)
            colour_variant_reports.append({'object':dup.name,'source_object':obj.name,'variable':variable,'value':value,'texture':texture_path})
            bindings.append({'efmi_object':dup.name,'component':cid,'target_token':target_token(dup),'official_object':find_official(target_token(dup)).name,'target_path':str(dup.data.get('eiem_target_path','')),'target_asset':str(dup.data.get('eiem_target_asset','')),'vertices':len(dup.data.vertices),'triangles':len(dup.data.polygons),'vertex_groups':len(dup.vertex_groups),'hidden_by_default':False,'material_slot':material_slot,'materials':[s.material.name if s.material else None for s in dup.material_slots],'colour_variant':{'variable':variable,'value':value}})
    bound.extend(additions)
    print('EFMI_COLOUR_VARIANTS',len(additions),sorted({x['variable'] for x in colour_variant_reports}))

# Remove malformed metadata from any unbound EFMI leftovers attached to the rig.
bound_set=set(bound)
for obj in bpy.data.objects:
    if obj.type!='MESH' or obj in bound_set or obj.find_armature()!=arm: continue
    if 'efmi_component' in obj:
        for key in list(obj.keys()):
            if key.startswith('eiem_'): del obj[key]

# Keys reserved by EFF global hotkeys (reload=F10, gui=INSERT), eff_mod_switcher (F9),
# hide_uid (HOME), Windows (ALT+F4), and system keys. EFF rejects an entire mod package
# if ANY [KeySwitchN] overlaps a global shortcut!
EFF_RESERVED_KEYS={
    'F9','F10','F11','F12','INSERT','INS','HOME','END','ESCAPE','ESC','PRINTSCREEN','ALT+F4',
}
EFF_SAFE_FALLBACK_KEYS=(
    [f'CTRL+SHIFT+{i}' for i in range(1,10)]
    +[f'CTRL+ALT+{i}' for i in range(1,10)]
    +[f'SHIFT+ALT+{i}' for i in range(1,10)]
    +[f'CTRL+SHIFT+{chr(c)}' for c in range(ord('A'),ord('Z')+1)]
    +[f'CTRL+ALT+{chr(c)}' for c in range(ord('A'),ord('Z')+1)]
    +[f'CTRL+F{i}' for i in range(1,9)]
    +[f'SHIFT+F{i}' for i in range(1,9)]
    +[f'ALT+{i}' for i in range(1,10)]
    +[f'CTRL+{i}' for i in range(1,10)]
    +[f'SHIFT+{i}' for i in range(1,10)]
    +['F4','F5','F6','F7','F8']
    +[f'F{i}' for i in range(13,25)]
)
_FALLBACK_KEY_OFFSET=int(hashlib.sha1(out.name.encode('utf-8')).hexdigest()[:8],16)%len(EFF_SAFE_FALLBACK_KEYS)

def _clean_switch_label(variable):
    raw=variable.lstrip('$')
    if '\\' in raw:
        raw=raw.rsplit('\\',1)[-1]
    raw=re.sub(r'^(?:ui_show_|zfgui_show_)','',raw,flags=re.IGNORECASE)
    raw=re.sub(r'^draw_(?:component_|c)\d+_(?:[0-9a-f]{8}_)?','',raw,flags=re.IGNORECASE)
    raw=re.sub(r'^swapvar_','',raw,flags=re.IGNORECASE)
    raw=raw.strip('_ ')
    return raw or ('EFMI_'+variable.lstrip('$').replace('\\','_'))

def efmi_key_to_eff(raw_key,used_keys):
    parts=[part for part in re.split(r'[\s+]+',str(raw_key or '').strip()) if part]
    modifiers=[]
    for part in parts[:-1]:
        token=part.upper()
        if token in ('CTRL','SHIFT','ALT') and token not in modifiers:
            modifiers.append(token)
    key=parts[-1].upper() if parts else ''
    candidate='+'.join(modifiers+[key]) if key else ''
    if candidate:
        try:
            valid=addon.validate_switch_key(candidate)
            if valid not in used_keys and valid.upper() not in EFF_RESERVED_KEYS:
                used_keys.add(valid)
                return valid
        except Exception:
            pass
    n=len(EFF_SAFE_FALLBACK_KEYS)
    for step in range(n):
        fallback=EFF_SAFE_FALLBACK_KEYS[(_FALLBACK_KEY_OFFSET+step)%n]
        try:
            valid=addon.validate_switch_key(fallback)
        except Exception:
            continue
        if valid not in used_keys and valid.upper() not in EFF_RESERVED_KEYS:
            used_keys.add(valid)
            return valid
    raise RuntimeError('no available EFF fallback switch key')


def create_efmi_switch_collections(objects):
    by_variable={}
    for obj in objects:
        condition=switchable.get(obj.name)
        if condition:
            variable,value=condition
            by_variable.setdefault(variable,{}).setdefault(value,[]).append(obj)
        if use_efmi_color_switches and obj.get('efmi_colour_variable'):
            try:
                variable=str(obj['efmi_colour_variable']); value=int(obj.get('efmi_colour_option',0))
                by_variable.setdefault(variable,{}).setdefault(value,[]).append(obj)
            except Exception:
                pass
    if not by_variable: return []

    root=next((collection for collection in bpy.context.scene.collection.children
               if collection.get('eiem_switch_root')),None)
    if root is None:
        root=bpy.data.collections.new('EFF Switches')
        root['eiem_switch_root']=True
        bpy.context.scene.collection.children.link(root)

    def variable_order(item):
        variable=item[0]
        m=re.search(r'(\d+)$',variable)
        return int(m.group(1)) if m else 9999

    used_keys=set(); switch_info=[]
    for variable,states_by_value in sorted(by_variable.items(),key=variable_order):
        info=key_swaps.get(variable,{})
        values=[int(x) for x in info.get('values',[]) if isinstance(x,(int,float))]
        for value in sorted(states_by_value):
            if value not in values: values.append(value)
        if not values: values=[0,1]
        if len(values)<2:
            if values==[1]:
                values=[0,1]
            elif values==[0]:
                values=[0,1]
            elif values==[-1]:
                values=[-1,0]
            else:
                values.append(max(values)+1)
        default_fallback=1 if (1 in states_by_value and 0 not in states_by_value and variable not in efmi_defaults) else (values[0] if values else 0)
        default=int(efmi_defaults.get(variable,default_fallback))
        if default not in values: default=values[0]
        override=switch_overrides.get(variable,{}) if isinstance(switch_overrides,dict) else {}
        key=efmi_key_to_eff(override.get('key') or info.get('key',''),used_keys)
        raw_label=str(override.get('label') or override.get('name') or '').strip()
        raw_label=re.sub(r'[\r\n=]+',' ',raw_label).strip()
        default_col_name=_clean_switch_label(variable)
        desired_label=raw_label or default_col_name
        # EFF_Blender writes group.name directly to [KeySwitchN] label= in mod.ini.
        # Clamp by UTF-8 byte length (Blender ID.name limit is 63 bytes) and deduplicate.
        def fit_utf8(text,max_bytes=58):
            if len(text.encode('utf-8'))<=max_bytes:
                return text
            out_chars=[]; used_b=0
            for ch in text:
                b=len(ch.encode('utf-8'))
                if used_b+b>max_bytes: break
                out_chars.append(ch); used_b+=b
            return ''.join(out_chars) or default_col_name
        base_col=fit_utf8(desired_label,58)
        col_name=base_col; suffix=2
        while col_name in bpy.data.collections:
            tag='_%d'%suffix
            col_name=fit_utf8(desired_label,58-len(tag))+tag
            suffix+=1
        label=col_name
        group=bpy.data.collections.new(col_name)
        group['eiem_switch_group']=True
        group['eiem_key']=key
        group['eiem_label']=label
        root.children.link(group)
        states={}
        for value in values:
            state=bpy.data.collections.new('value%d'%value)
            state['eiem_switch_state']=True
            state['eiem_state_value']=value
            state['eiem_default']=(value==default)
            group.children.link(state)
            states[value]=state
        group['eiem_next_state']=max(values)+1
        for value,objs in states_by_value.items():
            if value not in states: continue
            for obj in objs:
                if obj.name not in group.objects: group.objects.link(obj)
                if obj.name not in states[value].objects: states[value].objects.link(obj)
        switch_info.append({
            'variable':variable,'group':group.name,'key':key,'label':label,'source_key':info.get('key',''),
            'values':values,'default':default,
            'states':{str(value):[o.name for o in states[value].objects] for value in values},
        })
    return switch_info


# Skip exporting completely unmodified pass-through official targets (for example
# untouched hair/face/brow/iris/eyeshadow components in outfit-only mods). Leaving
# those targets untouched preserves official blendshapes and multi-material passes
# such as hair_01 + hairt_01 translucent bangs.
coverage_by_obj={r['object']:float(r.get('coverage',0.0)) for r in channel_transfer_reports if isinstance(r,dict) and 'object' in r}
overrides_by_obj={r['object']:bool(r.get('texture_overrides')) for r in material_reports if isinstance(r,dict) and 'object' in r}
bound_by_target={}
for obj in bound:
    bound_by_target.setdefault(target_token(obj),[]).append(obj)
skipped_unmodified_targets=[]
filtered_bound=[]
for token,objs in bound_by_target.items():
    if len(objs)==1:
        obj=objs[0]
        off=find_official(token)
        if (not obj.hide_render
            and obj.name not in switchable
            and not obj.get('efmi_colour_variable')
            and not obj.get('efmi_ttl_draw')
            and not overrides_by_obj.get(obj.name,False)
            and len(obj.data.polygons)==len(off.data.polygons)
            and coverage_by_obj.get(obj.name,0.0)>=0.90):
            skipped_unmodified_targets.append({'target_token':token,'object':obj.name,'official_object':off.name,'coverage':coverage_by_obj.get(obj.name,0.0)})
            continue
    filtered_bound.extend(objs)
bound=filtered_bound
if skipped_unmodified_targets:
    print('SKIPPED_UNMODIFIED_TARGETS',len(skipped_unmodified_targets),[x['target_token'] for x in skipped_unmodified_targets])

# When a hair-toggle mod replaces a dual-material official hair_01 + hairt_01 target
# with BOTH an unmodified vanilla hair state (no texture override, coverage >= 0.90) and
# a custom hair state, duplicate the unmodified vanilla hair state onto material_slot=1
# (official hairt_01) in the same switch state so vanilla translucent bangs are preserved!
hairt_pair_additions=[]
for obj in list(bound):
    if obj.get('efmi_colour_variable') or obj.get('efmi_ttl_draw'):
        continue
    if overrides_by_obj.get(obj.name,False):
        continue
    off=find_official(target_token(obj))
    if len(off.material_slots)<2:
        continue
    slot1_mat=off.material_slots[1].material
    if slot1_mat is None or 'hairt' not in slot1_mat.name.lower():
        continue
    if len(obj.data.polygons)!=len(off.data.polygons) or coverage_by_obj.get(obj.name,0.0)<0.90:
        continue
    if len(obj.data.materials)<2:
        continue
    dup=obj.copy()
    dup.data=obj.data.copy()
    dup.name=(obj.name[:52]+'__hairt')[:60]
    link_collection=obj.users_collection[0] if obj.users_collection else bpy.context.scene.collection
    link_collection.objects.link(dup)
    for poly in dup.data.polygons:
        poly.material_index=1
    if obj.name in switchable:
        switchable[dup.name]=switchable[obj.name]
    dup.hide_render=obj.hide_render
    try: dup.hide_set(False)
    except Exception: pass
    hairt_pair_additions.append(dup)
    print('RESTORED_VANILLA_HAIRT_PASS',obj.name,'->',dup.name,slot1_mat.name)
bound.extend(hairt_pair_additions)

switch_info=create_efmi_switch_collections(bound) if use_efmi_switches else []

# Sanitize any unmapped vertex groups (groups not present in the shared armature,
# e.g. out-of-palette LOD1 or legacy slot indices) so EFF export_skin_binding
# never fails on stray unmapped groups.
arm_bone_names={b.name for b in arm.data.bones}
skin_sanitized_reports=[]
for obj in bound:
    bad_groups=[g for g in list(obj.vertex_groups) if g.name not in arm_bone_names]
    if not bad_groups:
        continue
    valid_groups=[g for g in obj.vertex_groups if g.name in arm_bone_names]
    fallback_group=valid_groups[0] if valid_groups else None
    if fallback_group is None:
        cid=int(obj['efmi_component'])
        off_obj=official_by_component.get(cid)
        off_bone=next((g.name for g in (off_obj.vertex_groups if off_obj else []) if g.name in arm_bone_names),None)
        if off_bone:
            fallback_group=obj.vertex_groups.new(name=off_bone)
    bad_indices={g.index for g in bad_groups}
    reassigned=0
    for v in obj.data.vertices:
        has_valid=any(gr.group not in bad_indices and gr.weight>0.0 for gr in v.groups)
        if not has_valid and fallback_group is not None:
            fallback_group.add([v.index],1.0,'REPLACE')
            reassigned+=1
    bad_names=[g.name for g in bad_groups]
    for g in bad_groups:
        obj.vertex_groups.remove(g)
    skin_sanitized_reports.append({'object':obj.name,'removed_groups':bad_names,'reassigned_vertices':reassigned})
    print('SKIN_SANITIZED',obj.name,'removed',bad_names,'reassigned',reassigned)

# Components intercepted by EFMI but never redrawn are hidden replacements,
# EXCEPT CPU-posed pass-through components: those redraw the vanilla mesh
# unchanged (draw = from_caller) with only texture overrides, so hiding them
# would incorrectly erase body parts (e.g. eyebrows) the author never meant
# to remove.
failed_cids=set(int(x) for x in json_prop(bpy.context.scene,'efmi_failed_components_json',[]) if isinstance(x,(int,float)))
hidden_targets=[]
for cid in sorted(mapped_cids-recon_cids):
    if components[cid].get('cpu_posed'):
        print('CPU_POSED_PASSTHROUGH', cid, Path(components[cid]['mesh']).stem, '(kept visible, texture overrides not yet applied)')
        continue
    if cid in failed_cids:
        print('FAILED_RECON_PASSTHROUGH', cid, Path(components[cid]['mesh']).stem, '(kept visible because reconstruction failed)')
        continue
    token=Path(components[cid]['mesh']).stem
    obj=find_official(token)
    obj.hide_render=True
    hidden_targets.append(obj)
export_objects=bound+hidden_targets
print('EXPORT_START objects=%d visible=%d hidden=%d hidden_targets=%d lods=%s'%(len(export_objects),sum(not o.hide_render for o in export_objects),sum(o.hide_render for o in export_objects),len(hidden_targets),lod_levels))
# LOD expansion is handled by the upstream exporter after metadata binding.
if out.exists(): shutil.rmtree(out)
out.parent.mkdir(parents=True,exist_ok=True)

# ``shared_bone_source_candidates`` intentionally merges donors from every Mesh
# on the shared armature. EFMI merged-skeleton slots are stricter: a vertex
# group must keep the Component donor that produced its numeric slot. Scope the
# addon callback to the object currently being exported and clear the cached
# candidates between Mesh writes.
current_source_object=None
original_shared_candidates=addon.shared_bone_source_candidates
original_export_skin_binding=addon.export_skin_binding
original_inherited_material_slot=getattr(addon.native_export,'inherited_source_material_slot',None)

def reconstructed_material_slot(author_slot):
    """EFMI draw objects deliberately use official submesh indices as material slots."""
    if not isinstance(author_slot,int) or isinstance(author_slot,bool) or author_slot<0:
        raise ValueError('作者材质槽编号无效')
    return author_slot

def scoped_shared_candidates(armature):
    if current_source_object is not None:
        return object_bone_source_catalog(current_source_object)
    return original_shared_candidates(armature)

def scoped_export_skin_binding(obj,armature,source_vertices,skin_cache=None):
    global current_source_object
    context=addon._skin_export_context(armature,skin_cache)
    context.pop('candidates',None)
    current_source_object=obj
    try:
        return original_export_skin_binding(obj,armature,source_vertices,skin_cache)
    finally:
        current_source_object=None

addon.shared_bone_source_candidates=scoped_shared_candidates
addon.export_skin_binding=scoped_export_skin_binding
if original_inherited_material_slot is not None:
    addon.native_export.inherited_source_material_slot=reconstructed_material_slot
try:
    result=addon.export_package(out, mesh_objects=export_objects, armatures=[], physics_objects=[], lod_levels=lod_levels,
                                include_switches=use_efmi_switches, effect_roots=[])
finally:
    addon.shared_bone_source_candidates=original_shared_candidates
    addon.export_skin_binding=original_export_skin_binding
    if original_inherited_material_slot is not None:
        addon.native_export.inherited_source_material_slot=original_inherited_material_slot
print('EXPORT_RESULT',{k:result.get(k) for k in ('meshes','materials','textures','effects','exportSeconds')})
report={'bone_slot_map':str(map_path),'bindings':bindings,'material_assignments':material_reports,'transcoded_dds':_TRANSCODED_REPORT,'channel_transfers':channel_transfer_reports,'auto_ttl_donor':auto_ttl_donor_info,'skipped_unmodified_targets':skipped_unmodified_targets,'skipped_unmapped_components':skipped_unmapped_components,'hidden_targets':[o.name for o in hidden_targets],'switches':switch_info,'export':{k:result.get(k) for k in ('meshes','materials','textures','effects','exportSeconds')},'lod_levels':lod_levels,'efmi_materials':use_efmi_materials,'efmi_switches':use_efmi_switches,'output':str(out)}
if report_path:
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('DONE')
