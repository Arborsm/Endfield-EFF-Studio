import bpy, json, sys
from pathlib import Path
from mathutils import Vector

argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
if len(argv)<1: raise SystemExit('usage: inspect_blend_scene.py -- <out_json> [eff_package]')
out=Path(argv[0])

def box(points):
    xs=[p.x for p in points]; ys=[p.y for p in points]; zs=[p.z for p in points]
    return {'min':[min(xs),min(ys),min(zs)],'max':[max(xs),max(ys),max(zs)],'center':[(min(xs)+max(xs))/2,(min(ys)+max(ys))/2,(min(zs)+max(zs))/2], 'size':[max(xs)-min(xs),max(ys)-min(ys),max(zs)-min(zs)]}

rows=[]
for obj in bpy.data.objects:
    if obj.type!='MESH': continue
    obj_eval=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me=obj_eval.data
    me.calc_loop_triangles()
    world=[obj.matrix_world @ v.co for v in me.vertices]
    local=[v.co for v in me.vertices]
    rows.append({
        'name':obj.name,
        'collection':obj.users_collection[0].name if obj.users_collection else '',
        'vertices':len(me.vertices),'polygons':len(me.polygons),'triangles':len(me.loop_triangles),
        'dimensions':list(obj.dimensions),'local_bbox':box(local),'world_bbox':box(world),
        'vertex_groups':[g.name for g in obj.vertex_groups],
        'vertex_group_count':len(obj.vertex_groups),
        'materials':[s.material.name if s.material else None for s in obj.material_slots],
        'modifiers':[(m.type,m.name) for m in obj.modifiers],
        'custom':{k:obj.get(k) for k in obj.keys() if k.startswith(('efmi_','eiem_')) and not k.endswith('_json')},
        'hide':bool(obj.hide_get()),'hide_render':bool(obj.hide_render),
    })
arm=[]
for obj in bpy.data.objects:
    if obj.type!='ARMATURE': continue
    arm.append({'name':obj.name,'bones':len(obj.data.bones),'bone_sample':[b.name for b in obj.data.bones[:20]],'dimensions':list(obj.dimensions)})
result={'objects':rows,'armatures':arm,'counts':{'mesh_objects':len(rows),'armatures':len(arm),'materials':len(bpy.data.materials),'images':len(bpy.data.images)}}
out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print('WROTE',out,'objects',len(rows),'armatures',len(arm))
