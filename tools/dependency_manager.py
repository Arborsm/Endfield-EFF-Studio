"""Compatibility entry point for dependency-manager subprocesses."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.deps.resolver import (  # noqa: E402
    ANIMESTUDIO_VERSION,
    EFF_ADDON_VERSION,
    DependencyResolver,
    _cli_main,
    _ensure_utf8_stdio,
    emit_progress,
    run_index_update_streamed,
)


if __name__ == '__main__':
    raise SystemExit(_cli_main())
