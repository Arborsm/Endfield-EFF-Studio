import { useTranslation } from 'react-i18next'
import type { InstallerController } from '../hooks/useInstaller'
import { ProgressMeter } from '../components/ProgressMeter'

export function ProgressPage({ controller }: { controller: InstallerController }) {
  const { t } = useTranslation()
  const failed = Boolean(controller.installError)
  return (
    <main className="installer-page progress-page ef-in-come">
      <header className="page-head compact">
        <p className="ef-eyebrow slash">{t('progress.kicker')}</p>
        <h1>{failed ? t('progress.errorTitle') : t('progress.title')}</h1>
        {!failed ? <p>{t('progress.wait')}</p> : null}
      </header>
      <div className="install-console">
        <div className="console-percent ef-field">{String(Math.round(controller.progress.percent)).padStart(3, '0')}%</div>
        <ProgressMeter progress={controller.progress} />
        <div className="console-log">
          <span className="ef-eyebrow">{t('progress.log')}</span>
          <code>{controller.progress.step || 'prepare'}</code>
          <p>{controller.progress.message || '—'}</p>
        </div>
      </div>
      {failed ? (
        <div className="failure-panel">
          <p className="ef-notice slim" data-flag="ERR">{controller.installError}</p>
          <p className="failure-copy">{t('progress.errorCopy')}</p>
          <footer className="page-actions inline-actions">
            <button className="ef-btn" type="button" onClick={() => controller.setStep('options')}>{t('common.back')}</button>
            <button className="ef-btn go" type="button" onClick={() => void controller.beginInstall()}>{t('common.retry')}</button>
          </footer>
        </div>
      ) : null}
    </main>
  )
}
