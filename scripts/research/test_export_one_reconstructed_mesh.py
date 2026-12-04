"""Minimal conversion-chain test: metadata-bind one EFMI mesh and export Format 3."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys


def main(argv: list[str] | None = None) -> int:
    """Bind one reconstructed EFMI mesh to an official mesh and export."""
    import bpy
    import EFF_Blender.eiem_blender_addon as addon

    if argv is None:
        args = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
    else:
        args = list(argv)
    if len(args) < 2:
        raise SystemExit(
            'usage: scripts/research/test_export_one_reconstructed_mesh.py -- '
            '<output_dir> <efmi_prefix> [official_token]'
        )
    out = Path(args[0]).resolve()
    prefix = args[1]
    token = args[2] if len(args) > 2 else 'face_01_lod0'

    ef = next(
        (
            o
            for o in bpy.data.objects
            if o.type == 'MESH' and o.name.startswith(prefix)
        ),
        None,
    )
    off = next(
        (
            o
            for o in bpy.data.objects
            if o.type == 'MESH'
            and token.lower() in o.name.lower()
            and o != ef
        ),
        None,
    )
    arm = next(
        (o for o in bpy.data.objects if o.type == 'ARMATURE'), None
    )
    if not ef or not off or not arm:
        raise RuntimeError(
            f'missing objects: ef={bool(ef)} off={bool(off)} arm={bool(arm)}'
        )
    print('TEST_PAIR', ef.name, '=>', off.name)

    copy_keys = (
        'eiem_section',
        'eiem_source',
        'eiem_asset',
        'eiem_target_path',
        'eiem_target_asset',
        'eiem_coordinate_space',
    )
    for key in list(ef.data.keys()):
        if key.startswith('eiem_') or key.startswith('author_'):
            del ef.data[key]
    for key in copy_keys:
        if key in off.data:
            ef.data[key] = off.data[key]
    if ef.data.uv_layers:
        ef.data.uv_layers[0].name = 'UV0'

    for key in list(ef.keys()):
        if key.startswith('eiem_'):
            del ef[key]
    for key in off.keys():
        if key.startswith('eiem_'):
            ef[key] = off[key]

    while len(ef.data.materials):
        ef.data.materials.pop(index=0)
    for slot in off.material_slots:
        ef.data.materials.append(slot.material)
    for poly in ef.data.polygons:
        poly.material_index = 0

    mod = ef.modifiers.get('EFF Armature') or ef.modifiers.new(
        'EFF Armature', 'ARMATURE'
    )
    mod.object = arm
    ef.hide_render = False
    try:
        ef.hide_set(False)
    except RuntimeError:
        pass

    if out.exists():
        shutil.rmtree(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    print('EXPORT_DEST', out)
    print('DATA_META', {k: ef.data.get(k) for k in copy_keys})
    print(
        'OBJ_RENDER',
        ef.get('eiem_render_asset'),
        ef.get('eiem_author_package'),
    )
    result = addon.export_package(
        out,
        mesh_objects=[ef],
        armatures=[],
        physics_objects=[],
        lod_levels=[0],
        include_switches=False,
        effect_roots=[],
    )
    print(
        'EXPORT_RESULT',
        {
            k: result.get(k)
            for k in (
                'meshes',
                'materials',
                'textures',
                'effects',
                'exportSeconds',
            )
        },
    )
    print('DONE')
    return 0


if __name__ == '__main__':
    main()
