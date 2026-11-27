"""Generic reconstructed-EFMI -> EFF Format 3 export.

The scene must contain both reconstructed objects (with ``efmi_component`` and
``eiem_vertex_group_bone_paths_json``) and one imported official EFF package.
A bone-slot map produced by ``tools/build_bone_slot_map.py`` supplies the
Component -> official Mesh binding targets.
"""
import bpy, sys, shutil, json, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from eff_addon_runtime import ensure_eff_addon

ensure_eff_addon()

ROOT=Path(__file__).resolve().parents[1]
argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
if len(argv)<2: raise SystemExit('usage: export_reconstructed_efmi.py -- <bone_slot_map.json> <output_dir> [--report path] [--lods 0] [--efmi-materials] [--ttl-transparent]')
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
            switch_overrides=json.loads(Path(argv[i+1]).read_text(encoding='utf-8'))
        except Exception as exc:
            print('WARNING failed to read switch overrides:',exc)
slot_map=json.loads(map_path.read_text(encoding='utf-8'))
components={int(k):v for k,v in slot_map['components'].items()}

import EFF_Blender.eiem_blender_addon as addon

arm=next((o for o in bpy.data.objects if o.type=='ARMATURE'),None)
if not arm: raise RuntimeError('missing armature')
all_reconstructed=[o for o in bpy.data.objects if o.type=='MESH' and 'efmi_component' in o]
all_reconstructed=sorted(all_reconstructed,key=lambda o:(int(o['efmi_component']),o.name))
if not all_reconstructed: raise RuntimeError('no reconstructed EFMI objects')

def simple_swapkey_condition(obj):
    text=str(obj.get('efmi_conditions','')).strip()
    m=re.fullmatch(r'\$(\w+)\s*==\s*(-?\d+)',text)
    if not m: return None
    return '$'+m.group(1),int(m.group(2))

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
if use_efmi_color_switches:
    use_efmi_switches=True

switchable={}
if use_efmi_switches:
    for obj in all_reconstructed:
        condition=simple_swapkey_condition(obj)
        if condition and condition[0] in key_swaps:
            switchable[obj.name]=condition

reconstructed=[]
for obj in all_reconstructed:
    if not obj.get('hidden_by_default_key_state',False):
        reconstructed.append(obj)
    elif use_efmi_switches and obj.name in switchable:
        reconstructed.append(obj)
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
    is_switch_member=use_efmi_switches and ef.name in switchable
    ef.hide_render=False if is_switch_member else bool(ef.get('hidden_by_default_key_state',False))
    try: ef.hide_set(False)
    except Exception: pass
    bound.append(ef)
    bindings.append({'efmi_object':ef.name,'component':cid,'target_token':token,'official_object':off.name,'target_path':str(ef.data.get('eiem_target_path','')),'target_asset':str(ef.data.get('eiem_target_asset','')),'vertices':len(ef.data.vertices),'triangles':len(ef.data.loop_triangles) if ef.data.loop_triangles else len(ef.data.polygons),'vertex_groups':len(ef.vertex_groups),'hidden_by_default':ef.hide_render,'material_slot':material_slot,'materials':[s.material.name if s.material else None for s in ef.material_slots]})

def efmi_resource_path(resource_name):
    info=efmi_resources.get(resource_name) or {}
    rel=str(info.get('normalized_filename') or info.get('filename') or '')
    if not rel: return None
    path=(mod_root/rel).resolve()
    return str(path) if path.is_file() else None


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
            if valid not in used_keys:
                used_keys.add(valid)
                return valid
        except Exception:
            pass
    for index in range(4,25):
        fallback='F%d'%index
        if fallback not in used_keys:
            used_keys.add(fallback)
            return fallback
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
            values.append(max(values)+1)
        default=int(efmi_defaults.get(variable,values[0] if values else 0))
        if default not in values: default=values[0]
        override=switch_overrides.get(variable,{}) if isinstance(switch_overrides,dict) else {}
        key=efmi_key_to_eff(override.get('key') or info.get('key',''),used_keys)
        label=str(override.get('label') or override.get('name') or ('EFMI '+variable))
        group=bpy.data.collections.new('EFMI_'+variable.lstrip('$'))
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


switch_info=create_efmi_switch_collections(bound) if use_efmi_switches else []

# Components intercepted by EFMI but never redrawn are hidden replacements.
hidden_targets=[]
for cid in sorted(mapped_cids-recon_cids):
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
report={'bone_slot_map':str(map_path),'bindings':bindings,'material_assignments':material_reports,'hidden_targets':[o.name for o in hidden_targets],'switches':switch_info,'export':{k:result.get(k) for k in ('meshes','materials','textures','effects','exportSeconds')},'lod_levels':lod_levels,'efmi_materials':use_efmi_materials,'efmi_switches':use_efmi_switches,'output':str(out)}
if report_path:
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('DONE')
