/**
 * Skeleton reconstruction from EFFMESH bone palettes.
 *
 * Facts verified against Lino author snapshots (2026-03):
 * - `bindposes` are INVERSE bind matrices in the game coordinate system,
 *   stored row-major for the row-vector convention `v' = v * M`
 *   (translation lives in the last ROW, DirectX style). Verified: inverting
 *   the Bip001_Head palette entry places the bone at z=1.47m in the z-up
 *   game frame — the anatomically correct head height — while reading the
 *   raw matrix as forward places it at x=1.47, which is impossible.
 * - `bone_paths` are `/`-separated hierarchy paths; parent path is the path
 *   minus its last segment. Several palette entries may share one bone only
 *   in theory — in practice paths are unique per mesh.
 * - Multiple meshes in one package reference the same shared skeleton; the
 *   viewer rebuilds one skeleton per package and maps each mesh's palette
 *   onto it by path.
 *
 * Coordinate conversion matches coords.ts: positions map as (x,y,z) ->
 * (-x, z, -y). For matrices this is the change of basis M' = C * M * C^-1
 * with C orthonormal (det -1, hence the winding reversal already applied to
 * geometry). Because the source matrices are row-vector, converting to
 * three.js column-vector storage also requires a transpose.
 */
import * as THREE from 'three';

// Change-of-basis matrix C for (x,y,z) -> (-x,z,-y), column-vector form.
const C = new THREE.Matrix4().set(
    -1, 0, 0, 0,
    0, 0, 1, 0,
    0, -1, 0, 0,
    0, 0, 0, 1,
);
const C_INV = C.clone().invert();

/** Convert one row-vector game-space inverse-bind matrix (16 floats,
 * row-major) into a three.js column-vector Matrix4 in converted space.
 * The same change-of-basis applies to inverse binds: v_bone = M*v_world in
 * game space becomes C*M*C^-1 in viewer space. */
export function convertBindMatrix(rowMajor16: ArrayLike<number>): THREE.Matrix4 {
    // The source array is row-major for a row-vector matrix (translation in
    // the last row). Reinterpreting the same flat array as column-major
    // storage IS the transpose into the column-vector convention: element
    // (r,c) of the column-vector matrix reads src[c*4+r], which is exactly
    // M_row(c,r) as required for M_col = M_row^T.
    const gameSpace = new THREE.Matrix4();
    gameSpace.elements = Array.from(rowMajor16) as unknown as THREE.Matrix4Tuple;
    // Change of basis into viewer space.
    return new THREE.Matrix4().multiplyMatrices(C, gameSpace).multiply(C_INV);
}

export interface RebuiltSkeleton {
    root: THREE.Bone;
    bones: THREE.Bone[];
    /** Map from full bone path to bone index in `bones`. */
    indexByPath: Map<string, number>;
    /** Inverse bind matrices indexed like `bones`. */
    inverseBinds: THREE.Matrix4[];
}

/**
 * Rebuild a shared skeleton from the union of one or more meshes' bone
 * palettes. Paths appearing in any mesh become bones; hierarchy is derived
 * from the path structure. Nodes referenced as parents but absent from all
 * palettes (e.g. `Root` itself) are created with identity-relative bind
 * transforms derived from their first child — in practice `Root` is the
 * identity node.
 */
export function rebuildSkeleton(palettes: Array<{ bonePaths: string[]; bindposes: ArrayLike<number>[] }>): RebuiltSkeleton {
    // Collect inverse bind matrices (viewer space) by path. First writer
    // wins; meshes sharing the skeleton agree on shared bones in practice.
    const invBindByPath = new Map<string, THREE.Matrix4>();
    for (const palette of palettes) {
        for (let i = 0; i < palette.bonePaths.length; i++) {
            const path = palette.bonePaths[i];
            const bind = palette.bindposes[i];
            if (!invBindByPath.has(path) && bind && bind.length === 16) {
                invBindByPath.set(path, convertBindMatrix(bind));
            }
        }
    }
    // Rest-pose bone world matrices are the inverses of the inverse binds.
    const worldByPath = new Map<string, THREE.Matrix4>();
    for (const [path, invBind] of invBindByPath) {
        worldByPath.set(path, invBind.clone().invert());
    }

    // Build the full node set including intermediate hierarchy nodes.
    const allPaths = new Set<string>();
    for (const path of worldByPath.keys()) {
        const segments = path.split('/');
        for (let i = 1; i <= segments.length; i++) {
            allPaths.add(segments.slice(0, i).join('/'));
        }
    }

    // Order so parents precede children.
    const ordered = [...allPaths].sort((a, b) => a.split('/').length - b.split('/').length || a.localeCompare(b));
    const bones: THREE.Bone[] = [];
    const indexByPath = new Map<string, number>();
    const inverseBinds: THREE.Matrix4[] = [];

    const worldOf = (path: string): THREE.Matrix4 => {
        const direct = worldByPath.get(path);
        if (direct) return direct;
        // Pass-through containers (e.g. `face_Head` under `Bip001_Head`) have
        // no inverse-bind matrix in mesh palettes; inherit the nearest bound
        // ancestor's world transform so child facial joints keep game-accurate
        // local rest poses.
        let cursor = path;
        while (cursor.includes('/')) {
            cursor = cursor.slice(0, cursor.lastIndexOf('/'));
            const ancestor = worldByPath.get(cursor);
            if (ancestor) return ancestor;
        }
        return new THREE.Matrix4();
    };

    const boneForPath = new Map<string, THREE.Bone>();
    for (const path of ordered) {
        const bone = new THREE.Bone();
        bone.name = path.split('/').pop() ?? path;
        indexByPath.set(path, bones.length);
        bones.push(bone);
        boneForPath.set(path, bone);
    }

    // Attach hierarchy and set local transforms from bind worlds.
    for (const path of ordered) {
        const bone = boneForPath.get(path)!;
        const slash = path.lastIndexOf('/');
        const parentPath = slash >= 0 ? path.slice(0, slash) : '';
        const parent = parentPath ? boneForPath.get(parentPath) : undefined;
        const world = worldOf(path);
        if (parent) {
            parent.add(bone);
            const parentWorld = worldOf(parentPath);
            const local = new THREE.Matrix4().copy(parentWorld).invert().multiply(world);
            local.decompose(bone.position, bone.quaternion, bone.scale);
        } else {
            localRootAttach(bone, world);
        }
        const invBind = invBindByPath.get(path);
        inverseBinds.push(invBind ? invBind.clone() : world.clone().invert());
    }

    for (const bone of bones) {
        bone.userData.effRest = {
            p: bone.position.clone(),
            q: bone.quaternion.clone(),
            s: bone.scale.clone(),
        };
    }

    const rootPath = ordered[0];
    return { root: boneForPath.get(rootPath)!, bones, indexByPath, inverseBinds };
}

function localRootAttach(bone: THREE.Bone, world: THREE.Matrix4): void {
    world.decompose(bone.position, bone.quaternion, bone.scale);
}

/**
 * Build a Skeleton for one mesh: remap its palette onto the shared skeleton
 * bones and pick the matching inverse bind matrices.
 */
export function skeletonForMesh(
    shared: RebuiltSkeleton,
    bonePaths: string[],
    bindposes?: ArrayLike<number>[],
): THREE.Skeleton {
    // Inverse binds are a property of the MESH/armature binding, never of
    // the shared skeleton (upstream: "belongs to the Mesh/armature binding,
    // never to the Armature resource"). Two meshes referencing the same bone
    // can legitimately carry different inverse binds, so each mesh converts
    // its own palette here; only the bone nodes are shared.
    const meshBones: THREE.Bone[] = [];
    const meshInverses: THREE.Matrix4[] = [];
    for (let i = 0; i < bonePaths.length; i++) {
        const path = bonePaths[i];
        const index = shared.indexByPath.get(path);
        if (index === undefined) {
            meshBones.push(shared.root);
            meshInverses.push(new THREE.Matrix4());
            continue;
        }
        meshBones.push(shared.bones[index]);
        const own = bindposes?.[i];
        meshInverses.push(own && own.length === 16 ? convertBindMatrix(own) : shared.inverseBinds[index].clone());
    }
    return new THREE.Skeleton(meshBones, meshInverses);
}
