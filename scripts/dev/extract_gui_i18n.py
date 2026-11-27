"""Semi-automatically extract direct Qt UI string literals into studio catalogs.

This tool is intentionally conservative: it only rewrites string/f-string nodes
that are direct arguments to known user-facing Qt/QFluentWidgets calls. It is a
development aid, not a CI transformation step; generated source and catalogs are
reviewed and committed like hand-written code.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE_PATH = ROOT / 'work' / 'gui-translate-cache.json'

CALL_NAMES = {
    'setText', 'setToolTip', 'setPlaceholderText', 'setWindowTitle', 'addItem', 'addTab',
    'setTitle', 'setInformativeText', 'setHeaderLabel', 'getSaveFileName', 'getOpenFileName',
    'getOpenFileNames', 'getExistingDirectory', 'warning', 'information', 'error',
    'success', 'info', 'question', 'critical', 'BodyLabel', 'CaptionLabel', 'TitleLabel',
    'StrongBodyLabel', 'PushButton', 'PrimaryPushButton', 'PillPushButton', 'CheckBox',
    'RadioButton', 'GroupBox', 'Label', 'HyperlinkLabel', 'QLabel', 'QCheckBox', 'SubtitleLabel',
    'GoldCTAButton', 'QTableWidgetItem', 'addItems', 'setHorizontalHeaderLabels',
}
MODULE_PREFIX = {
    'main_window.py': 'app',
    'constants.py': 'app.constants',
    'workers.py': 'app.workers',
}


def has_cjk(text: str) -> bool:
    return any('\u4e00' <= char <= '\u9fff' for char in text)


def slug(text: str) -> str:
    text = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', text).lower()
    text = re.sub(r'[^a-z0-9]+', '_', text).strip('_')
    return text or 'text'


def module_prefix(path: Path) -> str:
    rel = path.relative_to(ROOT).as_posix()
    name = path.name
    if name in MODULE_PREFIX:
        return MODULE_PREFIX[name]
    if '/pages/mod_library/' in rel:
        return 'mod_library.' + ('page' if name == 'page.py' else name[:-3])
    if '/pages/' in rel:
        return name[:-3]
    if '/widgets/' in rel:
        return 'widgets.' + name[:-3]
    return 'gui.' + name[:-3]


def static_text(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for item in node.values:
            if isinstance(item, ast.Constant):
                parts.append(str(item.value))
            else:
                parts.append('{}')
        return ''.join(parts)
    return ''


def call_name(call: ast.Call) -> str:
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ''


def owner_chain(expr: ast.AST) -> str:
    parts = []
    while isinstance(expr, ast.Attribute):
        parts.append(expr.attr)
        expr = expr.value
    if isinstance(expr, ast.Name) and expr.id != 'self':
        parts.append(expr.id)
    return '_'.join(reversed(parts))


def enclosing_function(node: ast.AST, parent: dict[ast.AST, ast.AST]) -> str:
    cur = parent.get(node)
    while cur is not None:
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
            name = cur.name
            for prefix in ('_on_', 'on_', '_'):
                if name.startswith(prefix) and len(name) > len(prefix):
                    name = name[len(prefix):]
                    break
            return slug(name)
        cur = parent.get(cur)
    return 'ui'


def assigned_name(node: ast.AST, parent: dict[ast.AST, ast.AST]) -> str:
    cur = parent.get(node)
    while cur is not None and not isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        if isinstance(cur, ast.Assign):
            target = cur.targets[0] if cur.targets else None
            if isinstance(target, ast.Attribute):
                return slug(target.attr)
            if isinstance(target, ast.Name):
                return slug(target.id)
        cur = parent.get(cur)
    return ''


def positional_index(call: ast.Call, node: ast.AST) -> int | None:
    for index, arg in enumerate(call.args):
        if arg is node:
            return index
    return None


def keyword_name(node: ast.AST, parent: dict[ast.AST, ast.AST]) -> str:
    par = parent.get(node)
    if isinstance(par, ast.keyword) and par.arg:
        return slug(par.arg)
    return ''


def role_for(call: ast.Call, node: ast.AST, parent: dict[ast.AST, ast.AST]) -> str:
    kw = keyword_name(node, parent)
    if kw in {'text', 'title', 'content', 'description', 'name', 'tooltip'}:
        return kw
    name = call_name(call)
    pos = positional_index(call, node)
    mapping = {
        'setText': 'text', 'setToolTip': 'tooltip', 'setPlaceholderText': 'placeholder',
        'setWindowTitle': 'window_title', 'addItem': 'item', 'addTab': 'tab',
        'setTitle': 'title', 'setInformativeText': 'informative_text', 'setHeaderLabel': 'header',
        'addItems': 'item', 'setHorizontalHeaderLabels': 'header',
    }
    if name in mapping:
        return mapping[name]
    if name in {'getSaveFileName', 'getOpenFileName', 'getOpenFileNames', 'getExistingDirectory'} and pos == 1:
        return 'title'
    if isinstance(call.func, ast.Attribute) and owner_chain(call.func.value) == 'QMessageBox':
        if pos == 1:
            return 'title'
        if pos == 2:
            return 'text'
    if name in {'warning', 'information', 'error', 'success', 'info', 'question', 'critical'}:
        if pos == 0:
            return 'title'
        if pos == 1:
            return 'content'
    return 'text'


def key_context(call: ast.Call, node: ast.AST, parent: dict[ast.AST, ast.AST]) -> str:
    if isinstance(call.func, ast.Attribute):
        owner = owner_chain(call.func.value)
        if owner and owner not in {'InfoBar', 'QMessageBox'}:
            return slug(owner)
    assigned = assigned_name(call, parent)
    if assigned:
        return assigned
    return enclosing_function(node, parent)


def escape_literal_braces(text: str) -> str:
    return text.replace('{', '{{').replace('}', '}}')


def template_and_params(source: str, node: ast.AST) -> tuple[str, list[tuple[str, str]]] | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return escape_literal_braces(node.value), []
    if not isinstance(node, ast.JoinedStr):
        return None
    parts: list[str] = []
    params: list[tuple[str, str]] = []
    for item in node.values:
        if isinstance(item, ast.Constant):
            parts.append(escape_literal_braces(str(item.value)))
            continue
        if not isinstance(item, ast.FormattedValue):
            return None
        if item.conversion != -1:
            return None
        expr = ast.get_source_segment(source, item.value)
        if not expr:
            return None
        spec = ''
        if item.format_spec is not None:
            if len(item.format_spec.values) != 1 or not isinstance(item.format_spec.values[0], ast.Constant):
                return None
            spec_value = str(item.format_spec.values[0].value)
            if '{' in spec_value or '}' in spec_value:
                return None
            spec = ':' + spec_value
        name = f'p{len(params)}'
        parts.append('{' + name + spec + '}')
        params.append((name, expr))
    return ''.join(parts), params


def replacement_for(key: str, params: list[tuple[str, str]]) -> str:
    if not params:
        return f"tr({key!r})"
    args = ', '.join(f'{name}=({expr})' for name, expr in params)
    return f"tr({key!r}, {args})"


def load_catalog(lang: str) -> dict:
    path = ROOT / 'locales' / 'studio' / f'{lang}.json'
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save_catalog(lang: str, payload: dict) -> None:
    path = ROOT / 'locales' / 'studio' / f'{lang}.json'
    payload['messages'] = dict(sorted(payload['messages'].items()))
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8', newline='\n')


def load_translate_cache() -> dict[str, str]:
    try:
        return json.loads(CACHE_PATH.read_text(encoding='utf-8'))
    except Exception:
        return {}


def translate_one(text: str, cache: dict[str, str]) -> str:
    if text in cache:
        return cache[text]
    if not text.strip() or not has_cjk(text):
        cache[text] = text
        return text
    url = 'https://translate.googleapis.com/translate_a/single?client=gtx&sl=zh-CN&tl=en&dt=t&q=' + urllib.parse.quote(text)
    try:
        with urllib.request.urlopen(url, timeout=12) as response:
            data = json.loads(response.read().decode('utf-8'))
        translated = ''.join(part[0] for part in data[0] if part and part[0])
        cache[text] = translated or text
    except Exception:
        cache[text] = text
    CACHE_PATH.parent.mkdir(exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')
    time.sleep(0.04)
    return cache[text]


def char_offsets(lines: list[str]) -> list[int]:
    offsets = []
    total = 0
    for line in lines:
        offsets.append(total)
        total += len(line)
    return offsets


def byte_col_to_char_col(line: str, byte_col: int) -> int:
    raw = line.encode('utf-8')[:byte_col]
    return len(raw.decode('utf-8', errors='ignore'))


def node_span(node: ast.AST, lines: list[str]) -> tuple[int, int]:
    offsets = char_offsets(lines)
    start_col = byte_col_to_char_col(lines[node.lineno - 1], node.col_offset)
    end_col = byte_col_to_char_col(lines[node.end_lineno - 1], node.end_col_offset)
    return offsets[node.lineno - 1] + start_col, offsets[node.end_lineno - 1] + end_col


def insert_tr_import(text: str) -> str:
    if re.search(r'^from studio\.i18n import .*\btr\b', text, re.MULTILINE):
        return text
    lines = text.splitlines(keepends=True)
    insert_at = 0
    if lines and (lines[0].lstrip().startswith('"""') or lines[0].lstrip().startswith("'''")):
        stripped = lines[0].lstrip()
        quote = stripped[:3]
        if stripped.count(quote) >= 2 and len(stripped.strip()) > 6:
            insert_at = 1
        else:
            for i in range(1, len(lines)):
                if quote in lines[i]:
                    insert_at = i + 1
                    break
    for i in range(insert_at, min(len(lines), insert_at + 15)):
        if lines[i].startswith('from __future__ import'):
            insert_at = i + 1
    lines.insert(insert_at, 'from studio.i18n import tr\n')
    return ''.join(lines)


def extract_file(path: Path, apply: bool, translate: bool) -> dict:
    source = path.read_text(encoding='utf-8')
    tree = ast.parse(source)
    parent: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[child] = node

    zh_payload = load_catalog('zh-CN')
    en_payload = load_catalog('en-US')
    zh_messages = zh_payload['messages']
    en_messages = en_payload['messages']
    cache = load_translate_cache()
    prefix = module_prefix(path)
    candidates = []
    skipped = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and isinstance(parent.get(node), ast.JoinedStr):
            continue
        if not isinstance(node, (ast.Constant, ast.JoinedStr)):
            continue
        raw_static = static_text(node)
        if not has_cjk(raw_static):
            continue
        par = parent.get(node)
        if isinstance(par, ast.keyword):
            par = parent.get(par)
        elif isinstance(par, (ast.List, ast.Tuple)):
            container = par
            par = parent.get(container)
            if isinstance(par, ast.keyword):
                par = parent.get(par)
        if not isinstance(par, ast.Call):
            skipped.append((node.lineno, raw_static, 'not-direct-call'))
            continue
        if call_name(par) not in CALL_NAMES:
            skipped.append((node.lineno, raw_static, 'call-not-whitelisted:' + call_name(par)))
            continue
        built = template_and_params(source, node)
        if built is None:
            skipped.append((node.lineno, raw_static, 'unsupported-dynamic-format'))
            continue
        candidates.append((node, par, built))

    used = set(zh_messages)
    replacements = []
    entries = []
    lines = source.splitlines(keepends=True)
    for node, call, (template, params) in candidates:
        base = '.'.join((prefix, key_context(call, node, parent), role_for(call, node, parent)))
        base = re.sub(r'\.+', '.', base).strip('.').lower()
        key = base
        if key in used and zh_messages.get(key) != template:
            digest = hashlib.sha1(template.encode('utf-8')).hexdigest()[:6]
            key = f'{base}_{digest}'
        index = 2
        unique = key
        while unique in used and zh_messages.get(unique) != template:
            unique = f'{key}_{index}'
            index += 1
        key = unique
        zh_messages[key] = template
        if key not in en_messages:
            en_messages[key] = translate_one(template, cache) if translate else template
        used.add(key)
        replacements.append((node_span(node, lines), replacement_for(key, params)))
        entries.append((node.lineno, key, template, len(params)))

    result = {
        'file': str(path.relative_to(ROOT)),
        'candidates': len(candidates),
        'skipped': len(skipped),
        'entries': entries,
        'skipped_detail': skipped,
    }
    if not apply:
        return result

    updated = source
    for (start, end), replacement in sorted(replacements, key=lambda item: item[0][0], reverse=True):
        updated = updated[:start] + replacement + updated[end:]
    if replacements:
        updated = insert_tr_import(updated)
        path.write_text(updated, encoding='utf-8', newline='\n')
        save_catalog('zh-CN', zh_payload)
        save_catalog('en-US', en_payload)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('files', nargs='+', type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--translate', action='store_true')
    args = parser.parse_args()
    reports = []
    for file_arg in args.files:
        path = file_arg if file_arg.is_absolute() else ROOT / file_arg
        reports.append(extract_file(path, args.apply, args.translate))
    print(json.dumps(reports, ensure_ascii=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
