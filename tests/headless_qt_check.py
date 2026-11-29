"""Subprocess helper for test_no_qt_imports_in_backend.

Runs in a clean interpreter with PySide6/qfluentwidgets hard-blocked; the
backend method registry must still import, and no Qt module may leak in.
"""
import sys
import importlib.abc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class Blocker(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == 'PySide6' or name.startswith('PySide6.') or name.startswith('qfluentwidgets'):
            raise ImportError(name + ' blocked in headless test')


sys.meta_path.insert(0, Blocker())

import studio.server.methods as methods  # noqa: E402

registry = methods.build_registry()
assert registry, 'empty registry'
assert 'PySide6' not in sys.modules, 'PySide6 leaked into backend import chain'
print('clean')
