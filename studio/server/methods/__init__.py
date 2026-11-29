"""RPC method registry: each module exposes ``register(registry)``."""
from __future__ import annotations

from studio.server.methods import app, chars, deps, efmi, env, gamebanana, jobs as jobs_methods, library, logs, profile, queue, settings, viewer


def build_registry() -> dict:
    registry: dict = {}
    for module in (app, settings, env, deps, chars, efmi, profile, queue, logs, jobs_methods, library, viewer, gamebanana):
        module.register(registry)
    return registry
