# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Studio JSON-RPC backend sidecar.

Builds ``studio_backend.exe``: the Qt-free RPC host the Tauri shell spawns.
It must stay PySide-free — the whole point of the sidecar is that the GUI
stack never loads inside the protocol process. numpy/PIL ship inside because
``efmi.inspect`` parses mod geometry in-process.
"""

import os

_extra_hidden = [
    'configparser', 'dataclasses', 'ast', 'json',
    'numpy', 'PIL', 'PIL.Image', 'py7zr', 'zstandard',
    'cffi', 'pythonnet', 'clr', 'clr_loader', 'clr_loader.netfx', 'clr_loader.netfx_loader',
    'clr_loader.util', 'clr_loader.util.find', 'clr_loader.hostfxr',
    'studio.core.animestudio_runtime',
    'studio.core.endfield_exporter',
    'studio.core.cache_manager',
    'studio.core.official_sources',
    'studio.core.local_anim_index',
    'studio.core.local_anim_glb',
    'studio.core.local_face_rig',
    'studio.core.local_animations',
    'studio.core.mod_profiles',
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
]
_extra_datas = []
try:
    from PyInstaller.utils.hooks import collect_data_files, collect_submodules
    _extra_hidden += collect_submodules('clr_loader') + collect_submodules('pythonnet')
    _extra_datas += collect_data_files('pythonnet') + collect_data_files('clr_loader')
except Exception:
    pass

a = Analysis(
    [os.path.join('studio', 'server', '__main__.py')],
    pathex=['.'],
    binaries=[],
    datas=_extra_datas,
    hiddenimports=_extra_hidden,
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
