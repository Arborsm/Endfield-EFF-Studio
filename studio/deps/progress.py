"""Structured dependency progress output."""
from pathlib import Path
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile


def _ensure_utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(encoding='utf-8', errors='replace')
            except Exception:
                pass


def emit_progress(**payload):
    # ensure_ascii=True keeps the JSON payload pure ASCII on the wire so Windows
    # pipe codepages can never corrupt Chinese text; json.loads restores Unicode.
    print('[PROGRESS] ' + json.dumps(payload, ensure_ascii=True), flush=True)
