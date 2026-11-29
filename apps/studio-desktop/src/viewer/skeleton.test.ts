import { describe, expect, it } from 'vitest';
import { parseEffSkeleton, rebuildSkeleton } from './skeleton';

function pushBytes(out: number[], values: number[] | Uint8Array): void {
    for (const value of values) out.push(value);
}

function pushVarint(out: number[], value: number): void {
    let remaining = value >>> 0;
    do {
        let byte = remaining & 0x7f;
        remaining >>>= 7;
        if (remaining) byte |= 0x80;
        out.push(byte);
    } while (remaining);
}

function pushString(out: number[], value: string): void {
    const encoded = new TextEncoder().encode(value);
    pushVarint(out, encoded.length);
    pushBytes(out, encoded);
}

function pushI32(out: number[], value: number): void {
    const data = new DataView(new ArrayBuffer(4));
    data.setInt32(0, value, true);
    pushBytes(out, new Uint8Array(data.buffer));
}

function pushF32(out: number[], value: number): void {
    const data = new DataView(new ArrayBuffer(4));
    data.setFloat32(0, value, true);
    pushBytes(out, new Uint8Array(data.buffer));
}

function pushNode(
    out: number[],
    path: string,
    parentIndex: number,
    position: [number, number, number],
    quaternion: [number, number, number, number],
    scale: [number, number, number],
): void {
    pushString(out, path);
    pushI32(out, parentIndex);
    for (const value of [...position, ...quaternion, ...scale]) pushF32(out, value);
}

function fixture(): ArrayBuffer {
    const out: number[] = [];
    pushBytes(out, Array.from(new TextEncoder().encode('EFFSKEL\0')));
    pushI32(out, 2);
    pushString(out, 'unity-y-up-left-handed');
    pushI32(out, 3);
    pushNode(out, '', 0, [0, 0, 0], [0, 0, 0, 1], [1, 1, 1]);
    pushNode(out, 'Root', 0, [1, 2, 3], [0, 0, 0, 1], [4, 5, 6]);
    pushNode(out, 'Root/Bip001/scale_jnt', 1, [0.1, 0.2, 0.3], [0, 0, 0, 1], [1, 1, 1]);
    // Palette/provenance trailer; the viewer parser only needs the node table.
    pushI32(out, 0);
    pushI32(out, -1);
    pushI32(out, 3);
    pushBytes(out, [1, 1, 1]);
    return new Uint8Array(out).buffer;
}

describe('parseEffSkeleton', () => {
    it('uses the authoritative EFFSKEL header/count and converts Unity rest TRS to viewer space', () => {
        const nodes = parseEffSkeleton(fixture());
        expect(nodes.map((node) => node.path)).toEqual(['Root', 'Root/Bip001/scale_jnt']);
        expect(nodes[0].parentIndex).toBe(0);
        expect(nodes[0].position.x).toBeCloseTo(-1, 6);
        expect(nodes[0].position.y).toBeCloseTo(2, 6);
        expect(nodes[0].position.z).toBeCloseTo(3, 6);
        expect(nodes[0].scale.x).toBeCloseTo(4, 6);
        expect(nodes[0].scale.y).toBeCloseTo(5, 6);
        expect(nodes[0].scale.z).toBeCloseTo(6, 6);
    });

    it('rejects malformed headers instead of scanning for incidental Root bytes', () => {
        const garbage = new Uint8Array(256);
        garbage[100] = 4;
        garbage.set(Array.from(new TextEncoder().encode('Root')), 101);
        expect(parseEffSkeleton(garbage.buffer)).toEqual([]);
    });
});

describe('rebuildSkeleton rest hierarchy', () => {
    it('creates unweighted animated nodes such as scale_jnt from rest nodes', () => {
        const nodes = parseEffSkeleton(fixture());
        const shared = rebuildSkeleton([], nodes);
        const scaleJoint = shared.bones.find((bone) => bone.name === 'scale_jnt');
        expect(scaleJoint).toBeDefined();
        expect(scaleJoint!.position.x).toBeCloseTo(-0.1, 6);
        expect(scaleJoint!.position.y).toBeCloseTo(0.2, 6);
        expect(scaleJoint!.position.z).toBeCloseTo(0.3, 6);
        expect(shared.indexByPath.get('Root/Bip001/scale_jnt')).toBeDefined();
    });
});
