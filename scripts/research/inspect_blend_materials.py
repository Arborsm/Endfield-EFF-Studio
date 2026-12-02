"""Inspect materials, image texture nodes, and mesh material slots in a `.blend`."""
from __future__ import annotations


def main() -> int:
    """Print material, image, and object material-slot summaries."""
    import bpy

    print('MATERIALS', len(bpy.data.materials))
    for mat in bpy.data.materials:
        nodes = (
            list(mat.node_tree.nodes)
            if mat.use_nodes and mat.node_tree
            else []
        )
        imgs = []
        for node in nodes:
            if node.bl_idname == 'ShaderNodeTexImage' and node.image:
                imgs.append((
                    node.image.name,
                    node.image.filepath,
                    node.image.packed_file is not None,
                    node.image.size[:],
                ))
        print('MAT', mat.name, 'users', mat.users, 'images', imgs)
    print('IMAGES', len(bpy.data.images))
    for im in bpy.data.images:
        print(
            'IMG',
            im.name,
            im.filepath,
            'packed',
            im.packed_file is not None,
            'size',
            tuple(im.size),
        )
    print('OBJECT_MATS')
    for obj in bpy.data.objects:
        if obj.type == 'MESH':
            print(
                obj.name,
                [
                    ms.material.name if ms.material else None
                    for ms in obj.material_slots
                ],
            )
    return 0


if __name__ == '__main__':
    main()
