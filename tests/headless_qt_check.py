"""Subprocess helper for ``test_no_qt_imports_in_backend``.

Runs in a clean interpreter with ``PySide6`` and ``qfluentwidgets`` hard-blocked;
the backend method registry must still import, and no Qt module may leak in.
"""
from __future__ import annotations

import importlib.abc
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


class Blocker(importlib.abc.MetaPathFinder):
    """Meta-path finder that rejects any import of PySide6 or qfluentwidgets."""

    def find_spec(self, name: str, path=None, target=None):
        del path, target
        if (
            name == 'PySide6'
            or name.startswith('PySide6.')
            or name.startswith('qfluentwidgets')
        ):
            raise ImportError(name + ' blocked in headless test')
        return None


def main() -> int:
    """Verify the backend registry builds without importing Qt modules."""
    sys.meta_path.insert(0, Blocker())

    import studio.server.methods as methods

    registry = methods.build_registry()
    assert registry, 'empty registry'
    assert 'PySide6' not in sys.modules, (
        'PySide6 leaked into backend import chain'
    )
    print('clean')
    return 0


if __name__ == '__main__':
    main()
