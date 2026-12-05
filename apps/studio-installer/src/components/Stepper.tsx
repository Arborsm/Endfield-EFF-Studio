import { useTranslation } from 'react-i18next'
import type { InstallerStep } from '../hooks/useInstaller'

const ORDER: InstallerStep[] = ['language', 'options', 'install', 'modules', 'finish']

export function Stepper({ step, uninstall = false }: { step: InstallerStep; uninstall?: boolean }) {
  const { t } = useTranslation()
  const current = ORDER.indexOf(step)
  return (
    <aside className="wizard-rail">
      <div className="rail-brand" aria-label="Endfield Studio">
        <span className="rail-brand-solid">ENDFIELD</span>
        <span className="rail-brand-hollow">STUDIO</span>
        <span className="rail-brand-meta">SETUP / 1.1.2</span>
      </div>
      {uninstall ? (
        <div className="rail-uninstall">
          <span className="ef-tag">UN</span>
          <b>{t('steps.uninstall')}</b>
        </div>
      ) : (
        <ol className="rail-steps" aria-label="installation steps">
          {ORDER.map((item, index) => {
            const state = index === current ? 'current' : index < current ? 'done' : 'todo'
            return (
              <li key={item} className={state} aria-current={index === current ? 'step' : undefined}>
                <span className="rail-no ef-field">{String(index + 1).padStart(2, '0')}</span>
                <span className="rail-label">{t(`steps.${item}`)}</span>
              </li>
            )
          })}
        </ol>
      )}
      <div className="rail-footer">
        <span className="ef-field">DATA / %APPDATA%</span>
        <span className="ef-field">PAYLOAD / VERIFIED</span>
      </div>
    </aside>
  )
}
