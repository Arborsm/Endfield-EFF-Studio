/**
 * Bind backend notifications to stores. Called once at startup.
 * Also performs the initial handshake: app.info + settings.get + fs.roots,
 * since the startup fs.roots notification may fire before the webview
 * attaches its listener.
 */
import { call, onAnyNotification } from './client';
import { useAppStore, type AppInfo, type FsRoot } from '../stores/appStore';
import { useJobStore } from '../stores/jobStore';
import { initDownloadStore } from '../stores/downloadStore';
import { applyLanguage, toBackendLanguage } from '../i18n';

let booted = false;

export async function bootstrapRpc(): Promise<void> {
    if (booted) return;
    booted = true;
    const app = useAppStore.getState;
    const jobs = useJobStore.getState;

    onAnyNotification((method, params) => {
        const p = (params ?? {}) as Record<string, never>;
        switch (method) {
            case 'fs.roots':
                app().setRoots((p as unknown as { roots: FsRoot[] }).roots ?? []);
                break;
            case 'settings.changed': {
                const nextSettings = (p as unknown as { settings: Record<string, unknown> }).settings ?? {};
                app().setSettings(nextSettings);
                const lang = typeof nextSettings.language === 'string' ? nextSettings.language : undefined;
                applyLanguage(lang);
                void call('app.setLanguage', { language: toBackendLanguage(lang) }).catch(() => undefined);
                break;
            }
            case 'job.progress':
                jobs().upsertJob({ jobId: p.jobId as unknown as string, status: 'running', progress: p });
                break;
            case 'job.log':
                jobs().appendLogs(p.jobId as unknown as string, (p as unknown as { lines: string[] }).lines ?? []);
                break;
            case 'job.done':
                jobs().upsertJob({
                    jobId: p.jobId as unknown as string,
                    status: (p as unknown as { status: 'done' | 'error' | 'cancelled' }).status,
                    error: (p as unknown as { error?: string }).error,
                    artifacts: (p as unknown as { artifacts?: Record<string, string> }).artifacts,
                    progress: (p as unknown as { progress?: Record<string, unknown> }).progress,
                });
                break;
        }
    });

    try {
        const [info, settings, roots] = await Promise.all([
            call<AppInfo>('app.info'),
            call<{ settings: Record<string, unknown> }>('settings.get'),
            call<{ roots: FsRoot[] }>('fs.roots'),
        ]);
        app().setInfo(info);
        app().setSettings(settings.settings);
        app().setRoots(roots.roots);
        const lang = settings.settings.language as string | undefined;
        applyLanguage(lang);
        await call('app.setLanguage', { language: toBackendLanguage(lang) }).catch(() => undefined);
        app().setBackendState('ready');
        initDownloadStore();
    } catch (error) {
        console.error('backend bootstrap failed', error);
        app().setBackendState('degraded');
    }
}
