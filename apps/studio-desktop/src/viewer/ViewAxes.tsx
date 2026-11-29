import { useEffect, useState } from 'react';
import { Quaternion, Vector3 } from 'three';
import type { StudioCamera } from './studioCamera';

const axes = [
    { name: 'X', color: '#db5963', direction: new Vector3(1, 0, 0) },
    { name: 'Y', color: '#58a84e', direction: new Vector3(0, 1, 0) },
    { name: 'Z', color: '#3980d8', direction: new Vector3(0, 0, 1) },
];

function project(rig: StudioCamera) {
    const inverse = rig.active.quaternion.clone().invert();
    return axes.flatMap(({ name, color, direction }) => [1, -1].map(sign => {
        const normal = direction.clone().multiplyScalar(sign);
        const point = normal.clone().applyQuaternion(inverse);
        return { label: sign > 0 ? name : '−' + name, color, normal, x: point.x * 25, y: -point.y * 25, z: point.z };
    })).sort((a, b) => a.z - b.z);
}

export function ViewAxes({ rig }: { rig: StudioCamera }) {
    const [directions, setDirections] = useState(() => project(rig));
    useEffect(() => {
        const last = new Quaternion();
        let frame = 0;
        const update = () => {
            if (last.angleTo(rig.active.quaternion) > 0.009) {
                last.copy(rig.active.quaternion);
                setDirections(project(rig));
            }
            frame=requestAnimationFrame(update);
        };
        update();
        return () => cancelAnimationFrame(frame);
    }, [rig]);

    const align = (direction: Vector3) => rig.align(direction);
    return <div className="wf-axes">
        <svg viewBox="0 0 72 72" width="72" height="72" aria-hidden="true">
            {directions.map(d => <line key={d.label} x1="36" y1="36" x2={36 + d.x} y2={36 + d.y} stroke={d.color} opacity={d.z < 0 ? 0.45 : 1} />)}
        </svg>
        {directions.map(d => <button type="button" key={d.label} title={d.label} aria-label={d.label}
            onClick={() => align(d.normal)}
            style={{ left: 36 + d.x, top: 36 + d.y, borderColor: d.color, background: d.z >= 0 ? d.color : 'var(--wf-paper)' }}>
            {d.z >= 0 ? d.label : ''}
        </button>)}
    </div>;
}
