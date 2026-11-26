"""Generic reconstructed-EFMI -> EFF Format 3 export.

The scene must contain both reconstructed objects (with ``efmi_component`` and
``eiem_vertex_group_bone_paths_json``) and one imported official EFF package.
A bone-slot map produced by ``tools/build_bone_slot_map.py`` supplies the
Component -> official Mesh binding targets.
"""
import bpy, sys, shutil, json, re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
if len(argv)<2: raise SystemExit('usage: export_reconstructed_efmi.py -- <bone_slot_map.json> <output_dir> [--report path] [--lods 0] [--efmi-materials] [--ttl-transparent]')
map_path=Path(argv[0]).resolve(); out=Path(argv[1]).resolve()
report_path=None; lod_levels=[0]; use_efmi_materials='--efmi-materials' in argv
use_ttl_transparent='--ttl-transparent' in argv
ttl_material_token=None
for i,a in enumerate(argv):
    if a=='--report' and i+1<len(argv): report_path=Path(argv[i+1]).resolve()
    if a=='--lods' and i+1<len(argv): lod_levels=[int(x) for x in argv[i+1].split(',') if x.strip()]
    if a=='--ttl-material-token' and i+1<len(argv): ttl_material_token=argv[i+1]
slot_map=json.loads(map_path.read_text(encoding='utf-8'))
components={int(k):v for k,v in slot_map['components'].items()}

import EFF_Blender.eiem_blender_addon as addon

arm=next((o for o in bpy.data.objects if o.type=='ARMATURE'),None)
if not arm: raise RuntimeError('missing armature')
all_reconstructed=[o for o in bpy.data.objects if o.type=='MESH' and 'efmi_component' in o]
all_reconstructed=sorted(all_reconstructed,key=lambda o:(int(o['efmi_component']),o.name))
if not all_reconstructed: raise RuntimeError('no reconstructed EFMI objects')
reconstructed=[o for o in all_reconstructed if not o.get('hidden_by_default_key_state',False)]
mapped_cids=set(components)
all_recon_cids={int(o['efmi_component']) for o in all_reconstructed}
recon_cids={int(o['efmi_component']) for o in reconstructed}
missing_map=sorted(all_recon_cids-mapped_cids)
if missing_map: raise RuntimeError('components missing from slot map: '+str(missing_map))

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
            prop='_BaseMap'
        elif kind=='NormalMap':
            prop='_BumpMap' if 'eiem_texture._BumpMap' in source_mat else '_SplitNormalMap'
        elif kind=='LightMap':
            if 'eiem_texture._MetallicGlossMap' not in source_mat:
                warnings.append(f'{kind}: source material has no _MetallicGlossMap; skipped {path.name}')
                continue
            prop='_MetallicGlossMap'
        else:
            warnings.append(f'{kind}: no proven EFF texture slot mapping; skipped {path.name}')
            continue
        spec[prop]=str(path)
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

ttl_source_mat=None
if ttl_material_token:
    ttl_source_obj=find_official(ttl_material_token)
    ttl_source_mat=next((s.material for s in ttl_source_obj.material_slots if s.material),None)
    if ttl_source_mat is None:
        raise RuntimeError('TTL material token %s has no material'%ttl_material_token)
ttl_ordered=sorted((o for o in reconstructed if o.get('efmi_ttl_draw')),
                   key=lambda o:(int(o.get('efmi_component',0)),int(o.get('efmi_draw_first',0)),int(o.get('efmi_draw_count',0)),o.name))
ttl_layer_order={o.name:index+1 for index,o in enumerate(ttl_ordered)}
for ef in reconstructed:
    token=target_token(ef)
    off=find_official(token)
    cid=int(ef['efmi_component'])
    entry=components[cid]
    for key in list(ef.data.keys()):
        if key.startswith('eiem_') or key.startswith('author_'):
            del ef.data[key]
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
        material_spec,material_warnings=material_texture_overrides(entry,base_mat,mod_root)
        if material_spec or ttl_transparent:
            clone=base_mat.copy()
            clone.name=base_mat.name+'_EFMI_C'+str(cid)+'_'+re.sub(r'[^A-Za-z0-9_]+','_',ef.name)[:28]
            for prop,path in material_spec.items():
                clone['eiem_texture.'+prop]=path
            if ttl_transparent:
                layer=ttl_layer_order.get(ef.name,1)
                clone['eiem_render_queue']=str(3000+layer)
                clone['eiem_float._characterRenderQueue']=str(2000+layer)
                if ttl_source_mat is None:
                    for key,value in {
                        '_SurfaceType':'1','_BlendMode':'4','_SrcBlend':'1','_DstBlend':'10',
                        '_AlphaPremultiply':'1','_AlphaSrcBlend':'1','_AlphaDstBlend':'10','_Cull':'0',
                        '_ZWrite':'1','_TransparentDepthWrite':'1','_EnableOutline':'0',
                        '_UseShadowLutTex':'1','_ShadowColorInput':'1',
                        '_UseEmission':'0',
                    }.items():
                        clone['eiem_float.'+key]=value
                    material_warnings.append('TTL transparent material approximation applied')
                else:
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
    ef.hide_render=bool(ef.get('hidden_by_default_key_state',False))
    try: ef.hide_set(False)
    except Exception: pass
    bound.append(ef)
    bindings.append({'efmi_object':ef.name,'component':cid,'target_token':token,'official_object':off.name,'target_path':str(ef.data.get('eiem_target_path','')),'target_asset':str(ef.data.get('eiem_target_asset','')),'vertices':len(ef.data.vertices),'triangles':len(ef.data.loop_triangles) if ef.data.loop_triangles else len(ef.data.polygons),'vertex_groups':len(ef.vertex_groups),'hidden_by_default':ef.hide_render,'material_slot':material_slot,'materials':[s.material.name if s.material else None for s in ef.material_slots]})

# Remove malformed metadata from any unbound EFMI leftovers attached to the rig.
bound_set=set(bound)
for obj in bpy.data.objects:
    if obj.type!='MESH' or obj in bound_set or obj.find_armature()!=arm: continue
    if 'efmi_component' in obj:
        for key in list(obj.keys()):
            if key.startswith('eiem_'): del obj[key]

# Components intercepted by EFMI but never redrawn are hidden replacements.
hidden_targets=[]
for cid in sorted(mapped_cids-recon_cids):
    token=Path(components[cid]['mesh']).stem
    obj=find_official(token)
    obj.hide_render=True
    hidden_targets.append(obj)
export_objects=bound+hidden_targets
print('EXPORT_START objects=%d visible=%d hidden=%d hidden_targets=%d lods=%s'%(len(export_objects),sum(not o.hide_render for o in export_objects),sum(o.hide_render for o in export_objects),len(hidden_targets),lod_levels))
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
                                include_switches=False, effect_roots=[])
finally:
    addon.shared_bone_source_candidates=original_shared_candidates
    addon.export_skin_binding=original_export_skin_binding
    if original_inherited_material_slot is not None:
        addon.native_export.inherited_source_material_slot=original_inherited_material_slot
print('EXPORT_RESULT',{k:result.get(k) for k in ('meshes','materials','textures','effects','exportSeconds')})
report={'bone_slot_map':str(map_path),'bindings':bindings,'material_assignments':material_reports,'hidden_targets':[o.name for o in hidden_targets],'export':{k:result.get(k) for k in ('meshes','materials','textures','effects','exportSeconds')},'lod_levels':lod_levels,'efmi_materials':use_efmi_materials,'output':str(out)}
if report_path:
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('DONE')
