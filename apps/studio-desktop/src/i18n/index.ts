import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import en from './locales/en.json';
import zhCN from './locales/zh-CN.json';

export function detectSystemLanguage(): 'zh-CN' | 'en' {
  try {
    const locale =
      (typeof navigator !== 'undefined' &&
        (navigator.language ||
          (Array.isArray(navigator.languages) ? navigator.languages[0] : ''))) ||
      '';
    if (locale.toLowerCase().startsWith('zh')) {
      return 'zh-CN';
    }
    if (locale) {
      return 'en';
    }
  } catch {
    // Ignore navigator locale access errors.
  }
  return 'zh-CN';
}

export function resolveUiLanguage(lang: string | undefined): 'zh-CN' | 'en' {
  const raw = (lang ?? '').trim().toLowerCase();
  if (!raw || raw === 'system' || raw === 'auto') {
    return detectSystemLanguage();
  }
  if (raw === 'zh' || raw.startsWith('zh-')) {
    return 'zh-CN';
  }
  return 'en';
}

export function toBackendLanguage(lang: string | undefined): 'zh-CN' | 'en-US' {
  return resolveUiLanguage(lang) === 'en' ? 'en-US' : 'zh-CN';
}

function readBootLanguage(): string {
  try {
    const saved = window.localStorage.getItem('studio.language');
    return resolveUiLanguage(saved ?? undefined);
  } catch {
    // Ignore localStorage access errors.
  }
  return detectSystemLanguage();
}

void i18n.use(initReactI18next).init({
  resources: {
    'zh-CN': { translation: zhCN },
    en: { translation: en },
  },
  lng: readBootLanguage(),
  fallbackLng: 'en',
  interpolation: { escapeValue: false },
});

export function applyLanguage(lang: string | undefined): void {
  const raw = (lang ?? '').trim().toLowerCase();
  const persisted =
    !raw || raw === 'system' || raw === 'auto' ? 'system' : resolveUiLanguage(lang);
  const normalized = resolveUiLanguage(lang);
  try {
    window.localStorage.setItem('studio.language', persisted);
  } catch {
    // Ignore localStorage access errors.
  }
  if (i18n.language !== normalized) {
    void i18n.changeLanguage(normalized);
  }
}

export { i18n };
