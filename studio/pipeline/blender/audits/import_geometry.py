"""Deep geometry audit for an exported EFF package.

Run:
blender -b --factory-startup -noaudio --python studio/pipeline/blender/audits/import_geometry.py -- <package_dir> <out_json>
"""
import bpy, json, sys, math
from pathlib import Path
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
if len(argv) < 2:
    raise SystemExit('usage: audit_eff_import_geometry.py -- <package_dir> <out_json>')
package = Path(argv[0]).resolve()
out = Path(argv[1]).resolve()

r = bpy.ops.eiem.import_package(directory=str(package), clean=False, include_physics=False)
report = {'package': str(package), 'import_result': list(r), 'objects': []}
for obj in bpy.data.objects:
    if obj.type != 'MESH':
        continue
    me = obj.data
    coords = []
    bad = 0
    far = 0
    minv = [math.inf] * 3
    maxv = [-math.inf] * 3
    for v in me.vertices:
        co = v.co
        vals = (co.x, co.y, co.z)
        coords.append(vals)
        if any((not math.isfinite(x)) or abs(x) > 20.0 for x in vals):
            bad += 1
        if any(abs(x) > 3.0 for x in vals):
            far += 1
        for i, x in enumerate(vals):
            minv[i] = min(minv[i], x)
            maxv[i] = max(maxv[i], x)
    weight_bad = 0
    weight_sum_bad = 0
    for v in me.vertices:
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
    report['objects'].append({
        'name': obj.name,
        'section': me.get('eiem_section'),
        'target_asset': me.get('eiem_target_asset'),
        'vertices': len(me.vertices),
        'polygons': len(me.polygons),
        'min': minv if coords else None,
        'max': maxv if coords else None,
        'bad_or_huge_vertices': bad,
        'vertices_over_3m': far,
        'bad_weight_values': weight_bad,
        'bad_weight_sums': weight_sum_bad,
        'max_edge_len': round(max_edge_len, 4),
        'huge_edge_tris': huge_edge_tris,
        'hide_render': bool(obj.hide_render),
    })
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print('IMPORT_RESULT', r, 'objects', len(report['objects']))
print('WROTE', out)
