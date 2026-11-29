/**
 * Approximate material assembly for the V1 viewer.
 *
 * Merge order (plan §7.4): EFFMAT embedded baseline → EFFMAT sparse
 * overrides → mod.ini [Material*] texture bindings. V1 only wires the albedo
 * (`_BaseMap`/`_BaseColorMap`) plus linear/sRGB correctness; toon shading is
 * the V3 milestone.
 */
import * as THREE from 'three';
import { call } from '../rpc/client';
import { studioFileUrl } from '../files/studioFileUrl';

export interface TextureSection {
    dds: string;
    linear: boolean;
}

export interface MaterialSection {
    path: string;
    textureBindings: Record<string, string>;
}

const textureLoader = new THREE.TextureLoader();

function loadThreeTexture(url: string, srgb: boolean): THREE.Texture {
    const texture = textureLoader.load(url);
    texture.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    texture.flipY = true;
    texture.wrapS = THREE.RepeatWrapping;
    texture.wrapT = THREE.RepeatWrapping;
    return texture;
}

/** Parse texture.xxx=TextureY overrides out of an EFFMAT payload text. */
export function parseEffmatBindings(payload: string): Record<string, string> {
    const bindings: Record<string, string> = {};
    for (const line of payload.split('\n')) {
        const trimmed = line.trim();
        if (!trimmed || trimmed.startsWith(';') || trimmed.startsWith('#')) continue;
        const eq = trimmed.indexOf('=');
        if (eq < 0) continue;
        const key = trimmed.slice(0, eq).trim();
        if (key.startsWith('texture.')) {
            bindings[key.slice('texture.'.length)] = trimmed.slice(eq + 1).trim();
        }
    }
    return bindings;
}

/**
 * Build materials for one part. Resolution chain: ini bindings win over
 * EFFMAT overrides; each references a [Texture*] section whose DDS is
 * transcoded on demand by the backend.
 */
export class MaterialFactory {
    private textureCache = new Map<string, Promise<THREE.Texture | null>>();
    private materialCache = new Map<string, THREE.Material>();

    constructor(
        private packageDir: string,
        private textures: Record<string, TextureSection>,
        private materialPayloads: Record<string, string>,
        private toonTextures: Record<string, Record<string, { rootId: string; relativePath: string }>> = {},
    ) {}

    private async resolveTexture(ddsPath: string, linear: boolean): Promise<THREE.Texture | null> {
        const key = `${this.packageDir}|${ddsPath}`;
        if (!this.textureCache.has(key)) {
            this.textureCache.set(
                key,
                (async () => {
                    try {
                        const ref = await call<{ rootId: string; relativePath: string }>('viewer.texture', {
                            packageDir: this.packageDir,
                            dds: ddsPath,
                        });
                        return loadThreeTexture(studioFileUrl(ref.rootId, ref.relativePath), !linear);
                    } catch {
                        return null;
                    }
                })(),
            );
        }
        return this.textureCache.get(key)!;
    }

    /** Ramp texture resolved from the character source for one material. */
    private async rampFor(materialKey: string): Promise<THREE.Texture | null> {
        const slots = this.toonTextures[materialKey];
        const ramp = slots?.['_DiffRampMap'];
        if (!ramp) return null;
        const key = `ramp|${ramp.rootId}|${ramp.relativePath}`;
        if (!this.textureCache.has(key)) {
            this.textureCache.set(
                key,
                (async () => {
                    try {
                        const tex = loadThreeTexture(studioFileUrl(ramp.rootId, ramp.relativePath), true);
                        // gradientMap sampling in three's toon shader expects
                        // nearest-ish filtering across the x (cosine) axis;
                        // keep linear but clamp vertically — the RD textures
                        // are uniform enough across v for the slice.
                        tex.minFilter = THREE.LinearFilter;
                        tex.magFilter = THREE.LinearFilter;
                        tex.generateMipmaps = false;
                        return tex;
                    } catch {
                        return null;
                    }
                })(),
            );
        }
        return this.textureCache.get(key)!;
    }

    /** Albedo texture for a material section, if resolvable. */
    async albedoFor(materialKey: string, section: MaterialSection | undefined): Promise<THREE.Texture | null> {
        // ini bindings first, then EFFMAT sparse overrides
        const iniBindings = section?.textureBindings ?? {};
        const effmatBindings = parseEffmatBindings(this.materialPayloads[materialKey] ?? '');
        const bindingName =
            iniBindings['_BaseMap'] ?? iniBindings['_BaseColorMap'] ??
            effmatBindings['_BaseMap'] ?? effmatBindings['_BaseColorMap'];
        if (!bindingName) return null;
        const textureSection = this.textures[bindingName];
        if (!textureSection?.dds) return null;
        return this.resolveTexture(textureSection.dds, textureSection.linear);
    }

    /**
     * Material array for a part mesh. Submesh groups index materials by
     * slot; V1 assigns one material per part and repeats it across slots.
     */
    async materialsForPart(
        partName: string,
        materialKey: string,
        section: MaterialSection | undefined,
        slotCount: number,
    ): Promise<THREE.Material[]> {
        const cacheKey = `${partName}|${materialKey}`;
        const cached = this.materialCache.get(cacheKey);
        if (cached) {
            return Array(Math.max(1, slotCount)).fill(cached);
        }
        const albedo = await this.albedoFor(materialKey, section);
        const ramp = await this.rampFor(materialKey);
        let material: THREE.MeshStandardMaterial | THREE.MeshToonMaterial;
        if (ramp) {
            // V3 slice: MeshToonMaterial with the game's own diffuse ramp as
            // gradientMap. The RD textures are laid out with cosine remap on
            // x (appendix C.2 t5), which matches three's dotNL sampling axis.
            const toon = new THREE.MeshToonMaterial({
                color: 0xffffff,
                gradientMap: ramp,
                side: THREE.DoubleSide,
            });
            material = toon;
        } else {
            material = new THREE.MeshStandardMaterial({
                color: 0xffffff,
                roughness: 0.8,
                metalness: 0.02,
                side: THREE.DoubleSide,
            });
        }
        if (albedo) {
            material.map = albedo;
            material.color.set(0xffffff);
        } else {
            material.color.set(0xbfc6d4);
        }
        this.materialCache.set(cacheKey, material);
        return Array(Math.max(1, slotCount)).fill(material);
    }
}
