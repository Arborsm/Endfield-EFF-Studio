"""Validate translation catalog JSON, key parity, and named placeholders."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANGS = ('zh-CN', 'en-US')
PLACEHOLDER_RE = re.compile(r'\{([A-Za-z_][A-Za-z0-9_]*)\}')


def logical_key(key: str) -> str:
    if key.endswith('.one') or key.endswith('.other'):
        return key.rsplit('.', 1)[0]
    return key


def load_catalog(namespace: str, lang: str) -> dict[str, str]:
    path = ROOT / 'locales' / namespace / f'{lang}.json'
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if data.get('locale') != lang:
        raise ValueError(f'{path}: locale field mismatch')
    messages = data.get('messages')
    if not isinstance(messages, dict):
        raise ValueError(f'{path}: missing messages object')
    bad = [key for key in messages if not re.fullmatch(r'[a-z0-9_\-]+(?:\.[a-z0-9_\-]+)+', key)]
    if bad:
        raise ValueError(f'{path}: non-canonical keys: {bad[:5]}')
    return {str(k): str(v) for k, v in messages.items()}


def validate_namespace(namespace: str) -> list[str]:
    errors: list[str] = []
    try:
        catalogs = {lang: load_catalog(namespace, lang) for lang in LANGS}
    except Exception as exc:
        return [str(exc)]

    logical = {
        lang: {logical_key(key) for key in catalog}
        for lang, catalog in catalogs.items()
    }
    for lang in LANGS:
        other = LANGS[1] if lang == LANGS[0] else LANGS[0]
        missing = sorted(logical[other] - logical[lang])
        if missing:
            errors.append(f'{namespace}: {lang} missing logical keys: {missing[:10]}')

    for base in sorted(set.union(*logical.values())):
        placeholders = []
        for lang in LANGS:
            values = [
                value for key, value in catalogs[lang].items()
                if logical_key(key) == base
            ]
            placeholders.append(set().union(*(PLACEHOLDER_RE.findall(v) for v in values)) if values else set())
        if placeholders[0] != placeholders[1]:
            errors.append(f'{namespace}: placeholder mismatch for {base}: zh-CN={sorted(placeholders[0])} en-US={sorted(placeholders[1])}')
    return errors


def main() -> int:
    locale_root = ROOT / 'locales'
    namespaces = sorted(p.name for p in locale_root.iterdir() if p.is_dir()) if locale_root.is_dir() else []
    if not namespaces:
        print('ERROR: no locale namespaces found', file=sys.stderr)
        return 1
    errors: list[str] = []
    for namespace in namespaces:
        errors.extend(validate_namespace(namespace))
    if errors:
        for error in errors:
            print('ERROR:', error, file=sys.stderr)
        return 1
    print(f'I18N_CHECK_OK namespaces={len(namespaces)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
