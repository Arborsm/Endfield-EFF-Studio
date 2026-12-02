"""Shared import path bootstrap for standard-library unittest discovery.

Ensures the repository root and ``tools/`` compatibility directory are on
``sys.path`` when running ``python -m unittest discover -s tests -v`` without
``pytest``.
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
for _path in (ROOT, TOOLS):
    _value = str(_path)
    if _value not in sys.path:
        sys.path.insert(0, _value)
