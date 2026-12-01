# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Studio JSON-RPC backend sidecar.

Builds ``studio_backend.exe``: the Qt-free RPC host the Tauri shell spawns.
It must stay PySide-free — the whole point of the sidecar is that the GUI
stack never loads inside the protocol process. numpy/PIL ship inside because
``efmi.inspect`` parses mod geometry in-process.
"""

import os

a = Analysis(
    [os.path.join('studio', 'server', '__main__.py')],
    pathex=['.'],
    binaries=[],
    datas=[],
    hiddenimports=[
        'configparser', 'dataclasses', 'ast', 'json',
        'numpy', 'PIL', 'PIL.Image', 'py7zr', 'zstandard',
        'studio.server.methods.app',
        'studio.server.methods.settings',
        'studio.server.methods.env',
        'studio.server.methods.deps',
        'studio.server.methods.chars',
        'studio.server.methods.efmi',
        'studio.server.methods.profile',
        'studio.server.methods.queue',
        'studio.server.methods.logs',
        'studio.server.methods.jobs',
        'studio.server.methods.library',
        'studio.server.methods.viewer',
        'studio.server.methods.gamebanana',
        'studio.server.methods.ecosystem',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PySide6', 'PyQt5', 'PyQt6', 'shiboken6',
        'tkinter', 'matplotlib',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='studio_backend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
