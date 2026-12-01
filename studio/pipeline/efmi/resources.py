"""Resource section collection and structured binary readers."""
from __future__ import annotations

from pathlib import Path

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
