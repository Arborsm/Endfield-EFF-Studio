import { call } from '../rpc/client';
import { useAppStore } from '../stores/appStore';
import { applyLanguage, resolveUiLanguage, toBackendLanguage } from './index';

export function useLanguageToggle() {
    const language = useAppStore(s => s.settings.language);
    const updateSettings = useAppStore(s => s.updateSettings);
    const isEn = resolveUiLanguage(language as string | undefined) === 'en';
    async function toggleLanguage() {
        const next = isEn ? 'zh-CN' : 'en';
        applyLanguage(next);
        updateSettings({ language: next });
        await Promise.all([
            call('settings.set', { patch: { language: next } }).catch(() => undefined),
            call('app.setLanguage', { language: toBackendLanguage(next) }).catch(() => undefined),
        ]);
    }
    return { isEn, toggleLanguage };
}
