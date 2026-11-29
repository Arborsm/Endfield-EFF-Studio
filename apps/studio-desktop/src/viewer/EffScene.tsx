/**
 * EffScene: three.js canvas rendering the loaded package parts.
 * Visibility is driven externally by evaluated part states.
 */
import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { ViewerAnimator } from './animation';

export interface ScenePart {
    name: string;
    geometry: THREE.BufferGeometry;
    materialSlotCount: number;
    materials?: THREE.Material[];
    skeleton?: THREE.Skeleton;
    skeletonRoot?: THREE.Bone;
    morphNames?: string[];
}

export interface EffSceneHandle {
    setPartVisible: (name: string, visible: boolean) => void;
    screenshot: () => string | null;
    fitView: () => void;
    playClip: (clip: THREE.AnimationClip, loop: boolean) => void;
    stopClip: () => void;
}

export function EffScene({
    parts,
    materials,
    onReady,
}: {
    parts: ScenePart[];
    materials: THREE.Material[];
    onReady: (handle: EffSceneHandle) => void;
}) {
    const mountRef = useRef<HTMLDivElement>(null);
    const stateRef = useRef<{
        scene: THREE.Scene;
        camera: THREE.PerspectiveCamera;
        renderer: THREE.WebGLRenderer;
        controls: OrbitControls;
        meshes: Map<string, THREE.Mesh>;
        skeletonRootRef?: THREE.Bone;
    } | null>(null);

    useEffect(() => {
        const mount = mountRef.current;
        if (!mount) return;

        const scene = new THREE.Scene();
        scene.background = new THREE.Color(0x1b1d22);
        const camera = new THREE.PerspectiveCamera(45, 1, 0.01, 200);
        camera.position.set(0, 1.2, 2.4);
        const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
        renderer.setPixelRatio(window.devicePixelRatio);
        mount.appendChild(renderer.domElement);

        const controls = new OrbitControls(camera, renderer.domElement);
        controls.target.set(0, 0.9, 0);
        controls.enableDamping = true;

        const hemi = new THREE.HemisphereLight(0xffffff, 0x3a3f4a, 1.1);
        scene.add(hemi);
        const key = new THREE.DirectionalLight(0xffffff, 1.6);
        key.position.set(2, 4, 3);
        scene.add(key);
        const fill = new THREE.DirectionalLight(0xcfd8ff, 0.5);
        fill.position.set(-3, 1.5, -2);
        scene.add(fill);
        const grid = new THREE.GridHelper(4, 16, 0x333a45, 0x262b33);
        grid.position.y = -0.001;
        scene.add(grid);

        const meshes = new Map<string, THREE.Mesh>();
        const animator = new ViewerAnimator();
        const disposeScene = () => {
            animator.stop();
            for (const mesh of meshes.values()) {
                scene.remove(mesh);
                mesh.geometry.dispose();
            }
            meshes.clear();
        };

        stateRef.current = { scene, camera, renderer, controls, meshes };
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

        let raf = 0;
        const tick = () => {
            animator.update();
            controls.update();
            renderer.render(scene, camera);
            raf = requestAnimationFrame(tick);
        };
        tick();

        onReady({
            setPartVisible: (name, visible) => {
                const mesh = meshes.get(name);
                if (mesh) mesh.visible = visible;
            },
            screenshot: () => {
                try {
                    renderer.render(scene, camera);
                    return renderer.domElement.toDataURL('image/png');
                } catch {
                    return null;
                }
            },
            playClip: (clip, loop) => {
                const state = stateRef.current;
                if (!state) return;
                const rootBone = state.skeletonRootRef ?? scene;
                animator.attach(rootBone);
                animator.play(clip, loop);
            },
            stopClip: () => animator.stop(),
            fitView: () => {
                const box = new THREE.Box3();
                for (const mesh of meshes.values()) {
                    if (mesh.visible) box.expandByObject(mesh);
                }
                if (box.isEmpty()) return;
                const center = box.getCenter(new THREE.Vector3());
                const size = box.getSize(new THREE.Vector3()).length();
                controls.target.copy(center);
                const distance = Math.max(size * 0.9, 0.5);
                camera.position.copy(center).add(new THREE.Vector3(distance * 0.4, distance * 0.5, distance));
                camera.near = distance / 100;
                camera.far = distance * 10;
                camera.updateProjectionMatrix();
            },
        });

        return () => {
            cancelAnimationFrame(raf);
            observer.disconnect();
            disposeScene();
            controls.dispose();
            renderer.dispose();
            mount.removeChild(renderer.domElement);
            stateRef.current = null;
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    // Rebuild meshes when the part list changes.
    useEffect(() => {
        const state = stateRef.current;
        if (!state) return;
        for (const mesh of state.meshes.values()) {
            state.scene.remove(mesh);
        }
        state.meshes.clear();
        let skeletonRoot: THREE.Bone | null = null;
        for (const part of parts) {
            let mesh: THREE.Mesh;
            if (part.skeleton) {
                const skinned = new THREE.SkinnedMesh(part.geometry, part.materials ?? materials);
                // The skeleton root must enter the scene graph or bone
                // matrixWorld never updates (bones stay at identity and the
                // mesh renders mangled). bones[0] is a PALETTE bone — often a
                // leaf — so the shared hierarchy root is passed separately.
                const root = part.skeletonRoot;
                if (root && skeletonRoot == null) {
                    if (root.parent) root.parent.remove(root);
                    state.scene.add(root);
                    skeletonRoot = root;
                    stateRef.current!.skeletonRootRef = root;
                }
                skinned.bind(part.skeleton, new THREE.Matrix4());
                mesh = skinned;
            } else {
                mesh = new THREE.Mesh(part.geometry, part.materials ?? materials);
            }
            if (part.morphNames?.length) {
                (mesh as unknown as { morphTargetsRelative: boolean }).morphTargetsRelative = true;
            }
            mesh.name = part.name;
            state.scene.add(mesh);
            state.meshes.set(part.name, mesh);
        }
    }, [parts, materials]);

    return <div ref={mountRef} style={{ width: '100%', height: '100%', minHeight: 420 }} />;
}
