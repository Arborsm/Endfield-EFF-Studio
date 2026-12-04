import { open } from '@tauri-apps/plugin-dialog'
import { useTranslation } from 'react-i18next'
import { isTauriRuntime } from '../core/rpc'

export function FolderInput({ value, onChange, onCommit, label, help }: { value: string; onChange: (value: string) => void; onCommit?: (value: string) => void; label: string; help?: string }) {
  const { t } = useTranslation()
  const browse = async () => {
    if (!isTauriRuntime()) return
    const selected = await open({ directory: true, multiple: false, defaultPath: value || undefined })
    if (typeof selected === 'string') {
      onChange(selected)
      onCommit?.(selected)
    }
  }
  return (
    <label className="field installer-folder">
      <span>{label}</span>
      <span className="folder-line">
        <input value={value} onChange={(event) => onChange(event.target.value)} onBlur={() => onCommit?.(value)} spellCheck={false} />
        <button className="ef-btn small" type="button" onClick={() => void browse()}>{t('common.browse')}</button>
      </span>
      {help ? <small>{help}</small> : null}
    </label>
  )
}
