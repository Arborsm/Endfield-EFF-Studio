import bpy,json
for o in bpy.data.objects:
    if o.type=='MESH' and 'efmi_component' in o:
        names=[g.name for g in o.vertex_groups]
        print(o.name,'component',o['efmi_component'],'groups',len(names),'sample',names[:20])
        mp=o.get('eiem_vertex_group_bone_paths_json','')
        print(' pathmap_len',len(json.loads(mp)) if mp else 0)
