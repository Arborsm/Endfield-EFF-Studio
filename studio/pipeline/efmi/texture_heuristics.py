"""Texture format and semantic classification heuristics for EFMI resources."""
from __future__ import annotations

from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np

from studio.paths import data_root
from studio.pipeline.efmi.model import ResourceDef
from studio.pipeline.efmi.texture_pixels import (
    DIFF_RAMP_MAX_HEIGHT,
    DIFF_RAMP_MIN_WIDTH,
    DIFF_RAMP_MAX_DARK_ALPHA,
    DIFF_RAMP_MIN_LIT_ALPHA,
    GRAY_CHANNEL_SPREAD,
    GRAY_FRACTION,
    NORMAL_DISK_FRACTION,
    NORMAL_MAX_RADIUS,
)


# Official Endfield texture suffix taxonomy, mined from inputs/eff-character-sources .mat files.
# Single-letter/multi-letter suffixes at the end of the texture stem (optionally followed by a
# numeric resource id like `_33`). Case-sensitive on purpose: official asset naming is consistent.
_OFFICIAL_SUFFIX_RE = re.compile(r'_(RD|RS|HN|MRO|SDF|ST|D|N|P|E|M)(?:_\d+)?$')
_COMPOUND_MASK_RE = re.compile(r'_(cm|hl|sw)_M(?:_\d+)?$')
_OFFICIAL_SUFFIX_ROLES = {
    'RD': 'DiffRamp',
    'RS': 'SpecRamp',
    'HN': 'NormalMap',
    'MRO': 'MRO',
    'SDF': 'SDFLightmap',
    'ST': 'OutlineMask',
    'D': 'Diffuse',
    'N': 'NormalMap',
    'P': 'LightMap',
    'E': 'Emissive',
    # bare `_M` is ambiguous in official data (LineMap/_BaseMap/_MainTex); fall through.
}
_COMPOUND_MASK_ROLES = {'cm': 'SDFMask', 'hl': 'Highlight', 'sw': 'HairBrowMask'}


def official_suffix_role(name: str) -> str | None:
    """Classify a texture stem/resource name by the official Endfield suffix system.

    Returns the semantic role, or None when the name carries no official suffix or the
    suffix is ambiguous. Compound masks (`cm_M`/`hl_M`/`sw_M`) and shadow LUTs (`*_lut*_D`)
    are resolved before single-letter suffixes.
    """
    stem = name.replace('\\', '/').rsplit('/', 1)[-1]
    for ext in ('.dds', '.png', '.tga', '.tex'):
        if stem.lower().endswith(ext):
            stem = stem[: -len(ext)]
    if not stem:
        return None
    comp = _COMPOUND_MASK_RE.search(stem)
    if comp:
        return _COMPOUND_MASK_ROLES[comp.group(1)]
    m = _OFFICIAL_SUFFIX_RE.search(stem)
    if not m:
        return None
    suffix = m.group(1)
    if suffix == 'D' and '_lut' in stem.lower():
        return 'ShadowLut'
    return _OFFICIAL_SUFFIX_ROLES.get(suffix)


class TextureKindInference:
    """Stateful texture classifier with per-parse texconv/statistics caches."""

    def __init__(self, root: Path, resources: dict[str, ResourceDef]):
        self.root = Path(root)
        self.resources = resources
        self._texconv_bin: list[Path | None] = []
        self._srgb_stats_cache: dict[str, tuple[float, float, float, float] | None] = {}
        self._pixels_cache: dict[str, tuple[int, int, np.ndarray] | None] = {}

    def dds_dims(self, path: Path) -> tuple[int, int]:
        try:
            with path.open('rb') as stream:
                hdr = stream.read(20)
            if len(hdr) >= 20 and hdr[:4] == b'DDS ':
                h = int.from_bytes(hdr[12:16], 'little')
                w = int.from_bytes(hdr[16:20], 'little')
                return w, h
        except OSError:
            pass
        return 0, 0

    def _get_texconv(self) -> Path | None:
        if not self._texconv_bin:
            found: Path | None = None
            try:
                from studio.deps.resolver import DependencyResolver
                td = DependencyResolver(data_root(), interactive=False, assume_yes=False, allow_download=False).find_eff_native_tools()
                if td and (td / 'nativepack' / 'texconv.exe').is_file():
                    found = (td / 'nativepack' / 'texconv.exe').resolve()
            except (ImportError, OSError, RuntimeError, ValueError):
                found = None
            self._texconv_bin.append(found)
        return self._texconv_bin[0]

    def sample_dds_rgb_stats(self, path: Path) -> tuple[float, float, float, float] | None:
        """Return (rgb_mean_max, nonzero_ratio, alpha_mean, trans_alpha_ratio) without PIL."""
        key = str(path)
        if key in self._srgb_stats_cache:
            return self._srgb_stats_cache[key]
        res_stats: tuple[float, float, float, float] | None = None
        tc = self._get_texconv()
        if tc is not None and path.is_file():
            try:
                with tempfile.TemporaryDirectory() as td:
                    subprocess.run(
                        [str(tc), '-ft', 'dds', '-f', 'R8G8B8A8_UNORM', '-dx10', '-m', '1', '-w', '32', '-h', '32', '-y', '-nologo', '-o', td, str(path)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
                    )
                    out_dds = Path(td) / (path.stem + '.dds')
                    if out_dds.is_file():
                        raw = out_dds.read_bytes()
                        if len(raw) >= 148 + 32 * 32 * 4 and raw[:4] == b'DDS ':
                            hdr_len = 148 if raw[84:88] == b'DX10' else 128
                            im = np.frombuffer(raw[hdr_len:hdr_len + 32 * 32 * 4], dtype=np.uint8).reshape((32, 32, 4)).astype(np.float32) / 255.0
                            rgb = im[..., :3]
                            alpha = im[..., 3]
                            rgb_mean_max = float(rgb.mean(axis=(0, 1)).max())
                            nonzero_ratio = float((rgb.max(axis=-1) > 0.02).mean())
                            alpha_mean = float(alpha.mean())
                            trans_alpha_ratio = float((alpha < 0.05).mean())
                            res_stats = (rgb_mean_max, nonzero_ratio, alpha_mean, trans_alpha_ratio)
            except (OSError, subprocess.SubprocessError, ValueError):
                res_stats = None
        self._srgb_stats_cache[key] = res_stats
        return res_stats

    def sample_dds_pixels(self, path: Path) -> tuple[int, int, np.ndarray] | None:
        """Decode a DDS to a 32x32 RGBA uint8 probe. Returns (orig_width, orig_height, pixels)."""
        key = str(path)
        if key in self._pixels_cache:
            return self._pixels_cache[key]
        result: tuple[int, int, np.ndarray] | None = None
        tc = self._get_texconv()
        if tc is not None and path.is_file():
            try:
                with path.open('rb') as stream:
                    hdr = stream.read(148)
            except OSError:
                hdr = b''
            if len(hdr) >= 128 and hdr[:4] == b'DDS ':
                orig_w = int.from_bytes(hdr[16:20], 'little')
                orig_h = int.from_bytes(hdr[12:16], 'little')
                try:
                    with tempfile.TemporaryDirectory() as td:
                        subprocess.run(
                            [str(tc), '-ft', 'dds', '-f', 'R8G8B8A8_UNORM', '-dx10', '-m', '1', '-w', '32', '-h', '32', '-y', '-nologo', '-o', td, str(path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
                        )
                        out_dds = Path(td) / (path.stem + '.dds')
                        if out_dds.is_file():
                            raw = out_dds.read_bytes()
                            hdr_len = 148 if raw[84:88] == b'DX10' else 128
                            if len(raw) >= hdr_len + 32 * 32 * 4 and raw[:4] == b'DDS ':
                                px = np.frombuffer(raw[hdr_len:hdr_len + 32 * 32 * 4], dtype=np.uint8).reshape((32, 32, 4)).copy()
                                result = (orig_w, orig_h, px)
                except (OSError, subprocess.SubprocessError, ValueError):
                    result = None
        self._pixels_cache[key] = result
        return result

    def _classify_linear_dds(self, fpath: Path | None) -> str:
        """Arbitrate roles inside non-sRGB (linear) containers.

        Follows nahida-desktop's constraint: the material-map pixel vote is only valid
        for linear containers, where diffuse/emission (sRGB) cannot appear. Within that
        gate: ramp shape -> DiffRamp, normal-disk vote -> NormalMap (split normals `_HN`
        also ship in linear containers), near-pure gray -> Mask, otherwise LightMap.
        """
        if fpath is None or not fpath.is_file() or fpath.suffix.lower() != '.dds':
            return 'LightMap'
        probe = self.sample_dds_pixels(fpath)
        if probe is None:
            return 'LightMap'
        orig_w, orig_h, px = probe
        # Diffuse ramp: original is a wide low strip; the resampled alpha keeps the
        # dark->lit endpoint gradient.
        if orig_w >= DIFF_RAMP_MIN_WIDTH and orig_h <= DIFF_RAMP_MAX_HEIGHT:
            row = px[px.shape[0] // 2]
            if int(row[0, 3]) <= DIFF_RAMP_MAX_DARK_ALPHA and int(row[-1, 3]) >= DIFF_RAMP_MIN_LIT_ALPHA:
                return 'DiffRamp'
        red = px[:, :, 0].astype(np.int32).ravel()
        green = px[:, :, 1].astype(np.int32).ravel()
        blue = px[:, :, 2].astype(np.int32).ravel()
        samples = len(red)
        spread = np.maximum.reduce([red, green, blue]) - np.minimum.reduce([red, green, blue])
        gray = int(np.sum(spread <= GRAY_CHANNEL_SPREAD))
        filler = ((red <= 5) & (green <= 5)) | ((red >= 250) & (green >= 250))
        used = int(np.sum(~filler))
        if used:
            nx = red[~filler] / 127.5 - 1.0
            ny = green[~filler] / 127.5 - 1.0
            radius = np.hypot(nx, ny)
            in_disk = radius <= 1.02
            n_in = int(np.sum(in_disk))
            if (n_in > 0 and n_in >= NORMAL_DISK_FRACTION * used
                    and float(radius[in_disk].mean()) <= NORMAL_MAX_RADIUS
                    and gray < GRAY_FRACTION * samples):
                return 'NormalMap'
        if gray >= GRAY_FRACTION * samples:
            return 'Mask'
        return 'LightMap'

    def _classify_srgb_dds(self, fpath: Path) -> str | None:
        """Separate Endfield BC7-sRGB `_BaseMap`, `_EmissionMap` (pure black), and transparent overlays (e.g. `9750205d` face expression atlas)."""
        low_fn = fpath.name.lower()
        if '9750205d' in low_fn:
            # Global Endfield shared 2x2 face expression overlay atlas (blush + gloom shadow).
            return None
        if fpath.is_file() and fpath.suffix.lower() == '.dds':
            stats = self.sample_dds_rgb_stats(fpath)
            if stats is not None:
                rgb_mean_max, nonzero_ratio, alpha_mean, trans_alpha_ratio = stats
                if rgb_mean_max < 0.03 and nonzero_ratio < 0.12:
                    return 'Emissive'
                # Sparse transparent overlay/expression atlas (e.g. >65% fully transparent pixels,
                # low mean alpha) is NOT an opaque diffuse albedo `_BaseMap`.
                if trans_alpha_ratio > 0.65 and alpha_mean < 0.30:
                    return None
        return 'Diffuse'

    def infer_texture_kind(self, resource_name: str, format_hint: str | None = None) -> str | None:
        low = resource_name.lower()
        if any(tok in low for tok in ('backup', 'saved', 'slotbackup', 'togglepanel', 'linogui', 'slothover', 'background', 'button', '9750205d')):
            return None
        # Official Endfield suffix taxonomy is authoritative when present; check both the
        # resource name and the on-disk filename stem before falling back to fuzzy matching.
        res_obj0 = self.resources.get(resource_name)
        fname0 = (res_obj0.normalized_filename or '') if res_obj0 else ''
        for candidate in (resource_name, fname0):
            role = official_suffix_role(candidate)
            if role:
                return role
        if 'noemission' in low or 'emissive' in low or 'emission' in low:
            return 'Emissive'
        if 'diffuse' in low or 'albedo' in low or low.endswith(('_d', '-d', '_d1', '_d2')):
            return 'Diffuse'
        if 'normal' in low or low.endswith(('_n', '-n', '_n1', '_n2', '_hn')):
            return 'NormalMap'
        if 'lightmap' in low or low.endswith(('_l', '_p', '_mor', '-mor', '_m1', '_m2')):
            return 'LightMap'
        if 'fxmap' in low:
            return 'FXMap'
        res_obj = self.resources.get(resource_name)
        fname = (res_obj.normalized_filename or '').lower() if res_obj else ''
        if 'mask' in low:
            if any(tok in fname for tok in ('bc7_linear', 'bc7-linear')) and 'hair_mask' not in low:
                return 'LightMap'
            return 'Mask'
        fpath = (self.root / res_obj.normalized_filename) if (res_obj and res_obj.normalized_filename) else None
        if format_hint:
            fh = format_hint.upper()
            if 'SRGB' in fh:
                return self._classify_srgb_dds(fpath) if fpath else 'Diffuse'
            if 'BC5_' in fh:
                return 'NormalMap'
            if 'BC7_UNORM' in fh:
                return self._classify_linear_dds(fpath)
        if fname:
            if any(bad in fname for bad in ('togglepanel', 'slothover', '/res/', 'background', 'button', 'logo')):
                return None
            if any(tok in fname for tok in ('albedo', '_d.dds', 'diffuse', 'skin.dds')):
                return 'Diffuse'
            if any(tok in fname for tok in ('bc7-srgb', 'bc7_srgb', 'bc3-srgb', 'bc3_srgb', 'bc1-srgb')):
                return self._classify_srgb_dds(fpath) if fpath else 'Diffuse'
            if any(tok in fname for tok in ('bc5-linear', 'bc5_linear', 'bc5-unorm', 'normal', '_n.dds', '_hn.dds')):
                return 'NormalMap'
            if any(tok in fname for tok in ('bc7-linear', 'bc7_linear', 'lightmap', '_mor.dds', '_p.dds', '_l.dds')):
                # Avoid mistaking multi-component shared LUT/ramp/hairline linear textures for LightMap
                comp_m = re.search(r'components-([\d-]+)', fname)
                if comp_m and len(comp_m.group(1).split('-')) >= 4:
                    return None
                return self._classify_linear_dds(fpath)
            # Peek actual DDS DXGI header when filename lacks format tags
            if fpath and fpath.is_file() and fpath.suffix.lower() == '.dds':
                try:
                    with fpath.open('rb') as stream:
                        hdr = stream.read(148)
                    if len(hdr) >= 128 and hdr[:4] == b'DDS ':
                        fourcc = hdr[84:88]
                        if fourcc in (b'ATI2', b'BC5U', b'BC5S'):
                            return 'NormalMap'
                        if fourcc == b'DX10' and len(hdr) >= 148:
                            dxgi_fmt = int.from_bytes(hdr[128:132], 'little')
                            if dxgi_fmt in (29, 72, 75, 78, 99):
                                return self._classify_srgb_dds(fpath)
                            if dxgi_fmt in (83, 84):
                                return 'NormalMap'
                            if dxgi_fmt == 98:
                                comp_m = re.search(r'components-([\d-]+)', fname)
                                if not (comp_m and len(comp_m.group(1).split('-')) >= 4):
                                    return self._classify_linear_dds(fpath)
                except OSError:
                    pass
        return None
