"""Attach the official Zhuang Fangyi EFF armature and measure rest-pose deformation.

Run:
blender -b -noaudio zhuangfangyi_reconstructed_named_bones.blend --python scripts/research/test_attach_official_armature.py -- <eff_package> <out_report> [out_blend]
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np


def _world_positions(bpy: Any, obj: Any) -> np.ndarray:
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.data
    arr = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get('co', arr)
    arr = arr.reshape(-1, 3)
    mw = np.array(obj.matrix_world, dtype=np.float32)
    return arr[:, :3] @ mw[:3, :3].T + mw[:3, 3]


def _mesh_objects_by_token(bpy: Any, token: str) -> list[Any]:
    lowered = token.lower()
    return [
        o
        for o in bpy.data.objects
        if o.type == 'MESH' and lowered in o.name.lower()
    ]


def main(argv: list[str] | None = None) -> int:
    """Import the official EFF package and measure rest-pose deformation."""
    import bpy
    from mathutils import kdtree

    if argv is None:
        args = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
    else:
        args = list(argv)
    if len(args) < 2:
        raise SystemExit(
            'usage: scripts/research/test_attach_official_armature.py -- '
            '<eff_package> <out_report> [out_blend]'
        )
    package = Path(args[0])
    report_path = Path(args[1])
    out_blend = Path(args[2]) if len(args) > 2 else None
    start = time.time()

    prefixes = ('C0_', 'C1_', 'C2_', 'C3_', 'C4_', 'C5_', 'C6_', 'C7_', 'C8_')
    reconstruction_objects = {
        o.name: o
        for o in list(bpy.data.objects)
        if o.type == 'MESH' and o.name.startswith(prefixes)
    }
    print('RECON_OBJECTS', len(reconstruction_objects))

    bpy.ops.eiem.import_package(
        directory=str(package), clean=False, include_physics=False
    )
    armatures = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    if len(armatures) != 1:
        raise RuntimeError(
            f'expected one official armature, got {len(armatures)}'
        )
    armature = armatures[0]
    print('ARMATURE', armature.name, 'bones', len(armature.data.bones))
    bone_names = {b.name for b in armature.data.bones}

    results = []
    missing_report: dict[str, list[str]] = {}
    comparison_report: list[dict[str, Any]] = []

    pairs = [
        ('C1_', 'hair_01_lod0'),
        ('C3_', 'face_01_lod0'),
        ('C5_', 'eyebrow_01_lod0'),
        ('C6_', 'iris_01_lod0'),
        ('C7_', 'eyeshadow_01_lod0'),
    ]
    for efmi_prefix, official_token in pairs:
        ef = next(
            (
                o
                for o in reconstruction_objects.values()
                if o.name.startswith(efmi_prefix)
            ),
            None,
        )
        off = next(
            (
                o
                for o in _mesh_objects_by_token(bpy, official_token)
                if o not in reconstruction_objects.values()
            ),
            None,
        )
        if not ef or not off:
            comparison_report.append({
                'efmi_prefix': efmi_prefix,
                'official_token': official_token,
                'error': 'missing object',
            })
            continue
        ep = _world_positions(bpy, ef)
        op = _world_positions(bpy, off)
        tree = kdtree.KDTree(len(op))
        for i, pos in enumerate(op):
            tree.insert(tuple(pos), i)
        tree.balance()
        dists = []
        for pos in ep[:: max(1, len(ep) // 5000)]:
            _co, _idx, dist = tree.find(tuple(pos))
            dists.append(dist)
        arr = np.array(dists)
        comparison_report.append({
            'efmi': ef.name,
            'official': off.name,
            'efmi_vertices': len(ep),
            'official_vertices': len(op),
            'sample_count': len(dists),
            'nearest_mean': float(arr.mean()),
            'nearest_p50': float(np.percentile(arr, 50)),
            'nearest_p95': float(np.percentile(arr, 95)),
            'nearest_max': float(arr.max()),
        })

    for obj in reconstruction_objects.values():
        try:
            obj.hide_set(False)
        except RuntimeError:
            pass
        vgroups = [g.name for g in obj.vertex_groups]
        missing = sorted(set(vgroups) - bone_names)
        if missing:
            missing_report[obj.name] = missing
        before = _world_positions(bpy, obj)
        mod = obj.modifiers.get('EFF Armature') or obj.modifiers.new(
            'EFF Armature', 'ARMATURE'
        )
        mod.object = armature
        mod.use_deform_preserve_volume = False
        bpy.context.view_layer.update()
        after = _world_positions(bpy, obj)
        delta = np.linalg.norm(after - before, axis=1)
        results.append({
            'object': obj.name,
            'vertices': len(before),
            'vertex_groups': len(vgroups),
            'missing_bones': len(missing),
            'mean_displacement': float(delta.mean()),
            'p95_displacement': float(np.percentile(delta, 95)),
            'max_displacement': float(delta.max()),
        })
        print(
            'DEFORM',
            obj.name,
            'mean',
            delta.mean(),
            'p95',
            np.percentile(delta, 95),
            'max',
            delta.max(),
        )

    report = {
        'package': str(package),
        'armature': armature.name,
        'bone_count': len(armature.data.bones),
        'reconstruction_objects': len(reconstruction_objects),
        'missing_vertex_group_bones': missing_report,
        'official_geometry_nearest_comparison': comparison_report,
        'armature_rest_deformation': results,
        'elapsed_seconds': time.time() - start,
    }
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print('WROTE', report_path)
    if out_blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
        print('SAVED', out_blend)
    return 0


if __name__ == '__main__':
    main()
