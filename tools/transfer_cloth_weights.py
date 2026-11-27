"""Transfer selected mesh weights to existing cloth bone chains.

This is an experimental, config-driven helper intended to run after
attach_native_physics.py.  It does not create bones or colliders; it only moves
part of the weight of explicitly matched objects onto already existing chains.

Run:
blender -b input.blend -noaudio --python transfer_cloth_weights.py -- <rules_json> <out_blend> [report_json]
"""
import bpy, json, sys, time
from pathlib import Path

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
if len(argv) < 2:
    raise SystemExit('usage: transfer_cloth_weights.py -- <rules_json> <out_blend> [report_json]')
rules_path = Path(argv[0]).resolve()
out_blend = Path(argv[1]).resolve()
report_path = Path(argv[2]).resolve() if len(argv) > 2 else None
rules = json.loads(rules_path.read_text(encoding='utf-8'))
if isinstance(rules, dict):
    rules = rules.get('rules', [])
if not isinstance(rules, list) or not rules:
    raise SystemExit('cloth weight rules must be a non-empty list or {"rules": [...]} object')

armatures = [o for o in bpy.data.objects if o.type == 'ARMATURE']
if len(armatures) != 1:
    raise RuntimeError('expected exactly one armature, got %d' % len(armatures))
arm = armatures[0]
start = time.time()
report = {'rules': [], 'rule_count': len(rules)}

for rule_index, rule in enumerate(rules):
    pattern = rule.get('object_pattern') or rule.get('object')
    prefixes = rule.get('bone_prefixes') or []
    if not pattern or not prefixes:
        raise RuntimeError('cloth weight rule %d requires object_pattern and bone_prefixes' % rule_index)
    objects = [o for o in bpy.data.objects if o.type == 'MESH' and pattern in o.name]
    if not objects:
        raise RuntimeError('cloth weight rule %d matched no mesh objects: %s' % (rule_index, pattern))

    chains = []
    missing_prefixes = []
    for prefix in prefixes:
        bones = sorted((b for b in arm.data.bones if b.name.startswith(prefix)), key=lambda b: b.name)
        if len(bones) < 2:
            missing_prefixes.append(prefix)
        else:
            chains.append(bones)
    if missing_prefixes:
        raise RuntimeError('cloth weight rule %d missing bone chains: %s' % (rule_index, missing_prefixes))

    segments = []
    for bones in chains:
        for a, b in zip(bones[:-1], bones[1:]):
            segments.append((a.name, b.name, a.head_local.copy(), b.head_local.copy()))
    if not segments:
        raise RuntimeError('cloth weight rule %d produced no chain segments' % rule_index)

    def nearest_segment(p):
        best = None
        for an, bn, a, b in segments:
            ab = b - a
            den = ab.length_squared
            t = 0.0 if den < 1e-12 else max(0.0, min(1.0, (p - a).dot(ab) / den))
            q = a + ab * t
            d = (p - q).length_squared
            if best is None or d < best[0]:
                best = (d, an, bn, t)
        return best[1:]

    axis = rule.get('axis', 'z')
    axis_index = {'x': 0, 'y': 1, 'z': 2}.get(str(axis).lower())
    if axis_index is None:
        raise RuntimeError('cloth weight rule %d unsupported axis: %s' % (rule_index, axis))
    high = float(rule.get('high', rule.get('z_hi', 1.06)))
    low = float(rule.get('low', rule.get('z_lo', 0.86)))
    max_transfer = float(rule.get('max_transfer', 0.9))
    if high <= low:
        raise RuntimeError('cloth weight rule %d requires high > low' % rule_index)

    rule_report = {'object_pattern': pattern, 'objects': [], 'segments': len(segments)}
    arm_inv = arm.matrix_world.inverted()
    for ob in objects:
        vgs = {g.name: g for g in ob.vertex_groups}
        for bones in chains:
            for bone in bones:
                if bone.name not in vgs:
                    vgs[bone.name] = ob.vertex_groups.new(name=bone.name)
        changed = 0
        total_weight = 0.0
        max_seen = 0.0
        mw = ob.matrix_world
        for v in ob.data.vertices:
            p = arm_inv @ (mw @ v.co)
            h = p[axis_index]
            if h >= high:
                continue
            f = max_transfer if h <= low else max_transfer * (high - h) / (high - low)
            if f <= 0.0:
                continue
            an, bn, t = nearest_segment(p)
            for ge in v.groups:
                ge.weight *= 1.0 - f
            vgs[an].add([v.index], f * (1.0 - t), 'ADD')
            vgs[bn].add([v.index], f * t, 'ADD')
            changed += 1
            total_weight += f
            max_seen = max(max_seen, f)
        rule_report['objects'].append({
            'object': ob.name,
            'vertices': len(ob.data.vertices),
            'changed': changed,
            'average_transfer': total_weight / max(1, changed),
            'max_transfer': max_seen,
        })
        print('CLOTHWEIGHTS', ob.name, 'changed', changed,
              'avg_f', total_weight / max(1, changed), 'segments', len(segments))
    report['rules'].append(rule_report)

out_blend.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(out_blend), check_existing=False)
report['elapsed_seconds'] = time.time() - start
if report_path:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print('SAVED', out_blend)
