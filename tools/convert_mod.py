"""One-command EFMI/XXMI -> EFF conversion orchestrator.

This deliberately keeps each pipeline stage in the existing audited scripts.  The
orchestrator owns paths, character defaults, logging and optional installation.
"""
from pathlib import Path
import argparse, json, shutil, subprocess, sys, time

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BLENDER = Path('C:/Program Files/Blender Foundation/Blender 5.2/blender.exe')


def rel_or_abs(value):
    p = Path(str(value))
    return p if p.is_absolute() else (ROOT / p).resolve()


def load_config(name_or_path):
    if not name_or_path:
        return {}
    p = Path(name_or_path)
    if not p.suffix:
        p = ROOT / 'config' / (name_or_path + '.json')
    elif not p.is_absolute():
        p = ROOT / p
    return json.loads(p.read_text(encoding='utf-8'))


def run(cmd, log, dry=False):
    print('+', ' '.join(str(x) for x in cmd), flush=True)
    if dry:
        return
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('w', encoding='utf-8', errors='replace') as stream:
        cp = subprocess.run([str(x) for x in cmd], cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    if cp.returncode:
        tail = log.read_text(encoding='utf-8', errors='replace')[-3000:]
        raise RuntimeError(f'command failed ({cp.returncode}): {log}\n{tail}')


def main():
    ap = argparse.ArgumentParser(description='Convert one EFMI/XXMI mod to an EFF Format 3 package')
    ap.add_argument('--mod', required=True, help='EFMI/XXMI mod directory')
    ap.add_argument('--eff', help='official unpacked .eff source package')
    ap.add_argument('--character', help='config name in config/ or JSON path')
    ap.add_argument('--out', help='output package directory')
    ap.add_argument('--work', help='intermediate work directory')
    ap.add_argument('--install', help='copy result into this plugin mods directory')
    ap.add_argument('--blender', default=str(DEFAULT_BLENDER))
    ap.add_argument('--backend', choices=['blender-exe', 'bpy-module'], default='blender-exe')
    ap.add_argument('--lods', help='comma separated LOD targets, default from config or 0')
    ap.add_argument('--ttl-material-token', help='official transparent mesh token')
    ap.add_argument('--no-switches', action='store_true')
    ap.add_argument('--no-colors', action='store_true')
    ap.add_argument('--physics', choices=['off', 'inherit'], help='experimental physics conversion')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    cfg = load_config(args.character)
    mod = rel_or_abs(args.mod).resolve()
    eff = rel_or_abs(args.eff or cfg.get('official_package', '')).resolve() if (args.eff or cfg.get('official_package')) else None
    if not mod.is_dir():
        raise SystemExit(f'mod directory not found: {mod}')
    if eff is None or not eff.is_dir():
        raise SystemExit('official .eff package is required (--eff or character config)')
    if args.backend != 'blender-exe':
        raise SystemExit('bpy-module backend is reserved but not validated yet; use --backend blender-exe')
    blender = Path(args.blender)
    if not blender.is_file() and not args.dry_run:
        raise SystemExit(f'Blender not found: {blender}')

    stem = mod.name.replace(' ', '_')
    out = rel_or_abs(args.out).resolve() if args.out else (ROOT / 'outputs' / 'exports' / (stem + '-eff')).resolve()
    work = rel_or_abs(args.work).resolve() if args.work else (ROOT / 'work' / 'convert' / stem).resolve()
    reports = ROOT / 'outputs' / 'reports'
    logs = work / 'logs'
    work.mkdir(parents=True, exist_ok=True)
    slot_map = reports / f'{stem}-bone-slot-map.json'
    recon_blend = work / '01_reconstructed.blend'
    named_blend = work / '02_named_bones.blend'
    conversion_blend = work / '03_conversion.blend'
    physics_blend = work / '04_conversion_physics.blend'
    report = reports / f'{stem}-conversion-report.json'

    py = sys.executable
    run([py, ROOT/'tools/build_bone_slot_map.py', mod, eff, slot_map], logs/'00_slotmap.log', args.dry_run)
    run([blender, '-b', '--factory-startup', '-noaudio', '--python', ROOT/'tools/blender_reconstruct.py', '--', mod, recon_blend, work/'texture-previews', reports/f'{stem}-reconstruct.json'], logs/'01_reconstruct.log', args.dry_run)
    run([blender, '-b', recon_blend, '-noaudio', '--python', ROOT/'tools/apply_bone_names.py', '--', slot_map, named_blend], logs/'02_bones.log', args.dry_run)
    run([blender, '-b', named_blend, '-noaudio', '--python', ROOT/'tools/import_official_and_attach.py', '--', eff, slot_map, reports/f'{stem}-attach.json', conversion_blend], logs/'03_attach.log', args.dry_run)

    export_blend = conversion_blend
    physics_mode = args.physics or cfg.get('physics', 'off')
    if physics_mode == 'inherit':
        components_json = eff / 'physics' / 'components.json'
        run([blender, '-b', conversion_blend, '-noaudio', '--python', ROOT/'tools/attach_native_physics.py', '--', components_json, physics_blend], logs/'04_physics.log', args.dry_run)
        export_blend = physics_blend

    export_cmd = [blender, '-b', export_blend, '-noaudio', '--python', ROOT/'tools/export_reconstructed_efmi.py', '--', slot_map, out,
                  '--report', report, '--lods', args.lods or cfg.get('lods', '0')]
    if cfg.get('efmi_materials', True):
        export_cmd.append('--efmi-materials')
    if cfg.get('ttl_transparent') or args.ttl_material_token:
        export_cmd.append('--ttl-transparent')
    token = args.ttl_material_token or cfg.get('ttl_material_token')
    if token:
        export_cmd.extend(['--ttl-material-token', token])
    if cfg.get('switches', True) and not args.no_switches:
        export_cmd.append('--efmi-switches')
    if cfg.get('color_switches', True) and not args.no_colors:
        export_cmd.append('--efmi-color-switches')
    run(export_cmd, logs/'05_export.log', args.dry_run)

    if args.install:
        target_root = rel_or_abs(args.install).resolve()
        target = target_root / out.name
        if not args.dry_run:
            target_root.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(out, target)
        print('INSTALLED', target)
    print('DONE', out)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print('ERROR', exc, file=sys.stderr)
        raise SystemExit(1)
