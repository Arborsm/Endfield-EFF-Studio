import * as THREE from 'three';
import { studioFileUrl } from '../files/studioFileUrl';
export interface Emitter { mount: string; position: number[]; rotation: number[]; rate: number; lifetime: number[]; radius: number; size: number; sprite: string; alpha: number[][]; scale: { mul?: number; max?: number[][] } }
function curve(keys: number[][], t: number, fallback: number) {
  if (!keys.length) {
    return fallback;
  }
  let i = 1;
  while (i < keys.length && keys[i][0] < t) {
    i++;
  }
  if (i === keys.length) {
    return keys[i - 1][1];
  }
  const a = keys[i - 1], b = keys[i];
  return THREE.MathUtils.lerp(a[1], b[1], THREE.MathUtils.clamp((t - a[0]) / (b[0] - a[0] || 1), 0, 1));
}
export class PotentialParticles {
  private emitters: { attachment: THREE.Group; sprites: THREE.Sprite[]; spec: Emitter; texture: THREE.Texture | null }[] = [];
  constructor(root: THREE.Object3D, rootId: string, specs: Emitter[]) {
    for (const spec of specs) {
      const bone = root.getObjectByName(spec.mount);
      if (!bone || !(spec.rate > 0)) {
        continue;
      }
      const attachment = new THREE.Group();
      attachment.name = 'potential:' + spec.mount;
      attachment.position.fromArray(spec.position);
      attachment.quaternion.fromArray(spec.rotation);
      bone.add(attachment);
      const texture = spec.sprite ? new THREE.TextureLoader().load(studioFileUrl(rootId, spec.sprite)) : null;
      const sprites = Array.from({ length: Math.max(1, Math.min(64, Math.ceil(spec.rate * spec.lifetime[1]) + 1)) }, () => {
        const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
        attachment.add(sprite);
        return sprite;
      });
      this.emitters.push({ attachment, sprites, spec, texture });
    }
  }
  update(time: number) {
    for (const { sprites, spec } of this.emitters) {
      const born = Math.floor(time * spec.rate);
      sprites.forEach((s, i) => {
        const id = born - i, age = time - id / spec.rate, seed = Math.sin(id * 78.233 + spec.rotation[2]) * 43758.5453;
        const random = seed - Math.floor(seed), life = THREE.MathUtils.lerp(spec.lifetime[0], spec.lifetime[1], random);
        s.visible = id >= 0 && age < life;
        if (!s.visible) {
          return;
        }
        const t = age / life, angle = id * 2.39996;
        s.position.set(Math.cos(angle) * spec.radius * random, age * 0.04, Math.sin(angle) * spec.radius * random);
        s.scale.setScalar(spec.size * (spec.scale.mul || 1) * curve(spec.scale.max || [], t, 1));
        s.material.opacity = curve(spec.alpha, t, 1);
        s.material.rotation = angle;
      });
    }
  }
  dispose() {
    for (const e of this.emitters) {
      e.attachment.removeFromParent();
      e.texture?.dispose();
      for (const s of e.sprites) {
        s.material.dispose();
      }
    }
  }
}
