import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { bakeClipForSkeleton } from './animation';
export interface RestBone {name:string; parent:number; p:number[]; q:number[]; s:number[];}
self.onmessage = async ({data}:{data:{buffer:ArrayBuffer; rig:RestBone[]; mounts:string[]; faceNames:string[]}}) => {
    try {
        const gltf = await new GLTFLoader().parseAsync(data.buffer,'');
        const bones: THREE.Bone[] = [];
        for (const rest of data.rig) {
            const b = new THREE.Bone(); b.name = rest.name;
            b.position.fromArray(rest.p); b.quaternion.fromArray(rest.q); b.scale.fromArray(rest.s);
            if (rest.parent >= 0) bones[rest.parent].add(b);
            bones.push(b);
        }
        const authoredFace = gltf.animations[0].tracks.some(track => {
            if (!/^(face|eye|mouth|lip|brow|lineJoint)/i.test(track.name) || track.times.length < 2) return false;
            const width=track.getValueSize();
            return track.values.some((v,i)=>i>=width && Math.abs(v-track.values[i%width])>0.00005);
        });
        const {clip, resolved, unresolved} = bakeClipForSkeleton({clip:gltf.animations[0],nodes:gltf.scene},bones[0],60,data.mounts,authoredFace?data.faceNames:[]);
        const tracks = clip.tracks.map(t=>({name:t.name,times:t.times,values:t.values}));
        self.postMessage({authoredFace,resolved,aux:unresolved.length,name:clip.name,duration:clip.duration,tracks},{transfer:tracks.flatMap(t=>[t.times.buffer,t.values.buffer])});
    } catch(e) {self.postMessage({error:String(e)});}
};
