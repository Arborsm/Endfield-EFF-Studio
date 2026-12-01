"""Registry for EFMI, EFF, and BEM ecosystem adapters and cross-ecosystem checks."""
from __future__ import annotations

from typing import Any

from studio.ecosystems.base import ALL_ECOSYSTEMS, EcosystemAdapter, EcosystemId
from studio.ecosystems.bem.adapter import BemAdapter
from studio.ecosystems.eff.adapter import EffAdapter
from studio.ecosystems.efmi.adapter import EfmiAdapter

_ADAPTERS: dict[EcosystemId, EcosystemAdapter] = {
    'efmi': EfmiAdapter(),
    'eff': EffAdapter(),
    'bem': BemAdapter(),
}


def get_adapter(ecosystem: str) -> EcosystemAdapter:
    key = str(ecosystem or '').strip().lower()
    if key not in _ADAPTERS:
        raise ValueError(f'unknown ecosystem: {ecosystem!r}; expected one of {", ".join(ALL_ECOSYSTEMS)}')
    return _ADAPTERS[key]  # type: ignore[index]


def all_adapters() -> list[EcosystemAdapter]:
    return [_ADAPTERS[k] for k in ALL_ECOSYSTEMS]


def probe_all_runtimes(ctx: Any) -> dict[str, Any]:
    """Probe all three ecosystems and compute cross-ecosystem coexistence warnings."""
    runtimes: dict[str, dict[str, Any]] = {}
    for eco in ALL_ECOSYSTEMS:
        adapter = _ADAPTERS[eco]
        status = adapter.probe_runtime(ctx)
        payload = status.to_dict()
        payload['capabilities'] = adapter.capabilities().to_dict()
        payload['displayName'] = adapter.display_name
        runtimes[eco] = payload

    coexistence_warnings: list[str] = []
    if runtimes['eff']['enabled'] and runtimes['bem']['enabled']:
        coexistence_warnings.append('eff_and_bem_both_active')
    return {
        'ecosystems': runtimes,
        'coexistenceWarnings': coexistence_warnings,
    }
