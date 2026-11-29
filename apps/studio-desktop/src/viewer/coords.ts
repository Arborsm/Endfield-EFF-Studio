/**
 * Coordinate conversion — THE ONLY place mesh-space conversion happens.
 *
 * EFF mesh data is `unity-y-up-left-handed` in name, but the upstream Blender
 * importer's measured behavior is: vertex/normal/tangent get `(-x, y, z)`
 * with winding reversal because the serialized Mesh buffer actually lives in
 * a Z-up model space. The direct-to-three candidate therefore is
 * `(-x, z, -y)` + winding reversal (three.js is Y-up right-handed).
 *
 * This remains a hypothesis to be verified against the official mesh +
 * Warfarin GLB + in-game screenshots triple (plan §7.3). Until then it is
 * applied uniformly here and NOWHERE else.
 */

/** Convert one xyz triple in-place at `offset` in `array`. */
export type MeshConversionMode = 'legacy-z-up' | 'mirror-x';

export function convertTriple(array: Float32Array, offset: number, mode: MeshConversionMode = 'legacy-z-up'): void {
    const x = array[offset];
    const y = array[offset + 1];
    const z = array[offset + 2];
    array[offset] = -x;
    if (mode === 'mirror-x') {
        array[offset + 1] = y;
        array[offset + 2] = z;
    } else {
        array[offset + 1] = z;
        array[offset + 2] = -y;
    }
}

/** Convert an interleaved vec3/vec4 attribute in place. */
export function convertVec3Attribute(array: Float32Array, stride: number, mode: MeshConversionMode = 'legacy-z-up'): void {
    for (let i = 0; i + 2 < array.length; i += stride) {
        convertTriple(array, i, mode);
    }
}

/**
 * Reverse triangle winding in place. Indices may use a base vertex offset;
 * winding reversal is order-only, so values are untouched.
 */
export function reverseWinding(indices: Uint32Array, start: number, count: number): void {
    const end = start + count;
    for (let i = start; i + 2 < end; i += 3) {
        const second = indices[i + 1];
        indices[i + 1] = indices[i + 2];
        indices[i + 2] = second;
    }
}
