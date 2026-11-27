"""Dependency-manager command line entry."""
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from studio.deps.resolver import _cli_main  # noqa: E402


if __name__ == '__main__':
    raise SystemExit(_cli_main())
