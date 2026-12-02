"""Batch EFF package audit worker running inside a single Blender session.

Processes multiple packages in one Blender process, resetting the scene between
packages and combining ``verify_import`` and ``import_geometry`` checks. Writes
one JSON report per package incrementally so a crash only loses the current
package.

Run:
blender -b -noaudio --python scripts/audit/blender_audit_worker.py -- <job_json>

job_json: {"packages": ["<dir>", ...], "out_dir": "<dir>"}
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import time
import traceback
from typing import Any

try:
    import bpy
except ImportError:  # pragma: no cover - imported outside Blender
    bpy = None  # type: ignore[assignment]


def audit_package(pkg_dir: Path) -> dict[str, Any]:
    """Import one EFF package into a fresh scene and return its audit dict."""
    start = time.time()
    report: dict[str, Any] = {'package': str(pkg_dir), 'name': pkg_dir.name}
    try:
        bpy.ops.wm.read_homefile(use_empty=True)
    except RuntimeError:
        pass
    try:
        res = bpy.ops.eiem.import_package(
            directory=str(pkg_dir), clean=False, include_physics=False
        )
        report['import_result'] = list(res)
    except Exception as exc:  # Broad catch: isolate per-package addon crashes.
        report['import_result'] = ['EXCEPTION']
        report['import_error'] = f'{type(exc).__name__}: {exc}'
        report['objects'] = []
        report['counts'] = {
            'meshes': 0,
            'armatures': 0,
            'materials': 0,
            'images': 0,
        }
        report['elapsed_seconds'] = time.time() - start
        return report

    objects = []
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        me = obj.data
        entry: dict[str, Any] = {
            'name': obj.name,
            'section': me.get('eiem_section'),
            'target_asset': me.get('eiem_target_asset'),
            'materials': [
                s.material.name if s.material else None
                for s in obj.material_slots
            ],
            'vertex_groups': len(obj.vertex_groups),
            'hide_render': bool(obj.hide_render),
        }
        try:
            obj_eval = obj.evaluated_get(depsgraph)
            em = obj_eval.data
            em.calc_loop_triangles()
            entry['vertices'] = len(em.vertices)
            entry['triangles'] = len(em.loop_triangles)
            entry['dimensions'] = list(obj_eval.dimensions)
        except RuntimeError:
            entry['vertices'] = len(me.vertices)
            entry['triangles'] = 0
            entry['dimensions'] = [0, 0, 0]

        bad = 0
        far = 0
        minv = [math.inf] * 3
        maxv = [-math.inf] * 3
        weight_bad = 0
        weight_sum_bad = 0
        for vert in me.vertices:
            vals = (vert.co.x, vert.co.y, vert.co.z)
            if any((not math.isfinite(x)) or abs(x) > 20.0 for x in vals):
                bad += 1
            if any(abs(x) > 3.0 for x in vals):
                far += 1
            for i, x in enumerate(vals):
                if math.isfinite(x):
                    minv[i] = min(minv[i], x)
                    maxv[i] = max(maxv[i], x)
            total = 0.0
            for group in vert.groups:
                w = float(group.weight)
                if not math.isfinite(w) or w < -1e-5 or w > 1.0001:
                    weight_bad += 1
                total += w
            if vert.groups and (total < 0.999 or total > 1.001):
                weight_sum_bad += 1
        max_edge_len = 0.0
        huge_edge_tris = 0
        for poly in me.polygons:
            if len(poly.vertices) < 3:
                continue
            p0 = me.vertices[poly.vertices[0]].co
            p1 = me.vertices[poly.vertices[1]].co
            p2 = me.vertices[poly.vertices[2]].co
            edge_len = max(
                (p1 - p0).length, (p2 - p1).length, (p0 - p2).length
            )
            if edge_len > max_edge_len:
                max_edge_len = edge_len
            if edge_len > 0.85:
                huge_edge_tris += 1
        entry.update({
            'min': minv if len(me.vertices) else None,
            'max': maxv if len(me.vertices) else None,
            'bad_or_huge_vertices': bad,
            'vertices_over_3m': far,
            'bad_weight_values': weight_bad,
            'bad_weight_sums': weight_sum_bad,
            'max_edge_len': round(max_edge_len, 4),
            'huge_edge_tris': huge_edge_tris,
        })
        objects.append(entry)

    armatures = [
        {'name': o.name, 'bones': len(o.data.bones)}
        for o in bpy.data.objects
        if o.type == 'ARMATURE'
    ]
    images = list(bpy.data.images)
    images_with_pixels = 0
    for image in images:
        images_with_pixels += int(image.size[0] > 0)
        # Release large decoded DDS buffers between probes.
        if image.source == 'FILE':
            image.buffers_free()
    report['objects'] = objects
    report['armatures'] = armatures
    report['counts'] = {
        'meshes': len(objects),
        'armatures': len(armatures),
        'materials': len(bpy.data.materials),
        'images': len(images),
        'images_with_pixels': images_with_pixels,
    }
    report['elapsed_seconds'] = time.time() - start
    return report


def main(argv: list[str] | None = None) -> int:
    """Execute a batch of EFF package audits defined by a job JSON file."""
    if argv is None:
        args = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
    else:
        args = list(argv)
    if len(args) < 1:
        raise SystemExit(
            'usage: scripts/audit/blender_audit_worker.py -- <job_json>'
        )
    job = json.loads(Path(args[0]).read_text(encoding='utf-8'))
    out_dir = Path(job['out_dir'])
    out_dir.mkdir(parents=True, exist_ok=True)

    for pkg in job['packages']:
        pkg_dir = Path(pkg)
        out_file = out_dir / f'{pkg_dir.name}.audit.json'
        try:
            rep = audit_package(pkg_dir)
        except Exception:  # Broad catch: keep batch worker alive across crashes.
            rep = {
                'package': str(pkg_dir),
                'name': pkg_dir.name,
                'import_result': ['WORKER-CRASH'],
                'import_error': traceback.format_exc()[-2000:],
                'objects': [],
                'counts': {
                    'meshes': 0,
                    'armatures': 0,
                    'materials': 0,
                    'images': 0,
                },
            }
        try:
            out_file.write_text(
                json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8'
            )
        except OSError as exc:
            print(
                f'[BATCH-AUDIT] WRITE-FAIL {pkg_dir.name}: {exc}', flush=True
            )
        cnt = rep.get('counts', {})
        print(
            f"[BATCH-AUDIT] {pkg_dir.name}: result={rep.get('import_result')} "
            f"meshes={cnt.get('meshes')} images={cnt.get('images')} "
            f"elapsed={rep.get('elapsed_seconds', 0):.1f}s",
            flush=True,
        )

    print('[BATCH-AUDIT] WORKER DONE', flush=True)
    return 0


if __name__ == '__main__':
    main()
