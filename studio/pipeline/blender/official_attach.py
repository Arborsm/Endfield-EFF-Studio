"""Import an official EFF package into a reconstructed EFMI scene and attach its armature.

Run:
blender -b input.blend -noaudio --python studio/pipeline/blender/official_attach.py -- <eff_package> <bone_slot_map_json> <out_report> [out_blend]
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.pipeline.blender.runtime import ensure_eff_addon  # noqa: E402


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
    """Import the official EFF package and attach its armature to EFMI meshes."""
    import bpy
    from mathutils import kdtree

    ensure_eff_addon()

    if argv is None:
        args = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
    else:
        args = list(argv)
    if len(args) < 3:
        raise SystemExit(
            'usage: studio/pipeline/blender/official_attach.py -- '
            '<eff_package> <bone_slot_map_json> <out_report> [out_blend]'
        )
    package = Path(args[0])
    map_path = Path(args[1])
    report_path = Path(args[2])
    out_blend = Path(args[3]) if len(args) > 3 else None

    slot_map = json.loads(map_path.read_text(encoding='utf-8'))
    components = {int(k): v for k, v in slot_map['components'].items()}
    start = time.time()

    recon = {
        o.name: o
        for o in list(bpy.data.objects)
        if o.type == 'MESH' and 'efmi_component' in o
    }
    print('RECON_OBJECTS', len(recon))
    bpy.ops.eiem.import_package(
        directory=str(package), clean=False, include_physics=False
    )
    armatures = [o for o in bpy.data.objects if o.type == 'ARMATURE']
    if len(armatures) != 1:
        raise RuntimeError(
            f'expected one official armature, got {len(armatures)}'
        )
    armature = armatures[0]
    bone_names = {b.name for b in armature.data.bones}
    print('ARMATURE', armature.name, 'bones', len(bone_names))

    results: list[dict[str, Any]] = []
    missing_report: dict[str, list[str]] = {}
    comparisons: list[dict[str, Any]] = []
    for cid, entry in sorted(components.items()):
        token = Path(entry['mesh']).stem
        officials = [
            o for o in _mesh_objects_by_token(bpy, token) if o.name not in recon
        ]
        if not officials:
            comparisons.append({
                'component': cid,
                'official_token': token,
                'error': 'missing official object',
            })
            continue
        off = officials[0]
        # Use the first reconstructed object for the component only as a coarse
        # geometry check.
        ef = next(
            (
                o
                for o in recon.values()
                if int(o.get('efmi_component', -1)) == cid
            ),
            None,
        )
        if not ef:
            continue
        ep = _world_positions(bpy, ef)
        op = _world_positions(bpy, off)
        sample = min(3000, len(ep))
        if len(op) and sample:
            tree = kdtree.KDTree(len(op))
            for i, pos in enumerate(op):
                tree.insert(tuple(pos), i)
            tree.balance()
            step = max(1, len(ep) // sample)
            dists = [tree.find(tuple(pos))[2] for pos in ep[::step]]
            arr = np.array(dists)
            comparisons.append({
                'component': cid,
                'efmi': ef.name,
                'official': off.name,
                'efmi_vertices': len(ep),
                'official_vertices': len(op),
                'nearest_mean': float(arr.mean()),
                'nearest_p50': float(np.percentile(arr, 50)),
                'nearest_p95': float(np.percentile(arr, 95)),
                'nearest_max': float(arr.max()),
            })

    for obj in recon.values():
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
            'component': int(obj['efmi_component']),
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
        'bone_slot_map': str(map_path),
        'armature': armature.name,
        'bone_count': len(armature.data.bones),
        'reconstruction_objects': len(recon),
        'missing_vertex_group_bones': missing_report,
        'official_geometry_nearest_comparison': comparisons,
        'armature_rest_deformation': results,
        'elapsed_seconds': time.time() - start,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print('WROTE', report_path)
    if out_blend:
        out_blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(
            filepath=str(out_blend), check_existing=False
        )
        print('SAVED', out_blend)
    return 0


if __name__ == '__main__':
    main()
