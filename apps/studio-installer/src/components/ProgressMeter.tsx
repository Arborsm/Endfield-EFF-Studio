import type { CSSProperties } from 'react'
import type { InstallProgress } from '../core/contracts'

export function ProgressMeter({ progress }: { progress: InstallProgress }) {
  const percent = Math.max(0, Math.min(100, progress.percent))
  return (
    <div className="ef-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} style={{ '--p': percent / 100 } as CSSProperties}>
      <span className="ef-eyebrow">{progress.step || 'prepare'} / {progress.message || 'waiting'}</span>
      <span className="ef-field">{String(percent).padStart(3, '0')}%</span>
      <i />
    </div>
  )
}
