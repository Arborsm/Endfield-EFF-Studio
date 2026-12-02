"""Standalone CLI entry wrapper for pure-Python EFMI -> BEM conversion."""
from __future__ import annotations

from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from studio.ecosystems.bem.worker import run_bem_convert_cli  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Entry point for the BEM conversion CLI."""
    return run_bem_convert_cli(argv)


if __name__ == '__main__':
    raise SystemExit(main())
