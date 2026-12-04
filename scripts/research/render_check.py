"""Render front, back, and side Workbench check PNGs for a `.blend` file."""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Any


def _look_at(obj: Any, target: Any) -> None:
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()


def main(argv: list[str] | None = None) -> int:
    """Open ``blend`` and render front/back/side PNG views into ``outdir``."""
    import bpy
    from mathutils import Vector

    if argv is None:
        args = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
    else:
        args = list(argv)
    if len(args) < 2:
        raise SystemExit(
            'usage: scripts/research/render_check.py -- <blend> <outdir>'
        )
    blend = Path(args[0])
    outdir = Path(args[1])
    outdir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_WORKBENCH'
    scene.display.shading.light = 'STUDIO'
    scene.display.shading.color_type = 'TEXTURE'
    scene.display.shading.show_shadows = True
    scene.display.shading.show_cavity = True
    scene.render.resolution_x = 700
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'

    # Visible objects only; variants hidden in the reconstruction stay hidden.
    objs = [
        o for o in scene.objects if o.type == 'MESH' and not o.hide_get()
    ]
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    for obj in objs:
        for corner in obj.bound_box:
            world = obj.matrix_world @ Vector(corner)
            mins.x = min(mins.x, world.x)
            mins.y = min(mins.y, world.y)
            mins.z = min(mins.z, world.z)
            maxs.x = max(maxs.x, world.x)
            maxs.y = max(maxs.y, world.y)
            maxs.z = max(maxs.z, world.z)
    center = (mins + maxs) / 2
    size = max((maxs - mins).length, 0.1)
    print(
        'BOUNDS',
        tuple(mins),
        tuple(maxs),
        'center',
        tuple(center),
        'visible',
        len(objs),
    )

    cam_data = bpy.data.cameras.new('CheckCamera')
    cam = bpy.data.objects.new('CheckCamera', cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam_data.lens = 52
    for label, offset in {
        'front': Vector((0, -2.75, 0.25)),
        'back': Vector((0, 2.75, 0.25)),
        'side': Vector((2.75, 0, 0.25)),
    }.items():
        cam.location = center + offset * size
        _look_at(cam, center)
        scene.render.filepath = str(outdir / f'{label}.png')
        bpy.ops.render.render(write_still=True)
        print('RENDERED', scene.render.filepath)
    return 0


if __name__ == '__main__':
    main()
