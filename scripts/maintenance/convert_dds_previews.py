"""Decode this mod's BC7 DDS textures into Blender-friendly PNG previews."""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import time

from PIL import Image
import texture2ddecoder


def decode_dds_bc7(path: Path, max_size: int) -> Image.Image:
    data = path.read_bytes()
    if data[:4] != b'DDS ':
        raise ValueError(f'{path}: not a DDS file')
    height, width = struct.unpack_from('<II', data, 12)
    dx10 = data[84:88] == b'DX10'
    if not dx10:
        raise ValueError(f'{path}: not a DX10 DDS')
    dxgi = struct.unpack_from('<I', data, 128)[0]
    if dxgi not in (98, 99):  # BC7_UNORM / BC7_UNORM_SRGB
        raise ValueError(f'{path}: unsupported DXGI format {dxgi}')
    payload = data[148:]
    decoded = texture2ddecoder.decode_bc7(payload, width, height)
    img = Image.frombytes('RGBA', (width, height), decoded, 'raw', 'BGRA')
    if max(width, height) > max_size:
        scale = max_size / max(width, height)
        img = img.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.Resampling.LANCZOS)
    return img


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('textures_dir', type=Path)
    ap.add_argument('output_dir', type=Path)
    ap.add_argument('--max-size', type=int, default=1024)
    args = ap.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    for src in sorted(args.textures_dir.glob('*.dds')):
        dst = args.output_dir / f'{src.stem}.png'
        if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
            print(f'skip {src.name}')
            continue
        start = time.time()
        try:
            img = decode_dds_bc7(src, args.max_size)
            img.save(dst, format='PNG', compress_level=6)
            print(f'ok {src.name} -> {dst.name} {img.size[0]}x{img.size[1]} in {time.time()-start:.2f}s')
        except Exception as exc:
            print(f'FAIL {src.name}: {exc}')


if __name__ == '__main__':
    main()
