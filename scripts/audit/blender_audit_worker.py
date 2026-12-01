"""Batch EFF package audit worker - runs INSIDE one Blender session.

Processes multiple packages in a single Blender process, resetting the scene
between packages, combining what verify_eff_import.py and audit_eff_import_geometry.py
each collect. Writes one JSON report per package (incrementally, so a crash only
loses the current package).

Run:
blender -b -noaudio --python scripts/audit/blender_audit_worker.py -- <job_json>

job_json: {"packages": ["<dir>", ...], "out_dir": "<dir>"}
"""
import bpy
import json
import math
import sys
import time
import traceback
from pathlib import Path

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
if len(argv) < 1:
    raise SystemExit('usage: batch_audit_worker.py -- <job_json>')
job = json.loads(Path(argv[0]).read_text(encoding='utf-8'))
out_dir = Path(job['out_dir'])
out_dir.mkdir(parents=True, exist_ok=True)


def audit_package(pkg_dir: Path) -> dict:
    start = time.time()
    report = {'package': str(pkg_dir), 'name': pkg_dir.name}
    try:
        bpy.ops.wm.read_homefile(use_empty=True)
    except Exception:
        pass
    try:
        r = bpy.ops.eiem.import_package(directory=str(pkg_dir), clean=False, include_physics=False)
        report['import_result'] = list(r)
    except Exception as exc:
        report['import_result'] = ['EXCEPTION']
        report['import_error'] = f'{type(exc).__name__}: {exc}'
        report['objects'] = []
        report['counts'] = {'meshes': 0, 'armatures': 0, 'materials': 0, 'images': 0}
        report['elapsed_seconds'] = time.time() - start
        return report

    objects = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        me = obj.data
        entry = {
            'name': obj.name,
            'section': me.get('eiem_section'),
            'target_asset': me.get('eiem_target_asset'),
            'materials': [s.material.name if s.material else None for s in obj.material_slots],
            'vertex_groups': len(obj.vertex_groups),
            'hide_render': bool(obj.hide_render),
        }
        try:
            obj_eval = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            em = obj_eval.data
            em.calc_loop_triangles()
            entry['vertices'] = len(em.vertices)
            entry['triangles'] = len(em.loop_triangles)
            entry['dimensions'] = list(obj_eval.dimensions)
        except Exception:
            entry['vertices'] = len(me.vertices)
            entry['triangles'] = 0
            entry['dimensions'] = [0, 0, 0]

        bad = 0
        far = 0
        minv = [math.inf] * 3
        maxv = [-math.inf] * 3
        weight_bad = 0
        weight_sum_bad = 0
        for v in me.vertices:
            vals = (v.co.x, v.co.y, v.co.z)
            if any((not math.isfinite(x)) or abs(x) > 20.0 for x in vals):
                bad += 1
            if any(abs(x) > 3.0 for x in vals):
                far += 1
            for i, x in enumerate(vals):
                if math.isfinite(x):
                    minv[i] = min(minv[i], x)
                    maxv[i] = max(maxv[i], x)
            total = 0.0
            for g in v.groups:
                w = float(g.weight)
                if not math.isfinite(w) or w < -1e-5 or w > 1.0001:
                    weight_bad += 1
                total += w
            if v.groups and (total < 0.999 or total > 1.001):
                weight_sum_bad += 1
        max_edge_len = 0.0
        huge_edge_tris = 0
        for poly in me.polygons:
            if len(poly.vertices) < 3:
                continue
            p0 = me.vertices[poly.vertices[0]].co
            p1 = me.vertices[poly.vertices[1]].co
            p2 = me.vertices[poly.vertices[2]].co
            el = max((p1 - p0).length, (p2 - p1).length, (p0 - p2).length)
            if el > max_edge_len:
                max_edge_len = el
            if el > 0.85:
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

    armatures = [{'name': o.name, 'bones': len(o.data.bones)} for o in bpy.data.objects if o.type == 'ARMATURE']
    images = [im for im in bpy.data.images]
    images_with_pixels = 0
    for image in images:
        images_with_pixels += int(image.size[0] > 0)
        # This is the last image consumer. Release large decoded DDS buffers between probes.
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


for pkg in job['packages']:
    pkg_dir = Path(pkg)
    out_file = out_dir / f'{pkg_dir.name}.audit.json'
    t0 = time.time()
    try:
        rep = audit_package(pkg_dir)
    except Exception as exc:
        rep = {'package': str(pkg_dir), 'name': pkg_dir.name, 'import_result': ['WORKER-CRASH'],
               'import_error': traceback.format_exc()[-2000:], 'objects': [],
               'counts': {'meshes': 0, 'armatures': 0, 'materials': 0, 'images': 0}}
    try:
        out_file.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception as exc:
        print(f'[BATCH-AUDIT] WRITE-FAIL {pkg_dir.name}: {exc}', flush=True)
    cnt = rep.get('counts', {})
    print(f"[BATCH-AUDIT] {pkg_dir.name}: result={rep.get('import_result')} meshes={cnt.get('meshes')} "
          f"images={cnt.get('images')} elapsed={rep.get('elapsed_seconds', 0):.1f}s", flush=True)

print('[BATCH-AUDIT] WORKER DONE', flush=True)
