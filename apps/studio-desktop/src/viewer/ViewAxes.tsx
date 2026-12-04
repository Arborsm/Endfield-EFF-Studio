import { useEffect, useRef, useState } from 'react';
import { Quaternion, Vector3 } from 'three';
import { useTranslation } from 'react-i18next';
import type { StudioCamera } from './studioCamera';

const axes = [
  { name: 'X', color: '#ff3755', direction: new Vector3(1, 0, 0), views: ['right', 'left'] },
  { name: 'Y', color: '#95ce00', direction: new Vector3(0, 0, -1), views: ['back', 'front'] },
  { name: 'Z', color: '#2695ff', direction: new Vector3(0, 1, 0), views: ['top', 'bottom'] },
];

function project(rig: StudioCamera) {
  const inverse = rig.active.quaternion.clone().invert();
  return axes.flatMap(({ name, color, direction, views }) => [1, -1].map(sign => {
    const normal = direction.clone().multiplyScalar(sign);
    const point = normal.clone().applyQuaternion(inverse);
    return { label: sign > 0 ? name : '−' + name, positive: sign > 0, view: views[sign > 0 ? 0 : 1], color, normal, x: point.x * 26, y: -point.y * 26, z: point.z };
  })).sort((a, b) => a.z - b.z);
}

export function ViewAxes({ rig }: { rig: StudioCamera }) {
  const { t } = useTranslation();
  const pointer = useRef<{ id: number; x: number; y: number } | null>(null);
  const dragged = useRef(false);
  const [directions, setDirections] = useState(() => project(rig));
  useEffect(() => {
    const last = new Quaternion();
    let frame = 0;
    const update = () => {
      if (last.angleTo(rig.active.quaternion) > 0.009) {
        last.copy(rig.active.quaternion);
        setDirections(project(rig));
      }
      frame = requestAnimationFrame(update);
    };
    update();
    return () => cancelAnimationFrame(frame);
  }, [rig]);

  const align = (direction: Vector3) => rig.align(direction);
  return <div className="wf-axes"
    onPointerDown={e => {
      if (e.button !== 0 || pointer.current) {
        return;
      }
      pointer.current = { id: e.pointerId, x: e.clientX, y: e.clientY };
      dragged.current = false;
    }}
    onPointerMove={e => {
      const p = pointer.current;
      if (!p || p.id !== e.pointerId) {
        return;
      }
      const dx = e.clientX - p.x, dy = e.clientY - p.y;
      if (!dragged.current && Math.hypot(dx, dy) < 3) {
        return;
      }
      if (!dragged.current) {
        e.currentTarget.setPointerCapture(e.pointerId);
      }
      dragged.current = true;
      p.x = e.clientX;
      p.y = e.clientY;
      rig.orbitBy(dx * .01, dy * .01);
    }}
    onPointerLeave={() => {
      if (!dragged.current) {
        pointer.current = null;
      }
    }}
    onPointerUp={() => { pointer.current = null; }} onPointerCancel={() => { pointer.current = null; }}>
    <svg viewBox="0 0 80 80" width="80" height="80" aria-hidden="true">
      {directions.filter(d => d.positive).map(d => <line key={d.label} x1="40" y1="40" x2={40 + d.x} y2={40 + d.y} stroke={d.color} strokeWidth="2" />)}
    </svg>
    {directions.map(d => <button type="button" key={d.label} aria-label={t('viewer.axisViews.' + d.view)} data-positive={d.positive}
      onClick={e => {
        if (e.detail === 0 || !dragged.current) {
          align(d.normal);
        }
      }}
      style={{ left: 40 + d.x, top: 40 + d.y, borderColor: d.color, background: d.positive ? d.color : 'color-mix(in srgb,' + d.color + ' 28%, #ddd)' }}>
      {d.positive ? d.label : ''}
    </button>)}
  </div>;
}
