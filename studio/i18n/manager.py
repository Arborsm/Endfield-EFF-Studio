"""Runtime translation catalog manager for Endfield EFF Studio.

Catalogs are flat UTF-8 JSON files under ``locales/<namespace>/<locale>.json``.
Translation keys use dotted semantic names and named ``str.format`` parameters.
"""
from __future__ import annotations

import json
import locale
import os
from pathlib import Path
from typing import Any

from studio.paths import app_root

SUPPORTED_LANGUAGES = ('zh-CN', 'en-US')
DEFAULT_LANGUAGE = 'zh-CN'
_NAMESPACE = 'studio'
_catalogs: dict[tuple[str, str], dict[str, str]] = {}
_missing: set[tuple[str, str]] = set()
_current_language: str | None = None


def normalize_language(value: str | None) -> str | None:
    """Normalize a locale tag to a supported Studio language, or None if unknown."""
    if not value:
        return None
    normalized = str(value).strip().replace('_', '-').lower()
    if normalized in ('system', 'auto'):
        return 'system'
    if normalized.startswith('zh'):
        return 'zh-CN'
    if normalized.startswith('en'):
        return 'en-US'
    for language in SUPPORTED_LANGUAGES:
        if normalized == language.lower():
            return language
    return None


def system_language() -> str:
    """Return the closest supported UI language for the host operating system."""
    candidates: list[str] = []
    try:
        candidates.append(locale.getlocale()[0] or '')
    except (ValueError, TypeError, locale.Error):
        pass
    for key in ('LC_ALL', 'LC_MESSAGES', 'LANG'):
        if os.environ.get(key):
            candidates.append(os.environ[key])
    for candidate in candidates:
        normalized = normalize_language(candidate)
        if normalized in SUPPORTED_LANGUAGES:
            return normalized
    return DEFAULT_LANGUAGE


def explicit_language() -> str | None:
    """Language explicitly selected for this process by environment/CLI embedding."""
    return normalize_language(os.environ.get('EFMI2EFF_LANG'))


def resolve_language(configured: str | None = None) -> str:
    """Resolve language using explicit override > user setting > system > zh-CN."""
    explicit = explicit_language()
    if explicit in SUPPORTED_LANGUAGES:
        return explicit
    normalized = normalize_language(configured)
    if normalized in SUPPORTED_LANGUAGES:
        return normalized
    return system_language()


def set_language(language: str | None, configured: str | None = None) -> str:
    """Set the process language. ``system``/empty re-resolves from configuration."""
    normalized = normalize_language(language)
    global _current_language
    if normalized in SUPPORTED_LANGUAGES:
        _current_language = normalized
    else:
        _current_language = resolve_language(configured)
    return _current_language


def current_language() -> str:
    if _current_language is None:
        return resolve_language()
    return _current_language


def catalog_path(language: str, namespace: str = _NAMESPACE, root: Path | None = None) -> Path:
    base = Path(root) if root is not None else app_root()
    return base / 'locales' / namespace / f'{language}.json'


def load_catalog(language: str, namespace: str = _NAMESPACE, root: Path | None = None) -> dict[str, str]:
    """Load one catalog; malformed/missing catalogs are treated as empty."""
    key = (namespace, language)
    if root is None and key in _catalogs:
        return _catalogs[key]
    path = catalog_path(language, namespace, root)
    try:
        payload = json.loads(path.read_text(encoding='utf-8-sig'))
        messages = payload.get('messages', payload) if isinstance(payload, dict) else {}
        catalog = {str(k): str(v) for k, v in messages.items()} if isinstance(messages, dict) else {}
    except (OSError, ValueError, TypeError):
        catalog = {}
    if root is None:
        _catalogs[key] = catalog
    return catalog


def available_languages(namespace: str = _NAMESPACE, root: Path | None = None) -> list[str]:
    base = Path(root) if root is not None else app_root()
    directory = base / 'locales' / namespace
    found = []
    if directory.is_dir():
        for path in sorted(directory.glob('*.json')):
            normalized = normalize_language(path.stem)
            if normalized in SUPPORTED_LANGUAGES and normalized not in found:
                found.append(normalized)
    return found or list(SUPPORTED_LANGUAGES)


def missing_keys() -> list[str]:
    """Return missing keys observed in this process, primarily for development tests."""
    return sorted(key for key, _language in _missing)


def _lookup(key: str, language: str, namespace: str) -> tuple[str | None, str]:
    for candidate in (language, DEFAULT_LANGUAGE, 'en-US'):
        if candidate not in SUPPORTED_LANGUAGES:
            continue
        catalog = load_catalog(candidate, namespace)
        if key in catalog:
            return catalog[key], candidate
    return None, language


def plural_key(key: str, params: dict[str, Any], catalog: dict[str, str]) -> str:
    """Select a minimal plural-aware key when a catalog provides one/other forms."""
    count = params.get('count')
    if not isinstance(count, int) or count == 1:
        one = key + '.one'
        if one in catalog:
            return one
    other = key + '.other'
    if other in catalog:
        return other
    return key


def tr(message_key: str, namespace: str = _NAMESPACE, language: str | None = None, **params: Any) -> str:
    """Translate ``message_key`` with named parameters and zh-CN/en-US fallback.

    Fallback order is target language -> zh-CN -> en-US -> the message_key itself. Missing
    keys are remembered for development diagnostics but never raise at runtime.
    """
    lang = normalize_language(language) or current_language()
    if lang not in SUPPORTED_LANGUAGES:
        lang = DEFAULT_LANGUAGE
    source_catalog = load_catalog(lang, namespace)
    selected_key = plural_key(message_key, params, source_catalog)
    template, _found_language = _lookup(selected_key, lang, namespace)
    if template is None and selected_key != message_key:
        template, _found_language = _lookup(message_key, lang, namespace)
        selected_key = message_key
    if template is None:
        _missing.add((message_key, lang))
        template = message_key
    try:
        return template.format(**params)
    except (KeyError, IndexError, ValueError):
        return template
