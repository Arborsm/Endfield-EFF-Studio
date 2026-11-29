import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import zhCN from './locales/zh-CN.json';
import en from './locales/en.json';

void i18n.use(initReactI18next).init({
    resources: {
        'zh-CN': { translation: zhCN },
        en: { translation: en },
    },
    lng: 'zh-CN',
    fallbackLng: 'en',
    interpolation: { escapeValue: false },
});

export function applyLanguage(lang: string | undefined): void {
    const normalized = lang === 'en' || lang === 'en-US' ? 'en' : 'zh-CN';
    if (i18n.language !== normalized) {
        void i18n.changeLanguage(normalized);
    }
}

export default i18n;
