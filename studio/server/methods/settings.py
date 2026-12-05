"""settings.* methods: flat-key JSON store with atomic writes."""
from __future__ import annotations

from studio.core import settings as core_settings
from studio.server.context import ServerContext
from studio.server.rpc import invalid_params

# Keys the frontend owns; everything else is inherited from the legacy schema.
_KNOWN_KEYS = {
    'theme', 'language', 'mod_dir', 'character', 'install_dir', 'out_dir',
    'lods', 'switches', 'colors', 'ttl', 'physics', 'audit', 'allow_download',
    'efmi_mods_dir', 'max_texture_size', 'library_view_mode',
    'changelog_seen_version', 'ignored_updates', 'game_dir', 'blender_path',
    'animestudio_path', 'eff_addon_path', 'xxmi_launcher_path',
    'bem_dir', 'be_launcher_path',
    'wine_prefix', 'wine_binary',
}


def register(registry: dict) -> None:

    def settings_get(ctx: ServerContext, params):
        return {'settings': ctx.settings()}

    def settings_set(ctx: ServerContext, params):
        if not isinstance(params, dict):
            raise invalid_params('settings.set expects an object')
        patch = params.get('patch')
        if not isinstance(patch, dict):
            raise invalid_params('settings.set requires a "patch" object')
        unknown = sorted(k for k in patch if not str(k).startswith('frontend_') and k not in _KNOWN_KEYS)
        merged = ctx.merge_settings({str(k): v for k, v in patch.items()})
        from studio.server.methods.env import invalidate_probe_cache
        invalidate_probe_cache()
        if any(str(k) in (core_settings.WINE_PREFIX_KEY, core_settings.WINE_BINARY_KEY) for k in patch):
            # The backend itself also calls Wine (deps probes, texconv previews);
            # refresh the process environment so in-process calls and the jobs it
            # spawns switch prefixes immediately, without a restart.
            core_settings.apply_wine_environment(merged)
        result = {'settings': merged}
        if unknown:
            # Unknown keys are still stored (forward compatibility) but the
            # caller is told, so typos do not silently rot in the file.
            result['unknownKeys'] = unknown
        return result

    registry['settings.get'] = settings_get
    registry['settings.set'] = settings_set
