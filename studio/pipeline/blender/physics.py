"""Attach official source Physics to an existing conversion blend.

Run:
blender -b -noaudio input.blend --python studio/pipeline/blender/physics.py -- <components.json> <out_blend>
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.pipeline.blender.runtime import ensure_eff_addon  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Import native EFF physics groups and convert them to authoring groups."""
    import bpy

    ensure_eff_addon()

    if argv is None:
        args = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
    else:
        args = list(argv)
    if len(args) < 2:
        raise SystemExit(
            'usage: studio/pipeline/blender/physics.py -- '
            '<components.json> <out_blend>'
        )
    source_file = Path(args[0]).resolve()
    out_blend = Path(args[1]).resolve()

    import EFF_Blender.eiem_physics_authoring as author
    import EFF_Blender.eiem_physics_native as native
    import EFF_Blender.eiem_physics_source as source

    armatures = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    if len(armatures) != 1:
        raise RuntimeError(
            f'expected exactly one armature, got {len(armatures)}'
        )
    rig = armatures[0]
    rig.hide_set(False)
    bpy.context.view_layer.update()

    rig, made = native.import_source(source_file, rig)
    lookup = native.rig_paths(rig)
    native_groups = [o for o in made if o.eiem_physics.kind == 'NATIVE_GROUP']
    converted: list[dict[str, Any]] = []
    skipped_colliders: dict[str, list[str]] = {}
    for native_group in native_groups:
        payload = native.snapshot(native_group)
        component = native.record(native_group)
        paths = source.group_transform_paths(payload, component)
        missing = [path for path in paths if path not in lookup]
        if missing:
            raise RuntimeError(
                f'{native_group.name} missing rig bones: {missing[:5]}'
            )
        selection = [lookup[path] for path in paths]
        group = author.create_group(
            rig,
            selection,
            native_group.eiem_physics.label or native_group.name,
            template=native_group,
        )
        for ref in native_group.eiem_physics.colliders:
            collider = ref.object
            if (
                collider is None
                or collider.eiem_physics.kind != 'NATIVE_COLLIDER'
            ):
                continue
            geometry = source.collider_geometry(native.current_record(collider))
            if geometry['shape'] == 'PLANE':
                skipped_colliders.setdefault(native_group.name, []).append(
                    collider.name
                )
                continue
            group.eiem_physics.colliders.add().object = collider
        # Keep source components as reference but hide them from normal viewport
        # work.
        native_group.hide_set(True)
        converted.append({
            'native_group': native_group.name,
            'author_group': group.name,
            'nodes': len(group.eiem_physics.nodes),
            'colliders': len(group.eiem_physics.colliders),
            'paths': paths,
        })
        print(
            'CONVERTED',
            native_group.name,
            '->',
            group.name,
            'nodes',
            len(group.eiem_physics.nodes),
            'colliders',
            len(group.eiem_physics.colliders),
        )

    report = {
        'source': str(source_file),
        'rig': rig.name,
        'native_made': [(o.name, o.eiem_physics.kind) for o in made],
        'converted': converted,
        'skipped_plane_colliders': skipped_colliders,
    }
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print('PHYSICS_REPORT ' + json.dumps(report, ensure_ascii=False))
    print('SAVED', out_blend)
    return 0


if __name__ == '__main__':
    main()
