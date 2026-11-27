"""One-command EFMI/XXMI -> EFF conversion orchestrator.

This deliberately keeps each pipeline stage in the existing audited scripts.  The
orchestrator owns paths, character defaults, logging and optional installation.
"""
from pathlib import Path
import argparse, contextlib, json, os, runpy, shutil, subprocess, sys, time
from dependency_manager import DependencyResolver

def app_root():
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        for candidate in (exe_dir, exe_dir / '_internal'):
            if (candidate / 'tools' / 'build_bone_slot_map.py').is_file():
                return candidate
        return exe_dir
    return Path(__file__).resolve().parents[1]


ROOT = app_root()
DEFAULT_BLENDER = Path('C:/Program Files/Blender Foundation/Blender 5.2/blender.exe')


def rel_or_abs(value, base=None):
    p = Path(str(value)).expanduser()
    if p.is_absolute():
        return p
    return ((base or Path.cwd()) / p).resolve()


def app_rel_or_abs(value):
    return rel_or_abs(value, ROOT)


def normalize_switch_variable(value):
    value = str(value).strip()
    return value if value.startswith('$') else '$' + value


def parse_switch_assignments(values, field):
    result = {}
    for item in values or []:
        if '=' not in item:
            raise SystemExit(f'invalid switch override {item!r}; expected $variable=value')
        variable, value = item.split('=', 1)
        variable = normalize_switch_variable(variable)
        result.setdefault(variable, {})[field] = value.strip()
    return result


def load_config(name_or_path):
    if not name_or_path:
        return {}
    p = Path(name_or_path)
    if not p.suffix:
        p = ROOT / 'config' / (name_or_path + '.json')
    elif not p.is_absolute():
        p = rel_or_abs(p)
    return json.loads(p.read_text(encoding='utf-8-sig'))


def run(cmd, log, dry=False):
    print('+', ' '.join(str(x) for x in cmd), flush=True)
    if dry:
        return
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('w', encoding='utf-8', errors='replace') as stream:
        cp = subprocess.run([str(x) for x in cmd], cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    text = log.read_text(encoding='utf-8', errors='replace') if log.exists() else ''
    if cp.returncode or 'Traceback (most recent call last)' in text:
        tail = text[-3000:]
        raise RuntimeError(f'command failed ({cp.returncode}): {log}\n{tail}')


def run_python_script(script, args, log, dry=False):
    """Run one pure-Python pipeline stage.

    In a frozen PyInstaller executable there is no separate Python interpreter,
    but pure Python stages can still run in-process.  Script subprocesses remain
    the default in a normal checkout because they are easier to isolate/debug.
    """
    print('+', script, *args, flush=True)
    if dry:
        return
    log.parent.mkdir(parents=True, exist_ok=True)
    if getattr(sys, 'frozen', False):
        old_argv = sys.argv[:]
        tools = str(ROOT / 'tools')
        if tools not in sys.path:
            sys.path.insert(0, tools)
        try:
            sys.argv = [str(script), *[str(x) for x in args]]
            with log.open('w', encoding='utf-8', errors='replace') as stream:
                with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                    runpy.run_path(str(script), run_name='__main__')
        except SystemExit as exc:
            if int(exc.code or 0):
                raise RuntimeError(f'python stage failed ({exc.code}): {log}')
        finally:
            sys.argv = old_argv
        return
    run([sys.executable, script, *args], log, dry)


def default_addon_parent():
    bundled = ROOT / 'addon-scripts' / 'addons'
    if (bundled / 'EFF_Blender').is_dir():
        return bundled
    return Path(os.environ.get('APPDATA', '')) / 'Blender Foundation/Blender/5.2/scripts/addons'


def default_blender():
    bundled = ROOT / 'blender' / 'blender.exe'
    if bundled.is_file():
        return bundled
    return DEFAULT_BLENDER


def blender_scripts_root(addon_path=None):
    parent = Path(addon_path).resolve() if addon_path else default_addon_parent()
    if parent.name.lower() == 'eff_blender':
        parent = parent.parent
    if parent.name.lower() == 'addons':
        return parent.parent
    if (parent / 'addons' / 'EFF_Blender').is_dir():
        return parent
    return None


def load_bpy_with_eff(addon_path=None):
    try:
        import bpy
    except ImportError as exc:
        raise RuntimeError('bpy module is not installed in this Python environment; use the project .venv or install bpy==5.2.5') from exc

    def ops_ready():
        try:
            return (hasattr(bpy.ops, 'eiem') and
                    hasattr(bpy.ops.eiem, 'import_package') and
                    hasattr(bpy.ops.eiem, 'export_package'))
        except Exception:
            return False

    # bpy usually loads the installed addon from the user's Blender preferences,
    # but open_mainfile/read_factory_settings can leave operator attributes in a
    # stale visible-but-unregistered state.  Re-enable through Blender's addon
    # system every time; enable() is a no-op when the addon is already active.
    parent = Path(addon_path).resolve() if addon_path else default_addon_parent()
    if parent.name.lower() == 'eff_blender':
        parent = parent.parent
    if parent.is_dir() and str(parent) not in sys.path:
        sys.path.insert(0, str(parent))

    try:
        import addon_utils
        addon_utils.enable('EFF_Blender')
    except Exception:
        pass
    if ops_ready():
        return bpy

    import EFF_Blender
    EFF_Blender.register()
    return bpy


def run_blender_script(script, args, log, backend, blender, dry=False, blend=None, factory=False, addon_path=None):
    display = [script, *args]
    print('+', ' '.join(str(x) for x in display), flush=True)
    if dry:
        return
    if backend == 'blender-exe':
        cmd = [blender, '-b']
        if factory:
            cmd.append('--factory-startup')
        elif blend is not None:
            cmd.append(blend)
        cmd += ['-noaudio', '--python', script, '--', *args]
        run(cmd, log, dry)
        return

    log.parent.mkdir(parents=True, exist_ok=True)
    old_argv = sys.argv[:]
    try:
        with log.open('w', encoding='utf-8', errors='replace') as stream:
            with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                bpy = load_bpy_with_eff(addon_path)
                if factory:
                    bpy.ops.wm.read_factory_settings(use_empty=True)
                elif blend is not None:
                    bpy.ops.wm.open_mainfile(filepath=str(blend))
                # Factory startup can drop manually registered addon state.
                load_bpy_with_eff(addon_path)
                sys.argv = ['blender', '--python', str(script), '--', *[str(x) for x in args]]
                runpy.run_path(str(script), run_name='__main__')
    except SystemExit as exc:
        if int(exc.code or 0):
            raise RuntimeError(f'bpy stage failed ({exc.code}): {log}')
    finally:
        sys.argv = old_argv


def generate_eff_source(animestudio, game, prefab, target, work, log, dry=False, regenerate=False, workspace=None, resolver=None):
    """Generate one unpacked official .eff source package with AnimeStudio."""
    target = Path(target).resolve()
    if (target / 'mod.ini').is_file() and not regenerate:
        print('[source] existing', target, flush=True)
        return target
    if target.exists() and not regenerate:
        raise RuntimeError(f'source target exists but is not a valid unpacked .eff directory: {target}')
    stem = Path(prefab).stem
    staging = Path(work).resolve() / 'source-generation' / stem
    workspace = Path(workspace).resolve() if workspace else (ROOT / 'dependencies' / 'animestudio-workspace').resolve()
    expected = staging / 'assets/beyond/dynamicassets/gameplay/actors/postmodels/characters' / (stem + '.eff')
    if staging.exists() and not dry:
        shutil.rmtree(staging)

    current_index = workspace / 'index' / 'endfield_assets.eidx'
    rejected_file = workspace / 'index' / 'rejected-prebuilt-indexes.txt'
    if resolver is not None and not dry and not current_index.is_file():
        try:
            rejected = set(rejected_file.read_text(encoding='utf-8-sig').split())
        except Exception:
            rejected = set()
        downloaded = None
        try:
            downloaded = resolver.download_prebuilt_eff_index(skip_versions=rejected)
        except RuntimeError as exc:
            print('[source] prebuilt index unavailable or declined:', exc, flush=True)
        if downloaded:
            archive, version = downloaded
            import_cmd = [animestudio, '--import-eff-index', game, workspace, archive]
            import_log = Path(log).with_name('source-index-import.log')
            try:
                print('[source] trying prebuilt index', version, flush=True)
                run(import_cmd, import_log, dry)
                print('[source] prebuilt index imported', flush=True)
            except RuntimeError as exc:
                print('[source] prebuilt index does not match current game; discarding it and building locally', flush=True)
                try:
                    archive.unlink(missing_ok=True)
                except Exception:
                    pass
                try:
                    rejected_file.parent.mkdir(parents=True, exist_ok=True)
                    with rejected_file.open('a', encoding='utf-8') as stream:
                        stream.write(str(version) + '\n')
                except Exception:
                    pass

    print('[source] updating AnimeStudio index in', workspace, flush=True)
    print('[source] first local index build can take minutes; progress file:', workspace / 'index' / 'endfield-index-progress.json', flush=True)
    index_cmd = [animestudio, '--update-eff-index', game, workspace]
    index_log = Path(log).with_name('source-index-update.log')
    run(index_cmd, index_log, dry)

    cmd = [animestudio, '--export-eff-prefab', game, workspace, prefab, staging]
    print('[source] generating', target, 'from', prefab, flush=True)
    run(cmd, log, dry)
    if dry:
        return target
    if not (expected / 'mod.ini').is_file():
        raise RuntimeError(f'AnimeStudio did not produce expected source package: {expected}')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        backup = target.with_name(target.name + '.backup-' + time.strftime('%Y%m%d-%H%M%S'))
        shutil.move(str(target), str(backup))
        print('[source] previous source moved to', backup, flush=True)
    shutil.move(str(expected), str(target))
    print('[source] generated', target, flush=True)
    return target


def main():
    ap = argparse.ArgumentParser(description='Convert one EFMI/XXMI mod to an EFF Format 3 package')
    ap.add_argument('--mod', required=True, help='EFMI/XXMI mod directory')
    ap.add_argument('--eff', help='official unpacked .eff source package; generated with AnimeStudio when missing')
    ap.add_argument('--character', help='config name in config/ or JSON path')
    ap.add_argument('--out', help='output package directory')
    ap.add_argument('--work', help='intermediate work directory (kept; contains .blend files and stage logs)')
    ap.add_argument('--reports', help='report output directory (default outputs/reports)')
    ap.add_argument('--install', help='copy result into this plugin mods directory')
    ap.add_argument('--blender', help='Blender 5.2 blender.exe or portable directory; auto-downloads after confirmation when missing')
    ap.add_argument('--backend', choices=['blender-exe', 'bpy-module'], default='blender-exe')
    ap.add_argument('--eff-addon', help='EFF_Blender addon directory or its parent addons directory; auto-downloads after confirmation when missing')
    ap.add_argument('--animestudio', help='AnimeStudio.GUI.exe or its directory; used to generate missing .eff sources')
    ap.add_argument('--animestudio-workspace', help='shared AnimeStudio index workspace (default dependencies/animestudio-workspace)')
    ap.add_argument('--game', help='Arknights Endfield directory containing Endfield.exe; used to generate missing .eff sources')
    ap.add_argument('--prefab', help='official character prefab VFS path used for source generation')
    ap.add_argument('--regenerate-source', action='store_true', help='regenerate the official .eff source even when it already exists')
    ap.add_argument('--yes', action='store_true', help='answer yes to dependency download confirmations')
    ap.add_argument('--no-download', action='store_true', help='never download missing dependencies')
    ap.add_argument('--non-interactive', action='store_true', help='never prompt; fail when a dependency or path is missing')
    ap.add_argument('--lods', help='comma separated LOD targets, default from config or 0')
    ap.add_argument('--ttl-material-token', help='official transparent mesh token')
    ap.add_argument('--no-switches', action='store_true')
    ap.add_argument('--no-colors', action='store_true', help='disable automatic colour-variant switches detected from EFMI bindings')
    ap.add_argument('--switch-overrides', help='JSON object: {"$swapkey0":{"key":"F4","label":"动作名称"}}')
    ap.add_argument('--switch-key', action='append', help='override one switch key, for example $swapkey0=F4; repeatable')
    ap.add_argument('--switch-label', action='append', help='override one switch label, for example $swapkey0=上衣; repeatable')
    ap.add_argument('--physics', choices=['off', 'inherit'], help='experimental physics conversion')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    cfg = load_config(args.character)
    mod = rel_or_abs(args.mod).resolve()
    if not mod.is_dir():
        raise SystemExit(f'mod directory not found: {mod}')

    stem = mod.name.replace(' ', '_')
    out = rel_or_abs(args.out).resolve() if args.out else (ROOT / 'outputs' / 'exports' / (stem + '-eff')).resolve()
    work = rel_or_abs(args.work).resolve() if args.work else (ROOT / 'work' / 'convert' / stem).resolve()
    reports = rel_or_abs(args.reports).resolve() if args.reports else (ROOT / 'outputs' / 'reports').resolve()
    logs = work / 'logs'
    if not args.dry_run:
        work.mkdir(parents=True, exist_ok=True)
        reports.mkdir(parents=True, exist_ok=True)
    slot_map = reports / f'{stem}-bone-slot-map.json'
    recon_blend = work / '01_reconstructed.blend'
    named_blend = work / '02_named_bones.blend'
    conversion_blend = work / '03_conversion.blend'
    physics_blend = work / '04_conversion_physics.blend'
    cloth_blend = work / '05_conversion_clothweights.blend'
    report = reports / f'{stem}-conversion-report.json'

    resolver = DependencyResolver(
        ROOT,
        interactive=not args.non_interactive,
        assume_yes=args.yes,
        allow_download=not args.no_download,
    )

    prefab = args.prefab or cfg.get('prefab')
    if args.eff:
        eff = rel_or_abs(args.eff).resolve()
    elif cfg.get('official_package'):
        eff = app_rel_or_abs(cfg['official_package']).resolve()
    else:
        eff = None
    if eff is None:
        if not prefab:
            raise SystemExit('official .eff package is required (--eff, character config official_package, or --prefab for generation)')
        eff = (ROOT / 'inputs' / 'eff-character-sources' / (Path(prefab).stem + '.eff')).resolve()
    needs_source = args.regenerate_source or not (eff / 'mod.ini').is_file()
    if needs_source:
        if not prefab:
            raise SystemExit(f'official source missing at {eff}; provide --prefab or configure prefab to generate it with AnimeStudio')
        if args.dry_run:
            print('[dry-run] would generate official source:', eff, 'from', prefab)
        else:
            animestudio = resolver.resolve_animestudio(args.animestudio)
            game = resolver.resolve_game_dir(args.game, cfg.get('game'))
            generate_eff_source(animestudio, game, prefab, eff, work, logs/'source-generation.log',
                                args.dry_run, regenerate=args.regenerate_source,
                                workspace=rel_or_abs(args.animestudio_workspace).resolve() if args.animestudio_workspace else None,
                                resolver=resolver)

    if args.dry_run:
        blender = Path(args.blender).expanduser() if args.blender else default_blender()
        addon_path = args.eff_addon or str(default_addon_parent())
    else:
        blender = resolver.resolve_blender(args.blender) if args.backend == 'blender-exe' else (Path(args.blender).expanduser() if args.blender else default_blender())
        addon_path = str(resolver.resolve_eff_addon(args.eff_addon))
    if args.backend == 'blender-exe' and not blender.is_file() and not args.dry_run:
        raise SystemExit(f'Blender not found: {blender}')
    scripts_root = blender_scripts_root(addon_path)
    if args.backend == 'blender-exe' and scripts_root is not None:
        os.environ['BLENDER_USER_SCRIPTS'] = str(scripts_root)

    resource_root = resolver.eff_resource_root()
    os.environ['EFF_RESOURCE_ROOT'] = str(resource_root)
    shared_tools = resolver.find_eff_native_tools()
    if shared_tools:
        print('[deps] EFF shared native tools:', shared_tools, flush=True)
    elif args.dry_run:
        print('[dry-run] would prepare EFF shared native tools in', resource_root)
    else:
        if not resolver.confirm('未找到 EFF shared native tools。是否由 EFF addon 自动下载并准备？', default=False):
            raise SystemExit('EFF shared native tools are required; download declined')
        run_blender_script(ROOT/'tools/prepare_eff_shared_tools.py', [],
                           logs/'00b_shared_tools.log', args.backend, blender, args.dry_run,
                           factory=True, addon_path=addon_path)

    run_python_script(ROOT/'tools/build_bone_slot_map.py', [mod, eff, slot_map], logs/'00_slotmap.log', args.dry_run)
    run_blender_script(ROOT/'tools/blender_reconstruct.py', [mod, recon_blend, work/'texture-previews', reports/f'{stem}-reconstruct.json'],
                       logs/'01_reconstruct.log', args.backend, blender, args.dry_run, factory=True, addon_path=addon_path)
    run_blender_script(ROOT/'tools/apply_bone_names.py', [slot_map, named_blend],
                       logs/'02_bones.log', args.backend, blender, args.dry_run, blend=recon_blend, addon_path=addon_path)
    run_blender_script(ROOT/'tools/import_official_and_attach.py', [eff, slot_map, reports/f'{stem}-attach.json', conversion_blend],
                       logs/'03_attach.log', args.backend, blender, args.dry_run, blend=named_blend, addon_path=addon_path)

    export_blend = conversion_blend
    physics_mode = args.physics or cfg.get('physics', 'off')
    if physics_mode == 'inherit':
        components_json = eff / 'physics' / 'components.json'
        run_blender_script(ROOT/'tools/attach_native_physics.py', [components_json, physics_blend],
                           logs/'04_physics.log', args.backend, blender, args.dry_run, blend=conversion_blend, addon_path=addon_path)
        export_blend = physics_blend
        cloth_rules = cfg.get('cloth_weight_transfer') or []
        if cloth_rules:
            rules_json = work / 'cloth-weight-rules.json'
            if not args.dry_run:
                rules_json.write_text(json.dumps({'rules': cloth_rules}, ensure_ascii=False, indent=2), encoding='utf-8')
            run_blender_script(ROOT/'tools/transfer_cloth_weights.py',
                               [rules_json, cloth_blend, reports/f'{stem}-cloth-weights.json'],
                               logs/'04b_clothweights.log', args.backend, blender, args.dry_run,
                               blend=physics_blend, addon_path=addon_path)
            export_blend = cloth_blend

    switch_overrides = dict(cfg.get('switch_overrides') or {})
    if args.switch_overrides:
        try:
            file_overrides = json.loads(rel_or_abs(args.switch_overrides).read_text(encoding='utf-8-sig'))
            for variable, value in file_overrides.items():
                switch_overrides.setdefault(normalize_switch_variable(variable), {}).update(value or {})
        except Exception as exc:
            raise SystemExit(f'failed to read --switch-overrides: {exc}')
    for source in (parse_switch_assignments(args.switch_key, 'key'), parse_switch_assignments(args.switch_label, 'label')):
        for variable, value in source.items():
            switch_overrides.setdefault(variable, {}).update(value)
    switch_overrides_path = None
    if switch_overrides:
        switch_overrides_path = work / 'switch-overrides.json'
        if not args.dry_run:
            switch_overrides_path.write_text(json.dumps(switch_overrides, ensure_ascii=False, indent=2), encoding='utf-8')

    export_args = [slot_map, out, '--report', report, '--lods', args.lods or cfg.get('lods', '0')]
    if cfg.get('efmi_materials', True):
        export_args.append('--efmi-materials')
    if cfg.get('ttl_transparent') or args.ttl_material_token:
        export_args.append('--ttl-transparent')
    token = args.ttl_material_token or cfg.get('ttl_material_token')
    if token:
        export_args.extend(['--ttl-material-token', token])
    if cfg.get('switches', True) and not args.no_switches:
        export_args.append('--efmi-switches')
    if args.no_colors or cfg.get('color_switches', True) is False:
        export_args.append('--no-color-switches')
    if switch_overrides_path is not None:
        export_args.extend(['--switch-overrides', switch_overrides_path])
    run_blender_script(ROOT/'tools/export_reconstructed_efmi.py', export_args,
                       logs/'05_export.log', args.backend, blender, args.dry_run, blend=export_blend, addon_path=addon_path)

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
    print('WORK', work)
    print('LOGS', logs)
    print('REPORTS', reports)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print('ERROR', exc, file=sys.stderr)
        raise SystemExit(1)
