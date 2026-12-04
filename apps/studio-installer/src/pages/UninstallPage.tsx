import { useTranslation } from 'react-i18next'
import type { InstallerController } from '../hooks/useInstaller'

export function UninstallPage({ controller }: { controller: InstallerController }) {
  const { t } = useTranslation()
  const running = controller.uninstallState === 'running'
  const done = controller.uninstallState === 'done'
  return (
    <main className="installer-page uninstall-page ef-in-wipe">
      <header className="page-head">
        <p className="ef-eyebrow slash">{t('uninstall.kicker')}</p>
        <h1>{done ? t('uninstall.done') : t('uninstall.title')}</h1>
        <p className="ef-lede">{t('uninstall.lede')}</p>
      </header>
      <section className="ef-panel cut-br uninstall-panel">
        <div className="ef-kv"><span>{t('uninstall.path')}</span><span className="ef-field">{controller.installPath}</span></div>
        {!done ? (
          <>
            <label className="ef-setting">
              <span><b>{t('uninstall.deleteData')}</b><small>{t('uninstall.deleteDataHelp')}</small></span>
              <input className="ef-switch" type="checkbox" role="switch" checked={controller.deleteUserData} onChange={(event) => controller.setDeleteUserData(event.target.checked)} disabled={running} />
            </label>
            {controller.deleteUserData ? <p className="ef-notice" data-flag="DEL">{t('uninstall.danger')}</p> : null}
          </>
        ) : null}
        {running ? <div className="ef-progress is-unknown"><span className="ef-eyebrow">{t('uninstall.running')}</span><span className="ef-field">——</span><i /></div> : null}
        {controller.uninstallError ? <p className="ef-notice" data-flag="ERR">{t('uninstall.error')}: {controller.uninstallError}</p> : null}
      </section>
      <footer className="page-actions">
        {!done ? (
          <>
            <button className="ef-btn" type="button" onClick={() => void controller.close()} disabled={running}>{t('common.cancel')}</button>
            <button className="ef-btn danger" type="button" onClick={() => void controller.beginUninstall()} disabled={running || !controller.installPath.trim()}>{t('uninstall.confirm')}</button>
          </>
        ) : (
          <button className="ef-btn go" type="button" onClick={() => void controller.close()}>{t('common.close')}</button>
        )}
      </footer>
    </main>
  )
}
