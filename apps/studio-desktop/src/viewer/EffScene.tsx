/**
 * EffScene: full-bleed Warfarin/Nahida three.js studio stage.
 * Renders loaded EFF parts + synchronized EFMI clip-space outline hulls +
 * eye-through-hair overlay pass, directional shadow map + ground shadow disc,
 * floor rings, optional grid, camera framing presets, turntable rotation,
 * animation playback, and 1x/2x screenshot capture.
 */
import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { ViewerAnimator, type PlaybackState } from './animation';
import { FaceExpressionRig, type WarfarinFaceRigData } from './faceRig';
import {
    applyShadingConfig,
    computeLightDirection,
    createEffOutlineMaterial,
    DEFAULT_SHADING_CONFIG,
    measureEfmiFaceAxes,
    updateEffToonFrame,
    type EffLighting,
    type EffShadingConfig,
} from './effToonMaterial';

export interface ScenePart {
    name: string;
    geometry: THREE.BufferGeometry;
    materialSlotCount: number;
    materials?: THREE.Material[];
    skeleton?: THREE.Skeleton;
    skeletonRoot?: THREE.Bone;
    /** 0 is the character package; positive indices are companion packages. */
    packageIndex?: number;
    morphNames?: string[];
    defaultVisible?: boolean;
}

export interface PerfStats {
    frameAvgMs: number;
    frameP95Ms: number;
    fps: number;
    drawCalls: number;
    triangles: number;
    geometries: number;
    textures: number;
    programs: number;
    width: number;
    height: number;
    dpr: number;
}

export type CameraPreset = 'full' | 'upper' | 'face' | 'back' | 'left' | 'right';

export interface StageOptions {
    studioLight: boolean;
    showFloorRings: boolean;
    showGroundShadow: boolean;
    showGrid: boolean;
    backgroundCss?: string;
}

export interface EffSceneHandle {
    setPartVisible: (name: string, visible: boolean) => void;
    setMorphInfluence: (name: string, value: number) => void;
    resetMorphs: () => void;
    setShadingConfig: (cfg: EffShadingConfig) => void;
    setStageOptions: (opts: StageOptions) => void;
    setFov: (fov: number) => void;
    setCameraLocked: (locked: boolean) => void;
    setTurntable: (enabled: boolean, speed?: number) => void;
    setCameraPreset: (preset: CameraPreset) => void;
    fitView: () => void;
    screenshot: (backgroundCss?: string, scale?: 1 | 2) => string | null;
    playClip: (clip: THREE.AnimationClip, loop: boolean) => void;
    stopClip: () => void;
    togglePause: () => boolean;
    seekClip: (seconds: number) => void;
    setTimeScale: (scale: number) => void;
    setLoop: (loop: boolean) => void;
    setFaceRigData: (data: WarfarinFaceRigData | null) => number;
    setExpression: (name: string | null) => void;
    setAutoBlink: (enabled: boolean) => void;
    setFollowClipFace: (enabled: boolean) => void;
    setClipFaceAnim: (animName: string | null) => void;
    setCompanionClip: (clip: THREE.AnimationClip | null, loop?: boolean) => void;
}

function createFloorRingsTexture(lightMode: boolean): THREE.CanvasTexture {
    const size = 1024;
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext('2d')!;
    const cx = size / 2;
    const cy = size / 2;

    const bgGrad = ctx.createRadialGradient(cx, cy, 40, cx, cy, size * 0.49);
    if (lightMode) {
        bgGrad.addColorStop(0, 'rgba(255, 255, 255, 0.34)');
        bgGrad.addColorStop(0.55, 'rgba(225, 230, 238, 0.16)');
        bgGrad.addColorStop(1, 'rgba(225, 230, 238, 0)');
    } else {
        bgGrad.addColorStop(0, 'rgba(56, 68, 92, 0.28)');
        bgGrad.addColorStop(0.55, 'rgba(30, 36, 48, 0.14)');
        bgGrad.addColorStop(1, 'rgba(20, 24, 32, 0)');
    }
    ctx.fillStyle = bgGrad;
    ctx.fillRect(0, 0, size, size);

    ctx.strokeStyle = lightMode ? 'rgba(255, 255, 255, 0.65)' : 'rgba(148, 163, 184, 0.22)';
    ctx.lineWidth = 1.6;
    for (const r of [size * 0.17, size * 0.29, size * 0.42]) {
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.stroke();
    }

    const tex = new THREE.CanvasTexture(canvas);
    tex.needsUpdate = true;
    return tex;
}

function createContactShadowTexture(): THREE.CanvasTexture {
    const size = 256;
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext('2d')!;
    const cx = size / 2;
    const grad = ctx.createRadialGradient(cx, cx, 8, cx, cx, cx);
    grad.addColorStop(0, 'rgba(15, 23, 42, 0.40)');
    grad.addColorStop(0.45, 'rgba(15, 23, 42, 0.16)');
    grad.addColorStop(1, 'rgba(15, 23, 42, 0)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, size, size);
    const tex = new THREE.CanvasTexture(canvas);
    tex.needsUpdate = true;
    return tex;
}

export function EffScene({
    parts,
    materials,
    onReady,
    onStats,
    onPlayback,
}: {
    parts: ScenePart[];
    materials: THREE.Material[];
    onReady: (handle: EffSceneHandle) => void;
    onStats?: (stats: PerfStats) => void;
    onPlayback?: (state: PlaybackState) => void;
}) {
    const mountRef = useRef<HTMLDivElement>(null);
    const onStatsRef = useRef(onStats);
    const onPlaybackRef = useRef(onPlayback);
    onStatsRef.current = onStats;
    onPlaybackRef.current = onPlayback;

    const stateRef = useRef<{
        scene: THREE.Scene;
        camera: THREE.PerspectiveCamera;
        renderer: THREE.WebGLRenderer;
        controls: OrbitControls;
        shadowLight: THREE.DirectionalLight;
        shadowPlane: THREE.Mesh;
        meshes: Map<string, THREE.Mesh>;
        outlines: Map<string, THREE.Mesh>;
        eyeOverlays: Map<string, THREE.Mesh>;
        partVisibility: Map<string, boolean>;
        skeletonRootRef?: THREE.Bone;
        companionSkeletonRootRef?: THREE.Bone;
        faceAxes: {
            bone: THREE.Bone;
            restInverse: THREE.Matrix4;
            forward0: THREE.Vector3;
            right0: THREE.Vector3;
            forward: THREE.Vector3;
            right: THREE.Vector3;
            delta: THREE.Matrix4;
        } | null;
        faceRigData: WarfarinFaceRigData | null;
        faceRig: FaceExpressionRig | null;
        shading: EffShadingConfig;
        stage: StageOptions;
        floorMesh: THREE.Mesh;
        shadowMesh: THREE.Mesh;
        grid: THREE.GridHelper;
        floorLightTex: THREE.CanvasTexture;
        floorDarkTex: THREE.CanvasTexture;
        turntable: boolean;
        turntableSpeed: number;
    } | null>(null);

    useEffect(() => {
        const mount = mountRef.current;
        if (!mount) return;

        const scene = new THREE.Scene();
        const camera = new THREE.PerspectiveCamera(20, 1, 0.01, 200);
        camera.position.set(0.9, 1.35, 4.7);

        const renderer = new THREE.WebGLRenderer({
            alpha: true,
            antialias: true,
            preserveDrawingBuffer: true,
        });
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        renderer.outputColorSpace = THREE.SRGBColorSpace;
        renderer.setClearColor(0x000000, 0);
        renderer.shadowMap.enabled = true;
        renderer.shadowMap.type = THREE.PCFSoftShadowMap;
        mount.appendChild(renderer.domElement);

        const controls = new OrbitControls(camera, renderer.domElement);
        controls.target.set(0, 0.9, 0);
        controls.enableDamping = true;
        controls.dampingFactor = 0.08;

        const hemi = new THREE.HemisphereLight(0xffffff, 0x3a3f4a, 1.15);
        scene.add(hemi);
        const shadowLight = new THREE.DirectionalLight(0xffffff, 1.4);
        shadowLight.position.set(2, 4, 3);
        shadowLight.castShadow = true;
        shadowLight.shadow.mapSize.set(1024, 1024);
        shadowLight.shadow.camera.near = 0.2;
        shadowLight.shadow.camera.far = 12;
        const d = 1.6;
        shadowLight.shadow.camera.left = -d;
        shadowLight.shadow.camera.right = d;
        shadowLight.shadow.camera.top = d;
        shadowLight.shadow.camera.bottom = -d;
        shadowLight.shadow.bias = -0.0005;
        scene.add(shadowLight);
        const fill = new THREE.DirectionalLight(0xcfd8ff, 0.5);
        fill.position.set(-3, 1.5, -2);
        scene.add(fill);

        const floorLightTex = createFloorRingsTexture(true);
        const floorDarkTex = createFloorRingsTexture(false);
        const floorGeo = new THREE.PlaneGeometry(5.5, 5.5);
        floorGeo.rotateX(-Math.PI / 2);
        const floorMat = new THREE.MeshBasicMaterial({
            map: floorLightTex,
            transparent: true,
            depthWrite: false,
        });
        const floorMesh = new THREE.Mesh(floorGeo, floorMat);
        floorMesh.position.y = 0.0005;
        scene.add(floorMesh);

        const shadowPlaneGeo = new THREE.PlaneGeometry(4.5, 4.5);
        shadowPlaneGeo.rotateX(-Math.PI / 2);
        const shadowPlaneMat = new THREE.ShadowMaterial({ opacity: 0.22 });
        const shadowPlane = new THREE.Mesh(shadowPlaneGeo, shadowPlaneMat);
        shadowPlane.position.y = 0.0008;
        shadowPlane.receiveShadow = true;
        scene.add(shadowPlane);

        const shadowTex = createContactShadowTexture();
        const shadowGeo = new THREE.PlaneGeometry(1.5, 1.5);
        shadowGeo.rotateX(-Math.PI / 2);
        const shadowMat = new THREE.MeshBasicMaterial({
            map: shadowTex,
            transparent: true,
            depthWrite: false,
        });
        const shadowMesh = new THREE.Mesh(shadowGeo, shadowMat);
        shadowMesh.position.y = 0.0012;
        scene.add(shadowMesh);

        const grid = new THREE.GridHelper(4, 16, 0x64748b, 0x475569);
        grid.position.y = -0.001;
        grid.visible = false;
        scene.add(grid);

        const meshes = new Map<string, THREE.Mesh>();
        const outlines = new Map<string, THREE.Mesh>();
        const eyeOverlays = new Map<string, THREE.Mesh>();
        const partVisibility = new Map<string, boolean>();
        const animator = new ViewerAnimator();
        let companionMixer: THREE.AnimationMixer | null = null;
        let companionAction: THREE.AnimationAction | null = null;
        let companionLoop = true;

        const shading: EffShadingConfig = { ...DEFAULT_SHADING_CONFIG };
        const stage: StageOptions = {
            studioLight: true,
            showFloorRings: true,
            showGroundShadow: true,
            showGrid: false,
        };

        stateRef.current = {
            scene,
            camera,
            renderer,
            controls,
            shadowLight,
            shadowPlane,
            meshes,
            outlines,
            eyeOverlays,
            partVisibility,
            faceAxes: null,
            faceRigData: null,
            faceRig: null,
            shading,
            stage,
            floorMesh,
            shadowMesh,
            grid,
            floorLightTex,
            floorDarkTex,
            turntable: false,
            turntableSpeed: 0.6,
        };
        (window as unknown as { __effScene: unknown }).__effScene = { scene, meshes };

        const resize = () => {
            const width = mount.clientWidth || 1;
            const height = mount.clientHeight || 1;
            camera.aspect = width / height;
            camera.updateProjectionMatrix();
            renderer.setSize(width, height);
        };
        resize();
        const observer = new ResizeObserver(resize);
        observer.observe(mount);

        const computeBounds = () => {
            const box = new THREE.Box3();
            for (const mesh of meshes.values()) {
                if (mesh.visible) box.expandByObject(mesh);
            }
            return box;
        };

        const applyPreset = (preset: CameraPreset) => {
            const box = computeBounds();
            if (box.isEmpty()) return;
            const center = box.getCenter(new THREE.Vector3());
            const sizeVec = box.getSize(new THREE.Vector3());
            const height = Math.max(sizeVec.y, 0.4);
            const halfFov = Math.max(THREE.MathUtils.degToRad(camera.fov * 0.5), 0.01);
            const verticalDist = (height * 1.12) / (2 * Math.tan(halfFov));
            const horizontalDist = (Math.max(sizeVec.x, 0.2) * 1.12) / (2 * Math.tan(halfFov) * Math.max(camera.aspect, 0.1));
            const dist = Math.max(verticalDist, horizontalDist, 0.6);

            let target = center.clone();
            let offset = new THREE.Vector3(dist * 0.25, height * 0.08, dist);
            if (preset === 'upper') {
                target = new THREE.Vector3(center.x, box.min.y + height * 0.68, center.z);
                offset = new THREE.Vector3(dist * 0.16, height * 0.05, dist * 0.56);
            } else if (preset === 'face') {
                target = new THREE.Vector3(center.x, box.min.y + height * 0.84, center.z);
                offset = new THREE.Vector3(dist * 0.08, height * 0.02, dist * 0.32);
            } else if (preset === 'back') {
                offset = new THREE.Vector3(-dist * 0.2, height * 0.08, -dist);
            } else if (preset === 'left') {
                offset = new THREE.Vector3(-dist, height * 0.08, dist * 0.15);
            } else if (preset === 'right') {
                offset = new THREE.Vector3(dist, height * 0.08, dist * 0.15);
            }

            controls.target.copy(target);
            camera.position.copy(target).add(offset);
            camera.near = Math.max(0.005, dist / 120);
            camera.far = Math.max(50, dist * 12);
            camera.updateProjectionMatrix();
            controls.update();
        };

        const frameTimes: number[] = [];
        let lastFrameAt = performance.now();
        let lastStatsPush = 0;
        let lastPlaybackPush = 0;
        let raf = 0;

        const tick = () => {
            const now = performance.now();
            const dt = now - lastFrameAt;
            lastFrameAt = now;
            frameTimes.push(dt);
            if (frameTimes.length > 60) frameTimes.shift();

            const st = stateRef.current;
            if (st) {
                animator.update();
                const playback = animator.getPlaybackState();
                if (companionAction && companionMixer) {
                    const clipDuration = companionAction.getClip().duration || 1;
                    const sourceTime = playback.active ? playback.currentTime : 0;
                    companionAction.time = companionLoop ? sourceTime % clipDuration : Math.min(sourceTime, clipDuration);
                    companionMixer.update(0);
                }
                if (st.faceRig) {
                    st.faceRig.update(dt / 1000, playback.active ? playback.currentTime : 0);
                }
                if (st.turntable && st.controls.enabled) {
                    const offset = st.camera.position.clone().sub(st.controls.target);
                    offset.applyAxisAngle(new THREE.Vector3(0, 1, 0), st.turntableSpeed * (dt / 1000));
                    st.camera.position.copy(st.controls.target).add(offset);
                }
                st.controls.update();

                const dpr = st.renderer.getPixelRatio();
                const vw = Math.max(1, (mount.clientWidth || 1) * dpr);
                const vh = Math.max(1, (mount.clientHeight || 1) * dpr);

                const lDir = computeLightDirection(st.camera, st.shading);
                st.shadowLight.position.copy(st.controls.target).addScaledVector(lDir, 4.5);
                st.shadowLight.target.position.copy(st.controls.target);
                st.shadowLight.target.updateMatrixWorld();

                if (st.faceAxes) {
                    const axes = st.faceAxes;
                    axes.bone.updateWorldMatrix(true, false);
                    axes.delta.copy(axes.bone.matrixWorld).multiply(axes.restInverse);
                    axes.forward.copy(axes.forward0).transformDirection(axes.delta).normalize();
                    axes.right.copy(axes.right0).transformDirection(axes.delta).normalize();
                }

                st.scene.traverse((obj) => {
                    const mesh = obj as THREE.Mesh;
                    if (mesh.isMesh) {
                        const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
                        for (const mat of mats) {
                            const shader = mat as THREE.ShaderMaterial;
                            if (st.faceAxes && shader.uniforms?.faceForward && shader.uniforms?.faceRight) {
                                shader.uniforms.faceForward.value.copy(st.faceAxes.forward);
                                shader.uniforms.faceRight.value.copy(st.faceAxes.right);
                            }
                            updateEffToonFrame(mat, st.camera, st.shading, vw, vh);
                        }
                    }
                });
                st.renderer.render(st.scene, st.camera);

                if (onStatsRef.current && now - lastStatsPush > 240) {
                    lastStatsPush = now;
                    const sorted = [...frameTimes].sort((a, b) => a - b);
                    const avg = sorted.reduce((acc, v) => acc + v, 0) / Math.max(1, sorted.length);
                    const p95 = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))] ?? avg;
                    onStatsRef.current({
                        frameAvgMs: avg,
                        frameP95Ms: p95,
                        fps: avg > 0 ? Math.round(1000 / avg) : 0,
                        drawCalls: st.renderer.info.render.calls,
                        triangles: st.renderer.info.render.triangles,
                        geometries: st.renderer.info.memory.geometries,
                        textures: st.renderer.info.memory.textures,
                        programs: st.renderer.info.programs?.length ?? 0,
                        width: mount.clientWidth || 1,
                        height: mount.clientHeight || 1,
                        dpr,
                    });
                }

                if (onPlaybackRef.current && now - lastPlaybackPush > 66) {
                    lastPlaybackPush = now;
                    onPlaybackRef.current(animator.getPlaybackState());
                }
            }
            raf = requestAnimationFrame(tick);
        };
        tick();

        onReady({
            setPartVisible: (name, visible) => {
                const st = stateRef.current;
                if (!st) return;
                st.partVisibility.set(name, visible);
                const mesh = st.meshes.get(name);
                if (mesh) mesh.visible = visible;
                const outline = st.outlines.get(name);
                if (outline) outline.visible = visible && st.shading.outlineEnabled;
                const overlay = st.eyeOverlays.get(name);
                if (overlay) overlay.visible = visible && st.shading.eyeThroughHair;
            },
            setMorphInfluence: (name, value) => {
                const st = stateRef.current;
                if (!st) return;
                for (const mesh of st.meshes.values()) {
                    const idx = mesh.morphTargetDictionary?.[name];
                    if (idx !== undefined && mesh.morphTargetInfluences) {
                        mesh.morphTargetInfluences[idx] = value;
                    }
                }
            },
            resetMorphs: () => {
                const st = stateRef.current;
                if (!st) return;
                for (const mesh of st.meshes.values()) {
                    if (mesh.morphTargetInfluences) mesh.morphTargetInfluences.fill(0);
                }
            },
            setShadingConfig: (cfg) => {
                const st = stateRef.current;
                if (!st) return;
                st.shading = { ...cfg };
                for (const [partName, mesh] of st.meshes) {
                    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
                    for (const mat of mats) applyShadingConfig(mat, cfg);
                    const partVis = st.partVisibility.get(partName) ?? mesh.visible;
                    const outline = st.outlines.get(partName);
                    if (outline) {
                        outline.visible = partVis && cfg.outlineEnabled;
                        const oMats = Array.isArray(outline.material) ? outline.material : [outline.material];
                        for (const mat of oMats) applyShadingConfig(mat, cfg);
                    }
                    const overlay = st.eyeOverlays.get(partName);
                    if (overlay) {
                        overlay.visible = partVis && cfg.eyeThroughHair;
                        const eMats = Array.isArray(overlay.material) ? overlay.material : [overlay.material];
                        for (const mat of eMats) applyShadingConfig(mat, cfg);
                    }
                }
            },
            setStageOptions: (opts) => {
                const st = stateRef.current;
                if (!st) return;
                st.stage = { ...opts };
                st.floorMesh.visible = opts.showFloorRings;
                (st.floorMesh.material as THREE.MeshBasicMaterial).map = opts.studioLight
                    ? st.floorLightTex
                    : st.floorDarkTex;
                (st.floorMesh.material as THREE.MeshBasicMaterial).needsUpdate = true;
                st.shadowMesh.visible = opts.showGroundShadow;
                st.shadowPlane.visible = opts.showGroundShadow;
                st.grid.visible = opts.showGrid;
            },
            setFov: (fov) => {
                const st = stateRef.current;
                if (!st) return;
                st.camera.fov = Math.max(12, Math.min(85, fov));
                st.camera.updateProjectionMatrix();
            },
            setCameraLocked: (locked) => {
                const st = stateRef.current;
                if (st) st.controls.enabled = !locked;
            },
            setTurntable: (enabled, speed = 0.6) => {
                const st = stateRef.current;
                if (!st) return;
                st.turntable = enabled;
                st.turntableSpeed = speed;
            },
            setCameraPreset: applyPreset,
            fitView: () => applyPreset('full'),
            screenshot: (backgroundCss, scale = 1) => {
                const st = stateRef.current;
                if (!st) return null;
                const origDpr = st.renderer.getPixelRatio();
                const width = mount.clientWidth || 1;
                const height = mount.clientHeight || 1;
                try {
                    if (scale > 1) {
                        st.renderer.setPixelRatio(Math.min(origDpr * scale, 4));
                        st.renderer.setSize(width, height, false);
                    }
                    st.renderer.render(st.scene, st.camera);
                    const glCanvas = st.renderer.domElement;
                    if (!backgroundCss) return glCanvas.toDataURL('image/png');
                    const out = document.createElement('canvas');
                    out.width = glCanvas.width;
                    out.height = glCanvas.height;
                    const ctx = out.getContext('2d');
                    if (!ctx) return glCanvas.toDataURL('image/png');
                    if (backgroundCss.startsWith('linear-gradient') || backgroundCss.startsWith('radial-gradient')) {
                        const grad = ctx.createLinearGradient(0, 0, 0, out.height);
                        if (st.stage.studioLight) {
                            grad.addColorStop(0, '#D4D6DC');
                            grad.addColorStop(0.65, '#ECEEF2');
                            grad.addColorStop(1, '#CFD3DA');
                        } else {
                            grad.addColorStop(0, '#141820');
                            grad.addColorStop(0.65, '#1D222D');
                            grad.addColorStop(1, '#12151C');
                        }
                        ctx.fillStyle = grad;
                    } else {
                        ctx.fillStyle = backgroundCss;
                    }
                    ctx.fillRect(0, 0, out.width, out.height);
                    ctx.drawImage(glCanvas, 0, 0);
                    return out.toDataURL('image/png');
                } catch {
                    return null;
                } finally {
                    if (scale > 1) {
                        st.renderer.setPixelRatio(origDpr);
                        st.renderer.setSize(width, height, false);
                    }
                }
            },
            playClip: (clip, loop) => {
                const st = stateRef.current;
                if (!st) return;
                const rootBone = st.skeletonRootRef ?? st.scene;
                animator.attach(rootBone);
                animator.play(clip, loop);
                onPlaybackRef.current?.(animator.getPlaybackState());
            },
            stopClip: () => {
                animator.stop();
                onPlaybackRef.current?.(animator.getPlaybackState());
            },
            togglePause: () => {
                const playing = animator.togglePause();
                onPlaybackRef.current?.(animator.getPlaybackState());
                return playing;
            },
            seekClip: (seconds) => {
                animator.seek(seconds);
                onPlaybackRef.current?.(animator.getPlaybackState());
            },
            setTimeScale: (scale) => {
                animator.setTimeScale(scale);
                onPlaybackRef.current?.(animator.getPlaybackState());
            },
            setLoop: (loop) => {
                animator.setLoop(loop);
                onPlaybackRef.current?.(animator.getPlaybackState());
            },
            setFaceRigData: (data) => {
                const st = stateRef.current;
                if (!st) return 0;
                st.faceRig?.dispose();
                st.faceRig = null;
                st.faceRigData = data;
                if (data && st.skeletonRootRef) {
                    st.faceRig = new FaceExpressionRig(data, st.skeletonRootRef);
                    return st.faceRig.matchedBoneCount;
                }
                return 0;
            },
            setExpression: (name) => {
                stateRef.current?.faceRig?.setPickedExpression(name);
            },
            setAutoBlink: (enabled) => {
                stateRef.current?.faceRig?.setAutoBlink(enabled);
            },
            setFollowClipFace: (enabled) => {
                stateRef.current?.faceRig?.setFollowClipFace(enabled);
            },
            setClipFaceAnim: (animName) => {
                stateRef.current?.faceRig?.setClipFaceAnim(animName);
            },
            setCompanionClip: (clip, loop = true) => {
                const st = stateRef.current;
                companionMixer = null;
                companionAction = null;
                companionLoop = loop;
                const companionRoot = st?.companionSkeletonRootRef;
                if (!st || !clip || !companionRoot) return;
                // Companion packages have their own skeleton root. Warfarin clips
                // also contain a `Root` node, but that transform is identity for
                // the ability-entity rigs and is filtered defensively.
                const tracks = clip.tracks.filter((track) => !track.name.startsWith('Root.'));
                if (!tracks.length) return;
                const branchClip = new THREE.AnimationClip(`${clip.name}:companion`, clip.duration, tracks);
                companionMixer = new THREE.AnimationMixer(companionRoot);
                companionAction = companionMixer.clipAction(branchClip);
                companionAction.setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
                companionAction.clampWhenFinished = true;
                companionAction.play();
            },
        });

        return () => {
            cancelAnimationFrame(raf);
            observer.disconnect();
            animator.stop();
            stateRef.current?.faceRig?.dispose();
            for (const mesh of meshes.values()) {
                scene.remove(mesh);
                mesh.geometry.dispose();
            }
            for (const outline of outlines.values()) scene.remove(outline);
            for (const overlay of eyeOverlays.values()) scene.remove(overlay);
            meshes.clear();
            outlines.clear();
            eyeOverlays.clear();
            floorGeo.dispose();
            floorMat.dispose();
            floorLightTex.dispose();
            floorDarkTex.dispose();
            shadowPlaneGeo.dispose();
            shadowPlaneMat.dispose();
            shadowGeo.dispose();
            shadowMat.dispose();
            shadowTex.dispose();
            controls.dispose();
            renderer.dispose();
            mount.removeChild(renderer.domElement);
            stateRef.current = null;
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    // Rebuild meshes + outline hulls + eye-through-hair overlays when part list changes.
    useEffect(() => {
        const st = stateRef.current;
        if (!st) return;
        for (const mesh of st.meshes.values()) st.scene.remove(mesh);
        for (const outline of st.outlines.values()) {
            st.scene.remove(outline);
            const oMats = Array.isArray(outline.material) ? outline.material : [outline.material];
            for (const m of oMats) m.dispose();
        }
        for (const overlay of st.eyeOverlays.values()) {
            st.scene.remove(overlay);
            const eMats = Array.isArray(overlay.material) ? overlay.material : [overlay.material];
            for (const m of eMats) m.dispose();
        }
        st.meshes.clear();
        st.outlines.clear();
        st.eyeOverlays.clear();
        st.partVisibility.clear();
        st.faceRig?.dispose();
        st.faceRig = null;
        st.skeletonRootRef = undefined;
        st.companionSkeletonRootRef = undefined;
        st.faceAxes = null;
        const addedSkeletonRoots = new Set<THREE.Bone>();

        for (const part of parts) {
            const partMats = part.materials ?? materials;
            let mesh: THREE.Mesh;
            if (part.skeleton) {
                const skinned = new THREE.SkinnedMesh(part.geometry, partMats);
                const root = part.skeletonRoot;
                if (root && !addedSkeletonRoots.has(root)) {
                    if (root.parent) root.parent.remove(root);
                    st.scene.add(root);
                    addedSkeletonRoots.add(root);
                    if ((part.packageIndex ?? 0) === 0) {
                        st.skeletonRootRef ??= root;
                    } else {
                        st.companionSkeletonRootRef ??= root;
                    }
                }
                skinned.bind(part.skeleton, new THREE.Matrix4());
                mesh = skinned;
            } else {
                mesh = new THREE.Mesh(part.geometry, partMats);
            }
            if (part.morphNames?.length) {
                (mesh as unknown as { morphTargetsRelative: boolean }).morphTargetsRelative = true;
                mesh.morphTargetDictionary = Object.fromEntries(part.morphNames.map((n, idx) => [n, idx]));
                mesh.morphTargetInfluences = new Array(part.morphNames.length).fill(0);
            }
            for (const mat of partMats) applyShadingConfig(mat, st.shading);
            const primaryMat = partMats[0];
            const initialVisible = part.defaultVisible !== false;
            mesh.castShadow = !primaryMat?.userData?.noCast;
            mesh.receiveShadow = false;
            mesh.renderOrder = primaryMat?.userData?.isOverlay ? 3 : primaryMat?.userData?.role === 'hairt' ? 2 : 0;
            mesh.name = part.name;
            mesh.visible = initialVisible;
            st.scene.add(mesh);
            st.meshes.set(part.name, mesh);
            st.partVisibility.set(part.name, initialVisible);

            // Outline hull: skip hairt / eye / brow / shadow-overlay / noCast parts
            const skipOutline = Boolean(primaryMat?.userData?.noCast || primaryMat?.userData?.isOverlay);
            if (!skipOutline) {
                const outlineMats = partMats.map((m) =>
                    createEffOutlineMaterial({
                        diffuse: (m.userData?.diffuse as THREE.Texture | null) ?? null,
                        diffuseSrgb: m.userData?.diffuseSrgb !== false,
                        ramp: (m.userData?.ramp as THREE.Texture | null) ?? null,
                        outlineMask: (m.userData?.outlineMask as THREE.Texture | null) ?? null,
                        alphaCutoff: Number(m.userData?.alphaCutoff ?? 0),
                        role: m.userData?.role,
                        lighting: m.userData?.lighting as EffLighting | undefined,
                        width: st.shading.outlineWidth,
                        brightness: st.shading.outlineBrightness,
                        widthScale: Number(m.userData?.outlineWidthScale ?? 1.0),
                        brightnessScale: Number(m.userData?.outlineBrightnessScale ?? 1.0),
                        saturation: Number(m.userData?.outlineSaturation ?? 1.2),
                    }),
                );
                outlineMats.forEach((om) => applyShadingConfig(om, st.shading));
                let outlineMesh: THREE.Mesh;
                if (part.skeleton) {
                    const skinnedOutline = new THREE.SkinnedMesh(part.geometry, outlineMats);
                    skinnedOutline.bind(part.skeleton, new THREE.Matrix4());
                    outlineMesh = skinnedOutline;
                } else {
                    outlineMesh = new THREE.Mesh(part.geometry, outlineMats);
                }
                if (mesh.morphTargetInfluences) {
                    outlineMesh.morphTargetDictionary = mesh.morphTargetDictionary;
                    outlineMesh.morphTargetInfluences = mesh.morphTargetInfluences;
                    (outlineMesh as unknown as { morphTargetsRelative: boolean }).morphTargetsRelative = true;
                }
                outlineMesh.name = `${part.name}__outline`;
                outlineMesh.visible = initialVisible && st.shading.outlineEnabled;
                st.scene.add(outlineMesh);
                st.outlines.set(part.name, outlineMesh);
            }

            // Eye-Through-Hair overlay pass for iris/brow meshes
            const role = primaryMat?.userData?.role;
            if ((role === 'eye' || role === 'brow') && !primaryMat?.userData?.isOverlay) {
                const overlayMats = partMats.map((m) => {
                    const cloned = (m as THREE.ShaderMaterial).clone();
                    cloned.transparent = true;
                    cloned.depthWrite = false;
                    cloned.depthFunc = THREE.GreaterDepth;
                    if (cloned.uniforms?.roleOpacity) {
                        cloned.uniforms.roleOpacity.value = role === 'eye' ? 0.34 : 0.24;
                    }
                    cloned.userData = { ...m.userData };
                    return cloned;
                });
                let overlayMesh: THREE.Mesh;
                if (part.skeleton) {
                    const skinnedOverlay = new THREE.SkinnedMesh(part.geometry, overlayMats);
                    skinnedOverlay.bind(part.skeleton, new THREE.Matrix4());
                    overlayMesh = skinnedOverlay;
                } else {
                    overlayMesh = new THREE.Mesh(part.geometry, overlayMats);
                }
                if (mesh.morphTargetInfluences) {
                    overlayMesh.morphTargetDictionary = mesh.morphTargetDictionary;
                    overlayMesh.morphTargetInfluences = mesh.morphTargetInfluences;
                    (overlayMesh as unknown as { morphTargetsRelative: boolean }).morphTargetsRelative = true;
                }
                overlayMesh.renderOrder = 4;
                overlayMesh.name = `${part.name}__eyeoverlay`;
                overlayMesh.visible = initialVisible && st.shading.eyeThroughHair;
                st.scene.add(overlayMesh);
                st.eyeOverlays.set(part.name, overlayMesh);
            }
        }
        const facePart = parts.find((part) => {
            const mats = part.materials ?? materials;
            return mats.some((mat) => mat.userData?.role === 'face') && part.skeleton;
        });
        if (facePart?.skeleton) {
            const measured = measureEfmiFaceAxes(facePart.geometry);
            const head = facePart.skeleton.bones.find((bone) => /head/i.test(bone.name));
            if (measured && head) {
                head.updateWorldMatrix(true, false);
                st.faceAxes = {
                    bone: head,
                    restInverse: head.matrixWorld.clone().invert(),
                    forward0: measured.forward.clone().normalize(),
                    right0: measured.right.clone().normalize(),
                    forward: measured.forward.clone().normalize(),
                    right: measured.right.clone().normalize(),
                    delta: new THREE.Matrix4(),
                };
            }
        }

        if (st.faceRigData && st.skeletonRootRef) {
            st.faceRig = new FaceExpressionRig(st.faceRigData, st.skeletonRootRef);
        }
    }, [parts, materials]);

    return <div ref={mountRef} style={{ width: '100%', height: '100%' }} />;
}
