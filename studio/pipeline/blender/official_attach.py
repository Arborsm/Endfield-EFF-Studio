"""Import an official EFF package into a reconstructed EFMI scene and attach its armature.

Run:
blender -b input.blend -noaudio --python import_official_and_attach.py -- <eff_package> <bone_slot_map_json> <out_report> [out_blend]
"""
import bpy, json, sys, time, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import numpy as np
from mathutils import kdtree
from studio.pipeline.blender.runtime import ensure_eff_addon

ensure_eff_addon()

argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
if len(argv)<3: raise SystemExit('usage: import_official_and_attach.py -- <eff_package> <bone_slot_map_json> <out_report> [out_blend]')
package=Path(argv[0]); map_path=Path(argv[1]); report_path=Path(argv[2]); out_blend=Path(argv[3]) if len(argv)>3 else None
slot_map=json.loads(map_path.read_text(encoding='utf-8'))
components={int(k):v for k,v in slot_map['components'].items()}
start=time.time()

recon={o.name:o for o in list(bpy.data.objects) if o.type=='MESH' and 'efmi_component' in o}
print('RECON_OBJECTS',len(recon))
bpy.ops.eiem.import_package(directory=str(package), clean=False, include_physics=False)
armatures=[o for o in bpy.data.objects if o.type=='ARMATURE']
if len(armatures)!=1:
    raise RuntimeError('expected one official armature, got %d'%len(armatures))
armature=armatures[0]
bone_names={b.name for b in armature.data.bones}
print('ARMATURE',armature.name,'bones',len(bone_names))

def world_positions(obj):
    dg=bpy.context.evaluated_depsgraph_get()
    ev=obj.evaluated_get(dg)
    me=ev.data
    arr=np.empty(len(me.vertices)*3,dtype=np.float32)
    me.vertices.foreach_get('co',arr)
    arr=arr.reshape(-1,3)
    mw=np.array(obj.matrix_world,dtype=np.float32)
    return arr[:,:3] @ mw[:3,:3].T + mw[:3,3]

def mesh_objects_by_token(token):
    return [o for o in bpy.data.objects if o.type=='MESH' and token.lower() in o.name.lower()]

results=[]; missing_report={}; comparisons=[]
for cid,entry in sorted(components.items()):
    token=Path(entry['mesh']).stem
    officials=[o for o in mesh_objects_by_token(token) if o.name not in recon]
    if not officials:
        comparisons.append({'component':cid,'official_token':token,'error':'missing official object'})
        continue
    off=officials[0]
    # Use the first reconstructed object for the component only as a coarse geometry check.
    ef=next((o for o in recon.values() if int(o.get('efmi_component',-1))==cid),None)
    if not ef:
        continue
    ep=world_positions(ef); op=world_positions(off)
    sample=min(3000,len(ep))
    if len(op) and sample:
        tree=kdtree.KDTree(len(op))
        for i,p in enumerate(op): tree.insert(tuple(p),i)
        tree.balance()
        step=max(1,len(ep)//sample)
        dists=[tree.find(tuple(p))[2] for p in ep[::step]]
        arr=np.array(dists)
        comparisons.append({'component':cid,'efmi':ef.name,'official':off.name,'efmi_vertices':len(ep),'official_vertices':len(op),'nearest_mean':float(arr.mean()),'nearest_p50':float(np.percentile(arr,50)),'nearest_p95':float(np.percentile(arr,95)),'nearest_max':float(arr.max())})

for obj in recon.values():
    try: obj.hide_set(False)
    except Exception: pass
    vgroups=[g.name for g in obj.vertex_groups]
    missing=sorted(set(vgroups)-bone_names)
    if missing: missing_report[obj.name]=missing
    before=world_positions(obj)
    mod=obj.modifiers.get('EFF Armature') or obj.modifiers.new('EFF Armature','ARMATURE')
    mod.object=armature
    mod.use_deform_preserve_volume=False
    bpy.context.view_layer.update()
    after=world_positions(obj)
    delta=np.linalg.norm(after-before,axis=1)
    results.append({'object':obj.name,'component':int(obj['efmi_component']),'vertices':len(before),'vertex_groups':len(vgroups),'missing_bones':len(missing),'mean_displacement':float(delta.mean()),'p95_displacement':float(np.percentile(delta,95)),'max_displacement':float(delta.max())})
    print('DEFORM',obj.name,'mean',delta.mean(),'p95',np.percentile(delta,95),'max',delta.max())

report={'package':str(package),'bone_slot_map':str(map_path),'armature':armature.name,'bone_count':len(armature.data.bones),'reconstruction_objects':len(recon),'missing_vertex_group_bones':missing_report,'official_geometry_nearest_comparison':comparisons,'armature_rest_deformation':results,'elapsed_seconds':time.time()-start}
report_path.parent.mkdir(parents=True,exist_ok=True)
report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('WROTE',report_path)
if out_blend:
    out_blend.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend),check_existing=False)
    print('SAVED',out_blend)
