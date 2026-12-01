"""Wine runtime status for the prefix the conversion tools run in.

The Windows tools (Blender, AnimeStudio, texconv) execute under Wine. Which
prefix they use matters: AnimeStudio's installer/launcher path and .NET-based
helpers need a prefix with a .NET runtime, and the game runs in its own prefix.
The GUI therefore exposes a ``wine_prefix`` setting; this module reports what
the current selection resolves to so the dependencies page can show whether a
prefix is usable and whether .NET is present.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from studio import platform_compat as pc

PREFIX_ENV_KEYS = ('EFMI_WINE_PREFIX', 'WINEPREFIX')
BINARY_ENV_KEYS = ('EFMI_WINE',)

#: Prefix-relative locations that indicate a real .NET Framework installation.
FRAMEWORK_ROOTS = (
    'drive_c/windows/Microsoft.NET/Framework64',
    'drive_c/windows/Microsoft.NET/Framework',
)
MONO_ROOT = 'drive_c/windows/mono'
DOTNET_CORE_ROOTS = (
    'drive_c/Program Files/dotnet/shared/Microsoft.NETCore.App',
    'drive_c/Program Files (x86)/dotnet/shared/Microsoft.NETCore.App',
)


def _env_value(keys: tuple[str, ...]) -> str:
    for key in keys:
        value = (os.environ.get(key) or '').strip()
        if value:
            return value
    return ''


def prefix_source() -> str:
    """Where the effective prefix came from: an env var name or ``auto``."""
    for key in PREFIX_ENV_KEYS:
        if (os.environ.get(key) or '').strip():
            return key
    return 'auto'


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r'\d+', version)[:3])


def _framework_versions(prefix: Path) -> list[str]:
    versions: set[str] = set()
    for relative in FRAMEWORK_ROOTS:
        root = prefix.joinpath(*relative.split('/'))
        try:
            children = list(root.iterdir())
        except OSError:
            continue
        for child in children:
            try:
                if child.is_dir() and (child / 'mscorlib.dll').is_file():
                    versions.add(child.name)
            except OSError:
                continue
    return sorted(versions, key=_version_key, reverse=True)


def _has_dotnet_core(prefix: Path) -> bool:
    return any(prefix.joinpath(*relative.split('/')).is_dir() for relative in DOTNET_CORE_ROOTS)


def wine_status(prefix: Path | str | None = None) -> dict:
    """Describe the effective Wine prefix and the runtimes installed in it."""
    resolved = Path(prefix).expanduser() if prefix else pc.wine_prefix()
    try:
        resolved = resolved.resolve()
    except OSError:
        pass
    binary = pc.find_wine()
    valid = (resolved / 'drive_c').is_dir()
    framework_versions = _framework_versions(resolved) if valid else []
    mono = valid and (resolved.joinpath(*MONO_ROOT.split('/'))).is_dir()
    dotnet_core = valid and _has_dotnet_core(resolved)
    newest_framework = framework_versions[0] if framework_versions else ''
    return {
        'prefix': str(resolved),
        'source': prefix_source(),
        'valid': valid,
        'wine': str(binary) if binary else '',
        'wineSource': _env_value(BINARY_ENV_KEYS) or ('path' if binary else ''),
        'dotnetFramework': newest_framework,
        'dotnetFrameworkVersions': framework_versions,
        'dotnetMono': bool(mono),
        'dotnetCore': bool(dotnet_core),
        'hasDotnet': bool(newest_framework or mono or dotnet_core),
        'dotnetRecommended': bool(newest_framework or dotnet_core),
        'driveC': str(resolved / 'drive_c') if valid else '',
        'configurable': True,
        'defaultPrefix': str(pc.wine_prefix()),
    }


def describe(status: dict) -> str:
    """One-line human readable summary used in logs/CLI output."""
    prefix = status.get('prefix') or ''
    if not status.get('valid'):
        return f'invalid Wine prefix (drive_c missing): {prefix}'
    parts = [f'Wine prefix {prefix}']
    if status.get('dotnetFramework'):
        parts.append(f'.NET Framework {status["dotnetFramework"]}')
    elif status.get('dotnetCore'):
        parts.append('.NET Runtime')
    elif status.get('dotnetMono'):
        parts.append('Wine Mono only (may be insufficient for .NET apps)')
    else:
        parts.append('no .NET detected')
    return ' · '.join(parts)
