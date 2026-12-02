"""Structured dependency progress output."""
from __future__ import annotations

import json
import sys
from typing import Any


def ensure_utf8_stdio() -> None:
    """Reconfigure stdout/stderr to UTF-8 with replacement error handling when supported."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(encoding='utf-8', errors='replace')
            except (AttributeError, OSError, ValueError):
                pass


_ensure_utf8_stdio = ensure_utf8_stdio


def emit_progress(**payload: Any) -> None:
    """Emit a pure-ASCII JSON `[PROGRESS]` line safe across Windows pipe codepages."""
    print('[PROGRESS] ' + json.dumps(payload, ensure_ascii=True), flush=True)
