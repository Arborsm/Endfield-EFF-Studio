import * as THREE from 'three';
import { FullScreenQuad } from 'three/examples/jsm/postprocessing/Pass.js';
import { readDdsBlocks, readDdsHeader, type BlockFormat } from './ddsBlocks';

const formats = {
    bc1: ['WEBGL_compressed_texture_s3tc', THREE.RGBA_S3TC_DXT1_Format],
    bc2: ['WEBGL_compressed_texture_s3tc', THREE.RGBA_S3TC_DXT3_Format],
    bc3: ['WEBGL_compressed_texture_s3tc', THREE.RGBA_S3TC_DXT5_Format],
    bc4: ['EXT_texture_compression_rgtc', THREE.RED_RGTC1_Format],
    bc5: ['EXT_texture_compression_rgtc', THREE.RED_GREEN_RGTC2_Format],
    bc7: ['EXT_texture_compression_bptc', THREE.RGBA_BPTC_Format],
} as const satisfies Record<BlockFormat, readonly [string, THREE.CompressedPixelFormat]>;

export async function loadDdsTexture(renderer: THREE.WebGLRenderer, url: string, limit: number) {
    const prefix = await fetch(url, {headers: {Range: 'bytes=0-147'}});
    if (!prefix.ok) return null;
    const bytes = await prefix.arrayBuffer();
    const header = readDdsHeader(bytes);
    if (!header || !renderer.extensions.has(formats[header.format][0])) return null;
    const cap = Math.min(limit || Infinity, renderer.capabilities.maxTextureSize);
    // Match the native decoder: only select a lower source mip when it still
    // meets the requested resolution. Leave arbitrary resizing to its filter.
    let level = 0;
    while (level + 1 < header.levels && Math.floor(Math.max(header.width,header.height) / 2 ** (level + 1)) >= cap) level++;
    if (Math.floor(Math.max(header.width,header.height) / 2 ** level) > cap) return null;
    const response = prefix.status === 206 ? await fetch(url) : null;
    if (response && !response.ok) return null;
    const parsed = readDdsBlocks(response ? await response.arrayBuffer() : bytes);
    if (!parsed || parsed.format !== header.format) return null;
    const mip = parsed.mipmaps[level];
    if (!mip || renderer.getContext().isContextLost()) return null;
    const compressed = new THREE.CompressedTexture([mip], mip.width, mip.height, formats[parsed.format][1]);
    compressed.minFilter = THREE.NearestFilter;
    compressed.magFilter = THREE.NearestFilter;
    compressed.needsUpdate = true;
    // The old vertical flip during DDS conversion cancels TextureLoader.flipY.
    // Sample raw blocks in their original row order, with no colour transform.
    const material = new THREE.ShaderMaterial({
        uniforms: { image: {value: compressed} },
        vertexShader: 'varying vec2 vUv; void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}',
        fragmentShader: parsed.format === 'bc4'
            ? 'varying vec2 vUv;uniform sampler2D image;void main(){gl_FragColor=vec4(vec3(texture2D(image,vUv).r),1.);}'
            : 'varying vec2 vUv;uniform sampler2D image;void main(){gl_FragColor=texture2D(image,vUv);}',
        blending: THREE.NoBlending, depthTest:false, depthWrite:false,
    });
    const quad = new FullScreenQuad(material);
    const target = new THREE.WebGLRenderTarget(mip.width, mip.height, {
        depthBuffer:false, generateMipmaps:true, minFilter:THREE.LinearMipmapLinearFilter,
        wrapS:THREE.RepeatWrapping, wrapT:THREE.RepeatWrapping,
    });
    const previous = renderer.getRenderTarget();
    const face = renderer.getActiveCubeFace(), activeMip = renderer.getActiveMipmapLevel();
    try {
        renderer.setRenderTarget(target);
        quad.render(renderer);
    } catch (error) {
        target.dispose();
        throw error;
    } finally {
        renderer.setRenderTarget(previous, face, activeMip);
        quad.dispose();
        compressed.dispose();
        material.dispose();
    }
    target.texture.addEventListener('dispose', () => target.dispose());
    return target.texture;
}
