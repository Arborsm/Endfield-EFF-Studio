"""DDS support detection, texconv transcoding, and texture-slot mapping."""
import hashlib
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studio.deps.resolver import DependencyResolver  # noqa: E402
from studio.paths import data_root as _data_root  # noqa: E402
from studio.pipeline.efmi.linear_dds import rgba8_unorm_dds
from studio.pipeline.efmi.texture_pixels import compose_untinted_rgba, load_rgba

_TEXCONV_PATH=None

_TEXCONV_SEARCHED=False

_TRANSCODED_CACHE={}

_TRANSCODED_REPORT=[]


def _find_texconv():
    global _TEXCONV_PATH, _TEXCONV_SEARCHED
    if not _TEXCONV_SEARCHED:
        _TEXCONV_SEARCHED = True
        try:
            tools_dir = DependencyResolver(
                _data_root(),
                interactive=False,
                assume_yes=False,
                allow_download=False,
            ).find_eff_native_tools()
            if tools_dir and (tools_dir / 'nativepack' / 'texconv.exe').is_file():
                _TEXCONV_PATH = (tools_dir / 'nativepack' / 'texconv.exe').resolve()
        except (ImportError, OSError, RuntimeError, ValueError):
            _TEXCONV_PATH = None
    return _TEXCONV_PATH


def _dds_is_eff_supported(path: Path) -> tuple[bool, str]:
    """Return (supported, format_tag) matching EFF_Blender's RGBA8/BC5/BC7 requirement."""
    if path.suffix.lower() != '.dds':
        return True, 'non-dds'
    try:
        with path.open('rb') as stream:
            hdr = stream.read(148)
    except OSError:
        return True, 'unreadable'
    if len(hdr)<128 or hdr[:4]!=b'DDS ':
        return True,'non-dds'
    pf_flags,fourcc,rgb_bits,r_mask,g_mask,b_mask,a_mask=struct.unpack_from('<I4sIIIII',hdr,80)
    if fourcc==b'DX10' and len(hdr)>=148:
        dxgi_fmt=struct.unpack_from('<I',hdr,128)[0]
        # RGBA8 (28,29), BC5 (83,84), BC7 (98,99)
        if dxgi_fmt in (28,29,83,84,98,99):
            return True,f'DXGI_{dxgi_fmt}'
        return False,f'DXGI_{dxgi_fmt}'
    if fourcc in (b'ATI2',b'BC5U',b'BC5S'):
        return True,fourcc.decode('ascii','replace')
    if (pf_flags&0x40) and (pf_flags&0x1) and rgb_bits==32 and r_mask==0x000000FF and g_mask==0x0000FF00 and b_mask==0x00FF0000 and a_mask==0xFF000000:
        return True,'RGBA8'
    tag=fourcc.decode('ascii','replace').strip('\x00') if (pf_flags&0x4) else f'RGB{rgb_bits}'
    return False,tag or 'legacy_dds'


def bake_untinted_diffuse(base: Path, layers, cache_dir: Path, *, preserve_base_alpha=False,
                          opacity=1.0) -> Path:
    """Bake equally encoded DDS inputs to a content-addressed linear RGBA8 target."""
    import tempfile

    sources = [base, *(layer for layer in layers if layer is not None)]
    srgb = None
    pixels = []
    for source in sources:
        supported, tag = _dds_is_eff_supported(source)
        if not supported or tag not in {'DXGI_28', 'DXGI_29', 'DXGI_98', 'DXGI_99', 'RGBA8'}:
            raise ValueError(f'unsupported diffuse input {source}: {tag}')
        encoded = tag in {'DXGI_29', 'DXGI_99'}
        if srgb is not None and srgb != encoded:
            raise ValueError('mixed diffuse input color spaces')
        srgb = encoded
        image = load_rgba(source)
        if image is None:
            raise ValueError(f'could not decode diffuse input {source}')
        pixels.append(image)
    composed = compose_untinted_rgba(pixels[0], pixels[1:], srgb_inputs=srgb,
                                     preserve_base_alpha=preserve_base_alpha, opacity=opacity)
    payload = rgba8_unorm_dds(composed)
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / ('LayerMix_' + hashlib.sha256(payload).hexdigest() + '.dds')
    if not target.is_file():
        with tempfile.NamedTemporaryFile(dir=cache_dir, delete=False) as output:
            tmp = Path(output.name)
        try:
            tmp.write_bytes(payload)
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
    return target


_SRGB_DXGI_FORMATS = frozenset({29, 72, 75, 78, 91, 99})


def _read_uncompressed_rgba8_dds(path: Path):
    """Read an uncompressed RGBA8/DXGI_28/DXGI_29 DDS directly without PIL."""
    import numpy as np

    if path.suffix.lower() != '.dds':
        return None
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) < 128 or raw[:4] != b'DDS ':
        return None
    height, width = struct.unpack_from('<II', raw, 12)
    pf_flags, fourcc, rgb_bits, r_mask, g_mask, b_mask, a_mask = struct.unpack_from('<I4sIIIII', raw, 80)
    offset = None
    if fourcc == b'DX10' and len(raw) >= 148:
        dxgi_fmt = struct.unpack_from('<I', raw, 128)[0]
        if dxgi_fmt in (28, 29):
            offset = 148
    elif (pf_flags & 0x40) and (pf_flags & 0x1) and rgb_bits == 32 and r_mask == 0x000000FF and g_mask == 0x0000FF00 and b_mask == 0x00FF0000 and a_mask == 0xFF000000:
        offset = 128
    if offset is None or width <= 0 or height <= 0:
        return None
    needed = width * height * 4
    if len(raw) < offset + needed:
        return None
    return np.frombuffer(raw, dtype=np.uint8, offset=offset, count=needed).reshape(height, width, 4).copy()


def _dds_is_srgb(path: Path) -> bool:
    if path.suffix.lower() != '.dds':
        return False
    try:
        with path.open('rb') as stream:
            hdr = stream.read(148)
    except OSError:
        return False
    if len(hdr) < 148 or hdr[:4] != b'DDS ':
        return False
    fourcc = struct.unpack_from('<4s', hdr, 84)[0]
    if fourcc != b'DX10':
        return False
    return struct.unpack_from('<I', hdr, 128)[0] in _SRGB_DXGI_FORMATS


def _decode_rgba(path: Path):
    """Decode DDS/PNG/TGA to HxWx4 uint8 RGBA, working inside Blender without PIL."""
    import tempfile

    path = Path(path)
    direct = _read_uncompressed_rgba8_dds(path)
    if direct is not None:
        return direct
    pixels = load_rgba(path)
    if pixels is not None:
        return pixels
    texconv = _find_texconv()
    if texconv is None:
        return None
    target_fmt = 'R8G8B8A8_UNORM_SRGB' if _dds_is_srgb(path) else 'R8G8B8A8_UNORM'
    with tempfile.TemporaryDirectory(prefix='eff_ttl_dec_') as tmp:
        tmp_dir = Path(tmp)
        cmd = [str(texconv), '-f', target_fmt, '-dx10', '-m', '1', '-y', '-nologo', '-o', str(tmp_dir), str(path)]
        cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        produced = tmp_dir / (path.stem + '.dds')
        if cp.returncode != 0 or not produced.is_file():
            return None
        return _read_uncompressed_rgba8_dds(produced)


def _resize_plane_bilinear(plane, target_h: int, target_w: int):
    """Pure-numpy bilinear resize of a 2D float32 plane."""
    import numpy as np

    src_h, src_w = plane.shape
    if src_h == target_h and src_w == target_w:
        return plane
    ys = np.clip((np.arange(target_h, dtype=np.float32) + 0.5) * (src_h / target_h) - 0.5, 0.0, src_h - 1.0)
    xs = np.clip((np.arange(target_w, dtype=np.float32) + 0.5) * (src_w / target_w) - 0.5, 0.0, src_w - 1.0)
    y0 = np.floor(ys).astype(np.int32)
    x0 = np.floor(xs).astype(np.int32)
    y1 = np.minimum(y0 + 1, src_h - 1)
    x1 = np.minimum(x0 + 1, src_w - 1)
    wy = (ys - y0)[:, None]
    wx = (xs - x0)[None, :]
    top = plane[y0[:, None], x0[None, :]] * (1.0 - wx) + plane[y0[:, None], x1[None, :]] * wx
    bot = plane[y1[:, None], x0[None, :]] * (1.0 - wx) + plane[y1[:, None], x1[None, :]] * wx
    return top * (1.0 - wy) + bot * wy


def bake_ttl_diffuse(base, mask, channel, opacity, cache_dir, *, invert=False):
    """Preserve diffuse RGB and store saturate(alpha * mask) in straight alpha."""
    import tempfile
    import numpy as np

    base_path = Path(base)
    pixels = _decode_rgba(base_path)
    if pixels is None or not 0 <= channel <= 3 or not np.isfinite(opacity):
        raise ValueError('invalid TTL diffuse, mask channel or opacity')
    if mask is None:
        pixels[..., 3] = round(255 * max(0, min(1, opacity)))
    else:
        mask_rgba = _decode_rgba(Path(mask))
        if mask_rgba is None:
            raise ValueError(f'could not decode TTL mask {mask}')
        values = mask_rgba[..., channel].astype(np.float32)
        if values.shape != pixels.shape[:2]:
            values = _resize_plane_bilinear(values, pixels.shape[0], pixels.shape[1])
        if invert:
            values = 255 - values
        pixels[..., 3] = np.rint(np.clip(values * opacity, 0, 255)).astype(np.uint8)
    payload = rgba8_unorm_dds(pixels, srgb=_dds_is_srgb(base_path) or base_path.suffix.lower() != '.dds')
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / ('TTL_' + hashlib.sha256(payload).hexdigest() + '.dds')
    if not target.is_file():
        with tempfile.NamedTemporaryFile(dir=cache_dir, delete=False) as stream:
            tmp = Path(stream.name)
        try:
            tmp.write_bytes(payload)
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
    return target


def ensure_eff_supported_texture(path: Path, prop: str, out_dir: Path) -> tuple[str, str | None]:
    supported,fmt_tag=_dds_is_eff_supported(path)
    if supported:
        return str(path),None
    is_srgb=(prop=='_BaseMap')
    target_fmt='BC7_UNORM_SRGB' if is_srgb else 'BC7_UNORM'
    cache_key=(str(path),target_fmt)
    if cache_key in _TRANSCODED_CACHE:
        return _TRANSCODED_CACHE[cache_key],f'transcoded {path.name} ({fmt_tag} -> {target_fmt})'
    texconv=_find_texconv()
    if texconv is None:
        return str(path),f'unsupported DDS {fmt_tag} and texconv.exe not found'
    cache_dir=(Path(out_dir).parent/'.eff_transcoded_dds').resolve()
    cache_dir.mkdir(parents=True,exist_ok=True)
    digest=hashlib.sha1(f'{path}|{path.stat().st_size}|{path.stat().st_mtime_ns}|{target_fmt}'.encode('utf-8')).hexdigest()[:10]
    tmp_dir=cache_dir/f'tmp_{digest}'
    tmp_dir.mkdir(parents=True,exist_ok=True)
    dest=cache_dir/f'{path.stem}_{digest}.dds'
    if not dest.is_file():
        cmd=[str(texconv),'-f',target_fmt,'-dx10','-y','-nologo','-o',str(tmp_dir),str(path)]
        cp=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        produced=tmp_dir/(path.stem+'.dds')
        if cp.returncode!=0 or not produced.is_file():
            shutil.rmtree(tmp_dir,ignore_errors=True)
            return str(path),f'texconv failed for {path.name} ({fmt_tag}): {(cp.stdout or "").strip()[-160:]}'
        shutil.move(str(produced),str(dest))
    shutil.rmtree(tmp_dir,ignore_errors=True)
    _TRANSCODED_CACHE[cache_key]=str(dest)
    _TRANSCODED_REPORT.append({'source':str(path),'source_format':fmt_tag,'target_format':target_fmt,'output':str(dest)})
    print('TRANSCODED_DDS',path.name,fmt_tag,'->',target_fmt)
    return str(dest),f'transcoded {path.name} ({fmt_tag} -> {target_fmt})'


def material_texture_overrides(entry, source_mat, mod_root, out_dir):
    """Map parsed EFMI texture resources onto cloned EFF material slots."""
    spec = {}
    warnings = []
    textures=entry.get('textures') or {}
    for kind,info in textures.items():
        rel=str((info or {}).get('path',''))
        if not rel:
            warnings.append(f'{kind}: resource has no filename')
            continue
        path=(Path(mod_root)/rel).resolve()
        if not path.is_file():
            warnings.append(f'{kind}: missing texture file {path}')
            continue
        if kind=='Diffuse':
            if 'eiem_texture._BaseMap' not in source_mat:
                warnings.append(f'{kind}: source material has no _BaseMap; skipped {path.name}')
                continue
            prop='_BaseMap'
        elif kind=='Emissive':
            if 'eiem_texture._EmissionMap' in source_mat:
                prop='_EmissionMap'
            elif 'eiem_texture._EmissiveTex' in source_mat:
                prop='_EmissiveTex'
            else:
                warnings.append(f'{kind}: source material has no _EmissionMap/_EmissiveTex; skipped {path.name}')
                continue
        elif kind=='NormalMap':
            if 'eiem_texture._BumpMap' in source_mat:
                prop='_BumpMap'
            elif 'eiem_texture._SplitNormalMap' in source_mat:
                prop='_SplitNormalMap'
            else:
                warnings.append(f'{kind}: source material has no normal texture slot; skipped {path.name}')
                continue
        elif kind=='LightMap':
            if 'eiem_texture._MetallicGlossMap' not in source_mat:
                warnings.append(f'{kind}: source material has no _MetallicGlossMap; skipped {path.name}')
                continue
            prop='_MetallicGlossMap'
        else:
            warnings.append(f'{kind}: no proven EFF texture slot mapping; skipped {path.name}')
            continue
        final_path,note=ensure_eff_supported_texture(path,prop,out_dir)
        if note:
            warnings.append(note)
        spec[prop]=final_path
    return spec,warnings
