"""Minimal conversion-chain test: metadata-bind one reconstructed EFMI mesh and export it as Format 3."""
import bpy, sys, shutil
from pathlib import Path

argv=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
if len(argv)<2: raise SystemExit('usage: test_export_one_reconstructed_mesh.py -- <output_dir> <efmi_prefix> [official_token]')
out=Path(argv[0]).resolve(); prefix=argv[1]; token=argv[2] if len(argv)>2 else 'face_01_lod0'

import EFF_Blender.eiem_blender_addon as addon

ef=next((o for o in bpy.data.objects if o.type=='MESH' and o.name.startswith(prefix)),None)
off=next((o for o in bpy.data.objects if o.type=='MESH' and token.lower() in o.name.lower() and o!=ef),None)
arm=next((o for o in bpy.data.objects if o.type=='ARMATURE'),None)
if not ef or not off or not arm: raise RuntimeError('missing objects: ef=%s off=%s arm=%s'%(bool(ef),bool(off),bool(arm)))
print('TEST_PAIR',ef.name,'=>',off.name)

# Mesh identity metadata: only identity/coordinate fields. Geometry-channel
# provenance is deliberately not copied because the reconstructed mesh does
# not yet carry the same UVZW/source-normal attributes as the official mesh.
for key in list(ef.data.keys()):
    if key.startswith('eiem_') or key.startswith('author_'):
        del ef.data[key]
for key in ('eiem_section','eiem_source','eiem_asset','eiem_target_path','eiem_target_asset','eiem_coordinate_space'):
    if key in off.data:
        ef.data[key]=off.data[key]
# Exporter/channel fallback expects the primary layer either as first unnamed
# layer or UV0. Use the conventional EFF name.
if ef.data.uv_layers:
    ef.data.uv_layers[0].name='UV0'

# Renderer/source metadata lives on Object. Copy the complete official binding
# so bone palette hashes, bindposes, source candidates and prefab identity are available.
for key in list(ef.keys()):
    if key.startswith('eiem_'):
        del ef[key]
for key in off.keys():
    if key.startswith('eiem_'):
        ef[key]=off[key]

# Use the official material set for the initial pipeline test. EFMI texture
# replacement is a later conversion step; this test isolates geometry/skin export.
while len(ef.data.materials):
    ef.data.materials.pop(index=0)
for slot in off.material_slots:
    ef.data.materials.append(slot.material)
for poly in ef.data.polygons:
    poly.material_index=0

# Ensure armature binding points to the imported official rig.
mod=ef.modifiers.get('EFF Armature') or ef.modifiers.new('EFF Armature','ARMATURE')
mod.object=arm
ef.hide_render=False
try: ef.hide_set(False)
except Exception: pass

if out.exists(): shutil.rmtree(out)
out.parent.mkdir(parents=True,exist_ok=True)
print('EXPORT_DEST',out)
print('DATA_META',{k:ef.data.get(k) for k in ('eiem_section','eiem_source','eiem_asset','eiem_target_path','eiem_target_asset','eiem_coordinate_space')})
print('OBJ_RENDER',ef.get('eiem_render_asset'),ef.get('eiem_author_package'))
result=addon.export_package(out, mesh_objects=[ef], armatures=[], physics_objects=[], lod_levels=[0], include_switches=False, effect_roots=[])
print('EXPORT_RESULT',{k:result.get(k) for k in ('meshes','materials','textures','effects','exportSeconds')})
print('DONE')
