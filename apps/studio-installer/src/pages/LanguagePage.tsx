import { useTranslation } from 'react-i18next'
import type { InstallerController } from '../hooks/useInstaller'

export function LanguagePage({ controller }: { controller: InstallerController }) {
  const { t } = useTranslation()
  const choose = (language: string) => {
    controller.setLanguage(language)
    controller.setStep('options')
  }
  return (
    <main className="installer-page language-page ef-in-come">
      <header className="page-head compact">
        <p className="ef-eyebrow slash">{t('language.kicker')}</p>
        <h1>{t('language.title')}</h1>
        <p>{t('language.lede')}</p>
      </header>
      <div className="language-list" role="group" aria-label={t('language.title')}>
        <button className="language-row selected" type="button" onClick={() => choose('zh-CN')}>
          <span className="ef-tag">01</span>
          <span className="language-name">简体中文</span>
          <span className="ef-field">{t('language.recommended')}</span>
        </button>
        <button className="language-row" type="button" onClick={() => choose('en-US')}>
          <span className="ef-tag">02</span>
          <span className="language-name">English</span>
          <span className="ef-field">EN-US</span>
        </button>
      </div>
      <div className="page-note">
        <span className="ef-state">EFF</span>
        <span className="ef-state">EFMI / XXMI</span>
        <span className="ef-state">BEM</span>
      </div>
    </main>
  )
}
