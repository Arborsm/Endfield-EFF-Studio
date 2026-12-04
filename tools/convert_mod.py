"""Compatibility entry point for the pre-restructure CLI path."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.cli.convert import main  # noqa: E402


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - Broad catch: top-level CLI entrypoint error reporter
        print('ERROR', exc, file=sys.stderr)
        raise SystemExit(1)
