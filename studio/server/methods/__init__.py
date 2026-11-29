"""RPC method registry: each module exposes ``register(registry)``."""
from __future__ import annotations

from studio.server.methods import app, chars, deps, efmi, env, jobs as jobs_methods, logs, profile, queue, settings


def build_registry() -> dict:
    registry: dict = {}
    for module in (app, settings, env, deps, chars, efmi, profile, queue, logs, jobs_methods):
        module.register(registry)
    return registry
