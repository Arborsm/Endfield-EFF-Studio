"""Rename numeric EFMI merged-skeleton vertex groups to real bone leaf names.

Writes a new .blend; does not overwrite the geometry-only reconstruction.
Run:
blender -b input.blend --python apply_bone_names.py -- bone-map.json output.blend
"""
import bpy, sys, json
from pathlib import Path

argv=sys.argv[sys.argv.index('--')+1:]
map_path=Path(argv[0]); out_path=Path(argv[1])
slot_map=json.loads(map_path.read_text(encoding='utf-8'))
components={int(k):v for k,v in slot_map['components'].items()}
renamed_objects=0; renamed_groups=0; warnings=[]
for obj in bpy.data.objects:
    if obj.type!='MESH' or 'efmi_component' not in obj: continue
    cid=int(obj['efmi_component'])
    comp=components.get(cid)
    if not comp:
        warnings.append(f'{obj.name}: no component mapping for {cid}'); continue
    off=int(comp['offset']); count=int(comp['count'])
    slots=comp['slots']
    group_paths={}; used_paths=set(); bad=[]
    # Build the complete source compact palette in local slot order for future EFF binding.
    palette=['']*count
    for global_slot,info in slots.items():
        local=int(info['local_index'])
        if 0<=local<count: palette[local]=info['path']
    # Merged Skeleton slots are global: a component may reference bones from
    # another component's palette segment (for example cloth using body bones).
    global_slots={}
    slot_component={}
    for component_id,ce in components.items():
        global_slots.update(ce['slots'])
        for global_slot in ce['slots']:
            slot_component[str(global_slot)]=component_id
    group_slots={}; group_components={}
    for group in list(obj.vertex_groups):
        if not group.name.startswith('vg_'): continue
        try: slot=int(group.name[3:])
        except ValueError: continue
        info=global_slots.get(str(slot))
        if not info:
            bad.append(group.name); continue
        leaf=info['leaf']
        # Blender group names are shared per object. If a leaf collision ever occurs,
        # keep the first plain name and suffix later ones deterministically.
        name=leaf
        if name in group_paths and group_paths[name]!=info['path']:
            n=2
            while f'{leaf}.{n:03d}' in group_paths: n+=1
            name=f'{leaf}.{n:03d}'
        group.name=name
        group_paths[name]=info['path']
        group_slots[name]=slot
        group_components[name]=slot_component.get(str(slot),cid)
        used_paths.add(info['path'])
        renamed_groups+=1
    if bad:
        warnings.append(f'{obj.name}: slots outside component range: {bad}')
    obj['efmi_merged_skeleton_offset']=off
    obj['efmi_merged_skeleton_count']=count
    obj['eiem_bone_paths_json']=json.dumps(palette,separators=(',',':'))
    obj['eiem_vertex_group_bone_paths_json']=json.dumps(group_paths,separators=(',',':'))
    obj['efmi_vertex_group_bone_slots_json']=json.dumps(group_slots,separators=(',',':'))
    obj['efmi_vertex_group_bone_components_json']=json.dumps(group_components,separators=(',',':'))
    obj['reconstruction_status']='geometry_uv_normals_named_vertex_groups_no_armature'
    renamed_objects+=1
bpy.context.scene['efmi_bone_slot_map']=str(map_path)
bpy.context.scene['reconstruction_bone_mapping']='numeric merged slots mapped to official EFF bone paths; armature not created yet'
out_path.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(out_path),check_existing=False)
print(f'RENAMED objects={renamed_objects} groups={renamed_groups} output={out_path}')
for w in warnings: print('WARNING',w)
