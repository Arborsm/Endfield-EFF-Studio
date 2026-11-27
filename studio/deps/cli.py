"""Dependency-manager command line interface."""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile

from studio.paths import app_root
from studio.deps.constants import ANIMESTUDIO_VERSION, BLENDER_VERSION, EFF_ADDON_VERSION
from studio.deps.index import run_index_update_streamed
from studio.deps.progress import _ensure_utf8_stdio, emit_progress
from studio.deps.resolver import DependencyResolver


def _cli_main(argv=None):
    _ensure_utf8_stdio()
    ap = argparse.ArgumentParser(description='Probe or install converter dependencies with structured progress')
    ap.add_argument('--action', required=True, choices=[
        'probe', 'install-blender', 'install-addon', 'update-addon',
        'install-animestudio', 'update-animestudio',
        'install-shared-tools', 'download-index', 'update-index', 'import-index',
        'install-eff-runtime', 'uninstall-eff-runtime',
        'install-switcher', 'uninstall-switcher',
    ])
    ap.add_argument('--game', help='Arknights Endfield game directory')
    ap.add_argument('--blender', help='Explicit Blender 5.2 path')
    ap.add_argument('--eff-addon', help='Explicit EFF_Blender addon path')
    ap.add_argument('--animestudio', help='Explicit AnimeStudio path')
    ap.add_argument('--index-file', help='Local .effindex.gz archive path for import-index')
    ap.add_argument('--yes', action='store_true')
    args = ap.parse_args(argv)

    root = app_root()
    resolver = DependencyResolver(root, interactive=not args.yes, assume_yes=args.yes, allow_download=True)

    if args.action == 'probe':
        print(json.dumps(resolver.probe_all(args.game, args.blender, args.eff_addon, args.animestudio), ensure_ascii=False, indent=2))
        return 0
    if args.action == 'install-blender':
        path = resolver.resolve_blender(args.blender)
        print('READY blender', path, flush=True)
        return 0
    if args.action == 'install-addon':
        path = resolver.resolve_eff_addon(args.eff_addon)
        print('READY eff_addon', path, flush=True)
        return 0
    if args.action == 'update-addon':
        path, tag = resolver.update_eff_addon()
        print('READY eff_addon', tag, path, flush=True)
        return 0
    if args.action == 'install-animestudio':
        path = resolver.resolve_animestudio(args.animestudio)
        print('READY animestudio', path, flush=True)
        return 0
    if args.action == 'update-animestudio':
        path, tag = resolver.update_animestudio()
        print('READY animestudio', tag, path, flush=True)
        return 0
    if args.action == 'install-shared-tools':
        blender = resolver.resolve_blender(args.blender)
        addon_parent = resolver.resolve_eff_addon(args.eff_addon)
        os.environ['BLENDER_USER_SCRIPTS'] = str(addon_parent.parent if addon_parent.name.lower() == 'addons' else addon_parent)
        os.environ['EFF_RESOURCE_ROOT'] = str(resolver.eff_resource_root())
        emit_progress(stage='shared_tools', name='正在准备 EFF Shared Native Tools', percent=-1)
        cmd = [str(blender), '-b', '--factory-startup', '-noaudio', '--python', str(root / 'studio' / 'pipeline' / 'blender' / 'prepare_shared_tools.py')]
        cp = subprocess.run(cmd, cwd=root)
        if cp.returncode:
            raise SystemExit(cp.returncode)
        emit_progress(stage='shared_tools', name='EFF Shared Native Tools 已就绪', percent=100)
        print('READY shared_tools', resolver.find_eff_native_tools(), flush=True)
        return 0
    if args.action == 'download-index':
        animestudio = resolver.resolve_animestudio(args.animestudio)
        game = resolver.resolve_game_dir(args.game)
        ws = (root / 'dependencies' / 'animestudio-workspace').resolve()
        ws.mkdir(parents=True, exist_ok=True)
        emit_progress(stage='index', name='正在查询 GitHub 预建索引目录', percent=-1)
        dl = resolver.download_prebuilt_eff_index()
        if not dl:
            raise SystemExit('未找到可用的云端预建索引，请改用“本地增量更新”')
        archive, version = dl
        emit_progress(stage='index', name=f'正在校验并导入预建索引 {version}', percent=-1)
        cp = subprocess.run(
            [str(animestudio), '--import-eff-index', str(game), str(ws), str(archive)],
            cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
        )
        if cp.stdout:
            print(cp.stdout, end='', flush=True)
        if cp.returncode:
            if 'does not match the installed game content' in (cp.stdout or ''):
                print('WARNING 云端预建索引与当前游戏版本不匹配，自动回退为本地增量更新…', flush=True)
                rc = run_index_update_streamed(animestudio, game, ws, root)
                if rc:
                    raise SystemExit(rc)
            else:
                raise SystemExit(cp.returncode)
        emit_progress(stage='index', name='Endfield 资产索引已就绪', percent=100)
        print('READY eff_index', ws / 'index' / 'endfield_assets.eidx', flush=True)
        return 0
    if args.action == 'import-index':
        if not args.index_file or not Path(args.index_file).is_file():
            raise SystemExit('请指定有效的本地索引包 (.effindex.gz)')
        animestudio = resolver.resolve_animestudio(args.animestudio)
        game = resolver.resolve_game_dir(args.game)
        ws = (root / 'dependencies' / 'animestudio-workspace').resolve()
        ws.mkdir(parents=True, exist_ok=True)
        emit_progress(stage='index', name=f'正在导入本地索引包 {Path(args.index_file).name}', percent=-1)
        cp = subprocess.run(
            [str(animestudio), '--import-eff-index', str(game), str(ws), str(Path(args.index_file).resolve())],
            cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
        )
        if cp.stdout:
            print(cp.stdout, end='', flush=True)
        if cp.returncode:
            raise SystemExit(cp.returncode)
        emit_progress(stage='index', name='本地索引包导入完成', percent=100)
        print('READY eff_index', ws / 'index' / 'endfield_assets.eidx', flush=True)
        return 0
    if args.action == 'update-index':
        animestudio = resolver.resolve_animestudio(args.animestudio)
        game = resolver.resolve_game_dir(args.game)
        ws = (root / 'dependencies' / 'animestudio-workspace').resolve()
        ws.mkdir(parents=True, exist_ok=True)
        idx_file = ws / 'index' / 'endfield_assets.eidx'
        rc = run_index_update_streamed(animestudio, game, ws, root)
        if rc:
            raise SystemExit(rc)
        emit_progress(stage='index', name='Endfield 资产索引更新完成', percent=100)
        print('READY eff_index', idx_file, flush=True)
        return 0
    if args.action == 'install-eff-runtime':
        dst, tag = resolver.install_eff_runtime(args.game)
        print('READY eff_runtime', tag, dst, flush=True)
        return 0
    if args.action == 'uninstall-eff-runtime':
        resolver.uninstall_eff_runtime(args.game)
        print('UNINSTALLED eff_runtime', flush=True)
        return 0
    if args.action == 'install-switcher':
        dst = resolver.install_eff_switcher(args.game)
        print('READY eff_switcher', dst, flush=True)
        return 0
    if args.action == 'uninstall-switcher':
        resolver.uninstall_eff_switcher(args.game)
        print('UNINSTALLED eff_switcher', flush=True)
        return 0
    return 0
