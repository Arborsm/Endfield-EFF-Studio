/**
 * Animation playback for the viewer: Warfarin GLB clips retargeted onto the
 * reconstructed EFF skeleton by BAKING world-space poses.
 *
 * Why baking instead of track conversion (verified numerically, 2026-03):
 * - The EFF rest hierarchy and the glb rest hierarchy distribute transforms
 *   differently across Bip001/Bip001_Pelvis (inverse binds absorb the
 *   container nodes because they carry no skinned vertices), and biped bone
 *   local axes differ between the two rigs. Local TRS therefore cannot be
 *   transplanted track-by-track — the visible result is a bowing/mangled
 *   pose no matter which component permutation is tried.
 * - The consistent relation is at WORLD level: world_eff(b,t) = X·world_glb(b,t)
 *   with X = rotY(-90°) mapping (x,y,z)->(z,y,-x), verified consistent across
 *   Pelvis/Spine/Head/Neck to <0.03 matrix elements on rest poses.
 *
 * Bake algorithm: sample the clip on the glb node hierarchy it ships with,
 * evaluate world matrices, map them through X into viewer space, then solve
 * viewer-space bone-local TRS against the EFF hierarchy parents. The result
 * is a plain AnimationClip in viewer space, so playback needs no custom
 * per-frame machinery.
 */
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';

const gltfLoader = new GLTFLoader();

export interface ClipInfo {
    file: string;
    name: string;
    source: string;
    duration: number;
    loop: boolean;
    rootId: string | null;
}

export interface LoadedClip {
    clip: THREE.AnimationClip;
    nodes: THREE.Object3D;
}

export async function loadClip(url: string): Promise<LoadedClip> {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`clip fetch failed: ${response.status}`);
    const buffer = await response.arrayBuffer();
    return new Promise((resolve, reject) => {
        gltfLoader.parse(buffer, '', (gltf) => {
            if (!gltf.animations.length) {
                reject(new Error('clip GLB contains no animations'));
                return;
            }
            resolve({ clip: gltf.animations[0], nodes: gltf.scene });
        }, reject);
    });
}

/** X = rotY(-90°): (x,y,z) -> (z,y,-x). */
const X_FRAME = new THREE.Matrix4().set(
    0, 0, 1, 0,
    0, 1, 0, 0,
    -1, 0, 0, 0,
    0, 0, 0, 1,
);

export function bakeClipForSkeleton(
    loaded: LoadedClip,
    effRoot: THREE.Bone,
    fps = 30,
): { clip: THREE.AnimationClip; resolved: number; unresolved: string[] } {
    const { clip, nodes } = loaded;

    const effByName = new Map<string, THREE.Bone>();
    effRoot.traverse((obj) => {
        if ((obj as THREE.Bone).isBone) effByName.set(obj.name, obj as THREE.Bone);
    });

    const drivenNames = new Set<string>();
    for (const track of clip.tracks) {
        drivenNames.add(track.name.slice(0, track.name.lastIndexOf('.')));
    }
    const unresolved: string[] = [];
    const targetBones: THREE.Bone[] = [];
    for (const name of drivenNames) {
        const bone = effByName.get(name);
        if (bone) targetBones.push(bone);
        else unresolved.push(name);
    }

    const mixer = new THREE.AnimationMixer(nodes);
    const action = mixer.clipAction(clip);
    action.play();

    const frameCount = Math.max(2, Math.round(clip.duration * fps) + 1);
    const times: number[] = [];
    const posData = new Map<string, number[]>();
    const quatData = new Map<string, number[]>();
    for (const bone of targetBones) {
        posData.set(bone.name, []);
        quatData.set(bone.name, []);
    }

    const effWorld = new THREE.Matrix4();
    const local = new THREE.Matrix4();
    const pos = new THREE.Vector3();
    const quat = new THREE.Quaternion();
    const scale = new THREE.Vector3();

    // EFF rest world matrices: undriven bones contribute these, driven bones
    // are overridden per frame. Snapshot before any sampling.
    effRoot.updateMatrixWorld(true);
    const effRestWorld = new Map<THREE.Bone, THREE.Matrix4>();
    const restLocal = new Map<THREE.Bone, { p: THREE.Vector3; q: THREE.Quaternion }>();
    effRoot.traverse((obj) => {
        if ((obj as THREE.Bone).isBone) {
            const bone = obj as THREE.Bone;
            effRestWorld.set(bone, bone.matrixWorld.clone());
            restLocal.set(bone, { p: bone.position.clone(), q: bone.quaternion.clone() });
        }
    });

    for (let f = 0; f < frameCount; f++) {
        const t = Math.min(clip.duration, f / fps);
        times.push(t);
        mixer.setTime(t);
        nodes.updateMatrixWorld(true);

        // Pass 1: target eff world matrices for driven bones.
        const effWorlds = new Map<THREE.Bone, THREE.Matrix4>();
        for (const bone of targetBones) {
            const glbNode = nodes.getObjectByName(bone.name);
            if (!glbNode) continue;
            effWorld.copy(X_FRAME).multiply(glbNode.matrixWorld);
            effWorlds.set(bone, effWorld.clone());
        }

        // Pass 2: solve viewer-space local TRS. The parent world is the driven
        // world of the nearest DRIVEN ancestor composed through any undriven
        // ancestors' rest transforms; in practice undriven ancestors sit at
        // chain ends, so falling back to the ancestor's rest world is correct
        // for the common chain shapes.
        for (const bone of targetBones) {
            const we = effWorlds.get(bone);
            if (!we) continue;
            let ancestor = bone.parent as THREE.Bone | null;
            let parentWorld: THREE.Matrix4 | null = null;
            while (ancestor && (ancestor as THREE.Bone).isBone) {
                const driven = effWorlds.get(ancestor);
                if (driven) {
                    parentWorld = driven;
                    break;
                }
                if (effRestWorld.has(ancestor)) {
                    parentWorld = effRestWorld.get(ancestor)!;
                    break;
                }
                ancestor = ancestor.parent as THREE.Bone | null;
            }
            if (parentWorld) {
                local.copy(parentWorld).invert().multiply(we);
            } else {
                local.copy(we);
            }
            local.decompose(pos, quat, scale);
            posData.get(bone.name)!.push(pos.x, pos.y, pos.z);
            quatData.get(bone.name)!.push(quat.x, quat.y, quat.z, quat.w);
        }
    }

    // Restore viewer skeleton rest local state (sampling is read-only on the
    // EFF side, but keep the invariant explicit).
    for (const bone of targetBones) {
        const rest = restLocal.get(bone);
        if (rest) {
            bone.position.copy(rest.p);
            bone.quaternion.copy(rest.q);
        }
    }
    effRoot.updateMatrixWorld(true);

    const tracks: THREE.KeyframeTrack[] = [];
    let resolved = 0;
    for (const bone of targetBones) {
        const positions = posData.get(bone.name)!;
        const quats = quatData.get(bone.name)!;
        if (!positions.length) continue;
        resolved++;
        tracks.push(new THREE.VectorKeyframeTrack(`${bone.name}.position`, times.slice(0, positions.length / 3), positions));
        tracks.push(new THREE.QuaternionKeyframeTrack(`${bone.name}.quaternion`, times.slice(0, quats.length / 4), quats));
    }

    mixer.stopAllAction();
    return {
        clip: new THREE.AnimationClip(clip.name, clip.duration, tracks),
        resolved,
        unresolved,
    };
}

/** Per-scene animation driver. */
export class ViewerAnimator {
    private mixer: THREE.AnimationMixer | null = null;
    private action: THREE.AnimationAction | null = null;
    private clock = new THREE.Clock();

    attach(root: THREE.Object3D): void {
        this.stop();
        this.mixer = new THREE.AnimationMixer(root);
    }

    play(clip: THREE.AnimationClip, loop: boolean): void {
        if (!this.mixer) return;
        this.mixer.stopAllAction();
        const action = this.mixer.clipAction(clip);
        action.setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
        action.clampWhenFinished = !loop;
        action.play();
        this.action = action;
        this.clock.start();
    }

    stop(): void {
        this.mixer?.stopAllAction();
        this.action = null;
    }

    update(): boolean {
        if (!this.action || !this.mixer) return false;
        this.mixer.update(this.clock.getDelta());
        return true;
    }

    get playing(): boolean {
        return this.action != null;
    }
}
