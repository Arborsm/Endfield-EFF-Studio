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
    }
    get(file:string, prop=false, onReadyToBake?: () => void) {
        const cache = prop ? this.props : this.body;
        let pending = cache.get(file);
        if (!pending) {
            pending = this.read(file, prop, onReadyToBake).catch(e=>{if(cache.get(file)===pending)cache.delete(file);throw e;});
            cache.set(file,pending);
            if (cache.size>10) cache.delete(cache.keys().next().value!);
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
        try {
            this.rigDigest ??= digest(new TextEncoder().encode(JSON.stringify([this.rig,this.mounts,this.faceNames])).buffer);
            const [rig, source] = await Promise.all([this.rigDigest, digest(buffer)]);
            key = 'bake1:' + rig + ':' + source;
            const saved = await readBake(key);
            if (saved) { signal.throwIfAborted(); return restoreClip(saved); }
        } catch { /* Storage is optional; a failed read falls back to the worker. */ }
        signal.throwIfAborted();
        return new Promise<THREE.AnimationClip>((resolve,reject)=>{
            const worker=new Worker(new URL('./bake.worker.ts',import.meta.url),{type:'module'});
            const clean=()=>{worker.terminate();signal.removeEventListener('abort',abort);};
            const abort=()=>{clean();reject(new DOMException('Package changed','AbortError'));};
            signal.addEventListener('abort',abort,{once:true});
            worker.onerror=e=>{clean();reject(Error(e.message));};
            worker.onmessage=({data})=>{
                clean(); if(data.error){reject(Error(data.error));return;}
                resolve(restoreClip(data));
                if (key) void writeBake(key, data).catch(() => {});
            };
            worker.postMessage({buffer,rig:this.rig,mounts:this.mounts,faceNames:this.faceNames},[buffer]);
        });
    }
    dispose(){this.aborter.abort();this.body.clear();this.props.clear();}
}
