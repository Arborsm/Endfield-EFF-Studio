"""chars.* methods: character roster and auto-detection."""
from __future__ import annotations

from pathlib import Path

from studio.core.characters import auto_detect_character, list_characters
from studio.server.context import ServerContext
from studio.server.rpc import invalid_params


def register(registry: dict) -> None:

    def chars_list(ctx: ServerContext, params):
        roster = list_characters(None)
        for entry in roster:
            # Avatars ship as program resources; expose them as file refs.
            ref = ctx.roots.ref('resource', 'assets', 'character_icons', f"{entry['id']}.png")
            entry['icon'] = ref
        return {'characters': roster}

    def chars_detect(ctx: ServerContext, params):
        mod_dir = (params or {}).get('modDir') if isinstance(params, dict) else None
        if not mod_dir:
            raise invalid_params('chars.detect requires "modDir"')
        detected, reason = auto_detect_character(None, Path(str(mod_dir)))
        return {'character': detected, 'reason': reason}

    registry['chars.list'] = chars_list
    registry['chars.detect'] = chars_detect
