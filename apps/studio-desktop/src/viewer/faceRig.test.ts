import { describe, expect, it } from 'vitest';
import * as THREE from 'three';
import { rebuildSkeleton } from './skeleton';
import { FaceExpressionRig, unityPoseToEffLocal, type WarfarinFaceRigData } from './faceRig';

function invBindFromWorld(pos: [number, number, number]): Float32Array {
    // Row-vector inverse bind translation in last row: -pos
    return new Float32Array([
        1, 0, 0, 0,
        0, 1, 0, 0,
        0, 0, 1, 0,
        -pos[0], -pos[1], -pos[2], 1,
    ]);
}

describe('skeleton pass-through & facial expression rig', () => {
    it('inherits ancestor world matrix for pass-through containers like face_Head', () => {
        const sk = rebuildSkeleton([
            {
                bonePaths: [
                    'Root/Bip001/Bip001_Head',
                    'Root/Bip001/Bip001_Head/face_Head/faceMdJawDnJoint',
                ],
                bindposes: [
                    invBindFromWorld([0, 0, 1.47]),
                    invBindFromWorld([0.04, 0, 1.40]),
                ],
            },
        ]);
        sk.root.updateMatrixWorld(true);
        const faceHead = sk.bones.find((b) => b.name === 'face_Head')!;
        expect(faceHead).toBeDefined();
        expect(faceHead.position.length()).toBeLessThan(1e-5);
        expect(Math.abs(faceHead.quaternion.w)).toBeGreaterThan(0.9999);
    });

    it('converts Unity-LH faceMdJawDnJoint pose into exact EFF local TRS', () => {
        const pos = new THREE.Vector3();
        const quat = new THREE.Quaternion();
        const scale = new THREE.Vector3();
        const scratch = { qz: new THREE.Quaternion(), qy: new THREE.Quaternion(), qx: new THREE.Quaternion() };

        // Verified against official chr_0035_liino faceMdJawDnJoint & eyeRt02Joint
        unityPoseToEffLocal([0.042731, 0.065167, 0, -17.607, -90, 0, 1, 1, 1], pos, quat, scale, scratch);
        expect(pos.x).toBeCloseTo(-0.042731, 4);
        expect(pos.y).toBeCloseTo(0, 4);
        expect(pos.z).toBeCloseTo(-0.065167, 4);
        expect(Math.abs(quat.x)).toBeCloseTo(0.10822, 3);
        expect(Math.abs(quat.y)).toBeCloseTo(0.10822, 3);
        expect(Math.abs(quat.z)).toBeCloseTo(0.69878, 3);
        expect(Math.abs(quat.w)).toBeCloseTo(0.69878, 3);
    });

    it('applies expression deltas, cross-fades cleanly, and restores on dispose', () => {
        const root = new THREE.Group();
        const jaw = new THREE.Bone();
        jaw.name = 'faceMdJawDnJoint';
        jaw.position.set(1, 2, 3);
        root.add(jaw);

        const data: WarfarinFaceRigData = {
            bones: ['faceMdJawDnJoint'],
            base: [[0, 0, 0, 0, 0, 0, 1, 1, 1]],
            ctrls: {
                smile_ctrl: [[0, -0.02, 0.01, 0, 5, 0, 0, 0, 0, 0]],
                blink_ctrl: [[0, 0, -0.005, 0, 0, 0, 0, 0, 0, 0]],
            },
            emotions: {
                normala: { parts: { mouth: [] }, blink: 'b0', interval: 0.2, range: 0, speed: 1 },
                happysquinta: { parts: { mouth: [['smile_ctrl', 1.0]] }, blink: 'b0', interval: 5, range: 0, speed: 1 },
            },
            blinks: {
                b0: { rate: 10, duration: 0.2, parts: { eyeL: [['blink_ctrl', [0, 1, 0]]] } },
            },
        };

        const rig = new FaceExpressionRig(data, root);
        expect(rig.matchedBoneCount).toBe(1);
        rig.setPickedExpression('happysquinta');
        for (let i = 0; i < 6; i++) rig.update(0.05, 0);
        // -(-0.02) = +0.02 in EFF X
        expect(jaw.position.x).toBeCloseTo(0.02, 4);
        expect(jaw.position.z).toBeCloseTo(-0.01, 4);
        expect(Number.isNaN(jaw.quaternion.w)).toBe(false);

        rig.dispose();
        expect(jaw.position.x).toBeCloseTo(1, 5);
        expect(jaw.position.y).toBeCloseTo(2, 5);
    });

    it('keeps the sampled clip pose until the user takes control of the expression', () => {
        const root = new THREE.Group();
        const jaw = new THREE.Bone();
        jaw.name = 'faceMdJawDnJoint';
        root.add(jaw);
        const rig = new FaceExpressionRig({
            bones: [jaw.name],
            base: [[0, 0, 0, 0, 0, 0, 1, 1, 1]],
            ctrls: { smile: [[0, -0.02, 0, 0, 0, 0, 0, 0, 0, 0]] },
            emotions: {
                normala: { parts: {} },
                happy: { parts: { mouth: [['smile', 1]] } },
            },
        }, root);
        jaw.position.set(0.1, 0.2, 0.3);
        rig.update(1 / 60, 2.4, true);
        expect(jaw.position.toArray()).toEqual([0.1, 0.2, 0.3]);

        rig.setPickedExpression('happy');
        rig.update(1 / 60, 2.4, true);
        expect(jaw.position.x).toBeCloseTo(0.02);
        rig.setPickedExpression(null);
        jaw.position.x = 0.15;
        rig.update(1 / 60, 2.5, true);
        expect(jaw.position.x).toBe(0.15);

        rig.setFollowClipFace(false);
        rig.update(1 / 60, 2.5, true);
        expect(jaw.position.x).toBeCloseTo(0);
        rig.dispose();
    });

    it('preserves child world transform under unbound parent pass-through eyeRtJoint', () => {
        const faceHead = new THREE.Bone();
        faceHead.name = 'face_Head';
        const eyeRtJoint = new THREE.Bone();
        eyeRtJoint.name = 'eyeRtJoint';
        // Unbound parent sits at identity under face_Head in EFF skeleton
        const eyeRt02Joint = new THREE.Bone();
        eyeRt02Joint.name = 'eyeRt02Joint';
        // Child rest local in EFF equals P_base * child_base
        const pBasePos = new THREE.Vector3();
        const pBaseQuat = new THREE.Quaternion();
        const pBaseScale = new THREE.Vector3();
        const scratch = { qz: new THREE.Quaternion(), qy: new THREE.Quaternion(), qx: new THREE.Quaternion() };
        const pPose = [-0.044348, 0.022005, -0.026652, -90, -90, 0, 1, 1, 1];
        const cPose = [-0.044783, 0.066393, -0.026659, 179.438, -89.992, 90, 1, 1, 1];
        unityPoseToEffLocal(pPose, pBasePos, pBaseQuat, pBaseScale, scratch);
        const pMat = new THREE.Matrix4().compose(pBasePos, pBaseQuat, pBaseScale);
        const cPos = new THREE.Vector3();
        const cQuat = new THREE.Quaternion();
        const cScale = new THREE.Vector3();
        unityPoseToEffLocal(cPose, cPos, cQuat, cScale, scratch);
        const cMat = new THREE.Matrix4().compose(cPos, cQuat, cScale);
        const expectedNeutralWorld = new THREE.Matrix4().multiplyMatrices(pMat, cMat);
        expectedNeutralWorld.decompose(eyeRt02Joint.position, eyeRt02Joint.quaternion, eyeRt02Joint.scale);

        faceHead.add(eyeRtJoint);
        eyeRtJoint.add(eyeRt02Joint);

        const data: WarfarinFaceRigData = {
            bones: ['eyeRtJoint', 'eyeRt02Joint'],
            base: [pPose, cPose],
            ctrls: {
                eye_shift: [[0, 0.01, 0, 0, 0, 0, 0, 0, 0, 0]],
            },
            emotions: {
                normala: { parts: { eyeR: [] } },
                moved: { parts: { eyeR: [['eye_shift', 1.0]] } },
            },
        };

        const rig = new FaceExpressionRig(data, faceHead);
        rig.setAutoBlink(false);
        rig.update(0.016, 0);
        faceHead.updateMatrixWorld(true);
        const ep = new THREE.Vector3().setFromMatrixPosition(eyeRt02Joint.matrixWorld);
        const expP = new THREE.Vector3().setFromMatrixPosition(expectedNeutralWorld);
        expect(eyeRtJoint.position.length()).toBeLessThan(1e-5);
        expect(ep.distanceTo(expP)).toBeLessThan(1e-5);

        rig.setPickedExpression('moved');
        for (let i = 0; i < 6; i++) rig.update(0.05, 0);
        faceHead.updateMatrixWorld(true);
        const movedP = new THREE.Vector3().setFromMatrixPosition(eyeRt02Joint.matrixWorld);
        // Unity tx += 0.01 -> EFF x -= 0.01
        expect(movedP.x - expP.x).toBeCloseTo(-0.01, 4);
        expect(movedP.y - expP.y).toBeCloseTo(0, 4);
    });
});
