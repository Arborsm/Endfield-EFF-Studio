import { describe, expect, it } from 'vitest';
import { readDdsBlocks, readDdsHeader } from './ddsBlocks';

function fixture() {
    // An 8x8 BC7 texture followed by a 4x4 mip.
    const buffer = new ArrayBuffer(148 + 64 + 16);
    const view = new DataView(buffer);
    for (const [offset, value] of [[0, 0x20534444], [4, 124], [12, 8], [16, 8],
        [28, 2], [76, 32], [80, 4], [84, 0x30315844], [128, 99], [132, 3], [140, 1]]) {
        view.setUint32(offset, value, true);
    }
    return buffer;
}

describe('DDS compressed block selection', () => {
    it('reads the range header without requiring a payload and returns zero-copy mips', () => {
        const buffer = fixture();
        expect(readDdsHeader(buffer.slice(0, 148))?.format).toBe('bc7');
        const mips = readDdsBlocks(buffer)?.mipmaps;
        expect(mips?.map(m => [m.width, m.height, m.data.byteOffset, m.data.byteLength]))
            .toEqual([[8, 8, 148, 64], [4, 4, 212, 16]]);
        expect(mips?.[1].data.buffer).toBe(buffer);
    });

    it('rejects truncated mip chains and DX10 headers', () => {
        expect(readDdsBlocks(fixture().slice(0, -1))).toBeNull();
        expect(readDdsHeader(fixture().slice(0, 147))).toBeNull();
    });

    it.each([[128, 97], [140, 2], [132, 4], [136, 4], [112, 0x200000], [12, 0], [28, 5]])(
        'rejects unsupported header field at %i with value %i', (offset, value) => {
            const buffer = fixture();
            new DataView(buffer).setUint32(offset, value, true);
            expect(readDdsBlocks(buffer)).toBeNull();
        });
});
