"""Pytest configuration and import path bootstrap for a source checkout.

Places the repository root, ``tests/``, and ``tools/`` on ``sys.path`` so both
``from tests import _bootstrap`` and legacy ``import _bootstrap`` imports work
identically under ``pytest`` and ``python -m unittest discover -s tests -v``.

Blender-only research scripts under ``scripts/research`` and local build/data
directories are excluded from host test collection.
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
for _path in (ROOT, ROOT / 'tests', ROOT / 'tools'):
    _value = str(_path)
    if _value not in sys.path:
        sys.path.insert(0, _value)

# Build outputs and user data roots can contain downloaded toolchains with their
# own Python test suites (Blender's bundled site-packages, for example); they
# are never part of this project's test run.
collect_ignore_glob = [
    'scripts/research/*',
    'release/*',
    'dist/*',
    'build/*',
    'dependencies/*',
    'work/*',
    'inputs/*',
    'outputs/*',
    '.venv/*',
]
