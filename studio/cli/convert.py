"""One-command EFMI/XXMI -> EFF conversion orchestrator.

Three-layer configuration architecture:
  1. Character Registry (``config/characters.json`` + auto-discovered local ``.eff`` sources)
     describes ONLY official game characters (id, display_name, internal, prefab).
  2. Universal Pipeline Defaults (materials, switches, color switches, automatic
     TTL transparent donor detection, LOD 0..3) apply to every mod automatically.
  3. Per-Mod Profile (``--profile``, ``<mod>/efmi2eff.json``, ``work/mod-profiles/``,
     or ``config/mod-profiles/``) holds mod-specific switch overrides, manual TTL
     donor overrides, or experimental cloth weight transfer rules without ever
     polluting other mods of the same character.
"""
from pathlib import Path
import argparse, contextlib, importlib, importlib.machinery, json, os, re, runpy, shutil, subprocess, sys, threading, time

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from studio import platform_compat as pc
from studio.deps import native_tools
from studio.paths import DATA_ROOT_ENV, app_root, data_file, data_root, export_data_root_env, resolve_deps_dir
from studio.deps.resolver import DependencyResolver, _ensure_utf8_stdio, emit_progress, run_index_update_streamed
from studio.i18n import set_language, tr
from studio.core.source_versions import source_stale_reason, write_source_info
from studio.deps.constants import ANIMESTUDIO_VERSION
from studio.core.characters import (
    PIPELINE_DEFAULTS,
    auto_detect_character,
    load_mod_profile,
    mod_stem,
    resolve_character,
)


ROOT = app_root()  # resource root: script/tool locations only; data dirs use data_root()
DEFAULT_BLENDER = Path('C:/Program Files/Blender Foundation/Blender 5.2/blender.exe')


def rel_or_abs(value, base=None):
    p = Path(str(value)).expanduser()
    if p.is_absolute():
        return p
    return ((base or Path.cwd()) / p).resolve()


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


def run(cmd, log, dry=False, env=None):
    print('+', ' '.join(str(x) for x in cmd), flush=True)
    if dry:
        return
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('w', encoding='utf-8', errors='replace') as stream:
        cp = subprocess.run([str(x) for x in cmd], cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
    text = log.read_text(encoding='utf-8', errors='replace') if log.exists() else ''
    if cp.returncode or 'Traceback (most recent call last)' in text:
        tail = text[-3000:]
        raise RuntimeError(f'command failed ({cp.returncode}): {log}\n{tail}')


def run_with_index_progress(cmd, log, progress_file: Path, dry=False):
    """Run AnimeStudio index update while polling its JSON progress file for the GUI."""
    if dry:
        run(cmd, log, dry=True)
        return
    stop_event = threading.Event()

    def poller():
        last_pct = -1
        while not stop_event.wait(0.8):
            try:
                if not progress_file.is_file():
                    continue
                data = json.loads(progress_file.read_text(encoding='utf-8-sig'))
                done = int(data.get('completed') or data.get('processed') or data.get('current') or 0)
                total = int(data.get('total') or data.get('count') or 0)
                pct = int(done * 100 / total) if total > 0 else -1
                if pct != last_pct:
                    emit_progress(
                        stage='index', name=tr('deps.index.build'), name_key='deps.index.build', params={},
                        percent=pct, done=done, total=total,
                    )
                    last_pct = pct
            except Exception:
                pass

    t = threading.Thread(target=poller, daemon=True)
    t.start()
    try:
        run(cmd, log, dry=False)
    finally:
        stop_event.set()
        t.join(timeout=1.0)


class _StudioDiskFirstFinder:
    """Prefer the on-disk studio/ tree over PyInstaller's partial module set."""

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith('studio.') or path is None:
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
        if spec is None or not spec.origin:
            return None
        try:
            origin = Path(spec.origin).resolve()
            disk_root = (ROOT / 'studio').resolve()
        except (OSError, RuntimeError, ValueError):
            return None
        if origin.is_relative_to(disk_root):
            return spec
        return None


def _prepend_package_path(pkg, disk_dir: Path):
    pkg_path = getattr(pkg, '__path__', None)
    if pkg_path is None:
        return
    disk = str(disk_dir)
    disk_key = os.path.normcase(os.path.abspath(disk))
    paths = list(pkg_path)
    if not any(os.path.normcase(os.path.abspath(str(p))) == disk_key for p in paths):
        pkg.__path__ = [disk, *paths]


def _expose_disk_studio_package():
    root_value = str(ROOT)
    if root_value not in sys.path:
        sys.path.insert(0, root_value)
    pkg = sys.modules.get('studio')
    if pkg is None:
        import studio as pkg  # noqa: F401
    disk_root = ROOT / 'studio'
    _prepend_package_path(pkg, disk_root)
    if disk_root.is_dir():
        for module_name, module in list(sys.modules.items()):
            if not module_name.startswith('studio.') or module is None:
                continue
            package_dir = disk_root.joinpath(*module_name.split('.')[1:])
            if (package_dir / '__init__.py').is_file():
                _prepend_package_path(module, package_dir)
        finder = next((item for item in sys.meta_path if isinstance(item, _StudioDiskFirstFinder)), None)
        if finder is not None:
            sys.meta_path.remove(finder)
        sys.meta_path.insert(0, finder or _StudioDiskFirstFinder())
    importlib.invalidate_caches()


def run_python_script(script, args, log, dry=False):
    print('+', script, *args, flush=True)
    if dry:
        return
    log.parent.mkdir(parents=True, exist_ok=True)
    if getattr(sys, 'frozen', False):
        old_argv = sys.argv[:]
        _expose_disk_studio_package()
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
    bundled = data_file('addon-scripts', 'addons')
    if (bundled / 'EFF_Blender').is_dir():
        return bundled
    # %APPDATA%/Blender Foundation on Windows, ~/.config/blender elsewhere.
    return pc.user_blender_scripts_dir() / 'addons'


def default_blender():
    """Best-guess Blender for dry runs and the bpy backend.

    A real conversion resolves Blender through ``DependencyResolver``; this only
    has to be close enough to print a plausible command line.
    """
    for candidate in pc.blender_candidates(resolve_deps_dir(), ROOT):
        if candidate.is_file():
            return candidate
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


def run_blender_script(script, args, log, backend, blender, dry=False, blend=None, factory=False, addon_path=None, bridge=None):
    display = [script, *args]
    print('+', ' '.join(str(x) for x in display), flush=True)
    if dry:
        return
    if backend == 'blender-exe':
        bridge = bridge or pc.BlenderBridge(blender)
        if not bridge.export_capable:
            raise RuntimeError(pc.export_backend_error(blender))
        # Wine hosts need translated argv (host -> Z:/drive paths) plus an env
        # whose path-valued exports are Windows paths.
        cmd, env = bridge.command(script, args, blend=blend, factory=factory, cwd=ROOT)
        run(cmd, log, dry, env=env)
        return

    log.parent.mkdir(parents=True, exist_ok=True)
    old_argv = sys.argv[:]
    _expose_disk_studio_package()
    try:
        with log.open('w', encoding='utf-8', errors='replace') as stream:
            with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                bpy = load_bpy_with_eff(addon_path)
                if factory:
                    bpy.ops.wm.read_factory_settings(use_empty=True)
                elif blend is not None:
                    bpy.ops.wm.open_mainfile(filepath=str(blend))
                load_bpy_with_eff(addon_path)
                sys.argv = ['blender', '--python', str(script), '--', *[str(x) for x in args]]
                runpy.run_path(str(script), run_name='__main__')
    except SystemExit as exc:
        if int(exc.code or 0):
            raise RuntimeError(f'bpy stage failed ({exc.code}): {log}')
    finally:
        sys.argv = old_argv


def run_windows_tool(exe, args, log, dry=False, needs_display=True):
    """Run a Windows tool (AnimeStudio) natively or through Wine."""
    cmd, env = pc.tool_command(exe, args, cwd=ROOT, needs_display=needs_display)
    run(cmd, log, dry, env=env)


_INDEX_VERIFY_TTL_SECONDS = 24 * 3600.0  # Skip redundant index checks while game exe + index are unchanged


def _game_exe_fingerprint(game: Path) -> tuple[int, int]:
    exe = Path(game) / 'Endfield.exe'
    try:
        st = exe.stat()
        return st.st_mtime_ns, st.st_size
    except OSError:
        return 0, 0


def _index_recently_verified(workspace: Path, game: Path) -> bool:
    current_index = workspace / 'index' / 'endfield_assets.eidx'
    stamp_file = workspace / 'index' / '.last-verified.json'
    if not current_index.is_file() or not stamp_file.is_file():
        return False
    try:
        doc = json.loads(stamp_file.read_text(encoding='utf-8'))
        st = current_index.stat()
        exe_mtime, exe_size = _game_exe_fingerprint(game)
        return (
            isinstance(doc, dict)
            and doc.get('game') == str(Path(game).resolve())
            and doc.get('mtime_ns') == st.st_mtime_ns
            and doc.get('size') == st.st_size
            and doc.get('exe_mtime_ns') == exe_mtime
            and doc.get('exe_size') == exe_size
            and (time.time() - float(doc.get('verified_at') or 0)) < _INDEX_VERIFY_TTL_SECONDS
        )
    except Exception:
        return False


def _record_index_verified(workspace: Path, game: Path) -> None:
    current_index = workspace / 'index' / 'endfield_assets.eidx'
    stamp_file = workspace / 'index' / '.last-verified.json'
    if not current_index.is_file():
        return
    try:
        st = current_index.stat()
        exe_mtime, exe_size = _game_exe_fingerprint(game)
        stamp_file.parent.mkdir(parents=True, exist_ok=True)
        stamp_file.write_text(
            json.dumps({
                'game': str(Path(game).resolve()),
                'mtime_ns': st.st_mtime_ns,
                'size': st.st_size,
                'exe_mtime_ns': exe_mtime,
                'exe_size': exe_size,
                'verified_at': time.time(),
            }),
            encoding='utf-8',
        )
    except Exception:
        pass


def generate_eff_source(animestudio, game, prefab, target, work, log, dry=False, regenerate=False, workspace=None, resolver=None):
    """Generate one unpacked official .eff source package with AnimeStudio."""
    target = Path(target).resolve()
    if (target / 'mod.ini').is_file() and not regenerate:
        print('[source] existing', target, flush=True)
        return target
    if not regenerate and not dry:
        from studio.core.official_sources import is_valid_official_package, legacy_hashed_package_path
        legacy = legacy_hashed_package_path(data_root(), prefab)
        if legacy != target and is_valid_official_package(legacy):
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(legacy), str(target))
                if legacy.parent.is_dir() and not any(legacy.parent.iterdir()):
                    legacy.parent.rmdir()
                write_source_info(target, prefab)
                print('[source] reused legacy viewer package:', target, flush=True)
                return target
            except OSError:
                pass
    if target.exists() and not regenerate:
        raise RuntimeError(f'source target exists but is not a valid unpacked .eff directory: {target}')
    stem = Path(prefab).stem
    staging = Path(work).resolve() / 'source-generation' / stem
    workspace = Path(workspace).resolve() if workspace else (resolve_deps_dir() / 'animestudio-workspace').resolve()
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
            import_args = ['--import-eff-index', game, workspace, archive]
            import_log = Path(log).with_name('source-index-import.log')
            try:
                print('[source] trying prebuilt index', version, flush=True)
                emit_progress(stage='index', name=tr('cli.progress.import_prebuilt_index', version=version), percent=30)
                run_windows_tool(animestudio, import_args, import_log, dry)
                print('[source] prebuilt index imported', flush=True)
            except RuntimeError:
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

    if dry:
        run([animestudio, '--update-eff-index', game, workspace], Path(log).with_name('source-index-update.log'), dry=True)
    elif regenerate or not _index_recently_verified(workspace, Path(game)):
        print('[source] updating AnimeStudio index in', workspace, flush=True)
        index_log = Path(log).with_name('source-index-update.log')
        rc = run_index_update_streamed(animestudio, game, workspace, ROOT, log_file=index_log)
        if rc:
            raise RuntimeError(f'AnimeStudio index update failed ({rc}): {index_log}')
        _record_index_verified(workspace, Path(game))
    else:
        print('[source] AnimeStudio index recently verified; skipping redundant index scan', flush=True)

    print('[source] generating', target, 'from', prefab, flush=True)
    emit_progress(stage='source', name=tr('cli.progress.export_official_source', stem=stem), percent=85)

    exported_in_process = False
    if not dry and pc.NATIVE_WINDOWS:
        try:
            from studio.core.endfield_exporter import endfield_exporter
            exporter = endfield_exporter(Path(animestudio).parent, Path(game), workspace)
            expected.parent.mkdir(parents=True, exist_ok=True)
            exporter.export_prefab_package(prefab, expected)
            exported_in_process = (expected / 'mod.ini').is_file()
        except Exception as exc:
            print('[source] in-process exporter unavailable, falling back to AnimeStudio CLI:', exc, flush=True)

    if not exported_in_process:
        export_args = ['--export-eff-prefab', game, workspace, prefab, staging]
        run_windows_tool(animestudio, export_args, log, dry)
    if dry:
        return target
    try:
        if not (expected / 'mod.ini').is_file():
            raise RuntimeError(f'AnimeStudio did not produce expected source package: {expected}')
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            backup = target.with_name(target.name + '.backup-' + time.strftime('%Y%m%d-%H%M%S'))
            shutil.move(str(target), str(backup))
            print('[source] previous source moved to', backup, flush=True)
        shutil.move(str(expected), str(target))
        try:
            write_source_info(target, prefab)
        except Exception as exc:
            print('[source] WARNING failed to write source version marker:', exc, flush=True)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
    emit_progress(stage='source', name=tr('cli.progress.official_source_ready', stem=stem), percent=100)
    print('[source] generated', target, flush=True)
    return target


def main():
    _ensure_utf8_stdio()
    if len(sys.argv) >= 2 and sys.argv[1] == '--deps-action':
        from studio.deps.resolver import _cli_main as deps_cli_main
        return deps_cli_main(['--action', *sys.argv[2:]])
    from studio.version import APP_NAME, APP_VERSION
    ap = argparse.ArgumentParser(description=f'{APP_NAME} v{APP_VERSION} - Convert one EFMI/XXMI mod to an EFF Format 3 package')
    ap.add_argument('--version', action='version', version=f'{APP_NAME} {APP_VERSION}')
    ap.add_argument('--lang', choices=['system', 'zh-CN', 'en-US'], help='override UI/progress language for this run')
    ap.add_argument('--data-root', help='writable data root for dependencies/inputs/outputs/work (default: portable root or launcher config)')
    ap.add_argument('--mod', required=True, help='EFMI/XXMI mod directory')
    ap.add_argument('--eff', help='official unpacked .eff source package; generated with AnimeStudio when missing')
    ap.add_argument('--character', help='character id/alias/internal code in config/characters.json (auto-detected if omitted)')
    ap.add_argument('--profile', help='per-mod override JSON (default auto-loads <mod>/efmi2eff.json or mod-profiles/<mod>.json)')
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
    ap.add_argument('--lods', help='comma separated LOD targets (default 0,1,2,3)')
    ap.add_argument('--ttl-material-token', help='explicit official transparent mesh token (auto-detected when omitted)')
    ap.add_argument('--no-ttl', action='store_true', help='disable automatic TTL transparent material export')
    ap.add_argument('--no-switches', action='store_true')
    ap.add_argument('--no-colors', action='store_true', help='disable automatic colour-variant switches detected from EFMI bindings')
    ap.add_argument('--audit', action='store_true', help='run full 3-script Blender audits (bone_sources, verify_eff_import, geometry) + mod.ini key/texture checks after export')
    ap.add_argument('--switch-overrides', help=tr('cli.help.switch_overrides'))
    ap.add_argument('--switch-key', action='append', help='override one switch key, for example $swapkey0=F4; repeatable')
    ap.add_argument('--switch-label', action='append', help=tr('cli.help.switch_label'))
    ap.add_argument('--physics', choices=['off', 'inherit'], help='experimental physics conversion')
    ap.add_argument('--max-texture-size', type=int, default=0, help='optional VRAM optimization: cap exported DDS textures (e.g. 4096, 2048, 1024; -1 = smart half-step 8K->4K/4K->2K; 0 = keep original)')
    ap.add_argument('--keep-blends', action='store_true', help='save intermediate .blend files (uses multi-process legacy mode or saves conversion blend)')
    ap.add_argument('--legacy-multiprocess', action='store_true', help='force legacy 7-process Blender execution instead of fast single-session pipeline')
    ap.add_argument('--official-blend-cache', help='directory for per-character cached official .blend files (default work/official-blend-cache)')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if args.lang and args.lang != 'system':
        os.environ['EFMI2EFF_LANG'] = args.lang
        set_language(args.lang)
    if args.data_root:
        os.environ[DATA_ROOT_ENV] = str(Path(args.data_root).expanduser().resolve())
    DATA = export_data_root_env()
    from studio.core.settings import apply_wine_environment
    apply_wine_environment()

    mod = rel_or_abs(args.mod).resolve()
    if not mod.is_dir():
        raise SystemExit(f'mod directory not found: {mod}')

    # Layer 3: per-mod profile (never leaks across mods)
    profile, profile_path = load_mod_profile(None, mod, args.profile)
    if profile_path:
        print('[profile] loaded per-mod profile:', profile_path, flush=True)

    # Layer 1: character registry (explicit CLI > profile > auto-detect)
    char_key = args.character or profile.get('character')
    if not char_key and not args.eff and not args.prefab:
        detected_id, reason = auto_detect_character(None, mod)
        if detected_id:
            char_key = detected_id
            print(f'[character] auto-detected {detected_id} ({reason})', flush=True)
    char_info = resolve_character(None, char_key) if char_key else {}

    # Effective Layer 2 + Layer 3 options
    opts = dict(PIPELINE_DEFAULTS)
    for k in ('efmi_materials', 'ttl_transparent', 'switches', 'color_switches', 'lods', 'physics', 'ttl_material_token', 'cloth_weight_transfer'):
        if k in char_info:
            opts[k] = char_info[k]
        if k in profile:
            opts[k] = profile[k]

    stem = mod_stem(mod)
    out = rel_or_abs(args.out).resolve() if args.out else (DATA / 'outputs' / 'exports' / (stem + '-eff')).resolve()
    work = rel_or_abs(args.work).resolve() if args.work else (DATA / 'work' / 'convert' / stem).resolve()
    reports = rel_or_abs(args.reports).resolve() if args.reports else (DATA / 'outputs' / 'reports').resolve()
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
        DATA,
        interactive=not args.non_interactive,
        assume_yes=args.yes,
        allow_download=not args.no_download,
    )

    prefab = args.prefab or char_info.get('prefab')
    if args.eff:
        eff = rel_or_abs(args.eff).resolve()
    elif char_info.get('official_package'):
        eff = Path(char_info['official_package']).resolve()
    else:
        eff = None
    if eff is None:
        if not prefab:
            raise SystemExit('official .eff package is required (--eff, --character, or --prefab)')
        eff = (DATA / 'inputs' / 'eff-character-sources' / (Path(prefab).stem + '.eff')).resolve()

    needs_source = args.regenerate_source or not (eff / 'mod.ini').is_file()
    if not needs_source:
        stale_reason = source_stale_reason(eff)
        if stale_reason:
            print(f'[source] WARNING official source is stale ({stale_reason}): {eff}', flush=True)
            print(f'[source] current AnimeStudio is v{ANIMESTUDIO_VERSION}; rebuilding keeps the package in sync with the current toolchain', flush=True)
            if prefab:
                if args.yes or args.non_interactive:
                    regen = True
                else:
                    regen = resolver.confirm(f'official source is stale ({stale_reason}); regenerate with AnimeStudio v{ANIMESTUDIO_VERSION}?', default=True)
                if regen:
                    print('[source] auto-regenerating stale official source', flush=True)
                    args.regenerate_source = True
                    needs_source = True
                else:
                    print('[source] continuing with stale source at user request', flush=True)
            else:
                print('[source] no prefab known for this package; cannot auto-regenerate, continuing with stale data', flush=True)
    if needs_source:
        if not prefab:
            raise SystemExit(f'official source missing at {eff}; provide --prefab or --character to generate it with AnimeStudio')
        if args.dry_run:
            print('[dry-run] would generate official source:', eff, 'from', prefab)
        else:
            animestudio = resolver.resolve_animestudio(args.animestudio)
            game = resolver.resolve_game_dir(args.game, char_info.get('game'))
            generate_eff_source(animestudio, game, prefab, eff, work, logs / 'source-generation.log',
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
    # Host/Wine boundary for this run: job files and slot maps handed to a
    # Windows Blender must carry Windows paths, and a native Unix Blender can
    # never load the Windows-only EFF author DLLs.
    bridge = None
    if args.backend == 'blender-exe' and blender.is_file():
        bridge = pc.BlenderBridge(blender)
        if not bridge.export_capable:
            raise SystemExit(pc.export_backend_error(blender))
        if bridge.uses_wine:
            print('[deps] Blender:', bridge.describe(), flush=True)
    scripts_root = blender_scripts_root(addon_path)
    if addon_path:
        os.environ['EFF_ADDON_DIR'] = str(addon_path)
    if args.backend == 'blender-exe' and scripts_root is not None:
        os.environ['BLENDER_USER_SCRIPTS'] = str(scripts_root)

    eff_res_root = resolver.eff_resource_root()
    os.environ['EFF_RESOURCE_ROOT'] = str(eff_res_root)
    shared_tools = resolver.find_eff_native_tools()
    if shared_tools:
        print('[deps] EFF shared native tools:', shared_tools, flush=True)
        # A toolchain reused from another data root is invisible to the addon's
        # EFF_RESOURCE_ROOT lookup; pass the explicit override so the export
        # stage never re-downloads the ~93 MB package.
        if resolver.native_tools_are_reused(shared_tools):
            os.environ.setdefault('EFF_NATIVE_TOOLS_DIR', str(shared_tools))
            print('[deps] reusing shared tools from another Studio data root (EFF_NATIVE_TOOLS_DIR)', flush=True)
    elif args.dry_run:
        print('[dry-run] would prepare EFF shared native tools in', eff_res_root)
    else:
        offline_archive = os.environ.get(native_tools.ARCHIVE_ENV, '').strip()
        if not offline_archive and not getattr(resolver, 'allow_download', True):
            raise SystemExit('EFF shared native tools are required; downloads are disabled by --no-download')
        if not resolver.confirm(tr('cli.prompt.shared_tools'), default=False):
            raise SystemExit('EFF shared native tools are required; download declined')
        emit_progress(stage='shared_tools', name=tr('cli.progress.prepare_shared_tools'), percent=-1)
        installed = None
        try:
            installed = native_tools.install_native_tools(
                eff_res_root / 'tools',
                emit=emit_progress,
                name=tr('deps.progress.shared_tools_package'),
                log=lambda line: print(line, flush=True),
            )
        except native_tools.NativeToolsError as exc:
            print('[deps] host-side shared-tools install failed; using the EFF_Blender installer:', exc, flush=True)
        if installed is not None:
            os.environ['EFF_NATIVE_TOOLS_DIR'] = str(installed)
            print('[deps] EFF shared native tools installed:', installed, flush=True)
        else:
            run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'prepare_shared_tools.py', [],
                               logs / '00b_shared_tools.log', args.backend, blender, args.dry_run,
                               factory=True, addon_path=addon_path)

    emit_progress(stage='pipeline', step='slotmap', name=tr('cli.progress.build_bone_slot_map'), percent=12)
    run_python_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'bone_slots.py', [mod, eff, slot_map], logs / '00_slotmap.log', args.dry_run)

    # bone_slots.py is host Python and writes host paths; Blender may need a
    # translated copy (the report keeps the host form for the GUI).
    blender_slot_map = slot_map
    if bridge is not None and bridge.uses_wine and not args.dry_run:
        blender_slot_map = bridge.copy_json_for_blender(slot_map, work / f'{stem}-bone-slot-map.windows.json')

    physics_mode = args.physics or opts.get('physics', 'off')
    switch_overrides = {}
    for src_map in (char_info.get('switch_overrides'), profile.get('switch_overrides')):
        if isinstance(src_map, dict):
            for variable, value in src_map.items():
                switch_overrides.setdefault(normalize_switch_variable(variable), {}).update(value or {})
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

    bone_rep = reports / f'{stem}-audit-bone-sources.json'
    import_rep = reports / f'{stem}-audit-import.json'
    geom_rep = reports / f'{stem}-audit-geometry.json'

    use_fast_single_session = (
        not args.legacy_multiprocess
        and physics_mode != 'inherit'
    )

    diffuse_manifest = None
    if not args.dry_run and not args.no_colors and not args.no_switches and opts.get('switches', True) and opts.get('color_switches', True):
        from studio.pipeline.efmi.parser import parse_mod
        from studio.pipeline.efmi.compute_diffuse import panel_diffuse_recipes
        from studio.pipeline.blender.export.textures import bake_untinted_diffuse
        baked = {}
        texture_cache = {}
        for output, recipes in panel_diffuse_recipes(parse_mod(mod)).items():
            baked[output] = []
            for recipe in recipes:
                inputs = tuple(Path(path) if path else None for path in recipe['inputs'])
                preserve_alpha = recipe.get('preserve_base_alpha', False)
                opacity = recipe.get('opacity', 1.0)
                cache_key = (inputs, preserve_alpha, opacity)
                if cache_key not in texture_cache:
                    texture_cache[cache_key] = str(bake_untinted_diffuse(
                        inputs[0], inputs[1:], work / 'baked-diffuse',
                        preserve_base_alpha=preserve_alpha, opacity=opacity,
                    ))
                baked[output].append({'conditions': recipe['conditions'], 'texture': texture_cache[cache_key]})
        if baked:
            diffuse_manifest = work / 'diffuse-variants.json'
            diffuse_manifest.write_text(json.dumps(baked, ensure_ascii=False), encoding='utf-8')

    if use_fast_single_session:
        emit_progress(stage='pipeline', step='export', name=tr('cli.progress.fast_single_session'), percent=45)
        fast_cfg = {
            'diffuse_manifest': str(diffuse_manifest) if diffuse_manifest else None,
            'mod': str(mod),
            'eff': str(eff),
            'slot_map': str(blender_slot_map),
            'out': str(out),
            'work': str(work),
            'reports': str(reports),
            'stem': stem,
            'export_report': str(report),
            'official_blend_cache': str(
                rel_or_abs(args.official_blend_cache).resolve()
                if args.official_blend_cache
                else (DATA / 'work' / 'official-blend-cache').resolve()
            ),
            'lods': args.lods or opts.get('lods', '0,1,2,3'),
            'efmi_materials': bool(opts.get('efmi_materials', True)),
            'ttl_transparent': bool(not args.no_ttl and (opts.get('ttl_transparent', True) or args.ttl_material_token)),
            'ttl_material_token': args.ttl_material_token or opts.get('ttl_material_token') or '',
            'efmi_switches': bool(opts.get('switches', True) and not args.no_switches),
            'color_switches': bool(not args.no_colors and opts.get('color_switches', True) is not False),
            'switch_overrides_path': str(switch_overrides_path) if switch_overrides_path is not None else '',
            'audit': bool(args.audit),
            'keep_blends': bool(args.keep_blends),
            'bone_audit_report': str(bone_rep),
            'import_audit_report': str(import_rep),
            'geom_audit_report': str(geom_rep),
        }
        fast_cfg_path = work / 'fast-job.json'
        if not args.dry_run:
            if bridge is not None and bridge.uses_wine:
                bridge.write_job_file(fast_cfg_path, fast_cfg)
            else:
                fast_cfg_path.write_text(json.dumps(fast_cfg, ensure_ascii=False, indent=2), encoding='utf-8')
        run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'fast_pipeline.py', [fast_cfg_path],
                           logs / '01_fast_pipeline.log', args.backend, blender, args.dry_run, addon_path=addon_path, bridge=bridge)
    else:
        emit_progress(stage='pipeline', step='reconstruct', name=tr('cli.progress.reconstruct_geometry'), percent=28)
        run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'reconstruct.py', [mod, recon_blend, work / 'texture-previews', reports / f'{stem}-reconstruct.json', *([diffuse_manifest] if diffuse_manifest else [])],
                           logs / '01_reconstruct.log', args.backend, blender, args.dry_run, factory=True, addon_path=addon_path)

        emit_progress(stage='pipeline', step='bones', name=tr('cli.progress.write_bone_metadata'), percent=44)
        run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'bone_names.py', [blender_slot_map, named_blend],
                           logs / '02_bones.log', args.backend, blender, args.dry_run, blend=recon_blend, addon_path=addon_path)

        emit_progress(stage='pipeline', step='attach', name=tr('cli.progress.attach_official_skeleton'), percent=60)
        run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'official_attach.py', [eff, blender_slot_map, reports / f'{stem}-attach.json', conversion_blend],
                           logs / '03_attach.log', args.backend, blender, args.dry_run, blend=named_blend, addon_path=addon_path)

        export_blend = conversion_blend
        if physics_mode == 'inherit':
            emit_progress(stage='pipeline', step='physics', name=tr('cli.progress.inherit_physics'), percent=72)
            components_json = eff / 'physics' / 'components.json'
            run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'physics.py', [components_json, physics_blend],
                               logs / '04_physics.log', args.backend, blender, args.dry_run, blend=conversion_blend, addon_path=addon_path)
            export_blend = physics_blend
            cloth_rules = opts.get('cloth_weight_transfer') or []
            if cloth_rules:
                rules_json = work / 'cloth-weight-rules.json'
                if not args.dry_run:
                    rules_json.write_text(json.dumps({'rules': cloth_rules}, ensure_ascii=False, indent=2), encoding='utf-8')
                run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'cloth_weights.py',
                                   [rules_json, cloth_blend, reports / f'{stem}-cloth-weights.json'],
                                   logs / '04b_clothweights.log', args.backend, blender, args.dry_run,
                                   blend=physics_blend, addon_path=addon_path)
                export_blend = cloth_blend

        export_args = [blender_slot_map, out, '--report', report, '--lods', args.lods or opts.get('lods', '0,1,2,3')]
        if opts.get('efmi_materials', True):
            export_args.append('--efmi-materials')
        if not args.no_ttl and (opts.get('ttl_transparent', True) or args.ttl_material_token):
            export_args.append('--ttl-transparent')
        token = args.ttl_material_token or opts.get('ttl_material_token')
        if token:
            export_args.extend(['--ttl-material-token', token])
        if opts.get('switches', True) and not args.no_switches:
            export_args.append('--efmi-switches')
        if args.no_colors or opts.get('color_switches', True) is False:
            export_args.append('--no-color-switches')
        if switch_overrides_path is not None:
            export_args.extend(['--switch-overrides', switch_overrides_path])

        emit_progress(stage='pipeline', step='export', name=tr('cli.progress.export_eff_package'), percent=84)
        run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'export' / 'entry.py', export_args,
                           logs / '05_export.log', args.backend, blender, args.dry_run, blend=export_blend, addon_path=addon_path)

        if args.audit and not args.dry_run:
            emit_progress(stage='pipeline', step='audit', name=tr('cli.progress.run_blender_audits'), percent=90)
            run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'audits' / 'exported_bone_sources.py', [blender_slot_map, out, bone_rep],
                               logs / '06a_audit_bones.log', args.backend, blender, args.dry_run, blend=export_blend, addon_path=addon_path)
            run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'audits' / 'verify_import.py', [out, import_rep],
                               logs / '06b_audit_import.log', args.backend, blender, args.dry_run, addon_path=addon_path)
            run_blender_script(ROOT / 'studio' / 'pipeline' / 'blender' / 'audits' / 'import_geometry.py', [out, geom_rep],
                               logs / '06c_audit_geometry.log', args.backend, blender, args.dry_run, addon_path=addon_path)

    if not args.dry_run:
        copy_mod_preview(mod, out, dry=False)
        tex_cap = int(getattr(args, 'max_texture_size', 0) or 0)
        if tex_cap != 0:
            half_step = tex_cap < 0
            label = tr('cli.progress.smart_half_step') if half_step else f'≤{tex_cap}px BC7'
            emit_progress(stage='pipeline', step='export', name=tr('cli.progress.optimize_textures', label=label), percent=91)
            from studio.core.texture_optimizer import optimize_eff_packages
            opt_res = optimize_eff_packages(DATA, [out], max_dim=0 if half_step else tex_cap, compress_rgba=True, half_step=half_step, backup=False)
            print(f"[texopt] optimized={opt_res['optimized']} saved={opt_res['saved_mb']}MB ({opt_res['before_mb']}MB -> {opt_res['after_mb']}MB)", flush=True)

    if args.audit and not args.dry_run:
        emit_progress(stage='pipeline', step='audit_check', name=tr('cli.progress.validate_audits'), percent=93)

        audit_errors = []
        audit_warnings = []
        bdata = json.loads(bone_rep.read_text(encoding='utf-8'))
        bc = bdata.get('counts') or {}
        if int(bc.get('mismatched_groups', 0)) > 0:
            audit_errors.append(f'bone_sources mismatch: {bc["mismatched_groups"]} groups across {bc.get("mismatch_objects", 0)} objects')
        idata = json.loads(import_rep.read_text(encoding='utf-8'))
        if idata.get('import_result') != ['FINISHED']:
            audit_errors.append(f'verify_eff_import failed: {idata.get("import_result")}')
        gdata = json.loads(geom_rep.read_text(encoding='utf-8'))
        for o in gdata.get('objects') or []:
            if o.get('name') == 'Cube' and not o.get('section'):
                continue
            if int(o.get('bad_or_huge_vertices', 0)) > 0:
                audit_errors.append(f'geometry bad_or_huge_vertices in {o["name"]}: {o["bad_or_huge_vertices"]}')
            if int(o.get('bad_weight_values', 0)) > 0:
                audit_errors.append(f'geometry bad_weight_values in {o["name"]}: {o["bad_weight_values"]}')
            if int(o.get('huge_edge_tris', 0)) > 0:
                audit_errors.append(f'geometry huge_edge_tris (>0.85m) in {o["name"]}: {o["huge_edge_tris"]} (max_edge={o.get("max_edge_len")}m)')
        # Check mod.ini for EFF global shortcut overlap and missing textures
        reserved_keys = {'F9', 'F10', 'F11', 'F12', 'INSERT', 'INS', 'HOME', 'END', 'ESCAPE', 'ALT+F4'}
        mi_txt = (out / 'mod.ini').read_text(encoding='utf-8', errors='replace')
        cur_sec = ''
        for line in mi_txt.splitlines():
            s = line.strip()
            if s.startswith('['):
                cur_sec = s
            elif cur_sec.startswith('[KeySwitch') and s.lower().startswith('key='):
                k = s.split('=', 1)[1].strip().upper()
                if k in reserved_keys:
                    audit_errors.append(f'reserved global key overlap in {cur_sec}: {k}')
        src_dds = list(mod.rglob('*.dds'))
        exp_dds = list((out / 'textures').glob('*.dds')) if (out / 'textures').is_dir() else []
        if src_dds and not exp_dds:
            audit_warnings.append(f'source has {len(src_dds)} .dds textures but exported 0 textures')
        print(f'[audit] bones_checked={bc.get("checked_groups", 0)} bone_mismatches={bc.get("mismatched_groups", 0)} import={idata.get("import_result")} geom_objs={len(gdata.get("objects") or [])} exp_dds={len(exp_dds)} errors={len(audit_errors)} warnings={len(audit_warnings)}', flush=True)
        for w in audit_warnings:
            print(f'[audit] WARNING: {w}', flush=True)
        if audit_errors:
            for e in audit_errors:
                print(f'[audit] FAIL: {e}', file=sys.stderr, flush=True)
            raise SystemExit('Post-export Blender audit failed: ' + '; '.join(audit_errors))

    if not args.dry_run:
        try:
            from studio.core.export_manifest import write_export_manifest
            write_export_manifest(
                out,
                character=str(char_info.get('id') or char_key or ''),
                source_eff=eff,
                pipeline='fast' if use_fast_single_session else 'legacy',
            )
        except Exception as exc:
            print('[export] WARNING failed to write export manifest:', exc, flush=True)

    final_out = out
    if args.install:
        target_root = rel_or_abs(args.install).resolve()
        is_library = target_root.name.lower() == 'mod_library'
        emit_progress(stage='pipeline', step='install',
                      name=tr('cli.progress.install_to_library') if is_library else tr('cli.progress.install_to_mods'),
                      percent=95)
        target = target_root / out.name
        if not args.dry_run:
            target_root.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.rmtree(target)
            # Avoid leaving a permanent duplicate in outputs/exports when --out
            # was not explicitly requested by the user.
            if not args.out:
                try:
                    shutil.move(str(out), str(target))
                except OSError:
                    shutil.copytree(out, target)
                    shutil.rmtree(out, ignore_errors=True)
                final_out = target
            else:
                shutil.copytree(out, target)
            if is_library:
                for ini_file in target.rglob('mod.ini'):
                    if ini_file.is_file():
                        ini_file.rename(ini_file.with_name('mod.ini.off'))
        print('INSTALLED', target, flush=True)
    emit_progress(stage='pipeline', step='done', name=tr('cli.progress.conversion_complete'), percent=100)
    if not args.dry_run and final_out.is_dir():
        try:
            health = summarize_export_health(final_out, logs)
            print('HEALTH', json.dumps(health, ensure_ascii=False, separators=(',', ':')), flush=True)
        except Exception:
            pass
    print('DONE', final_out)
    print('WORK', work)
    print('LOGS', logs)
    print('REPORTS', reports)
    return 0


def summarize_export_health(pkg_dir: Path, logs_dir: Path | None = None) -> dict:
    """Compute a concise post-export health summary for UI badges & diagnostics."""
    ini_path = pkg_dir / 'mod.ini'
    if not ini_path.is_file():
        ini_path = pkg_dir / 'mod.ini.off'
    switches = 0
    controls = 0
    has_physics = False
    if ini_path.is_file():
        ini_txt = ini_path.read_text(encoding='utf-8', errors='replace')
        switches = len(re.findall(r'^\[KeySwitch[^\]]*\]', ini_txt, re.MULTILINE | re.IGNORECASE))
        controls = len(re.findall(r'^\[Control[^\]]*\]', ini_txt, re.MULTILINE | re.IGNORECASE))
        has_physics = bool(re.search(r'^\[ResourcePhysics[^\]]*\]', ini_txt, re.MULTILINE | re.IGNORECASE))
    meshes = sum(1 for _ in pkg_dir.rglob('*.mesh'))
    textures = sum(1 for p in pkg_dir.rglob('*') if p.is_file() and p.suffix.lower() in ('.dds', '.png') and not p.stem.lower().startswith('preview'))
    has_preview = any((pkg_dir / f'preview{ext}').is_file() for ext in ('.jpg', '.jpeg', '.png', '.webp'))
    repaired = 0
    if logs_dir and logs_dir.is_dir():
        for lf in logs_dir.glob('*.log'):
            try:
                txt = lf.read_text(encoding='utf-8', errors='replace')
                for m in re.finditer(r'DEGENERATE_TRIANGLES_REPAIRED\s+\S+\s+uv=(\d+)\s+position=(\d+)\s+normals=(\d+)', txt):
                    repaired += int(m.group(1)) + int(m.group(2)) + int(m.group(3))
            except OSError:
                pass
    return {
        'meshes': meshes,
        'textures': textures,
        'switches': switches,
        'controls': controls,
        'physics': has_physics,
        'repairedTriangles': repaired,
        'hasPreview': has_preview,
    }


def find_mod_preview_image(mod_root: Path) -> Path | None:
    """Locate the best preview image (preview.* / 1.* / cover) in mod_root or its wrapper parent."""
    exts = ('.png', '.jpg', '.jpeg', '.webp')
    bad_stems = {'logo', 'icon', 'button', 'slot', 'slothover', 'menu', 'bg', 'ui', 'panel', 'eff', 'k', 'mme', 'panel_icon'}
    search_dirs = [mod_root]
    cur = mod_root.parent
    for _ in range(2):
        if cur != mod_root and cur.is_dir() and cur.name.lower() not in ('efmi-mods', 'downloads', 'reconvert-inputs', 'work', 'inputs', 'mods'):
            try:
                subdirs = [d for d in cur.iterdir() if d.is_dir()]
                if len(subdirs) <= 6:
                    search_dirs.append(cur)
                    cur = cur.parent
                    continue
            except Exception:
                pass
        break

    candidates: list[tuple[tuple[int, int], Path]] = []
    for depth, sdir in enumerate(search_dirs):
        try:
            entries = list(sdir.iterdir())
        except Exception:
            continue
        for p in entries:
            if not p.is_file() or p.suffix.lower() not in exts:
                continue
            stem = p.stem.lower()
            if stem in bad_stems or any(stem.startswith(b) for b in ('bg_', 'ui_', 'slot', 'icon_', 'btn_')) or (stem.startswith('ui') and stem[2:].isdigit()):
                continue
            sz = p.stat().st_size
            if sz < 8192:
                continue
            if stem == 'preview':
                prio = 100
            elif stem in ('1', '0', 'cover', 'thumb', 'thumbnail', 'banner'):
                prio = 90
            elif any(tok in stem for tok in ('preview', 'cover', '展示', '预览', '效果')):
                prio = 80
            else:
                prio = 50 - depth * 5
            candidates.append(((prio, sz), p))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def copy_mod_preview(mod_root: Path, out_dir: Path, dry: bool = False) -> Path | None:
    src = find_mod_preview_image(mod_root)
    if src is None:
        return None
    if dry:
        return out_dir / 'preview.jpg'
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob('preview.*'):
        old.unlink(missing_ok=True)
    dst = out_dir / 'preview.jpg'
    try:
        from PIL import Image
        with Image.open(src) as im:
            im = im.convert('RGB')
            im.thumbnail((768, 768), Image.Resampling.LANCZOS)
            im.save(dst, format='JPEG', quality=88, optimize=True)
        print(f'[preview] saved {dst.name} from {src.name} ({dst.stat().st_size // 1024} KB)', flush=True)
        return dst
    except Exception:
        ext = src.suffix.lower()
        if ext in ('.jpg', '.jpeg', '.png'):
            fallback = out_dir / f'preview{ext}'
            shutil.copy2(src, fallback)
            print(f'[preview] copied {fallback.name} from {src.name}', flush=True)
            return fallback
        return None


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print('ERROR', exc, file=sys.stderr)
        raise SystemExit(1)
