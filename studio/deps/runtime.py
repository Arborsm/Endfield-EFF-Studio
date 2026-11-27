"""EFF runtime framework installation logic."""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile

from studio.paths import app_root
from studio.deps.progress import emit_progress
from studio.deps.constants import (
    ANIMESTUDIO_SHA256,
    ANIMESTUDIO_URL,
    ANIMESTUDIO_VERSION,
    BLENDER_SHA256,
    BLENDER_URL,
    BLENDER_VERSION,
    EFF_ADDON_SHA256,
    EFF_ADDON_URL,
    EFF_ADDON_VERSION,
)


class RuntimeMixin:
    def fetch_latest_eff_release(self) -> tuple[str, str, str]:
        return self.fetch_latest_github_asset('ssice-a/EFF', '_dll.zip')
    def install_eff_runtime(self, explicit_game=None) -> tuple[Path, str]:
        game_dir = self.resolve_game_dir(explicit_game)
        emit_progress(stage='eff_runtime', name='正在查询 ssice-a/EFF 最新版本', percent=5)
        tag, asset_name, url = self.fetch_latest_eff_release()
        self.log(f'latest EFF release: {tag} ({asset_name})')
        archive = self.download(f'EFF {tag}', url, sha256=None)

        staging = (self.downloads / f'eff_runtime_{tag}.extracting').resolve()
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True, exist_ok=True)
        try:
            self.safe_extract(archive, staging, name=f'EFF {tag}')
            eff_dll_hits = [p for p in staging.rglob('eff.dll') if p.is_file()]
            if not eff_dll_hits:
                raise RuntimeError(f'{asset_name} 中未找到 eff.dll')
            eff_dll_src = eff_dll_hits[0]
            # Locate package root (parent of plugin/ when structured as plugin/eff.dll)
            pkg_root = eff_dll_src.parent.parent if eff_dll_src.parent.name.lower() == 'plugin' else eff_dll_src.parent

            # Backup original Microsoft d3dcompiler_47.dll (>1 MB) once before replacing with proxy
            orig_d3d = game_dir / 'd3dcompiler_47.dll'
            bak_d3d = game_dir / 'd3dcompiler_47.dll.bak'
            if orig_d3d.is_file() and not bak_d3d.is_file() and orig_d3d.stat().st_size > 1024 * 1024:
                shutil.copy2(orig_d3d, bak_d3d)
                self.log(f'backed up original d3dcompiler_47.dll -> {bak_d3d}')

            emit_progress(stage='eff_runtime', name=f'正在部署 EFF {tag} 到游戏目录', percent=85)
            plugin_dir = game_dir / 'plugin'
            plugin_dir.mkdir(parents=True, exist_ok=True)
            (plugin_dir / 'mods').mkdir(parents=True, exist_ok=True)
            (plugin_dir / 'mod_library').mkdir(parents=True, exist_ok=True)

            copied = []
            for src in pkg_root.rglob('*'):
                if not src.is_file():
                    continue
                rel = src.relative_to(pkg_root)
                dst = game_dir / rel
                # Preserve user's existing eff.ini and mods/state.ini on update
                if rel.as_posix().lower() == 'plugin/eff.ini' and dst.is_file():
                    self.log('preserving existing plugin/eff.ini')
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(src, dst)
                    copied.append(rel.as_posix())
                except PermissionError as exc:
                    raise RuntimeError(f'无法写入 {rel.as_posix()}（文件被占用）。请先关闭终末地游戏后再安装或更新 EFF。') from exc

            ver_meta = plugin_dir / '.eff-runtime-version.json'
            ver_meta.write_text(json.dumps({
                'tag': tag,
                'asset': asset_name,
                'installed_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'files': copied,
            }, ensure_ascii=False, indent=2), encoding='utf-8')
            emit_progress(stage='eff_runtime', name=f'EFF {tag} 安装/更新完成', percent=100)
            self.log(f'installed EFF {tag} -> {game_dir} ({len(copied)} files)')
            return plugin_dir / 'eff.dll', tag
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
    def uninstall_eff_runtime(self, explicit_game=None) -> bool:
        game_dir = self.resolve_game_dir(explicit_game)
        plugin_dir = game_dir / 'plugin'
        emit_progress(stage='eff_runtime', name='正在卸载 EFF 运行时框架（保留 mods 与配置）', percent=50)
        removed = False
        for rel in ('plugin/eff.dll', 'plugin/package-protocol.json', 'plugin/.eff-runtime-version.json'):
            p = game_dir / rel
            if p.is_file():
                try:
                    p.unlink()
                    removed = True
                except PermissionError as exc:
                    raise RuntimeError(f'无法删除 {rel}（文件被占用）。请先关闭终末地游戏后再卸载。') from exc
        # Restore original d3dcompiler_47.dll if backup exists
        orig_d3d = game_dir / 'd3dcompiler_47.dll'
        bak_d3d = game_dir / 'd3dcompiler_47.dll.bak'
        if bak_d3d.is_file():
            try:
                if orig_d3d.is_file():
                    orig_d3d.unlink()
                shutil.move(str(bak_d3d), str(orig_d3d))
                removed = True
            except PermissionError as exc:
                raise RuntimeError('无法恢复 d3dcompiler_47.dll（文件被占用）。请先关闭终末地游戏。') from exc
        # Remove small proxy vulkan-1.dll if present
        vk = game_dir / 'vulkan-1.dll'
        if vk.is_file() and vk.stat().st_size < 1024 * 1024:
            try:
                vk.unlink()
            except PermissionError:
                pass
        emit_progress(stage='eff_runtime', name='已卸载 EFF 框架（plugin/mods 与 mod_library 已保留）', percent=100)
        return removed
