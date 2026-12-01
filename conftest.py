"""Pytest bootstrap for a source checkout.

``tests/`` is a package so the newer modules can ``from tests._bootstrap import *``
while the older ones keep using the flat ``import _bootstrap`` form; both work
because this file puts the repository, the tests directory and the tools
directory on ``sys.path``.

The research scripts under ``scripts/research`` drive ``bpy`` and can only run
inside Blender, so they are never collected by a plain host test run.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for _path in (ROOT, ROOT / 'tests', ROOT / 'tools'):
    _value = str(_path)
    if _value not in sys.path:
        sys.path.insert(0, _value)

# Build outputs and user data roots can contain downloaded toolchains with their
# own Python test suites (Blender's bundled site-packages, for example); they are
# never part of this project's test run.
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
