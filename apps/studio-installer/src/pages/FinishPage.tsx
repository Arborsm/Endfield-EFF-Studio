import { useTranslation } from 'react-i18next'
import type { InstallerController } from '../hooks/useInstaller'

export function FinishPage({ controller }: { controller: InstallerController }) {
  const { t } = useTranslation()
  const completion = controller.completion
  const warnings = completion?.dependencyWarnings ?? []
  return (
    <main className="installer-page finish-page ef-in-wipe">
      <header className="page-head">
        <p className="ef-eyebrow slash">{t('finish.kicker')}</p>
        <h1>{t('finish.title')}</h1>
        <p className="ef-lede">{t('finish.lede')}</p>
      </header>
      <section className="finish-panel ef-panel cut-br">
        <span className="ef-hollow-no">OK</span>
        <div className="finish-facts">
          <span className="ef-state">{completion?.dependencyActionsRun ? t('finish.actionsRun', { count: completion.dependencyActionsRun }) : t('finish.noDependencyActions')}</span>
          {completion?.dependencyActionsReady ? <span className="ef-state">{t('finish.readySkipped', { count: completion.dependencyActionsReady })}</span> : null}
          {warnings.length ? <span className="ef-state is-alert">{t('finish.warnings', { count: warnings.length })}</span> : null}
        </div>
        {warnings.length ? (
          <div className="warning-list">
            <p className="ef-notice" data-flag="!">{t('finish.warningsHelp')}</p>
            <ol>
              {warnings.map((warning) => <li key={warning}>{warning}</li>)}
            </ol>
          </div>
        ) : null}
        <label className="ef-setting">
          <span><b>{t('finish.launchNow')}</b></span>
          <input className="ef-switch" type="checkbox" role="switch" checked={controller.launchNow} onChange={(event) => controller.setLaunchNow(event.target.checked)} />
        </label>
        {controller.installError ? <p className="ef-notice" data-flag="ERR">{controller.installError}</p> : null}
      </section>
      <footer className="page-actions">
        <button className="ef-btn go" type="button" onClick={() => void controller.finish()}>{t('common.finish')}</button>
      </footer>
    </main>
  )
}
