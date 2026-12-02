"""EFF runtime probing and safe eff.dll enable/disable toggling.

IMPORTANT: Never touch shared proxy DLLs (``vulkan-1.dll`` / ``d3dcompiler_47.dll``)
when toggling EFF on or off, because other plugins (``eff_mod_switcher.dll``,
``hide_uid.dll``, etc.) share that loader proxy.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from studio.ecosystems.base import RuntimeStatus, resolve_game_dir


def _read_eff_version(plugin_dir: Path) -> str:
    meta = plugin_dir / '.eff-runtime-version.json'
    if meta.is_file():
        try:
            data = json.loads(meta.read_text(encoding='utf-8-sig'))
            return str(data.get('tag') or '')
        except (OSError, ValueError, AttributeError):
            pass
    return ''


def probe_eff_runtime(ctx: Any, explicit_game: str | None = None) -> RuntimeStatus:
    game_dir = resolve_game_dir(ctx, explicit_game)
    if game_dir is None:
        return RuntimeStatus(
            ecosystem='eff',
            installed=False,
            enabled=False,
            toggle_mode='dll_rename',
            warnings=['game_dir_missing'],
        )
    plugin_dir = game_dir / 'plugin'
    eff_dll = plugin_dir / 'eff.dll'
    eff_disabled = plugin_dir / 'eff.dll.disabled'
    switcher_dll = plugin_dir / 'eff_mod_switcher.dll'
    proxy_vk = game_dir / 'vulkan-1.dll'
    proxy_d3d = game_dir / 'd3dcompiler_47.dll'

    installed = eff_dll.is_file() or eff_disabled.is_file()
    enabled = eff_dll.is_file()
    version = _read_eff_version(plugin_dir)
    warnings: list[str] = []
    if installed and not (proxy_vk.is_file() or proxy_d3d.is_file()):
        warnings.append('eff_proxy_missing')
    if (plugin_dir / 'mods' / '_disabled').is_dir():
        warnings.append('eff_unreliable_disabled_subdir')

    return RuntimeStatus(
        ecosystem='eff',
        installed=installed,
        enabled=enabled,
        toggle_mode='dll_rename',
        version=version,
        root_path=str(plugin_dir),
        restart_required=True,
        warnings=warnings,
        details={
            'gameDir': str(game_dir),
            'pluginDir': str(plugin_dir),
            'effDll': str(eff_dll),
            'switcherInstalled': switcher_dll.is_file(),
            'hasVulkanProxy': proxy_vk.is_file(),
            'hasD3dProxy': proxy_d3d.is_file(),
        },
    )


def toggle_eff_runtime(ctx: Any, enabled: bool, explicit_game: str | None = None) -> RuntimeStatus:
    """Enable or disable EFF by renaming ``plugin/eff.dll`` ↔ ``plugin/eff.dll.disabled``."""
    game_dir = resolve_game_dir(ctx, explicit_game)
    if game_dir is None:
        raise ValueError('game directory is not configured')
    plugin_dir = game_dir / 'plugin'
    live = plugin_dir / 'eff.dll'
    disabled = plugin_dir / 'eff.dll.disabled'

    if enabled:
        if live.is_file():
            return probe_eff_runtime(ctx, str(game_dir))
        if not disabled.is_file():
            raise FileNotFoundError(f'EFF runtime is not installed in {plugin_dir}')
        try:
            disabled.replace(live)
        except PermissionError as exc:
            raise RuntimeError('Cannot enable eff.dll while the game is running; close Endfield first.') from exc
    else:
        if disabled.is_file() and not live.is_file():
            return probe_eff_runtime(ctx, str(game_dir))
        if not live.is_file():
            raise FileNotFoundError(f'EFF runtime is not installed in {plugin_dir}')
        try:
            live.replace(disabled)
        except PermissionError as exc:
            raise RuntimeError('Cannot disable eff.dll while the game is running; close Endfield first.') from exc
    return probe_eff_runtime(ctx, str(game_dir))
