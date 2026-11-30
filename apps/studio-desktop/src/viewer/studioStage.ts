import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { studioFileUrl } from '../files/studioFileUrl';
import { call } from '../rpc/client';

// The horizon is painted in the UVs of the enclosing dome. These samples are
// display-space values along its vertical strip, including the flat lower wall.
function wallRamp() {
    const samples = new Uint8Array(128 * 4);
    const stops = [[0, .73333], [75, .73333], [80, .74895], [88, .78256],
        [96, .82557], [104, .87044], [112, .91075], [120, .94530], [127, .96786]];
    for (let i = 1; i < stops.length; i++) {
        const [start, lo] = stops[i - 1], [end, hi] = stops[i];
        for (let y = start; y <= end; y++) {
            const value = Math.round(255 * THREE.MathUtils.lerp(lo, hi, (y - start) / (end - start)));
            samples.set([value, value, value, 255], y * 4);
        }
    }
    const texture = new THREE.DataTexture(samples, 1, 128);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.minFilter = texture.magFilter = THREE.LinearFilter;
    texture.needsUpdate = true;
    return texture;
}

/** Load the catalog's self-contained stage GLB through the desktop file cache. */
export async function loadStudioStage() {
    const asset = await call<{rootId: string; relativePath: string} | null>('viewer.stage', {});
    if (!asset) return null;
    const gltf = await new GLTFLoader().loadAsync(studioFileUrl(asset.rootId, asset.relativePath));
    const model = gltf.scene;
    const geometries = new Set<THREE.BufferGeometry>();
    const materials = new Set<THREE.Material>();
    const textures = new Set<THREE.Texture>();
    const tints = new Map<THREE.MeshBasicMaterial, THREE.Color>();
    const lines = {value: 1};
    let floor: THREE.MeshBasicMaterial | undefined;
    model.traverse(obj => {
        if (!(obj instanceof THREE.Mesh)) return;
        geometries.add(obj.geometry);
        const mat = obj.material;
        materials.add(mat);
        if (mat.map) textures.add(mat.map);
        if (!(mat instanceof THREE.MeshBasicMaterial)) return;
        obj.renderOrder = -10;
        obj.frustumCulled = false;
        if (/wall/i.test(mat.name)) {
            mat.map = wallRamp();
            textures.add(mat.map);
        } else if (/floor/i.test(mat.name)) {
            floor = mat;
            if (mat.map) mat.map.colorSpace = THREE.NoColorSpace;
        } else {
            // The optional ground grid is controlled by the existing desktop grid tool.
            obj.visible = false;
        }
        tints.set(mat, mat.color.clone());
    });
    const deco = floor?.userData.textures?.Qpwh;
    if (floor && deco?.index != null) {
        const sdf: THREE.Texture = await gltf.parser.getDependency('texture', deco.index);
        textures.add(sdf);
        sdf.colorSpace = THREE.NoColorSpace;
        const uv = new THREE.Vector4(...deco.scale, ...deco.offset);
        const color = new THREE.Vector4().fromArray(floor.userData.colors.Qecw);
        const {Q0pa: far, Q9hl: near, Q3d1: opacity} = floor.userData.floats;
        floor.onBeforeCompile = shader => {
            Object.assign(shader.uniforms, {floorLines: lines, sdf: {value: sdf}, lineUv: {value: uv},
                lineColor: {value: color}, lineDistance: {value: new THREE.Vector2(far, near)}, lineOpacity: {value: opacity}});
            shader.vertexShader = 'varying float stageDepth;\n' + shader.vertexShader.replace(
                '#include <project_vertex>', '#include <project_vertex>\nstageDepth = -mvPosition.z;');
            shader.fragmentShader = `varying float stageDepth;
                uniform sampler2D sdf;
                uniform vec4 lineUv, lineColor;
                uniform vec2 lineDistance;
                uniform float lineOpacity, floorLines;
            ` + shader.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>
                vec2 aligned = vec2(vMapUv.x, 1.0 - vMapUv.y) * lineUv.xy + lineUv.zw;
                vec4 decal = texture2D(sdf, vec2(aligned.x, 1.0 - aligned.y));
                float edge = 0.5 - decal.r;
                float pixel = max(length(vec2(dFdx(edge), dFdy(edge))), 0.000001);
                float depthBlend = clamp((abs(stageDepth) - lineDistance.x) / (lineDistance.y - lineDistance.x), 0.0, 1.0);
                float stroke = clamp(0.5 - mix(edge, edge / pixel, depthBlend), 0.0, 1.0);
                diffuseColor.rgb += floorLines * lineColor.rgb * stroke * decal.a *
                    clamp((diffuseColor.a * lineOpacity + decal.a) * lineColor.a, 0.0, 1.0);
            `);
        };
    }
    return {
        model,
        configure(active: boolean, light: boolean, rings: boolean) {
            model.visible = active;
            const brightness = light ? 1 : .1;
            for (const [material, tint] of tints) material.color.copy(tint).multiplyScalar(brightness);
            lines.value = rings ? brightness : 0;
        },
        dispose() {
            model.removeFromParent();
            for (const mesh of geometries) mesh.dispose();
            for (const material of materials) material.dispose();
            for (const texture of textures) texture.dispose();
        },
    };
}
