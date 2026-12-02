"""Prepare EFF shared native tools through the addon's own updater."""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.pipeline.blender.runtime import ensure_eff_addon  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Ensure EFF_Blender's shared native tools are installed and print their path."""
    del argv
    ensure_eff_addon()
    import EFF_Blender.eiem_shared_resources as shared

    path = shared.ensure_native_tools()
    print('EFF_SHARED_TOOLS', path)
    return 0


if __name__ == '__main__':
    main()
