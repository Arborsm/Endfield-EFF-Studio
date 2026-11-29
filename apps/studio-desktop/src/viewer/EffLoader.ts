/**
 * EffLoader: Range-reads author EFFMESH snapshots through studiofs and
 * builds three.js geometry. One loader instance per package.
 */
import * as THREE from 'three';
import { studioFileUrl } from '../files/studioFileUrl';
import { decodeEffMesh, type EffMesh } from './effmesh';
import { convertVec3Attribute, reverseWinding } from './coords';

export interface MeshRef {
    rootId: string;
    relativePath: string;
    authorOffset: number;
    authorLength: number;
    authorHash: string;
}

async function rangeRead(url: string, offset: number, length: number): Promise<ArrayBuffer> {
    const response = await fetch(url, {
        headers: { Range: `bytes=${offset}-${offset + length - 1}` },
    });
    if (response.status !== 206 && !response.ok) {
        throw new Error(`range read failed: ${response.status}`);
    }
    const buffer = await response.arrayBuffer();
    if (buffer.byteLength < length) {
        throw new Error(`short range read: ${buffer.byteLength} < ${length}`);
    }
    return buffer.slice(0, length);
}

export async function loadEffMesh(ref: MeshRef): Promise<EffMesh> {
    const url = studioFileUrl(ref.rootId, ref.relativePath);
    const buffer = await rangeRead(url, ref.authorOffset, ref.authorLength);
    return decodeEffMesh(buffer);
}

/**
 * Build a three.js BufferGeometry from a decoded mesh. Coordinate conversion
 * and winding reversal happen exactly once, here.
 */
export function buildGeometry(mesh: EffMesh): THREE.BufferGeometry {
    const geometry = new THREE.BufferGeometry();

    const positions = mesh.vertices.slice();
    convertVec3Attribute(positions, 3);
    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));

    if (mesh.normals.length >= positions.length) {
        const normals = mesh.normals.slice();
        convertVec3Attribute(normals, 3);
        geometry.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
    }
    if (mesh.tangents.length >= mesh.vertexCount * 4) {
        const tangents = mesh.tangents.slice();
        // tangent xyz converts like normals; w (handedness) flips with the mirror
        for (let i = 0; i + 3 < tangents.length; i += 4) {
            const x = tangents[i];
            const y = tangents[i + 1];
            const z = tangents[i + 2];
            tangents[i] = -x;
            tangents[i + 1] = z;
            tangents[i + 2] = -y;
            tangents[i + 3] = -tangents[i + 3];
        }
        geometry.setAttribute('tangent', new THREE.BufferAttribute(tangents, 4));
    }
    if (mesh.colors.length >= positions.length && mesh.colors.some((v) => v !== 0)) {
        geometry.setAttribute('color', new THREE.BufferAttribute(mesh.colors.slice(), 3));
    }
    const uv = mesh.uvs[0];
    if (uv && uv.length >= mesh.vertexCount * 2) {
        geometry.setAttribute('uv', new THREE.BufferAttribute(uv.slice(), 2));
    }

    const indices = mesh.indices.slice();
    // Winding reversal applies to the whole index buffer once — submesh
    // ranges partition the same buffer, so per-range reversal would flip
    // shared boundaries twice if ranges were overlapping (they are not, but
    // whole-buffer reversal is simpler and identical in outcome).
    reverseWinding(indices, 0, indices.length);
    geometry.setIndex(new THREE.BufferAttribute(indices, 1));

    // Submesh groups: position in the array IS the material slot.
    mesh.submeshes.forEach((submesh, slot) => {
        geometry.addGroup(submesh.start, submesh.count, slot);
    });

    geometry.computeBoundingSphere();
    geometry.computeBoundingBox();
    return geometry;
}

/** Skinning attributes are needed in V2; expose them separately so the V1
 * static path pays no conversion cost. */
export function buildSkinAttributes(mesh: EffMesh): {
    skinIndex: THREE.BufferAttribute;
    skinWeight: THREE.BufferAttribute;
} | null {
    if (!mesh.skinBones.length || !mesh.skinWeights.length) return null;
    return {
        skinIndex: new THREE.BufferAttribute(mesh.skinBones.slice(), 4),
        skinWeight: new THREE.BufferAttribute(mesh.skinWeights.slice(), 4),
    };
}
