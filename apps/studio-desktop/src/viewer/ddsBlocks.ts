/** Compressed 2D DDS payload. Views refer to the original file buffer. */
export type BlockFormat = 'bc1' | 'bc2' | 'bc3' | 'bc4' | 'bc5' | 'bc7';
const dxgi: Partial<Record<number, BlockFormat>> = {
  71: 'bc1', 72: 'bc1', 74: 'bc2', 75: 'bc2', 77: 'bc3', 78: 'bc3',
  80: 'bc4', 83: 'bc5', 98: 'bc7', 99: 'bc7',
};
const fourCC: Partial<Record<string, BlockFormat>> = {
  DXT1: 'bc1', DXT3: 'bc2', DXT5: 'bc3', ATI1: 'bc4', BC4U: 'bc4',
  ATI2: 'bc5', BC5U: 'bc5',
};

export function readDdsHeader(buffer: ArrayBuffer) {
  if (buffer.byteLength < 128) {
    return null;
  }
  const view = new DataView(buffer);
  const u32 = (offset: number) => view.getUint32(offset, true);
  if (u32(0) !== 0x20534444 || u32(4) !== 124 || u32(76) !== 32 || !(u32(80) & 4)) {
    return null;
  }
  if (u32(112) & (0xfe00 | 0x200000)) {
    return null; // Cubemap or volume
  }
  let width = u32(16), height = u32(12);
  const levels = Math.max(1, u32(28));
  if (!width || !height || levels > 1 + Math.floor(Math.log2(Math.max(width, height)))) {
    return null;
  }
  const code = String.fromCharCode(...new Uint8Array(buffer, 84, 4));
  let offset = 128;
  let format = fourCC[code];
  if (code === 'DX10') {
    if (buffer.byteLength < 148 || u32(132) !== 3 || u32(136) & 4 || u32(140) !== 1) {
      return null;
    }
    format = dxgi[u32(128)];
    offset = 148;
  }
  if (!format) {
    return null;
  }
  return { format, width, height, levels, offset };
}

export function readDdsBlocks(buffer: ArrayBuffer) {
  const header = readDdsHeader(buffer);
  if (!header) {
    return null;
  }
  const { format, levels } = header;
  let { width, height, offset } = header;
  const blockBytes = format === 'bc1' || format === 'bc4' ? 8 : 16;
  const mipmaps = [];
  for (let level = 0; level < levels; level++) {
    const length = Math.ceil(width / 4) * Math.ceil(height / 4) * blockBytes;
    if (length > buffer.byteLength - offset) {
      return null;
    }
    mipmaps.push({ width, height, data: new Uint8Array(buffer, offset, length) });
    offset += length;
    width = Math.max(1, Math.floor(width / 2));
    height = Math.max(1, Math.floor(height / 2));
  }
  return { format, mipmaps };
}
