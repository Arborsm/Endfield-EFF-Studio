"""Compatibility entry point for the pre-restructure GUI path."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.gui.main import *  # noqa: F401,F403,E402
from studio.gui.main import main  # noqa: E402


if __name__ == '__main__':
    raise SystemExit(main())
