"""Smoke-test an exported EFF package by importing it with the official addon.

Run:
blender -b --factory-startup -noaudio --python verify_eff_import.py -- <package_dir> <out_json>
"""
import bpy, json, sys, time
from pathlib import Path
from mathutils import Vector

argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
if len(argv)<2: raise SystemExit('usage: verify_eff_import.py -- <package_dir> <out_json>')
package=Path(argv[0]); out=Path(argv[1]); start=time.time()
r=bpy.ops.eiem.import_package(directory=str(package), clean=False, include_physics=False)
objects=[]
for obj in bpy.data.objects:
    if obj.type!='MESH': continue
    obj_eval=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me=obj_eval.data
    me.calc_loop_triangles()
    dims=list(obj_eval.dimensions)
    objects.append({
        'name':obj.name,'vertices':len(me.vertices),'triangles':len(me.loop_triangles),
        'dimensions':dims,'vertex_groups':len(obj.vertex_groups),
        'materials':[s.material.name if s.material else None for s in obj.material_slots],
        'eiem_section':obj.data.get('eiem_section'),'eiem_target_asset':obj.data.get('eiem_target_asset'),
        'hide_render':bool(obj.hide_render),
    })
armatures=[{'name':o.name,'bones':len(o.data.bones)} for o in bpy.data.objects if o.type=='ARMATURE']
report={'package':str(package),'import_result':list(r),'objects':objects,'armatures':armatures,'counts':{'meshes':len(objects),'armatures':len(armatures),'materials':len(bpy.data.materials),'images':len(bpy.data.images)},'elapsed_seconds':time.time()-start}
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('IMPORT_RESULT',r,'meshes',len(objects),'armatures',len(armatures),'materials',len(bpy.data.materials),'images',len(bpy.data.images))
print('WROTE',out)
