import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { bakeClipForSkeleton } from './animation';

export interface RestBone {
    name: string;
    parent: number;
    p: number[];
    q: number[];
    s: number[];
}

export interface BakeWorkerRequest {
    id: number;
    buffer: ArrayBuffer;
    rigKey: string;
    rig?: RestBone[];
    mounts: string[];
    faceNames: string[];
}

const gltfLoader = new GLTFLoader();
let cachedRigKey = '';
let cachedRoot: THREE.Bone | null = null;

function buildRig(restBones: RestBone[]): THREE.Bone {
    const bones: THREE.Bone[] = new Array(restBones.length);
    for (let i = 0; i < restBones.length; i++) {
        const rest = restBones[i];
        const b = new THREE.Bone();
        b.name = rest.name;
        b.position.fromArray(rest.p);
        b.quaternion.fromArray(rest.q);
        b.scale.fromArray(rest.s);
        if (rest.parent >= 0) bones[rest.parent].add(b);
        bones[i] = b;
    }
    return bones[0];
}

self.onmessage = async ({ data }: { data: BakeWorkerRequest }) => {
    const { id } = data;
    try {
        if (data.rig && data.rigKey !== cachedRigKey) {
            cachedRoot = buildRig(data.rig);
            cachedRigKey = data.rigKey;
        }
        if (!cachedRoot) {
            throw new Error('Bake worker missing skeleton rig');
        }
        const gltf = await gltfLoader.parseAsync(data.buffer, '');
        const authoredFace = gltf.animations[0].tracks.some(track => {
            if (!/^(face|eye|mouth|lip|brow|lineJoint)/i.test(track.name) || track.times.length < 2) return false;
            const width = track.getValueSize();
            return track.values.some((v, i) => i >= width && Math.abs(v - track.values[i % width]) > 0.00005);
        });
        const { clip, resolved, unresolved } = bakeClipForSkeleton(
            { clip: gltf.animations[0], nodes: gltf.scene },
            cachedRoot,
            60,
            data.mounts,
            authoredFace ? data.faceNames : [],
        );
        const tracks = clip.tracks.map(t => ({ name: t.name, times: t.times, values: t.values }));
        const transfer = new Set<Transferable>();
        for (const t of tracks) {
            if (t.times.buffer instanceof ArrayBuffer) transfer.add(t.times.buffer);
            if (t.values.buffer instanceof ArrayBuffer) transfer.add(t.values.buffer);
        }
        self.postMessage(
            { id, authoredFace, resolved, aux: unresolved.length, name: clip.name, duration: clip.duration, tracks },
            { transfer: Array.from(transfer) },
        );
    } catch (e) {
        self.postMessage({ id, error: String(e) });
    }
};
