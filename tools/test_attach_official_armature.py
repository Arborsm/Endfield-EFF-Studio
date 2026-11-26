"""Attach the official zhuangfy EFF armature to reconstructed EFMI meshes and measure rest-pose deformation.

Run:
blender -b -noaudio zhuangfangyi_reconstructed_named_bones.blend --python test_attach_official_armature.py -- <eff_package> <out_report> [out_blend]
"""
import bpy, json, sys, time
from pathlib import Path
import numpy as np
from mathutils import kdtree

argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
if len(argv)<2: raise SystemExit('usage: test_attach_official_armature.py -- <eff_package> <out_report> [out_blend]')
package=Path(argv[0]); report_path=Path(argv[1]); out_blend=Path(argv[2]) if len(argv)>2 else None
start=time.time()

reconstruction_objects={o.name:o for o in list(bpy.data.objects) if o.type=='MESH' and o.name.startswith(('C0_','C1_','C2_','C3_','C4_','C5_','C6_','C7_','C8_'))}
print('RECON_OBJECTS',len(reconstruction_objects))

# Import official source package into the reconstruction scene.
bpy.ops.eiem.import_package(directory=str(package), clean=False, include_physics=False)
armatures=[o for o in bpy.data.objects if o.type=='ARMATURE']
if len(armatures)!=1:
    raise RuntimeError('expected one official armature, got %d'%len(armatures))
armature=armatures[0]
print('ARMATURE',armature.name,'bones',len(armature.data.bones))
bone_names={b.name for b in armature.data.bones}

def world_positions(obj):
    dg=bpy.context.evaluated_depsgraph_get()
    ev=obj.evaluated_get(dg)
    me=ev.data
    arr=np.empty(len(me.vertices)*3,dtype=np.float32)
    me.vertices.foreach_get('co',arr)
    arr=arr.reshape(-1,3)
    mw=np.array(obj.matrix_world,dtype=np.float32)
    xyz=arr[:,:3] @ mw[:3,:3].T + mw[:3,3]
    return xyz

def mesh_objects_by_token(token):
    return [o for o in bpy.data.objects if o.type=='MESH' and token.lower() in o.name.lower()]

results=[]
missing_report={}
comparison_report=[]

# Compare exact/base components before adding modifiers.
pairs=[
    ('C1_','hair_01_lod0'),
    ('C3_','face_01_lod0'),
    ('C5_','eyebrow_01_lod0'),
    ('C6_','iris_01_lod0'),
    ('C7_','eyeshadow_01_lod0'),
]
for efmi_prefix, official_token in pairs:
    ef=next((o for o in reconstruction_objects.values() if o.name.startswith(efmi_prefix)),None)
    off=next((o for o in mesh_objects_by_token(official_token) if o not in reconstruction_objects.values()),None)
    if not ef or not off:
        comparison_report.append({'efmi_prefix':efmi_prefix,'official_token':official_token,'error':'missing object'})
        continue
    ep=world_positions(ef); op=world_positions(off)
    tree=kdtree.KDTree(len(op))
    for i,p in enumerate(op): tree.insert(tuple(p),i)
    tree.balance()
    dists=[]
    for p in ep[::max(1,len(ep)//5000)]:
        _co,_idx,dist=tree.find(tuple(p))
        dists.append(dist)
    arr=np.array(dists)
    comparison_report.append({
        'efmi':ef.name,'official':off.name,'efmi_vertices':len(ep),'official_vertices':len(op),
        'sample_count':len(dists),'nearest_mean':float(arr.mean()),'nearest_p50':float(np.percentile(arr,50)),
        'nearest_p95':float(np.percentile(arr,95)),'nearest_max':float(arr.max()),
    })

for obj in reconstruction_objects.values():
    # Make evaluation deterministic even for hidden variants.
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
    results.append({
        'object':obj.name,'vertices':len(before),'vertex_groups':len(vgroups),'missing_bones':len(missing),
        'mean_displacement':float(delta.mean()),'p95_displacement':float(np.percentile(delta,95)),
        'max_displacement':float(delta.max()),
    })
    print('DEFORM',obj.name,'mean',delta.mean(),'p95',np.percentile(delta,95),'max',delta.max())

report={
    'package':str(package),'armature':armature.name,'bone_count':len(armature.data.bones),
    'reconstruction_objects':len(reconstruction_objects),'missing_vertex_group_bones':missing_report,
    'official_geometry_nearest_comparison':comparison_report,
    'armature_rest_deformation':results,
    'elapsed_seconds':time.time()-start,
}
report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('WROTE',report_path)
if out_blend:
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print('SAVED',out_blend)
