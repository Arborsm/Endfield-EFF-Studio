"""Resource section collection and structured binary readers."""
from __future__ import annotations

import re
from pathlib import Path

from studio.pipeline.efmi.component_scan import build_section_map, resolve_section_name
from studio.pipeline.efmi.expressions import eval_default_expression

import numpy as np

from studio.pipeline.efmi.model import IniSection, ResourceDef


def collect_resources(sections: list[IniSection]) -> dict[str, ResourceDef]:
    resources: dict[str, ResourceDef] = {}
    for section in sections:
        if not section.name.startswith('Resource'):
            continue
        resource = ResourceDef(
            name=section.name,
            filename=section.kv.get('filename'),
            stride=int(section.kv['stride']) if section.kv.get('stride', '').isdigit() else None,
            format=section.kv.get('format'),
            type=section.kv.get('type'),
        )
        resources[section.name] = resource
        if section.namespace and not section.name.startswith('Resource\\'):
            qualified = 'Resource\\' + section.namespace + '\\' + section.name[len('Resource'):]
            resources[qualified] = resource
    return resources


def resource_path(root: Path, resource: ResourceDef) -> Path:
    if not resource.normalized_filename:
        raise ValueError(f'{resource.name} has no filename')
    return root / resource.normalized_filename


def read_structured(path: Path, stride: int) -> np.ndarray:
    data = np.fromfile(path, dtype=np.uint8)
    if len(data) % stride:
        raise ValueError(f'{path}: {len(data)} bytes is not divisible by stride {stride}')
    return data.reshape((-1, stride))


def resolve_present_resource_aliases(sections, resources, defaults):
    """Replay file-backed aliases in Present command lists at declared defaults."""
    lookup = build_section_map(sections)
    resolved = {}
    def walk(section, parents):
        if id(section) in parents:
            return
        parents = parents | {id(section)}
        active = True
        stack = []
        for raw in section.lines:
            line = raw.partition(';')[0].strip()
            branch = re.fullmatch(r'(if|elif|else if)\s+(.+)', line, re.I)
            if branch:
                expr = branch[2]
                known = re.fullmatch(r'[\w$\s!=<>&|().+*/%-]+', expr) and all(
                    var in defaults for var in re.findall(r'\$\w+', expr)) and not re.search(
                        r'(?<![$\w])[A-Za-z_]\w*', expr)
                result = eval_default_expression(expr, defaults) if known else None
                if branch[1].lower() == 'if':
                    stack.append((active, result))
                    active = bool(active and result)
                elif stack:
                    outer, taken = stack[-1]
                    active = bool(outer and taken is False and result)
                    stack[-1] = (outer, True if taken or result else (None if taken is None or result is None else False))
                continue
            if line.lower() == 'else' and stack:
                outer, taken = stack[-1]
                active = outer and taken is False
            elif line.lower() == 'endif' and stack:
                active, _ = stack.pop()
            elif active:
                assign = re.fullmatch(r'(Resource[\\.\w-]+)\s*=\s*ref(?:erence)?\s+(Resource[\\.\w-]+)', line, re.I)
                if assign:
                    dest = resources.get(assign[1])
                    src = resolved.get(assign[2]) or resources.get(assign[2])
                    if dest and not dest.filename and src and src.filename:
                        resolved[assign[1]] = src
                    continue
                call = re.fullmatch(r'run\s*=\s*(CommandList[^\s]+)', line, re.I)
                if call:
                    target = resolve_section_name(lookup, call[1])
                    if target is not None:
                        walk(target, parents)
    for section in sections:
        if section.name.casefold() == 'present':
            walk(section, set())
    for name, source in resolved.items():
        resource = resources[name]
        resource.filename = source.filename
        resource.stride = resource.stride or source.stride
        resource.format = resource.format or source.format
