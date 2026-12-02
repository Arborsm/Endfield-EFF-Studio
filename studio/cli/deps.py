"""Dependency-manager command line entry."""
from __future__ import annotations

from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from studio.deps.resolver import cli_main  # noqa: E402

_cli_main = cli_main


if __name__ == '__main__':
    raise SystemExit(cli_main())
