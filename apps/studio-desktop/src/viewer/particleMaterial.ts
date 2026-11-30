import * as THREE from 'three';
import { depthByRenderer } from './particleDepth';
import type { GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';

interface EffectLayers {
    keywords: string[];
    textures: Record<string, {index: number; srgb?: boolean}>;
    st: Record<string, number[]>;
}
interface EffectMaterial {
    colors?: Record<string, number[]>;
    floats?: Record<string, number>;
    Q91f?: number;
    Qq9m?: EffectLayers;
    lit?: EffectLayers;
}

// Packed texture roles exported by the particle shader: modulation, emission,
// dissolve noise, and a flag for atlases that keep coverage in their red channel.
const layers = [
    ['Qlf5', 'Q49t', 'Qmxz', 'Quw0', 'Qwru', 'Qzfm', 'Q1y6'],
    ['Qw9w', 'Qrly', 'Qstx', 'Qzwu', 'Qcie', 'Qqkm', 'Q5fw'],
    ['Qkcf', 'Qug2', 'Qyx3', 'Q1hl', 'Qf3i', 'Qqxj', 'Qyl8'],
    ['Qm3w', 'Qaii', 'Qu9g', 'Qpmv', 'Qvk7', 'Qinn', 'Qhgr'],
    ['Qo3l', 'Qvxn', 'Qbzm', 'Qwkb', 'Qhsk', 'Qcav', 'Qle4'],
];

export async function particleMaterial(gltf: GLTF, index: number, textures: Set<THREE.Texture>) {
    const extra: EffectMaterial = gltf.parser.json.materials[index]?.extras ?? {};
    const solid = extra.lit?.keywords.length === 1 && extra.lit.keywords[0] === 'Qp62';
    const source = solid ? extra.lit : extra.Qq9m;
    if (!source) return null;
    const floats = extra.floats ?? {};
    const colors = extra.colors ?? {};
    const clock = {value: 0};
    const uniforms: Record<string, THREE.IUniform> = {particleTime: clock};
    async function texture(slot: string) {
        const entry = source?.textures[slot];
        if (!entry) return null;
        const original: THREE.Texture = await gltf.parser.getDependency('texture', entry.index);
        const tex = original.clone();
        tex.colorSpace = entry.srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
        tex.needsUpdate = true;
        textures.add(original);
        textures.add(tex);
        return tex;
    }
    const map = await texture(solid ? 'Q160' : 'Qxgo');
    if (!map) return null;
    const rgba = (name: string) => {
        const v = colors[name] ?? [1, 1, 1, 1];
        const rgb = new THREE.Color().fromArray(v).convertSRGBToLinear();
        return new THREE.Vector4(rgb.r, rgb.g, rgb.b, v[3]);
    };
    if (solid) {
        const [flow,height,mask] = await Promise.all(['Q60k','Q8ou','Qftv'].map(texture));
        const hdr=(key:string) => new THREE.Vector3().fromArray(colors[key] ?? [0,0,0]);
        return {
            map, clock, order: extra.Q91f ?? 2000,
            configure(material: THREE.MeshBasicMaterial | THREE.SpriteMaterial) {
                material.transparent=false; material.depthWrite=true;
                material.side=[THREE.DoubleSide,THREE.BackSide,THREE.FrontSide][floats.Qmbv ?? 2] ?? THREE.FrontSide;
                material.customProgramCacheKey=()=>'lit-particle-mesh';
                material.onBeforeCompile=shader=>{
                    Object.assign(shader.uniforms,{
                        rockUv:{value:new THREE.Vector4().fromArray(source.st.Q160 ?? [1,1,0,0])},
                        rockTint:{value:rgba('Qq2o')}, veinA:{value:hdr('Q37x')}, veinB:{value:hdr('Qcjt')},
                        flowMap:{value:flow},heightMap:{value:height},veinMask:{value:mask},
                        baseControls:{value:new THREE.Vector4(floats.Q6bn??1,floats.Qhja??0,floats.Qoou??0,floats.Qsot??0)},
                        veinControls:{value:new THREE.Vector4(floats.Qdqs??1,floats.Qxsb??1,floats.Qq8r??1,floats.Qc2j??0)},
                        depthControls:{value:new THREE.Vector4(floats.Qm8k??0,floats.Qzbe??1,floats.Qwwz??1,height?1:0)},
                        pulse:{value:new THREE.Vector3(floats.Qm5t??0,floats.Qb9g??0,floats.Qw3d??0)},particleTime:clock,
                    });
                    shader.vertexShader=shader.vertexShader.replace('void main() {',`
                        varying vec3 worldPos,worldN; varying vec4 worldT;
                        #ifndef USE_TANGENT
                        attribute vec4 tangent;
                        #endif
                        void main() {
                            worldPos=(modelMatrix*vec4(position,1.)).xyz;
                            worldN=inverseTransformDirection(normalMatrix*normal,viewMatrix);
                            worldT=vec4(normalize(mat3(modelMatrix)*tangent.xyz),tangent.w);
                        `);
                    shader.fragmentShader=shader.fragmentShader.replace('void main() {',`
                        varying vec3 worldPos,worldN; varying vec4 worldT;
                        uniform vec4 rockUv,rockTint,baseControls,veinControls,depthControls;
                        uniform vec3 veinA,veinB,pulse; uniform float particleTime;
                        uniform sampler2D flowMap,heightMap,veinMask;
                        vec2 imageUv(vec2 uv){return vec2(uv.x,1.-uv.y);}
                        void main() {`).replace('#include <map_fragment>',`
                        vec2 uv=imageUv(vMapUv);
                        vec4 texel=texture2D(map,imageUv(uv*rockUv.xy+rockUv.zw));
                        vec3 base=mix(clamp(texel.rgb*rockTint.rgb*baseControls.x,0.,1.),rockTint.rgb,baseControls.y);
                        vec3 n=normalize(worldN),viewDir=normalize(cameraPosition-worldPos);
                        vec3 lighting=base*(.25+.75*max(dot(n,normalize(viewDir+vec3(0.,.6,0.))),0.));
                        float amount=baseControls.z!=0. ? mix(texel.a*rockTint.a,texture2D(veinMask,imageUv(uv)).r,baseControls.z)
                            :mix(texel.a,1.,clamp(veinControls.w-1.,0.,1.))*(1.-baseControls.w);
                        if(amount>.01){
                            vec3 tangentDir=normalize(worldT.xyz),bitangent=sign(worldT.w)*cross(n,tangentDir);
                            float facing=dot(n,viewDir);
                            vec2 stepUv=-vec2(dot(tangentDir,viewDir),dot(bitangent,viewDir))*depthControls.x/
                                ((facing+.42)*max(facing,.001));
                            vec2 offset=stepUv;
                            if(depthControls.w>0.){
                                float steps=clamp(depthControls.y,1.,20.);
                                float lastDist=1.;float prevLayer=0.;
                                for(int i=1;i<=20;i++){
                                    float layer=float(i)/steps;
                                    float dist=1.-layer-texture2D(heightMap,imageUv(uv*depthControls.z+stepUv*layer)).r;
                                    if(dist<=0.){offset=stepUv*mix(prevLayer,layer,lastDist/max(lastDist-dist,.0001));break;}
                                    if(layer>=1.)break;
                                    lastDist=dist;prevLayer=layer;
                                }
                            }
                            float flow=texture2D(flowMap,imageUv((uv+offset)*veinControls.x)).r;
                            float brightness=.5*((1.-pulse.z)*cos(particleTime*pulse.x*.05+dot(worldPos,vec3(pulse.y)))+1.+pulse.z);
                            lighting+=clamp(brightness*pow(max(facing,.001),floor(veinControls.y))*amount*amount*
                                mix(veinA,veinB,flow),0.,1000.)*veinControls.z;
                        }
                        diffuseColor=vec4(lighting,1.);
                    `);
                };
            },
        };
    }
    uniforms.baseTint = {value: rgba('Q431')};
    uniforms.emissionTint = {value: rgba('Qecw')};
    uniforms.gain = {value: new THREE.Vector4(floats.Qxtu ?? 1, floats.Q3d1 ?? 1, floats.Qp9t ?? 1, floats.Q1nv ?? 0)};
    uniforms.effectMode = {value: floats.Qvm7 ?? 0};
    uniforms.baseRedAlpha = {value: floats.Qn6n ?? 0};
    uniforms.coverage = {value: new THREE.Vector4(1 - (floats.Qkw4 ?? 0), floats.Qzmf ?? 0, floats.Q8s9 ?? 1, floats.Qqfn ?? 0)};
    function uv(slot: string, speed: string, prefix: string) {
        uniforms[prefix+'St'] = {value: new THREE.Vector4().fromArray(source!.st[slot] ?? [1,1,0,0])};
        const scroll = colors[speed] ?? [0,0];
        uniforms[prefix+'Speed'] = {value: new THREE.Vector2(scroll[0], scroll[1])};
    }
    uv('Qxgo', 'Qcna', 'base');
    let declarations = '';
    let sampling = '';
    let count = 0;
    for (const [keyword,slot,speed,modulate,emit,noise,red] of layers) {
        if (!source.keywords.includes(keyword)) break;
        const tex = await texture(slot);
        if (!tex) continue;
        const name = 'layer' + count++;
        uniforms[name] = {value: tex};
        uniforms[name+'Role'] = {value: new THREE.Vector4(floats[modulate] ?? 0, floats[emit] ?? 0, floats[noise] ?? 0, floats[red] ?? 0)};
        uv(slot, speed, name);
        declarations += `uniform sampler2D ${name}; uniform vec4 ${name}Role, ${name}St; uniform vec2 ${name}Speed;\n`;
        sampling += `{
            vec4 s = effectSample(${name}, ${name}St, ${name}Speed, ${name}Role.w);
            modulation += s * ${name}Role.x;
            emission += s * ${name}Role.y;
            dissolve += s.r * ${name}Role.z;
        }\n`;
    }
    return {
        map, clock, order: extra.Q91f ?? 3000,
        baseTransform: uniforms.baseSt.value as THREE.Vector4,
        gain: uniforms.gain.value as THREE.Vector4,
        configure(material: THREE.MeshBasicMaterial | THREE.SpriteMaterial) {
            material.toneMapped = false;
            material.userData.softParticle = source.keywords.includes('Qe47');
            material.side = [THREE.DoubleSide, THREE.BackSide, THREE.FrontSide][floats.Qmbv ?? 2] ?? THREE.DoubleSide;
            material.depthWrite = !!floats.Qero;
            material.blending = THREE.CustomBlending;
            material.blendSrc = THREE.OneFactor;
            material.blendDst = THREE.OneMinusSrcAlphaFactor;
            material.customProgramCacheKey = () => 'particle-layers-' + count;
            material.onBeforeCompile = (shader, renderer) => {
                Object.assign(shader.uniforms, uniforms);
                const depth = material.userData.softParticle && depthByRenderer.get(renderer);
                if (depth) {
                    Object.assign(shader.uniforms,{
                        opaqueDepth:depth.texture, depthSize:depth.size,
                        softRange:{value:floats.Qfop ?? 1}, softOffset:{value:floats.Q927 ?? 0},
                    });
                    shader.fragmentShader = 'uniform sampler2D opaqueDepth; uniform vec2 depthSize; uniform float softRange,softOffset; uniform mat4 projectionMatrix;\n' + shader.fragmentShader;
                }
                shader.fragmentShader = shader.fragmentShader.replace('void main() {', `
                    uniform vec4 baseTint, emissionTint, gain, coverage, baseSt;
                    uniform vec2 baseSpeed;
                    uniform float particleTime, effectMode, baseRedAlpha;
                    ${declarations}
                    vec4 effectSample(sampler2D tex, vec4 st, vec2 speed, float redAlpha) {
                        vec2 uv = vec2(vMapUv.x, 1.0-vMapUv.y);
                        uv = (uv + speed * particleTime) * st.xy + st.zw;
                        vec4 s = texture2D(tex, vec2(uv.x, 1.0-uv.y));
                        return mix(s, vec4(1., 1., 1., s.r), redAlpha);
                    }
                    void main() {`).replace('#include <map_fragment>', `
                    vec4 modulation = vec4(coverage.x), emission = vec4(0.0);
                    float dissolve = 0.0;
                    ${sampling}
                    vec4 base = effectSample(map, baseSt, baseSpeed, baseRedAlpha) * baseTint * diffuseColor * vec4(vec3(gain.x),gain.y);
                    diffuseColor = base * modulation;
                    diffuseColor.rgb += emission.rgb * emissionTint.rgb * clamp((diffuseColor.a + emission.a)*emissionTint.a,0.,1.);
                    if (coverage.y > 0.) diffuseColor.a *= clamp((dissolve + 1.01 - coverage.w*2.02)*coverage.z, 0., 1.);
                    diffuseColor.rgb += max(diffuseColor.rgb - gain.z, 0.0) * gain.w;
                    diffuseColor.a = clamp(diffuseColor.a, 0., 1.);
                    ${depth ? `float opaqueNdc=texture2D(opaqueDepth,gl_FragCoord.xy/depthSize).r*2.-1.;
                    float particleNdc=gl_FragCoord.z*2.-1.;
                    float separation=isOrthographic ? (opaqueNdc-particleNdc)/(-projectionMatrix[2][2]) :
                        projectionMatrix[3][2]*(1./(opaqueNdc+projectionMatrix[2][2])-1./(particleNdc+projectionMatrix[2][2]));
                    diffuseColor.a*=clamp((separation+softOffset)/max(softRange,.00001),0.,1.);` : ''}
                    diffuseColor.rgb *= diffuseColor.a;
                `).replace('#include <colorspace_fragment>', `#include <colorspace_fragment>
                    gl_FragColor.a *= max(1.0-effectMode,0.0);`);
            };
        },
    };
}
