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

    const effWorld = new THREE.Matrix4();
    const local = new THREE.Matrix4();
    const pos = new THREE.Vector3();
    const quat = new THREE.Quaternion();
    const scale = new THREE.Vector3();

    effRoot.updateMatrixWorld(true);
    nodes.updateMatrixWorld(true);
    const effRestWorld = new Map<THREE.Bone, THREE.Matrix4>();
    const restLocal = new Map<THREE.Bone, { p: THREE.Vector3; q: THREE.Quaternion }>();
    effRoot.traverse((obj) => {
        if ((obj as THREE.Bone).isBone) {
            const bone = obj as THREE.Bone;
            effRestWorld.set(bone, bone.matrixWorld.clone());
            restLocal.set(bone, { p: bone.position.clone(), q: bone.quaternion.clone() });
        }
    });

    // Align GLB rest world basis to EFF rest world basis per bone:
    //   effWorld(t) = glbWorld(t) * (glbRestWorld^-1 * effRestWorld)
    // Guarantees zero twist at rest pose and preserves +Z forward orientation.
    const boneAdapters = new Map<THREE.Bone, THREE.Matrix4>();
    for (const bone of targetBones) {
        const glbNode = nodes.getObjectByName(bone.name);
        const effRest = effRestWorld.get(bone);
        if (glbNode && effRest) {
            boneAdapters.set(bone, glbNode.matrixWorld.clone().invert().multiply(effRest));
        }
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

    for (let f = 0; f < frameCount; f++) {
        const t = Math.min(clip.duration, f / fps);
        times.push(t);
        mixer.setTime(t);
        nodes.updateMatrixWorld(true);

        const effWorlds = new Map<THREE.Bone, THREE.Matrix4>();
        for (const bone of targetBones) {
            const glbNode = nodes.getObjectByName(bone.name);
            const adapter = boneAdapters.get(bone);
            if (!glbNode || !adapter) continue;
            effWorld.copy(glbNode.matrixWorld).multiply(adapter);
            effWorlds.set(bone, effWorld.clone());
        }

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
