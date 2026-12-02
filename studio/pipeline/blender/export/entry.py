"""Generic reconstructed-EFMI -> EFF Format 3 export.

The scene must contain both reconstructed objects (with ``efmi_component`` and
``eiem_vertex_group_bone_paths_json``) and one imported official EFF package.
A bone-slot map produced by ``studio/pipeline/blender/bone_slots.py`` supplies the
Component -> official Mesh binding targets.
"""
import bpy, sys, shutil, json, re, struct, hashlib, subprocess, inspect
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from studio.pipeline.blender.runtime import ensure_eff_addon
from studio.i18n import tr
from studio.deps.resolver import DependencyResolver
from studio.pipeline.blender.export.conditions import (
    _is_static_component_wrapper, draw_switch_conditions, switch_condition_alternatives,
)
from studio.pipeline.blender.export.textures import _TRANSCODED_REPORT, bake_ttl_diffuse, ensure_eff_supported_texture, material_texture_overrides
from studio.pipeline.blender.export.materials import material_slot_for_object, transfer_author_channels
from studio.pipeline.blender.export.bones import json_prop, object_bone_source_catalog, official_slot_donor
from studio.pipeline.blender.export.switches import create_efmi_switch_collections, object_switch_membership
from studio.pipeline.blender.export.transfer import (
    collect_hidden_targets,
    filter_unmodified_targets,
    repair_degenerate_triangles,
    restore_vanilla_hairt_passes,
    sanitize_vertex_groups,
)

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
if 'boss_shared_rows' in slot_map:
    # Full/mid/far tables use different palette collapse rules. Only emit
    # tiers for which this conversion actually baked the vertex weights.
    lod_levels = [lod for lod in lod_levels if lod == 0]
    if not lod_levels:
        raise ValueError('This SiBoss palette was baked for LOD0')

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


if use_efmi_color_switches:
    use_efmi_switches=True

# Determine which UI-driven toggle variables (variables without a [Key*] section in INI)
# represent genuine user-toggleable outfit components vs static per-component wrappers.

try:
    dynamic_variables=set(json.loads(bpy.context.scene.get('efmi_dynamic_variables_json','[]') or '[]'))
except Exception:
    dynamic_variables=set()

switch_domains={}
for switch_variable,switch_info in (key_swaps or {}).items():
    try:
        values=[int(v) for v in (switch_info.get('values') or []) if isinstance(v,(int,float))]
    except Exception:
        values=[]
    if values:
        switch_domains[str(switch_variable)]=values

switchable={}
always_hidden=set()
alternatives_by_object={}
if use_efmi_switches:
    comp_obj_counts={}
    for obj in all_reconstructed:
        cid_o=int(obj['efmi_component'])
        comp_obj_counts[cid_o]=comp_obj_counts.get(cid_o,0)+1

    for obj in list(all_reconstructed):
        alternatives=switch_condition_alternatives(
            obj,toggle_aliases,switch_domains,efmi_defaults,dynamic_variables)
        if alternatives is None:
            continue
        if alternatives==[]:
            # Every branch is blocked by a constant that the author never writes
            # (e.g. `$shoe == 1 && $hb == 1` with `$hb = 0`): the draw can never
            # run in EFMI either.
            always_hidden.add(obj.name)
            print('CONDITION_ALWAYS_HIDDEN',obj.name,obj.get('efmi_conditions',''))
            continue
        alternatives_by_object[obj.name]=alternatives

    # A disjunction over switch values (`$shoe == 0 || $shoe == 2`) cannot be
    # expressed by one EFF switch state; clone the object once per alternative.
    additions=[]
    for obj in list(all_reconstructed):
        alternatives=alternatives_by_object.get(obj.name) or []
        if len(alternatives)<=1:
            continue
        for index,alternative in enumerate(alternatives[1:],1):
            dup=obj.copy()
            dup.data=obj.data.copy()
            dup.name=(obj.name+'__alt'+str(index))[:60]
            collection=obj.users_collection[0] if obj.users_collection else bpy.context.scene.collection
            collection.objects.link(dup)
            dup.hide_render=False
            try: dup.hide_set(False)
            except Exception: pass
            alternatives_by_object[dup.name]=[alternative]
            additions.append(dup)
    all_reconstructed.extend(additions)
    print('CONDITION_OR_SPLITS',len(additions))

    cand_by_var={}
    for obj in all_reconstructed:
        for alternative in (alternatives_by_object.get(obj.name) or []):
            for variable,_value in alternative:
                cand_by_var.setdefault(variable,[]).append(obj)
    for obj in all_reconstructed:
        alternatives=alternatives_by_object.get(obj.name)
        if not alternatives: continue
        assignment=alternatives[0]
        usable=False
        for variable,_value in assignment:
            if variable in key_swaps or not _is_static_component_wrapper(
                    variable, cand_by_var.get(variable,[]), comp_obj_counts, key_swaps):
                usable=True
                break
        if usable and assignment:
            switchable[obj.name]=assignment

reconstructed=[]
for obj in all_reconstructed:
    if obj.name in always_hidden:
        continue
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


official_by_component={cid:find_official(Path(entry['mesh']).stem) for cid,entry in components.items()}
slot_component={}
slot_donors={}
for cid,entry in components.items():
    off=official_by_component[cid]
    for global_slot,info in entry.get('slots',{}).items():
        slot=str(global_slot)
        slot_component[slot]=cid
        donors=official_slot_donor(off,int(info.get('local_index',0)),addon)
        if donors:
            slot_donors[slot]=donors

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
        for slot_index, slot in enumerate(obj.material_slots):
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

def apply_section_textures(material, overrides, warnings):
    sections = slot_map.get('texture_sections', {})
    for key, section in json_prop(material, 'eiem_texture_sections_json', {}).items():
        prop = key.removeprefix('texture.')
        if not key.startswith('texture.') or section not in sections or prop in overrides:
            continue
        path = (mod_root / sections[section]).resolve()
        if not path.is_file():
            warnings.append(f'{section}: missing texture file {path}')
            continue
        overrides[prop], note = ensure_eff_supported_texture(path, prop, out)
        if note:
            warnings.append(note)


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
    authored_metadata={
        key: ef.data[key]
        for key in ('author_uv_dimensions_json', 'eiem_uv_dimensions_json', 'author_uv_slots_json', 'eiem_blend_shapes_json', 'eiem_normal_baseline_crc')
        if key in ef.data
    }
    for key in list(ef.data.keys()):
        if key.startswith('eiem_') or key.startswith('author_'):
            del ef.data[key]
    for key, value in authored_metadata.items():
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
        material_spec,material_warnings=material_texture_overrides(material_entry,base_mat,mod_root,out)
        ttl_baked = False
        if ttl_transparent and material_spec.get('_BaseMap'):
            mask = ((material_entry.get('textures') or {}).get('Mask') or {}).get('path')
            material_spec['_BaseMap'] = str(bake_ttl_diffuse(
                material_spec['_BaseMap'], mod_root / mask if mask else None,
                int(ef.get('efmi_ttl_mask_channel', 0)), float(ef.get('efmi_ttl_alpha', 1.0)),
                map_path.parent / 'ttl-textures', invert=bool(ef.get('efmi_ttl_mask_invert', False)),
            ))
            ttl_baked = True
        apply_section_textures(base_mat, material_spec, material_warnings)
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
                    material_warnings.append('TTL transparent material approximation applied')
                else:
                    clone['eiem_float._EnableAlphaTest']='0'
                    clone['eiem_float._EnableOutline']='0'
                    material_warnings.append('TTL transparent donor material used: '+ttl_source_mat.name)
                ttl_alpha=ef.get('efmi_ttl_alpha')
                if ttl_baked:
                    clone['eiem_float._VFXColorAlpha']='1'
                elif ttl_alpha is not None:
                    clone['eiem_float._VFXColorAlpha']=str(float(ttl_alpha))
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
    final_path,_=ensure_eff_supported_texture(path,prop,out)
    return final_path


colour_variant_reports=[]
if use_efmi_color_switches:
    additions=[]
    for obj in list(bound):
        joint_variants=json_prop(obj,'efmi_baked_diffuse_variants_json',[])
        if joint_variants:
            cid=int(obj['efmi_component'])
            slot=material_slot_for_object(obj,components[cid])
            original=obj.data.materials[slot]
            if original is None:
                raise ValueError(f'{obj.name}: missing source material for baked diffuse variants')
            prepared=[]
            for variant in joint_variants:
                conditions=variant['conditions']
                texture=Path(variant['texture'])
                if not conditions or not texture.is_file():
                    raise ValueError(f'{obj.name}: incomplete baked diffuse variant {variant}')
                prepared.append((conditions,str(texture.resolve())))
            for index,(conditions,texture) in enumerate(prepared):
                target=obj
                if index:
                    target=obj.copy()
                    target.data=obj.data.copy()
                    target.name=f'{obj.name[:48]}__diffuse_{index}'
                    obj.users_collection[0].objects.link(target)
                    if obj.name in switchable:
                        switchable[target.name]=switchable[obj.name]
                    additions.append(target)
                clone=original.copy()
                image=bpy.data.images.load(texture,check_existing=True)
                image['eiem_section']=addon.texture_section_base(Path(texture))
                image['eiem_linear']='true'
                clone['eiem_texture._BaseMap']=texture
                target.data.materials[slot]=clone
                target['efmi_colour_conditions_json']=json.dumps(conditions,sort_keys=True)
                colour_variant_reports.append({'object':target.name,'source_object':obj.name,
                                               'conditions':conditions,'texture':texture})
                source_binding=next(row for row in bindings if row['efmi_object']==obj.name)
                if index:
                    source_binding=dict(source_binding,efmi_object=target.name)
                    bindings.append(source_binding)
                source_binding.update(materials=[s.material.name if s.material else None for s in target.material_slots],
                                      colour_variant={'conditions':conditions})
            continue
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
    unreachable = {obj.name for obj in bound
                   if object_switch_membership(obj, switchable, True) is None}
    if unreachable:
        bound = [obj for obj in bound if obj.name not in unreachable]
        bindings = [row for row in bindings if row['efmi_object'] not in unreachable]
        colour_variant_reports = [row for row in colour_variant_reports if row['object'] not in unreachable]
        print('EFMI_UNREACHABLE_VARIANTS', sorted(unreachable))
    print('EFMI_COLOUR_VARIANTS',len(additions),sorted({var for row in colour_variant_reports
          for var in (row['conditions'] if 'conditions' in row else [row['variable']])}))

# Remove malformed metadata from any unbound EFMI leftovers attached to the rig.
bound_set=set(bound)
for obj in bpy.data.objects:
    if obj.type!='MESH' or obj in bound_set or obj.find_armature()!=arm: continue
    if 'efmi_component' in obj:
        for key in list(obj.keys()):
            if key.startswith('eiem_'): del obj[key]

# Skip exporting completely unmodified pass-through official targets (for example
# untouched hair/face/brow/iris/eyeshadow components in outfit-only mods). Leaving
# those targets untouched preserves official blendshapes and multi-material passes
# such as hair_01 + hairt_01 translucent bangs.
coverage_by_obj={r['object']:float(r.get('coverage',0.0)) for r in channel_transfer_reports if isinstance(r,dict) and 'object' in r}
overrides_by_obj={r['object']:bool(r.get('texture_overrides')) for r in material_reports if isinstance(r,dict) and 'object' in r}
bound,skipped_unmodified_targets=filter_unmodified_targets(
    bound, target_token, find_official, switchable, coverage_by_obj, overrides_by_obj,
)

# When a hair-toggle mod replaces a dual-material official hair_01 + hairt_01 target
# with BOTH an unmodified vanilla hair state (no texture override, coverage >= 0.90) and
# a custom hair state, duplicate the unmodified vanilla hair state onto material_slot=1
# (official hairt_01) in the same switch state so vanilla translucent bangs are preserved!
hairt_pair_additions=restore_vanilla_hairt_passes(
    bound, target_token, find_official, overrides_by_obj, coverage_by_obj, switchable,
)
bound.extend(hairt_pair_additions)

# When a raw TextureOverride guards `handling = skip` inside a switch branch (e.g.
# `if $gui03_ears == 0: handling = skip` on hair, or `if $swapkey3 == 0: handling = skip`
# on a cape), the complement switch states still draw the untouched vanilla mesh in-game.
# Emit a cloned official mesh bound to those complement switch conditions so default/other
# states do not disappear (e.g. bald head) and conditional-skip parts hide when skipped.
if use_efmi_switches:
    for cid, comp_entry in sorted(components.items()):
        fallback_conds = comp_entry.get('vanilla_fallback_conditions') or []
        if not fallback_conds:
            continue
        off = official_by_component.get(cid)
        if off is None:
            continue
        dup = off.copy()
        dup.data = off.data.copy()
        dup.name = f'C{cid}_vanilla_fallback_{off.name}'[:60]
        link_col = off.users_collection[0] if off.users_collection else bpy.context.scene.collection
        link_col.objects.link(dup)
        dup['efmi_component'] = cid
        dup['efmi_conditions'] = ' && '.join(fallback_conds)
        cond = draw_switch_conditions(dup, toggle_aliases, key_swaps)
        if not cond:
            bpy.data.objects.remove(dup, do_unlink=True)
            continue
        if cid not in recon_cids and use_efmi_materials and comp_entry.get('textures'):
            slot_idx = int(comp_entry.get('material_slot', 0))
            if slot_idx < len(dup.data.materials) and dup.data.materials[slot_idx] is not None:
                src_m = dup.data.materials[slot_idx]
                mat_spec, mat_warn = material_texture_overrides(comp_entry, src_m, mod_root, out)
                if mat_spec:
                    clone_m = src_m.copy()
                    clone_m.name = (src_m.name + '_EFMI_C' + str(cid))[:60]
                    for prop, path in mat_spec.items():
                        clone_m['eiem_texture.' + prop] = path
                    dup.data.materials[slot_idx] = clone_m
                    material_reports.append({
                        'object': dup.name, 'component': cid, 'material_slot': slot_idx,
                        'source_material': src_m.name, 'exported_material': clone_m.name,
                        'texture_overrides': mat_spec, 'ttl_transparent': False, 'warnings': mat_warn,
                    })
        dup.hide_render = False
        try: dup.hide_set(False)
        except Exception: pass
        switchable[dup.name] = cond
        bound.append(dup)
        print('VANILLA_FALLBACK_ADDED', dup.name, 'cid=%d' % cid, 'cond=%s' % (cond,))

switch_info=create_efmi_switch_collections(
    bound, switchable, use_efmi_color_switches, key_swaps, efmi_defaults,
    switch_overrides, addon.validate_switch_key, out.name,
) if use_efmi_switches else []

# Key-swap variables that gate exported components but produced no [KeySwitchN]:
# typically a switch whose only components redraw native geometry (EFF cannot
# toggle a native renderer), so the user can see why the key is missing.
switch_variables={str(item.get('variable')) for item in switch_info if isinstance(item,dict)}
used_switch_variables=set()
for component_entry in components.values():
    used_switch_variables.update(component_entry.get('switch_variables') or [])
switches_unmapped=sorted(
    variable for variable in key_swaps
    if variable in used_switch_variables and variable not in switch_variables
)
if switches_unmapped:
    print('SWITCHES_UNMAPPED',switches_unmapped,'(components draw native geometry only or were filtered)')

# Sanitize any unmapped vertex groups (groups not present in the shared armature,
# e.g. out-of-palette LOD1 or legacy slot indices) so EFF export_skin_binding
# never fails on stray unmapped groups.
skin_sanitized_reports=sanitize_vertex_groups(bound, arm, official_by_component)

# Nudge degenerate UV0 / zero-area triangles so upstream MikkTSpace tangent
# generation can always produce a usable tangent (see SnowShine / YV mods whose
# UV0 repeats identical coordinates on some corners).
degenerate_triangle_reports=repair_degenerate_triangles(bound)

# Components intercepted by EFMI but never redrawn are hidden replacements,
# EXCEPT CPU-posed pass-through components: those redraw the vanilla mesh
# unchanged (draw = from_caller) with only texture overrides, so hiding them
# would incorrectly erase body parts (e.g. eyebrows) the author never meant
# to remove.
failed_cids=set(int(x) for x in json_prop(bpy.context.scene,'efmi_failed_components_json',[]) if isinstance(x,(int,float)))
hidden_targets=collect_hidden_targets(mapped_cids, recon_cids, components, failed_cids, find_official)
passthrough_objects = []
occupied = {official_by_component[int(obj['efmi_component'])] for obj in bound}
occupied.update(hidden_targets)
if use_efmi_materials and slot_map.get('texture_sections'):
    for obj in sorted(bpy.context.scene.objects, key=lambda item: item.name):
        if obj.type != 'MESH' or obj in occupied or 'efmi_component' in obj:
            continue
        if not re.search(r'_lod0(?:_|$)', str(obj.data.get('eiem_asset', '')), re.I):
            continue
        modified = False
        for index, source in enumerate(tuple(slot.material for slot in obj.material_slots)):
            if source is None:
                continue
            overrides, warnings = {}, []
            apply_section_textures(source, overrides, warnings)
            if not overrides and not warnings:
                continue
            if overrides:
                clone = source.copy()
                clone.name = source.name + '_EFMI'
                for prop, path in overrides.items():
                    clone['eiem_texture.' + prop] = path
                if not modified and obj.data.users > 1:
                    obj.data = obj.data.copy()
                obj.data.materials[index] = clone
                modified = True
            material_reports.append(dict(object=obj.name, material_slot=index,
                                         source_material=source.name, exported_material=obj.data.materials[index].name,
                                         texture_overrides=overrides, warnings=warnings, passthrough=True))
        if modified:
            passthrough_objects.append(obj)
if use_efmi_materials:
    passthrough_seen = set(passthrough_objects)
    for cid, comp_entry in sorted(components.items()):
        if cid in recon_cids or not comp_entry.get('texture_only_passthrough') or not comp_entry.get('textures'):
            continue
        obj = official_by_component.get(cid)
        if obj is None or obj in occupied or obj in passthrough_seen:
            continue
        slot_idx = int(comp_entry.get('material_slot', 0))
        if slot_idx >= len(obj.material_slots) or obj.material_slots[slot_idx].material is None:
            continue
        source = obj.material_slots[slot_idx].material
        overrides, warnings = material_texture_overrides(comp_entry, source, mod_root, out)
        if not overrides:
            continue
        clone = source.copy()
        clone.name = (source.name + '_EFMI_C' + str(cid))[:60]
        for prop, path in overrides.items():
            clone['eiem_texture.' + prop] = path
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        obj.data.materials[slot_idx] = clone
        passthrough_objects.append(obj)
        passthrough_seen.add(obj)
        material_reports.append(dict(object=obj.name, component=cid, material_slot=slot_idx,
                                     source_material=source.name, exported_material=clone.name,
                                     texture_overrides=overrides, warnings=warnings, passthrough=True))
export_objects=bound+hidden_targets+passthrough_objects
for obj in bound:
    if not obj.data.shape_keys:
        continue
    addon.sync_new_shape_controls(obj)
    for control in obj.data.eiem_shape_controls:
        variable = obj.get('efmi_shapekey_' + control.shape + '_variable')
        if variable and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', variable):
            control.variable = '$efmi_shape_' + variable.lower()
            control.label = variable
            value = efmi_defaults.get('$' + variable)
            if value is not None and control.minimum <= value <= control.maximum:
                control.default = value
                control.automatic = False
if not export_objects:
    raise RuntimeError('no exportable EFMI objects: every reconstructed component was unmapped (%s) or filtered as unmodified (%s)'%(skipped_unmapped_components,[x['target_token'] for x in skipped_unmodified_targets]))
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
        raise ValueError(tr('export.errors.invalid_author_material_slot'))
    return author_slot

def scoped_shared_candidates(armature):
    if current_source_object is not None:
        return object_bone_source_catalog(current_source_object, arm, addon, slot_donors)
    return original_shared_candidates(armature)

def scoped_export_skin_binding(obj,armature,source_vertices,skin_cache=None,*,independent=False):
    global current_source_object
    context=addon._skin_export_context(armature,skin_cache)
    context.pop('candidates',None)
    current_source_object=obj
    try:
        kwargs={}
        if 'independent' in inspect.signature(original_export_skin_binding).parameters:
            kwargs['independent']=independent
        return original_export_skin_binding(obj,armature,source_vertices,skin_cache,**kwargs)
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
texture_variant_reports=[]
if use_efmi_switches and slot_map.get('texture_variants'):
    try:
        from studio.pipeline.efmi.texture_variants import apply_texture_variants
        texture_variant_reports=apply_texture_variants(
            Path(out), slot_map['texture_variants'], Path(slot_map.get('source_package') or ''), mod_root)
        print('TEXTURE_VARIANTS',len(texture_variant_reports),
              [(row.get('variable'),row.get('switch'),row.get('key'),row.get('parts')) for row in texture_variant_reports])
    except Exception as exc:
        print('TEXTURE_VARIANTS_FAILED',exc)
material_repairs={'clone_files':0,'hair_materials':{'sections':0,'materials':0}}
try:
    from studio.pipeline.efmi.texture_variants import repair_hair_materials, repair_material_clone_files
    material_repairs['clone_files']=repair_material_clone_files(Path(out))
    material_repairs['hair_materials']=repair_hair_materials(Path(out))
    print('MATERIAL_REPAIRS',material_repairs)
except Exception as exc:
    print('MATERIAL_REPAIRS_FAILED',exc)
from studio.pipeline.efmi.packed_shapes import bind_interpolated_channels
from EFF_Blender import eiem_format
interpolated = {name for obj in bound for name in json_prop(obj, 'efmi_interpolated_channels', [])}
bind_interpolated_channels(out, interpolated, eiem_format.read_format3_mesh_resource)
report={'bone_slot_map':str(map_path),'bindings':bindings,'material_assignments':material_reports,'transcoded_dds':_TRANSCODED_REPORT,'channel_transfers':channel_transfer_reports,'auto_ttl_donor':auto_ttl_donor_info,'skipped_unmodified_targets':skipped_unmodified_targets,'skipped_unmapped_components':skipped_unmapped_components,'degenerate_triangles_repaired':degenerate_triangle_reports,'hidden_targets':[o.name for o in hidden_targets],'switches':switch_info,'switches_unmapped':switches_unmapped,'texture_variants':texture_variant_reports,'material_repairs':material_repairs,'export':{k:result.get(k) for k in ('meshes','materials','textures','effects','exportSeconds')},'lod_levels':lod_levels,'efmi_materials':use_efmi_materials,'efmi_switches':use_efmi_switches,'output':str(out)}
if report_path:
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('DONE')
