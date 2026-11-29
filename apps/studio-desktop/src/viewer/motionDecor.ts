import * as THREE from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { call } from '../rpc/client';
import { particleMaterial } from './particleMaterial';
import { loadClip } from './animation';
import { studioFileUrl } from '../files/studioFileUrl';

type Keys = number[][];
interface Curve {property: string; component?: string; points: Keys}
export interface DecorAsset {
    file: string; kind: 'static' | 'effect' | 'particles'; mount?: string; particles?: string;
    animation?: {file?:string;loop?:boolean;visible?:Record<string,Keys>}; systems?:string[];
    materials?: {node: number; slot: number; curves: Curve[]}[];
}
export interface DecorCue {visible?: Record<string, Keys>; start?: number; end?: number; shows?: boolean; offset?:number[]; spawnPose?:{pos:number[];rot:number[]}; rootPath?:{rate:number;pos:number[];rot:number[]}}
export interface DecorCatalog {assets: Record<string, DecorAsset>; assetClips: Record<string, Record<string, DecorCue>>}
export interface PreparedDecoration {montage?:boolean;object: THREE.Group; kind: DecorAsset['kind']; sample: (time: number, cue: DecorCue) => void; cue: DecorCue}

export function sampleCurve(keys: Keys | undefined, time: number, fallback: number) {
    if (!keys?.length) return fallback;
    if (time <= keys[0][0]) return keys[0][1];
    const i = keys.findIndex(key => key[0] > time);
    if (i < 0) return keys[keys.length - 1][1];
    const a = keys[i - 1], b = keys[i], span = b[0] - a[0], t = (time - a[0]) / span;
    if (a.length >= 4 && b.length >= 4) {
        return (2*t*t*t-3*t*t+1)*a[1] + (t*t*t-2*t*t+t)*span*a[3]
            + (-2*t*t*t+3*t*t)*b[1] + (t*t*t-t*t)*span*b[2];
    }
    return THREE.MathUtils.lerp(a[1], b[1], t);
}

interface Range {min?: number; max?: number; c?: number}
interface Gradient {c: Keys; a: Keys}
interface ParticleColor {c?: number[]; max?: Gradient | number[]; min?: number[]}
function gradientChannels(gradient?: Gradient) {
    return [1, 2, 3].map(channel => gradient?.c.map(row => [row[0], row[channel]]));
}
interface ParticleSystem {
    path:string; node: number; main: {startDelay?: Range; randomSeed: number; looping: boolean; Qn7r: number};
    renderer: {materials: number[];meshes?:number[];mode: number};
    initial: {Q3n9: Range; Q9ld: Range; Q7p2: Range; Q9no?: ParticleColor; Qfr0?: Range; Q18p?: number;
        Qtd8?: boolean; Quy5?: Range; Q1ya?: Range; Qh46?: boolean; Q6wq?: Range; Qc9n?: Range};
    modules: {
        Q334?: {Qrse?: Range; Qogt?: {time: number; Qtjr: Range; Qsoo?: number; Q13s?: number; probability?: number}[]};
        Q3ft?: {radius?: {value: number}; angle?: number};
        Q57w?: {gradient?: {max?: {a: Keys; c: Keys}}};
        Qt08?: {curve: {max?: Keys; mul?: number}};
    };
}
async function fileUrl(kind: string, file: string) {
    const ref = await call<{rootId: string; relativePath: string}>('viewer.motionAsset', {kind, file});
    return studioFileUrl(ref.rootId, ref.relativePath);
}
function random(i: number, seed: number) {
    return THREE.MathUtils.euclideanModulo(Math.sin(i * 127.1 + seed * 31.7) * 43758.5453, 1);
}
function pick(range: Range | undefined, t: number, fallback: number) {
    return range ? THREE.MathUtils.lerp(range.min ?? range.c ?? fallback, range.max ?? range.c ?? fallback, t) : fallback;
}
function fxTexture(gltf: GLTF, material: number, slot = 'Qxgo'): Promise<THREE.Texture | null> {
    const index = gltf.parser.json.materials[material]?.extras?.Qq9m?.textures?.[slot]?.index;
    return index == null ? Promise.resolve(null) : gltf.parser.getDependency('texture', index);
}
interface Birth {id: number; start: number; end: number}
export function particleBirthSlots(times: number[], capacity: number, lifetime: (id: number) => number) {
    const slots: Birth[][] = [];
    const freeAt: number[] = [];
    for (const [id, start] of times.sort((a,b) => a-b).entries()) {
        let slot = freeAt.findIndex(end => end <= start);
        if (slot < 0) {
            if (slots.length >= capacity) continue;
            slot = slots.length;
            slots.push([]);
        }
        const end = start + lifetime(id);
        slots[slot].push({id, start, end});
        freeAt[slot] = end;
    }
    return slots;
}

async function particleSampler(gltf: GLTF, system: ParticleSystem, textures: Set<THREE.Texture>) {
    const node: THREE.Object3D = await gltf.parser.getDependency('node', system.node);
    if(!system.renderer || system.renderer.materials[0]==null)return ()=>{};
    const meshIndex=system.renderer.mode===4?system.renderer.meshes?.[0]:undefined;
    const template:THREE.Mesh | undefined=meshIndex == null ? undefined : await gltf.parser.getDependency('mesh',meshIndex);
    if(system.renderer.mode===4 && !template?.isMesh)return ()=>{};
    const effect = await particleMaterial(gltf, system.renderer.materials[0], textures);
    if (!effect) return () => {};
    const {initial, modules, main} = system;
    const emission = modules.Q334;
    const rate = emission?.Qrse?.c ?? 0;
    const times = Array.from({length: Math.floor(main.Qn7r * rate)}, (_,i) => (i+1)/rate);
    for (const [index, burst] of (emission?.Qogt ?? []).entries()) {
        const interval = burst.Q13s ?? main.Qn7r;
        const cycles = burst.Qsoo || (interval > 0 ? Math.ceil(main.Qn7r/interval) : 1);
        for (let cycle=0; cycle<cycles; cycle++) {
            const at = burst.time + cycle*interval;
            if (at > main.Qn7r || random(index+cycle, main.randomSeed) >= (burst.probability ?? 1)) continue;
            const count = Math.round(pick(burst.Qtjr, random(index+cycle+1, main.randomSeed), 1));
            for (let n=0; n<count; n++) times.push(at);
        }
    }
    // Capacity applies to combined rate and burst emissions. A weapon flare
    // requests 30 simultaneous births but allows only one live particle.
    const slots = particleBirthSlots(times, initial.Q18p ?? 1000,
        id => pick(initial.Q3n9, random(id, main.randomSeed), 1));
    const sprites = slots.map(() => {
        const settings = {map: effect.map, transparent: true, depthWrite: false};
        const sprite = template ? new THREE.Mesh(template.geometry, new THREE.MeshBasicMaterial({...settings,side:THREE.DoubleSide}))
            : new THREE.Sprite(new THREE.SpriteMaterial(settings));
        effect.configure(sprite.material);
        sprite.renderOrder = effect.order;
        node.add(sprite);
        return sprite;
    });
    const gradient = modules.Q57w?.gradient?.max;
    const colorChannels = gradientChannels(gradient);
    const initialColor = initial.Q9no;
    const upper = initialColor?.max;
    const birthGradient = Array.isArray(upper) ? undefined : upper;
    const birthColors = gradientChannels(birthGradient);
    return (time: number) => {
        effect.clock.value = time;
        time -= main.startDelay?.c ?? 0;
        if(main.looping && main.Qn7r>0 && time>0) time %= main.Qn7r;
        sprites.forEach((s,i)=>{
            const births = slots[i];
            const birth = births.find(b => b.end > time);
            s.visible = !!birth && birth.start <= time;
            if (!birth || !s.visible) return;
            const {id, start, end} = birth;
            const seed = main.randomSeed, r = random(id, seed);
            const age = time-start, t = age/(end-start), az = random(id+1,seed)*Math.PI*2;
            const angle = THREE.MathUtils.degToRad(modules.Q3ft?.angle ?? 0)*r;
            const speed = pick(initial.Q7p2,random(id+2,seed),0), radial = (modules.Q3ft?.radius?.value ?? 0)*Math.sqrt(r) + age*speed*Math.sin(angle);
            s.position.set(radial*Math.cos(az),radial*Math.sin(az),age*speed*Math.cos(angle));
            const scale = modules.Qt08?.curve;
            const size = pick(initial.Q9ld, r, 0.05);
            const factor = (scale?.mul ?? 1) * sampleCurve(scale?.max, t, 1);
            s.scale.set(size, initial.Qh46 ? pick(initial.Q6wq, r, size) : size,
                initial.Qh46 ? pick(initial.Qc9n, r, size) : size).multiplyScalar(factor);
            const base = initialColor?.c;
            const birthChannel = (channel: number) => {
                if (base) return base[channel];
                if (Array.isArray(upper)) return THREE.MathUtils.lerp(initialColor?.min?.[channel] ?? upper[channel], upper[channel], r);
                return sampleCurve(channel === 3 ? birthGradient?.a : birthColors[channel], r, 1);
            };
            s.material.color.setRGB(
                birthChannel(0) * sampleCurve(colorChannels[0], t, 1),
                birthChannel(1) * sampleCurve(colorChannels[1], t, 1),
                birthChannel(2) * sampleCurve(colorChannels[2], t, 1),
                THREE.SRGBColorSpace,
            );
            s.material.opacity = birthChannel(3) * sampleCurve(gradient?.a,t,1);
            const rotation = pick(initial.Qfr0, r, 0);
            if (s instanceof THREE.Sprite) s.material.rotation = -rotation;
            else s.rotation.set(initial.Qtd8 ? pick(initial.Quy5, r, 0) : 0,
                initial.Qtd8 ? -pick(initial.Q1ya, r, 0) : 0, -rotation);

        });
    };
}

export class MotionDecor {
    readonly mounts: string[];
    private cache = new Map<string, Promise<Omit<PreparedDecoration,'cue'>>>();
    private sockets = new Map<string, THREE.Group>();
    private groups = new Set<THREE.Group>();
    private textures = new Set<THREE.Texture>();
    private disposed = false;
    constructor(private root: THREE.Object3D, private library: DecorCatalog, private character:string) {
        this.mounts = [...new Set(Object.values(library.assets ?? {}).map(it=>it.mount).filter((m): m is string => !!m))];
        for (const name of this.mounts) {
            const socket = new THREE.Group();
            socket.name = 'wf_mount_' + name;
            root.add(socket);
            this.sockets.set(name,socket);
        }
    }
    async prepare(file: string, events: Record<string,DecorCue> = {}) {
        const results=await Promise.allSettled(Object.entries({...this.library.assetClips?.[file],...events}).map(async ([id, cue])=>{
            let pending = this.cache.get(id);
            if (!pending) {
                pending = this.load(this.library.assets[id]).catch(e=>{this.cache.delete(id);throw e;});
                this.cache.set(id,pending);
            }
            return {...await pending, cue,montage:id in events};
        }));
        const decor:PreparedDecoration[]=[];
        const missing:string[]=[];
        for(const r of results) {
            if(r.status==='fulfilled')decor.push(r.value);else missing.push(String(r.reason));
        }
        return {decor,missing};
    }
    private async load(asset: DecorAsset) {
        type Ref = {rootId:string;relativePath:string};
        const ref=await call<Ref & {dependencies: Record<string,Ref>}>('viewer.motionAsset',{
            kind:asset.kind==='static'?'props':'effects', file:asset.file,
        });
        const url=studioFileUrl(ref.rootId,ref.relativePath);
        const urls=new Map(Object.entries(ref.dependencies ?? {}).map(([uri,r])=>[new URL(uri,url).href,studioFileUrl(r.rootId,r.relativePath)]));
        const manager=new THREE.LoadingManager().setURLModifier(request=>urls.get(new URL(request,url).href) ?? request);
        const gltf=await new GLTFLoader(manager).loadAsync(url);
        const group = gltf.scene;
        group.name = asset.kind==='static' ? 'prop:'+asset.mount : 'fx:'+asset.file;
        group.visible = false;
        const perFrame: ((time:number)=>void)[] = [];
        const nodeNames = new Map<string,THREE.Object3D>();
        group.traverse(o=>nodeNames.set(o.userData.name ?? o.name,o));
        try {
            if (asset.kind==='particles' && asset.particles) {
                const response = await fetch(await fileUrl('data',asset.particles));
                if (!response.ok) throw Error('Particle manifest '+response.status);
                const {systems} = await response.json() as {systems: ParticleSystem[]};
                const enabled=asset.systems?.length?systems.filter(s=>asset.systems!.some(path=>(path===s.path || path.endsWith('/'+s.path)))):systems;
                const samples = await Promise.all(enabled.map(system=>particleSampler(gltf,system,this.textures)));
                perFrame.push(...samples);
            } else if (asset.kind==='effect') {
                for (const entry of asset.materials ?? []) {
                    const node: THREE.Mesh = await gltf.parser.getDependency('node',entry.node);
                    if (!node.isMesh) continue;
                    const original = Array.isArray(node.material)?node.material[entry.slot]:node.material;
                    const matId = gltf.parser.associations.get(original)?.materials;
                    if (matId==null) continue;
                    const [map,mask] = await Promise.all([fxTexture(gltf,matId),fxTexture(gltf,matId,'Qwge')]);
                    if (!map) {node.visible=false;continue;}
                    this.textures.add(map);
                    if(mask)this.textures.add(mask);
                    const extra=gltf.parser.json.materials[matId].extras;
                    const mat = new THREE.ShaderMaterial({
                        transparent:true,depthWrite:false,side:THREE.DoubleSide,
                        uniforms:{
                            image:{value:map},maskMap:{value:mask ?? map},hasMask:{value:mask?1:0},
                            tint:{value:new THREE.Color().fromArray(extra.colors?.Qecw ?? [1,1,1])},
                            amount:{value:1}, uvTransform:{value:new THREE.Vector4(1,1,0,0)},
                            maskTransform:{value:new THREE.Vector4().fromArray(extra.Qq9m?.st?.Qwge ?? [1,1,0,0])},
                        },
                        vertexShader:`varying vec2 texCoord;
                            void main(){texCoord=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}`,
                        fragmentShader:`varying vec2 texCoord; uniform sampler2D image,maskMap;
                            uniform vec4 uvTransform,maskTransform; uniform vec3 tint; uniform float amount,hasMask;
                            void main(){
                                vec4 texel=texture2D(image,texCoord*uvTransform.xy+uvTransform.zw);
                                vec4 mask=texture2D(maskMap,texCoord*maskTransform.xy+maskTransform.zw);
                                float coverage=max(max(texel.r,texel.g),texel.b)*texel.a;
                                coverage *= mix(1.0,mask.r*mask.a,hasMask);
                                float alpha=clamp(coverage*amount,0.0,1.0);
                                if(alpha<0.002) discard;
                                gl_FragColor=vec4(clamp(texel.rgb*tint,0.0,1.0),alpha);
                            }`,
                    });
                    if(Array.isArray(node.material))node.material[entry.slot]=mat;else node.material=mat;
                    original.dispose();
                    const alpha=entry.curves.find(c=>c.property==='Q3d1');
                    const transform=entry.curves.filter(c=>c.property==='Qmc6' || c.property==='Qjcp');
                    perFrame.push(t=>{
                        mat.uniforms.amount.value=sampleCurve(alpha?.points,t,1);
                        for(const curve of transform){
                            const i='xyzw'.indexOf(curve.component ?? '-');
                            if(i>=0)mat.uniforms.uvTransform.value.setComponent(i,sampleCurve(curve.points,t,i<2?1:0));
                        }
                    });
                }
            }
            if(asset.animation?.file){
                const ref=await call<{rootId:string;relativePath:string}>('viewer.fetchClip',{character:this.character,file:asset.animation.file});
                const {clip}=await loadClip(studioFileUrl(ref.rootId,ref.relativePath));
                const mixer=new THREE.AnimationMixer(group);
                const tracks=clip.tracks.filter(track=>group.getObjectByName(track.name.slice(0,track.name.lastIndexOf('.'))));
                const action=mixer.clipAction(new THREE.AnimationClip(clip.name,clip.duration,tracks));
                action.clampWhenFinished=true;action.setLoop(asset.animation.loop?THREE.LoopRepeat:THREE.LoopOnce,asset.animation.loop?Infinity:1);
                action.play();action.paused=true;
                perFrame.push(t=>{
                    action.time=asset.animation?.loop?t%clip.duration:Math.min(t,clip.duration);
                    mixer.update(0);
                });
            }
            if (!this.disposed) {
                this.groups.add(group);
                (this.sockets.get(asset.mount ?? '') ?? this.root.parent ?? this.root).add(group);
            }
        } finally {
            if (this.disposed) this.free(group);
        }
        return {object: group,kind: asset.kind,sample: (t:number,cue:DecorCue)=>{
            if(cue.spawnPose) {
                group.position.fromArray(cue.spawnPose.pos);
                group.quaternion.fromArray(cue.spawnPose.rot);
            } else group.position.set(0,0,0);
            if(cue.rootPath){
                const f=Math.max(0,Math.min(cue.rootPath.pos.length/3-1,Math.floor((t-(cue.start??0))*cue.rootPath.rate)));
                group.position.fromArray(cue.rootPath.pos,f*3);group.quaternion.fromArray(cue.rootPath.rot,f*4);
            }
            if(cue.offset){group.position.x+=cue.offset[0];group.position.y+=cue.offset[1];group.position.z+=cue.offset[2];}
            for (const [name,keys] of Object.entries(cue.visible ?? asset.animation?.visible ?? {})) {
                const node = nodeNames.get(name);
                if (node) node.visible = (keys.reduce((value,k)=>k[0]<=t?k[1]:value,0))>0;
            }
            for (const fn of perFrame) fn(t-(cue.start ?? 0));
        }};
    }
    private free(group: THREE.Group) {
        group.removeFromParent();
        group.traverse(obj=>{
            const mesh = obj as THREE.Mesh;
            if (mesh.isMesh) mesh.geometry.dispose();
            for (const mat of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
                if (!mat) continue;
                for(const v of Object.values(mat)) if(v instanceof THREE.Texture) this.textures.add(v);
                mat.dispose();
            }
        });
        if(this.disposed){for(const map of this.textures)map.dispose();this.textures.clear();}
    }
    dispose() {
        this.disposed = true;
        this.groups.forEach(group=>this.free(group));
        this.sockets.forEach(s=>s.removeFromParent());
        this.groups.clear();
        this.cache.clear();
    }
}
