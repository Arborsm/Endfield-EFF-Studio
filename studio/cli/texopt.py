"""Texture optimization CLI wrapper delegating to ``studio.core.texture_optimizer``."""
from __future__ import annotations

from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from studio.core.texture_optimizer import emit_texopt_progress, run_texopt_cli  # noqa: E402

emit_progress = emit_texopt_progress


def main(argv: list[str] | None = None) -> int:
    """Entry point for the texture optimizer CLI."""
    return run_texopt_cli(argv)


if __name__ == '__main__':
    sys.exit(main())
