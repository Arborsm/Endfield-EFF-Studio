"""EFF Mod Switcher installation logic."""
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


class SwitcherMixin:
    def find_bundled_switcher_dll(self) -> Path | None:
        for cand in (
            self.root / 'plugins' / 'eff-mod-switcher' / 'bin' / 'eff_mod_switcher.dll',
            self.root / 'plugins' / 'eff-mod-switcher' / 'eff_mod_switcher.dll',
            self.root / 'plugins' / 'eff_mod_switcher.dll',
        ):
            if cand.is_file():
                return cand.resolve()
        return None
    def find_bundled_character_icons(self) -> Path | None:
        for cand in (
            self.root / 'assets' / 'character_icons',
            self.root / 'plugins' / 'eff-mod-switcher' / 'icons',
        ):
            if cand.is_dir() and any(cand.glob('*.png')):
                return cand.resolve()
        return None
    def install_eff_switcher(self, explicit_game=None) -> Path:
        bundled_dll = self.find_bundled_switcher_dll()
        if not bundled_dll:
            raise RuntimeError('未找到内置 eff_mod_switcher.dll，请先编译插件或使用完整发行包')
        game_dir = self.resolve_game_dir(explicit_game)
        plugin_dir = (game_dir / 'plugin').resolve()
        plugin_dir.mkdir(parents=True, exist_ok=True)
        (plugin_dir / 'mods').mkdir(parents=True, exist_ok=True)
        (plugin_dir / 'mod_library').mkdir(parents=True, exist_ok=True)

        emit_progress(stage='switcher', name='正在安装 eff_mod_switcher.dll', percent=25)
        dst_dll = plugin_dir / 'eff_mod_switcher.dll'
        try:
            shutil.copy2(bundled_dll, dst_dll)
        except PermissionError as exc:
            raise RuntimeError('无法覆盖 eff_mod_switcher.dll（文件被占用）。请先关闭正在运行的终末地游戏后再安装或更新。') from exc

        icons_src = self.find_bundled_character_icons()
        copied_icons = 0
        if icons_src:
            emit_progress(stage='switcher', name='正在同步角色头像图标', percent=65)
            icons_dst = plugin_dir / 'eff_mod_switcher_icons'
            icons_dst.mkdir(parents=True, exist_ok=True)
            for png in icons_src.glob('*.png'):
                shutil.copy2(png, icons_dst / png.name)
                copied_icons += 1

        ini_dst = plugin_dir / 'eff_mod_switcher.ini'
        if not ini_dst.is_file():
            ini_dst.write_text(
                '; EFF Mod 角色切换器配置\r\n'
                '; 同角色互斥：每个角色最多一个生效 Mod。生效 Mod 在 plugin\\mods\\，备用库在 plugin\\mod_library\\\r\n'
                '[gui]\r\n'
                '; 游戏内呼出/收起面板热键（默认 F9，支持 F1-F24 / HOME / END / PAGEUP / PAGEDOWN）\r\n'
                'toggle_key=F9\r\n',
                encoding='utf-8',
            )

        emit_progress(stage='switcher', name=f'EFF Mod Switcher 安装完成（含 {copied_icons} 个角色头像）', percent=100)
        self.log(f'installed eff_mod_switcher.dll -> {dst_dll} (icons={copied_icons})')
        return dst_dll
    def uninstall_eff_switcher(self, explicit_game=None) -> bool:
        game_dir = self.resolve_game_dir(explicit_game)
        plugin_dir = (game_dir / 'plugin').resolve()
        dst_dll = plugin_dir / 'eff_mod_switcher.dll'
        emit_progress(stage='switcher', name='正在卸载 eff_mod_switcher.dll', percent=50)
        if dst_dll.is_file():
            try:
                dst_dll.unlink()
            except PermissionError as exc:
                raise RuntimeError('无法删除 eff_mod_switcher.dll（文件被占用）。请先关闭正在运行的终末地游戏后再卸载。') from exc
            self.log(f'uninstalled {dst_dll} (mods/ and mod_library/ preserved)')
            emit_progress(stage='switcher', name='已卸载 eff_mod_switcher.dll（Mod 库已保留）', percent=100)
            return True
        emit_progress(stage='switcher', name='未检测到已安装的 eff_mod_switcher.dll', percent=100)
        return False
