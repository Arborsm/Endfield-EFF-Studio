/**
 * Animation playback for the viewer: Warfarin GLB clips retargeted onto the
 * reconstructed EFF skeleton by BAKING world-space poses, with full scrub,
 * pause/resume, loop, and playback speed controls.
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
    bytes?: number;
    face?: { anim?: string; emotion?: string; in?: number[]; out?: number[] };
    downloaded?: boolean;
}

export interface LoadedClip {
    clip: THREE.AnimationClip;
    nodes: THREE.Object3D;
}

export interface PlaybackState {
    active: boolean;
    playing: boolean;
    paused: boolean;
    currentTime: number;
    duration: number;
    timeScale: number;
    loop: boolean;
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

/** Fill channels omitted by a same-rig companion clip with the source rig's
 * rest TRS. Warfarin clips often animate rotation but omit translation for
 * leaf/detail chains (notably ears); three.js would otherwise keep those
 * channels at the viewer-space EFF rest pose. EFFSKEL rest data has already
 * been mirror-X converted into viewer space, so the fallback must be mirrored
 * back into the source GLB/Unity rig space before direct same-rig playback.
 *
 * The companion branch is inferred from the shallowest driven bones, avoiding
 * character bones when both packages share one root.
 */
export function fillMissingSameRigRestTracks(
    clip: THREE.AnimationClip,
    skeletonRoot: THREE.Object3D,
): THREE.AnimationClip {
    const boneByName = new Map<string, THREE.Object3D>();
    skeletonRoot.traverse((node) => {
        if ((node as THREE.Bone).isBone && !boneByName.has(node.name)) boneByName.set(node.name, node);
    });

    const drivenNames = new Set(
        clip.tracks
            .map((track) => track.name.split('.')[0])
            .filter((name) => name && name !== 'Root' && boneByName.has(name)),
    );
    if (!drivenNames.size) return clip;

    const hasDrivenAncestor = (bone: THREE.Object3D): boolean => {
        let parent = bone.parent;
        while (parent) {
            if (drivenNames.has(parent.name)) return true;
            if (parent === skeletonRoot) break;
            parent = parent.parent;
        }
        return false;
    };
    const branchRoots = [...drivenNames]
        .map((name) => boneByName.get(name)!)
        .filter((bone) => !hasDrivenAncestor(bone));
    if (!branchRoots.length) return clip;

    const branchBones = new Set<string>();
    for (const branchRoot of branchRoots) {
        branchRoot.traverse((node) => {
            if ((node as THREE.Bone).isBone && node.name !== 'Root') branchBones.add(node.name);
        });
    }

    const existing = new Set(clip.tracks.map((track) => track.name));
    const tracks = [...clip.tracks];
    const times = clip.duration > 0 ? [0, clip.duration] : [0];
    const repeat = (values: number[]) => clip.duration > 0 ? [...values, ...values] : values;
    const pushStatic = (boneName: string, suffix: 'position' | 'quaternion' | 'scale', values: number[]) => {
        const trackName = `${boneName}.${suffix}`;
        if (existing.has(trackName)) return;
        if (suffix === 'quaternion') {
            tracks.push(new THREE.QuaternionKeyframeTrack(trackName, times, repeat(values)));
        } else {
            tracks.push(new THREE.VectorKeyframeTrack(trackName, times, repeat(values)));
        }
    };

    for (const boneName of branchBones) {
        const bone = boneByName.get(boneName);
        const rest = bone?.userData?.effRest as
            | { p: THREE.Vector3; q: THREE.Quaternion; s: THREE.Vector3 }
            | undefined;
        if (!rest) continue;
        // Mirror-X is self-inverse: viewer (-x,qx,-qy,-qz) -> source (x,qx,qy,qz).
        pushStatic(boneName, 'position', [-rest.p.x, rest.p.y, rest.p.z]);
        pushStatic(boneName, 'quaternion', [rest.q.x, -rest.q.y, -rest.q.z, rest.q.w]);
        pushStatic(boneName, 'scale', [rest.s.x, rest.s.y, rest.s.z]);
    }
    return new THREE.AnimationClip(`${clip.name}:same-rig-rest`, clip.duration, tracks);
}

export function bakeClipForSkeleton(
    loaded: LoadedClip,
    effRoot: THREE.Bone,
    fps = 30,
    mounts: string[] = [],
    faceNames: string[] = [],
): { clip: THREE.AnimationClip; resolved: number; unresolved: string[] } {
    const { clip, nodes } = loaded;

    const effByName = new Map<string, THREE.Bone>();
    effRoot.traverse((obj) => {
        if ((obj as THREE.Bone).isBone) effByName.set(obj.name, obj as THREE.Bone);
    });

    const drivenNames = new Set<string>();
    const scaleDrivenNames = new Set<string>();
    for (const track of clip.tracks) {
        const nodeName = track.name.slice(0, track.name.lastIndexOf('.'));
        drivenNames.add(nodeName);
        if (track.name.endsWith('.scale')) scaleDrivenNames.add(nodeName);
    }
    const unresolved: string[] = [];
    const targetBones: THREE.Bone[] = [];
    for (const name of drivenNames) {
        const bone = effByName.get(name);
        if (bone) targetBones.push(bone);
        else unresolved.push(name);
    }

    const effWorld = new THREE.Matrix4();
    const local = new THREE.Matrix4();
    const pos = new THREE.Vector3();
    const quat = new THREE.Quaternion();
    const scale = new THREE.Vector3();

    const preBakeLocal = new Map<THREE.Bone, { p: THREE.Vector3; q: THREE.Quaternion; s: THREE.Vector3 }>();
    effRoot.traverse((obj) => {
        if ((obj as THREE.Bone).isBone) {
            const bone = obj as THREE.Bone;
            preBakeLocal.set(bone, { p: bone.position.clone(), q: bone.quaternion.clone(), s: bone.scale.clone() });
            const rest = bone.userData.effRest as { p: THREE.Vector3; q: THREE.Quaternion; s: THREE.Vector3 } | undefined;
            if (rest) {
                bone.position.copy(rest.p);
                bone.quaternion.copy(rest.q);
                bone.scale.copy(rest.s);
            }
        }
    });

    effRoot.updateMatrixWorld(true);
    nodes.updateMatrixWorld(true);
    const effRestWorld = new Map<THREE.Bone, THREE.Matrix4>();
    const restLocal = new Map<THREE.Bone, { p: THREE.Vector3; q: THREE.Quaternion; s: THREE.Vector3 }>();
    const allBones: THREE.Bone[] = [];
    effRoot.traverse((obj) => {
        if ((obj as THREE.Bone).isBone) {
            const bone = obj as THREE.Bone;
            allBones.push(bone);
            effRestWorld.set(bone, bone.matrixWorld.clone());
            restLocal.set(bone, { p: bone.position.clone(), q: bone.quaternion.clone(), s: bone.scale.clone() });
        }
    });
    const restLocalMatrix = new Map<THREE.Bone, THREE.Matrix4>();
    for (const bone of allBones) {
        const parent = bone.parent as THREE.Bone | null;
        const parentRest = parent && (parent as THREE.Bone).isBone ? effRestWorld.get(parent) : undefined;
        const boneRest = effRestWorld.get(bone);
        if (boneRest) {
            restLocalMatrix.set(
                bone,
                (parentRest ? parentRest.clone().invert() : new THREE.Matrix4()).multiply(boneRest),
            );
        }
    }

    // Align GLB rest world basis to EFF rest world basis per bone:
    //   effWorld(t) = glbWorld(t) * (glbRestWorld^-1 * effRestWorld)
    // Guarantees zero twist at rest pose and preserves +Z forward orientation.
    const sourceNodes = new Map<string, THREE.Object3D>();
    nodes.traverse(node => { if (!sourceNodes.has(node.name)) sourceNodes.set(node.name,node); });
    // Facial controls use the same authored local frame as face.json. Mesh
    // inverse binds collapse some undrawn eye containers into their children.
    // Apply the same parent compensation as FaceExpressionRig to GLB locals.
    const facial = new Map<THREE.Bone,{node:THREE.Object3D; base:THREE.Matrix4; inverse:THREE.Matrix4; collapsed:boolean}>();
    const faceLocal = (node:THREE.Object3D, result:THREE.Matrix4) => {
        const p=node.position, q=node.quaternion, s=node.scale;
        return result.compose(pos.set(p.x,p.z,-p.y),quat.set(q.x,q.z,-q.y,q.w),scale.set(s.x,s.z,s.y));
    };
    for (const name of faceNames) {
        const node=sourceNodes.get(name), bone=effByName.get(name);
        if (!node || !bone) continue;
        const base=faceLocal(node,new THREE.Matrix4());
        const collapsed=bone.position.lengthSq()<1e-8 && Math.abs(Math.abs(bone.quaternion.w)-1)<1e-5 && node.position.lengthSq()>1e-8;
        facial.set(bone,{node,base,inverse:base.clone().invert(),collapsed});
        if (!targetBones.includes(bone)) targetBones.push(bone);
    }
    const boneAdapters = new Map<THREE.Bone, THREE.Matrix4>();
    for (const bone of targetBones) {
        const glbNode = sourceNodes.get(bone.name);
        const effRest = effRestWorld.get(bone);
        if (glbNode && effRest) {
            // Preserve the EFF bone basis while placing its pivot at the
            // animated GLB joint. Side-facing rest meshes can otherwise carry
            // their bind-pose displacement through every animation frame.
            const adapter = glbNode.matrixWorld.clone().invert().multiply(effRest);
            adapter.setPosition(0,0,0);
            boneAdapters.set(bone, adapter);
        }
    }

    const mixer = new THREE.AnimationMixer(nodes);
    const action = mixer.clipAction(clip);
    action.setLoop(THREE.LoopOnce,1);
    action.clampWhenFinished = true;
    action.play();

    const frameCount = Math.max(2, Math.ceil(clip.duration * fps) + 1);
    const times: number[] = [];
    const posData = new Map<string, number[]>();
    const quatData = new Map<string, number[]>();
    const scaleData = new Map<string, number[]>();
    for (const bone of targetBones) {
        posData.set(bone.name, []);
        quatData.set(bone.name, []);
        scaleData.set(bone.name, []);
    }

    // EFF palettes omit unweighted attachment nodes. Bake their authored world
    // pose relative to the retargeted character root, without inventing rest bones.
    const sockets = mounts.flatMap(name => {
        const node = sourceNodes.get(name);
        return node ? [{node, name: 'wf_mount_' + name, p: [] as number[], q: [] as number[], s: [] as number[]}] : [];
    });
    for (let f = 0; f < frameCount; f++) {
        const t = Math.min(clip.duration, f / fps);
        times.push(t);
        mixer.setTime(t);
        nodes.updateMatrixWorld(true);

        const effWorlds = new Map<THREE.Bone, THREE.Matrix4>();
        for (const bone of targetBones) {
            const glbNode = sourceNodes.get(bone.name);
            const adapter = boneAdapters.get(bone);
            if (!glbNode || !adapter) continue;
            effWorld.copy(glbNode.matrixWorld).multiply(adapter);
            effWorlds.set(bone, effWorld.clone());
        }

        const frameWorlds = new Map<THREE.Bone, THREE.Matrix4>();
        const drivenLocals = new Map<THREE.Bone, THREE.Matrix4>();
        for (const bone of allBones) {
            const parent = bone.parent as THREE.Bone | null;
            const parentWorld = parent && (parent as THREE.Bone).isBone
                ? frameWorlds.get(parent) ?? new THREE.Matrix4()
                : new THREE.Matrix4();
            const drivenWorld = effWorlds.get(bone);
            if (drivenWorld) {
                const drivenLocal = parentWorld.clone().invert().multiply(drivenWorld);
                drivenLocals.set(bone, drivenLocal);
                frameWorlds.set(bone, drivenWorld.clone());
            } else {
                const rest = restLocalMatrix.get(bone) ?? new THREE.Matrix4();
                frameWorlds.set(bone, parentWorld.clone().multiply(rest));
            }
        }

        for (const socket of sockets) {
            local.copy(frameWorlds.get(effRoot)!).invert().multiply(socket.node.matrixWorld).decompose(pos, quat, scale);
            socket.p.push(pos.x, pos.y, pos.z);
            socket.q.push(quat.x, quat.y, quat.z, quat.w);
            socket.s.push(scale.x, scale.y, scale.z);
        }
        for (const bone of targetBones) {
            const drivenLocal = drivenLocals.get(bone);
            if (!drivenLocal) continue;
            const face = facial.get(bone);
            if (face) {
                faceLocal(face.node,local);
                if(face.collapsed)local.multiply(face.inverse);
                else {
                    const parent=facial.get(bone.parent as THREE.Bone);
                    if(parent?.collapsed)local.premultiply(parent.base);
                }
            } else local.copy(drivenLocal);
            local.decompose(pos, quat, scale);
            posData.get(bone.name)!.push(pos.x, pos.y, pos.z);
            quatData.get(bone.name)!.push(quat.x, quat.y, quat.z, quat.w);
            scaleData.get(bone.name)!.push(scale.x, scale.y, scale.z);
        }
    }

    for (const bone of allBones) {
        const before = preBakeLocal.get(bone);
        if (before) {
            bone.position.copy(before.p);
            bone.quaternion.copy(before.q);
            bone.scale.copy(before.s);
        }
    }
    effRoot.updateMatrixWorld(true);

    const tracks: THREE.KeyframeTrack[] = [];
    for (const socket of sockets) {
        tracks.push(new THREE.VectorKeyframeTrack(socket.name + '.position', times, socket.p));
        tracks.push(new THREE.QuaternionKeyframeTrack(socket.name + '.quaternion', times, socket.q));
        tracks.push(new THREE.VectorKeyframeTrack(socket.name + '.scale', times, socket.s));
    }
    let resolved = 0;
    for (const bone of targetBones) {
        const positions = posData.get(bone.name)!;
        const quats = quatData.get(bone.name)!;
        if (!positions.length) continue;
        resolved++;
        const scales = scaleData.get(bone.name)!;
        tracks.push(new THREE.VectorKeyframeTrack(`${bone.name}.position`, times.slice(0, positions.length / 3), positions));
        tracks.push(new THREE.QuaternionKeyframeTrack(`${bone.name}.quaternion`, times.slice(0, quats.length / 4), quats));
        if (scaleDrivenNames.has(bone.name) || facial.has(bone)) {
            tracks.push(new THREE.VectorKeyframeTrack(`${bone.name}.scale`, times.slice(0, scales.length / 3), scales));
        }
    }

    mixer.stopAllAction();
    return {
        clip: new THREE.AnimationClip(clip.name, clip.duration, tracks),
        resolved,
        unresolved,
    };
}

/** Per-scene animation driver with scrub, speed, pause, and loop control. */
export class ViewerAnimator {
    private mixer: THREE.AnimationMixer | null = null;
    private action: THREE.AnimationAction | null = null;
    private clip: THREE.AnimationClip | null = null;
    private clock = new THREE.Clock();
    private _paused = false;
    private _loop = true;
    private _timeScale = 1;

    attach(root: THREE.Object3D): void {
        this.stop();
        this.mixer = new THREE.AnimationMixer(root);
    }

    play(clip: THREE.AnimationClip, loop: boolean): void {
        if (!this.mixer) return;
        this.mixer.stopAllAction();
        this.clip = clip;
        this._loop = loop;
        this._paused = false;
        const action = this.mixer.clipAction(clip);
        action.setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
        action.clampWhenFinished = !loop;
        action.setEffectiveTimeScale(this._timeScale);
        action.paused = false;
        action.play();
        this.action = action;
        this.clock.start();
    }

    pause(): void {
        if (!this.action) return;
        this.action.paused = true;
        this._paused = true;
    }

    resume(): void {
        if (!this.action) return;
        this.action.paused = false;
        this._paused = false;
        this.clock.getDelta();
    }

    togglePause(): boolean {
        if (!this.action) return false;
        if (this._paused) this.resume();
        else this.pause();
        return !this._paused;
    }

    seek(seconds: number): void {
        if (!this.action || !this.mixer || !this.clip) return;
        const clamped = Math.max(0, Math.min(this.clip.duration, seconds));
        this.action.time = clamped;
        this.mixer.update(0);
    }

    setTimeScale(scale: number): void {
        this._timeScale = scale;
        if (this.action) this.action.setEffectiveTimeScale(scale);
    }

    setLoop(loop: boolean): void {
        this._loop = loop;
        if (this.action) {
            this.action.setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
            this.action.clampWhenFinished = !loop;
        }
    }

    stop(): void {
        this.mixer?.stopAllAction();
        this.action = null;
        this.clip = null;
        this._paused = false;
    }

    update(): boolean {
        if (!this.action || !this.mixer) return false;
        const dt = this.clock.getDelta();
        if (!this._paused) {
            this.mixer.update(dt);
        }
        return true;
    }

    getPlaybackState(): PlaybackState {
        return {
            active: this.action != null,
            playing: this.action != null && !this._paused,
            paused: this._paused,
            currentTime: this.action?.time ?? 0,
            duration: this.clip?.duration ?? 0,
            timeScale: this._timeScale,
            loop: this._loop,
        };
    }
}
