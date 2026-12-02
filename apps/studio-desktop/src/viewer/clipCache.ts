import * as THREE from 'three';
import type { RestBone } from './bake.worker';
import { digest, readBake, writeBake, type BakedClip } from './bakedClipStore';
import { studioFileUrl } from '../files/studioFileUrl';
import { call } from '../rpc/client';
import { fillMissingSameRigRestTracks, loadClip } from './animation';

export const embeddedFaces = new WeakSet<THREE.AnimationClip>();
export const bakeStats = new WeakMap<THREE.AnimationClip, {resolved:number; aux:number}>();

function restoreClip(data: BakedClip) {
    const tracks = data.tracks.map(t => new (t.name.endsWith('.quaternion')
        ? THREE.QuaternionKeyframeTrack : THREE.VectorKeyframeTrack)(t.name, t.times, t.values));
    const clip = new THREE.AnimationClip(data.name, data.duration, tracks);
    if (data.authoredFace) embeddedFaces.add(clip);
    bakeStats.set(clip, {resolved: data.resolved, aux: data.aux});
    return clip;
}

interface WorkerSlot {
    worker: Worker;
    busy: boolean;
    rigKey: string;
}

interface QueuedBake {
    buffer: ArrayBuffer;
    rigKey: string;
    rig: RestBone[];
    mounts: string[];
    faceNames: string[];
    signal: AbortSignal;
    resolve: (clip: BakedClip) => void;
    reject: (err: unknown) => void;
}

/** Persistent 2-worker pool so Three.js + GLTFLoader are compiled once instead of per clip. */
class BakeWorkerPool {
    private slots: WorkerSlot[] = [];
    private pending = new Map<number, { slot: WorkerSlot; job: QueuedBake; onAbort: () => void }>();
    private queue: QueuedBake[] = [];
    private nextId = 1;
    private readonly maxWorkers = 2;

    private createSlot(): WorkerSlot {
        const worker = new Worker(new URL('./bake.worker.ts', import.meta.url), { type: 'module' });
        const slot: WorkerSlot = { worker, busy: false, rigKey: '' };
        worker.onmessage = ({ data }) => {
            const entry = this.pending.get(data.id);
            if (!entry) return;
            this.pending.delete(data.id);
            entry.job.signal.removeEventListener('abort', entry.onAbort);
            slot.busy = false;
            if (!entry.job.signal.aborted) {
                if (data.error) entry.job.reject(new Error(data.error));
                else entry.job.resolve(data as BakedClip);
            }
            this.pump();
        };
        worker.onerror = (err) => {
            for (const [id, entry] of this.pending.entries()) {
                if (entry.slot === slot) {
                    this.pending.delete(id);
                    entry.job.signal.removeEventListener('abort', entry.onAbort);
                    if (!entry.job.signal.aborted) entry.job.reject(new Error(err.message || 'bake worker failed'));
                }
            }
            worker.terminate();
            this.slots = this.slots.filter(s => s !== slot);
            this.pump();
        };
        this.slots.push(slot);
        return slot;
    }

    run(job: Omit<QueuedBake, 'resolve' | 'reject'>): Promise<BakedClip> {
        return new Promise<BakedClip>((resolve, reject) => {
            if (job.signal.aborted) {
                reject(new DOMException('Package changed', 'AbortError'));
                return;
            }
            this.queue.push({ ...job, resolve, reject });
            this.pump();
        });
    }

    private pump(): void {
        while (this.queue.length > 0) {
            const next = this.queue[0];
            if (next.signal.aborted) {
                this.queue.shift();
                next.reject(new DOMException('Package changed', 'AbortError'));
                continue;
            }
            let slot = this.slots.find(s => !s.busy && s.rigKey === next.rigKey)
                ?? this.slots.find(s => !s.busy);
            if (!slot && this.slots.length < this.maxWorkers) {
                slot = this.createSlot();
            }
            if (!slot) return;
            this.queue.shift();
            slot.busy = true;
            const id = this.nextId++;
            const needsRig = slot.rigKey !== next.rigKey;
            slot.rigKey = next.rigKey;
            const onAbort = () => {
                next.reject(new DOMException('Package changed', 'AbortError'));
            };
            next.signal.addEventListener('abort', onAbort, { once: true });
            this.pending.set(id, { slot, job: next, onAbort });
            slot.worker.postMessage(
                {
                    id,
                    buffer: next.buffer,
                    rigKey: next.rigKey,
                    ...(needsRig ? { rig: next.rig } : {}),
                    mounts: next.mounts,
                    faceNames: next.faceNames,
                },
                [next.buffer],
            );
        }
    }
}

const bakePool = new BakeWorkerPool();

export class ClipCache {
    private body = new Map<string,Promise<THREE.AnimationClip>>();
    private props = new Map<string,Promise<THREE.AnimationClip>>();
    private aborter = new AbortController();
    private rig: RestBone[] = [];
    private rigDigest?: Promise<string>;
    constructor(private character:string,root:THREE.Bone,private prop?:THREE.Bone,private mounts: string[] = [],private faceNames:string[] = [], private onFetched?: (file:string)=>void) {
        const indices = new Map<THREE.Object3D,number>();
        root.traverse(obj=>{
            if (!(obj as THREE.Bone).isBone) return;
            const rest = obj.userData.effRest;
            indices.set(obj,this.rig.length);
            this.rig.push({name:obj.name,parent:obj.parent ? indices.get(obj.parent) ?? -1 : -1,
                p:(rest?.p ?? obj.position).toArray(),q:(rest?.q ?? obj.quaternion).toArray(),s:(rest?.s ?? obj.scale).toArray()});
        });
        this.rigDigest = digest(new TextEncoder().encode(JSON.stringify([this.rig,this.mounts,this.faceNames])).buffer);
    }
    get(file:string, prop=false, onReadyToBake?: () => void) {
        const cache = prop ? this.props : this.body;
        let pending = cache.get(file);
        if (!pending) {
            pending = this.read(file, prop, onReadyToBake).catch(e=>{if(cache.get(file)===pending)cache.delete(file);throw e;});
            cache.set(file,pending);
            if (cache.size>16) cache.delete(cache.keys().next().value!);
        }
        return pending;
    }
    private async read(file:string, prop:boolean, onReadyToBake?: () => void) {
        const ref = await call<{rootId:string;relativePath:string}>('viewer.fetchClip',{character:this.character,file});
        const url = studioFileUrl(ref.rootId,ref.relativePath);
        const signal=this.aborter.signal; signal.throwIfAborted();
        this.onFetched?.(file);
        if (prop && this.prop) return fillMissingSameRigRestTracks((await loadClip(url)).clip,this.prop);
        const response=await fetch(url,{signal});
        if(!response.ok) throw Error('Clip '+response.status);
        const buffer=await response.arrayBuffer(); signal.throwIfAborted();
        onReadyToBake?.();
        let key: string | undefined;
        let rigKey = this.character;
        try {
            const [rig, source] = await Promise.all([this.rigDigest!, digest(buffer)]);
            rigKey = rig;
            key = 'bake1:' + rig + ':' + source;
            const saved = await readBake(key);
            if (saved) { signal.throwIfAborted(); return restoreClip(saved); }
        } catch { /* Storage is optional; a failed read falls back to the worker. */ }
        signal.throwIfAborted();
        const baked = await bakePool.run({
            buffer,
            rigKey,
            rig: this.rig,
            mounts: this.mounts,
            faceNames: this.faceNames,
            signal,
        });
        signal.throwIfAborted();
        if (key) void writeBake(key, baked).catch(() => {});
        return restoreClip(baked);
    }
    dispose(){this.aborter.abort();this.body.clear();this.props.clear();}
}
