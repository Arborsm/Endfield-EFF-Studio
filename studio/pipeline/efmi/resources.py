"""Resource path and structured binary readers."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from studio.pipeline.efmi.model import ResourceDef


def resource_path(root: Path, resource: ResourceDef) -> Path:
    if not resource.normalized_filename:
        raise ValueError(f'{resource.name} has no filename')
    return root / resource.normalized_filename


def read_structured(path: Path, stride: int) -> np.ndarray:
    data = np.fromfile(path, dtype=np.uint8)
    if len(data) % stride:
        raise ValueError(f'{path}: {len(data)} bytes is not divisible by stride {stride}')
    return data.reshape((-1, stride))
