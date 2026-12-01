"""env.probe: fast non-downloading dependency/game detection."""
from __future__ import annotations

from studio.deps.resolver import DependencyResolver
from studio.server.context import ServerContext


def register(registry: dict) -> None:

    def env_probe(ctx: ServerContext, params):
        params = params if isinstance(params, dict) else {}
        settings = ctx.settings()
        resolver = DependencyResolver(ctx.data_root, interactive=False, assume_yes=False, allow_download=False)
        info = resolver.probe_all(
            explicit_game=params.get('game') or settings.get('game_dir') or None,
            explicit_blender=params.get('blender') or settings.get('blender_path') or None,
            explicit_animestudio=params.get('animestudio') or settings.get('animestudio_path') or None,
            explicit_addon=params.get('eff_addon') or settings.get('eff_addon_path') or None,
            explicit_xxmi=params.get('xxmi') or settings.get('xxmi_launcher_path') or None,
            explicit_bem_dir=params.get('bem_dir') or settings.get('bem_dir') or None,
            explicit_be_launcher=params.get('be_launcher') or settings.get('be_launcher_path') or None,
        )
        return {'env': info}

    registry['env.probe'] = env_probe
