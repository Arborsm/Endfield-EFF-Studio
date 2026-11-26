import bpy
print('MATERIALS', len(bpy.data.materials))
for m in bpy.data.materials:
    nodes=list(m.node_tree.nodes) if m.use_nodes and m.node_tree else []
    imgs=[]
    for n in nodes:
        if n.bl_idname=='ShaderNodeTexImage' and n.image:
            imgs.append((n.image.name,n.image.filepath,n.image.packed_file is not None,n.image.size[:]))
    print('MAT',m.name,'users',m.users,'images',imgs)
print('IMAGES',len(bpy.data.images))
for im in bpy.data.images:
    print('IMG',im.name,im.filepath,'packed',im.packed_file is not None,'size',tuple(im.size))
print('OBJECT_MATS')
for o in bpy.data.objects:
    if o.type=='MESH': print(o.name,[ms.material.name if ms.material else None for ms in o.material_slots])
