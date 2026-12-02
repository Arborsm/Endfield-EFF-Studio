"""Inspect named vertex groups and bone-path mappings on EFMI meshes in Blender."""
from __future__ import annotations

import json


def main() -> int:
    """Print vertex group names and ``eiem_vertex_group_bone_paths_json`` counts."""
    import bpy

    for obj in bpy.data.objects:
        if obj.type == 'MESH' and 'efmi_component' in obj:
            names = [g.name for g in obj.vertex_groups]
            print(
                obj.name,
                'component',
                obj['efmi_component'],
                'groups',
                len(names),
                'sample',
                names[:20],
            )
            mp = obj.get('eiem_vertex_group_bone_paths_json', '')
            print(' pathmap_len', len(json.loads(mp)) if mp else 0)
    return 0


if __name__ == '__main__':
    main()
