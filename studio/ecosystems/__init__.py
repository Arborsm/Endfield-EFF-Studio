"""Unified multi-ecosystem adapter layer for Endfield Studio (EFMI / EFF / BEM)."""
from studio.ecosystems.base import (  # noqa: F401
    ALL_ECOSYSTEMS,
    EcosystemAdapter,
    EcosystemCapabilities,
    EcosystemId,
    ModRecord,
    RuntimeStatus,
    RuntimeToggleMode,
)
from studio.ecosystems.registry import (  # noqa: F401
    all_adapters,
    get_adapter,
    probe_all_runtimes,
)
