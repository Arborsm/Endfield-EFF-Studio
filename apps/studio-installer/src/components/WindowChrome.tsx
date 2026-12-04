import { useTranslation } from 'react-i18next'
import { getCurrentWindow } from '@tauri-apps/api/window'
import { isTauriRuntime } from '../core/rpc'

export function WindowChrome({ close }: { close: () => void }) {
  const { t } = useTranslation()
  return (
    <div className="installer-chrome" data-tauri-drag-region>
      <div className="ef-tri" aria-hidden="true"><i /><i /><i /></div>
      <div className="chrome-row" data-tauri-drag-region>
        <span className="ef-eyebrow">Endfield Studio / Installer</span>
        <span className="chrome-actions">
          <button type="button" aria-label={t('window.minimize')} onClick={() => isTauriRuntime() && void getCurrentWindow().minimize()}>−</button>
          <button type="button" aria-label={t('window.close')} onClick={close}>×</button>
        </span>
      </div>
    </div>
  )
}
