"""EFF EcosystemAdapter delegating to existing EFF library, Blender pipeline, and viewer."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from studio.ecosystems.base import EcosystemCapabilities, ModRecord, RuntimeStatus
from studio.ecosystems.eff.runtime import probe_eff_runtime, toggle_eff_runtime


class EffAdapter:
    id = 'eff'
    display_name = 'EFF'

    def capabilities(self) -> EcosystemCapabilities:
        return EcosystemCapabilities(
            can_convert=True,
            requires_blender=True,
            supports_keybinds=True,
            supports_texture_optimize=True,
            supports_options_presets=False,
            supports_direct_launch=False,
            runtime_toggle_mode='dll_rename',
        )

    def probe_runtime(self, ctx: Any) -> RuntimeStatus:
        return probe_eff_runtime(ctx)

    def toggle_runtime(self, ctx: Any, enabled: bool) -> RuntimeStatus:
        return toggle_eff_runtime(ctx, enabled)

    def scan_mods(self, ctx: Any, *, force: bool = False) -> dict[str, Any]:
        from studio.server.methods.library import _scan
        raw = _scan(ctx, {'force': force})
        records: list[dict[str, Any]] = []
        for entry in raw.get('entries') or []:
            folder = str(entry.get('folder_name') or '')
            rec = ModRecord(
                id=folder,
                ecosystem='eff',
                name=folder,
                path=str(entry.get('path') or ''),
                enabled=bool(entry.get('active')),
                char_id=str(entry.get('char_id') or ''),
                char_display=str(entry.get('char_display') or ''),
                size_mb=float(entry.get('size_mb') or 0.0),
                preview=entry.get('preview'),
                preview_full=entry.get('previewFull'),
                switch_count=int(entry.get('switch_count') or 0),
                managed=bool(entry.get('managed', True)),
                in_active_dir=bool(entry.get('in_mods', True)),
                meta={
                    'folder_name': folder,
                    'in_mods': bool(entry.get('in_mods', True)),
                    'export_state': entry.get('export_state'),
                    'export_stale_reason': entry.get('export_stale_reason'),
                    'export_severity': entry.get('export_severity'),
                    'export_studio_version': entry.get('export_studio_version'),
                    'exported_at': entry.get('exported_at'),
                },
            )
            records.append(rec.to_dict())
        return {
            'ecosystem': 'eff',
            'entries': records,
            'active_count': int(raw.get('active_count') or 0),
            'library_count': int(raw.get('library_count') or 0),
            'conflict_chars': list(raw.get('conflict_chars') or []),
            'root_id': raw.get('pluginRootId'),
            'raw': raw,
        }

    def set_mod_enabled(self, ctx: Any, mod_id: str, enabled: bool, *, in_active_dir: bool = True) -> dict[str, Any]:
        from studio.core.mod_library.activation import activate_mod_in_library, deactivate_mod_to_library
        from studio.server.methods.library import _MUTATION_LOCK, _plugin_dir
        with _MUTATION_LOCK:
            plugin = _plugin_dir(ctx, None)
            if enabled:
                res = activate_mod_in_library(ctx.resource_root, plugin, mod_id)
            else:
                res = deactivate_mod_to_library(plugin, mod_id)
        scan = self.scan_mods(ctx, force=False)
        ctx.notify('mods.changed', scan.get('raw') or {})
        ctx.notify('ecosystem.mods.changed', {'ecosystem': 'eff', 'scan': scan})
        return {'result': res, 'scan': scan}

    def delete_mod(self, ctx: Any, mod_id: str, *, in_active_dir: bool = True) -> dict[str, Any]:
        from studio.core.mod_library.activation import delete_eff_mod
        from studio.server.methods.library import _MUTATION_LOCK, _plugin_dir
        with _MUTATION_LOCK:
            plugin = _plugin_dir(ctx, None)
            delete_eff_mod(plugin, mod_id, in_active_dir)
        scan = self.scan_mods(ctx, force=False)
        ctx.notify('mods.changed', scan.get('raw') or {})
        ctx.notify('ecosystem.mods.changed', {'ecosystem': 'eff', 'scan': scan})
        return {'deleted': mod_id, 'scan': scan}

    def import_mod(self, ctx: Any, source_path: Path, *, overwrite: bool = False) -> dict[str, Any]:
        from studio.core.mod_library.importer import import_eff_source
        from studio.server.methods.library import _MUTATION_LOCK, _plugin_dir
        with _MUTATION_LOCK:
            plugin = _plugin_dir(ctx, None)
            imported = import_eff_source(source_path, plugin, overwrite=overwrite)
        scan = self.scan_mods(ctx, force=False)
        ctx.notify('mods.changed', scan.get('raw') or {})
        ctx.notify('ecosystem.mods.changed', {'ecosystem': 'eff', 'scan': scan})
        return {'imported': [str(p) for p in imported], 'scan': scan}

    def build_convert_command(self, ctx: Any, opts: dict[str, Any]) -> list[str] | None:
        from studio.server.methods.efmi import build_convert_command
        return build_convert_command(ctx, opts)

    def describe_for_viewer(self, ctx: Any, target: dict[str, Any]) -> dict[str, Any]:
        from studio.server.methods.viewer import describe_package
        pkg_dir = Path(str(target['path'])).resolve()
        model = describe_package(pkg_dir)
        model['ecosystem'] = 'eff'
        model['capabilities'] = {'animation': True, 'expressions': True, 'saveState': True}
        return model
