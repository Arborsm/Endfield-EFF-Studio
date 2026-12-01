"""Pixel-level texture classification heuristics ported from nahida-desktop's
model viewer (GPL-3.0, internal/tools/model_viewer/efmi_material.go).

These operate on decoded RGBA pixels and complement the name-based suffix
taxonomy in texture_heuristics.py: official naming covers ~93% of textures, and
these heuristics disambiguate the rest (bare `_M` masks, hash-named mod files).

All functions are pure numpy; inputs are HxWx4 uint8 arrays in RGBA order.
"""
from __future__ import annotations

import math

import numpy as np

# Normal-map detection: red/green encode normal XY, which stay near the center
# of the unit disk for tangent-space normals (mostly flat surfaces).
NORMAL_DISK_FRACTION = 0.85
NORMAL_MAX_RADIUS = 0.5
MAP_SAMPLE_COUNT = 4096
GRAY_CHANNEL_SPREAD = 8
GRAY_FRACTION = 0.98

# Face maps.
FACE_MASK_CENTER_MAX_GREEN = 24
FACE_MASK_MIN_EDGE_FRACTION = 0.05
FACE_MASK_MAX_MEAN_ALPHA = 96
FACE_HIGHLIGHT_MAX_MEAN = 8
FACE_HIGHLIGHT_MIN_PEAK = 32
FACE_HIGHLIGHT_OPAQUE_BEYOND = 250

# Diffuse ramp: single-row strip whose alpha encodes lit coverage.
DIFF_RAMP_MIN_WIDTH = 64
DIFF_RAMP_MAX_HEIGHT = 8
DIFF_RAMP_MAX_DARK_ALPHA = 64
DIFF_RAMP_MIN_LIT_ALPHA = 200


def _strided_samples(arr: np.ndarray) -> np.ndarray:
    """Pick roughly MAP_SAMPLE_COUNT pixels on a regular grid."""
    h, w = arr.shape[:2]
    stride = max(1, int(math.sqrt((w * h) / MAP_SAMPLE_COUNT)))
    return arr[::stride, ::stride].reshape(-1, arr.shape[-1])


def is_diff_ramp(arr: np.ndarray) -> bool:
    """_DiffRampMap: wide single-row strip, dark alpha at the left end, lit alpha at the right.

    2D _SpecRampMap strips stay opaque everywhere, which is how the two are told apart.
    """
    h, w = arr.shape[:2]
    if w < DIFF_RAMP_MIN_WIDTH or h > DIFF_RAMP_MAX_HEIGHT:
        return False
    row = arr[h // 2]
    return bool(row[0, 3] <= DIFF_RAMP_MAX_DARK_ALPHA and row[w - 1, 3] >= DIFF_RAMP_MIN_LIT_ALPHA)


def face_map_role(arr: np.ndarray) -> str | None:
    """Recognize the shared face maps: 'Highlight' (opaque black with a faint gray
    nose highlight) or 'SDFMask' (green off across the face, on around its edge)."""
    h, w = arr.shape[:2]
    px = _strided_samples(arr)
    if px.size == 0:
        return None
    red = px[:, 0].astype(np.int32)
    green = px[:, 1].astype(np.int32)
    blue = px[:, 2].astype(np.int32)
    alpha = px[:, 3].astype(np.int32)
    samples = len(px)

    spread = np.maximum.reduce([red, green, blue]) - np.minimum.reduce([red, green, blue])
    opaque_gray = int(np.sum((alpha >= FACE_HIGHLIGHT_OPAQUE_BEYOND) & (spread <= GRAY_CHANNEL_SPREAD)))
    edge = int(np.sum(green >= 200))

    # Center region: x in [2/5, 3/5), y in [2/5, 4/5) of the image.
    stride = max(1, int(math.sqrt((w * h) / MAP_SAMPLE_COUNT)))
    ys, xs = np.mgrid[0:h:stride, 0:w:stride]
    center = (xs * 5 >= w * 2) & (xs * 5 < w * 3) & (ys * 5 >= h * 2) & (ys * 5 < h * 4)
    center_greens = arr[::stride, ::stride][center][:, 1].astype(np.int32) if np.any(center) else np.array([], dtype=np.int32)
    if len(center_greens) == 0:
        return None

    if opaque_gray == samples and red.sum() / samples < FACE_HIGHLIGHT_MAX_MEAN and int(red.max()) >= FACE_HIGHLIGHT_MIN_PEAK:
        return 'Highlight'
    if (center_greens.mean() <= FACE_MASK_CENTER_MAX_GREEN
            and edge >= FACE_MASK_MIN_EDGE_FRACTION * samples
            and alpha.sum() / samples <= FACE_MASK_MAX_MEAN_ALPHA):
        return 'SDFMask'
    return None


def material_map_role(arr: np.ndarray, accept_lightmap: bool = True) -> str | None:
    """Tell unnamed material maps apart by red/green channel statistics.

    Normal-map XY stays within the unit disk near its center; light maps hold
    opposite extremes (red near 0 metallic, green near 1 smoothness). Solid
    black/white atlas filler is excluded from the disk vote. Gray single-channel
    masks match neither and return None.
    """
    px = _strided_samples(arr)
    if px.size == 0:
        return None
    red = px[:, 0].astype(np.int32)
    green = px[:, 1].astype(np.int32)
    blue = px[:, 2].astype(np.int32)
    samples = len(px)

    spread = np.maximum.reduce([red, green, blue]) - np.minimum.reduce([red, green, blue])
    gray = int(np.sum(spread <= GRAY_CHANNEL_SPREAD))

    filler = ((red <= 5) & (green <= 5)) | ((red >= 250) & (green >= 250))
    used_mask = ~filler
    used = int(np.sum(used_mask))
    if used:
        nx = red[used_mask] / 127.5 - 1.0
        ny = green[used_mask] / 127.5 - 1.0
        radius = np.hypot(nx, ny)
        in_disk = radius <= 1.02
        in_disk_count = int(np.sum(in_disk))
        if (in_disk_count > 0
                and in_disk_count >= NORMAL_DISK_FRACTION * used
                and radius[in_disk].mean() <= NORMAL_MAX_RADIUS
                and gray < GRAY_FRACTION * samples):
            return 'NormalMap'

    if gray >= GRAY_FRACTION * samples:
        return None  # single-channel mask or shared dummy
    return 'LightMap' if accept_lightmap else None


def classify_rgba(arr: np.ndarray, accept_lightmap: bool = True) -> str | None:
    """Combined pixel classifier: face maps first, then the material map vote,
    then the ramp shape. Returns a role name compatible with texture_heuristics."""
    role = face_map_role(arr)
    if role:
        return role
    if is_diff_ramp(arr):
        return 'DiffRamp'
    return material_map_role(arr, accept_lightmap=accept_lightmap)


def compose_untinted_rgba(base: np.ndarray, layers, *, srgb_inputs=False,
                          preserve_base_alpha=False, opacity=1.0) -> np.ndarray:
    """Blend equal-format RGBA inputs into a linear UNORM target."""
    if base.dtype != np.uint8 or base.ndim != 3 or base.shape[-1] != 4:
        raise ValueError('expected an HxWx4 uint8 base texture')
    def sampled(pixels):
        values = pixels.astype(np.float32)
        if srgb_inputs:
            rgb = values[..., :3] / 255
            values[..., :3] = 255 * np.where(rgb <= 0.04045, rgb / 12.92,
                                             ((rgb + 0.055) / 1.055) ** 2.4)
        return values

    result = sampled(base)
    for layer in layers:
        if layer is None:
            continue
        if layer.dtype != np.uint8 or layer.shape != base.shape:
            raise ValueError('layer must match the base RGBA texture dimensions and dtype')
        front = sampled(layer)
        weight = np.clip(front[..., 3:4] / 255 * opacity, 0, 1)
        result[..., :3] = result[..., :3] * (1 - weight) + front[..., :3] * weight
        if not preserve_base_alpha:
            result[..., 3:4] = 255 * weight + result[..., 3:4] * (1 - weight)
    return np.rint(result).clip(0, 255).astype(np.uint8)


def load_rgba(path) -> np.ndarray | None:
    """Decode an image file to HxWx4 uint8 RGBA; supports PNG/TGA and non-BC DDS
    through PIL. Returns None on failure."""
    try:
        from PIL import Image
        with Image.open(path) as img:
            return np.asarray(img.convert('RGBA'), dtype=np.uint8).copy()
    except Exception:
        return None
