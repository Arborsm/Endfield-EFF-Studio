/**
 * GameBanana download manager state.
 *
 * Fed by `gb.download.progress` backend notifications (full record snapshots)
 * and resynced from `gb.download.list` on subscription start, so the UI
 * survives missed events, page switches and app restarts (interrupted rows).
 */
import { create } from 'zustand';
import i18next from 'i18next';
import { call, onNotification } from '../rpc/client';
import { useAppStore } from './appStore';

export type DownloadStatus =
    | 'queued'
    | 'downloading'
    | 'verifying'
    | 'processing'
    | 'done'
    | 'error'
    | 'cancelled'
    | 'interrupted';

export type DeployTarget = '' | 'efmi' | 'eff' | 'bem' | 'none';

export interface DownloadRecord {
    id: string;
    file: string;
    modName?: string;
    modId?: number;
    fileId?: number;
    targetEcosystem?: DeployTarget;
    deployState?: 'pending' | 'deployed' | 'queued_convert' | 'converting' | 'staged' | 'saved' | 'failed_fallback_ready';
    deployJobId?: string;
    fallbackPath?: string;
    status: DownloadStatus;
    bytes: number;
    total: number;
    speed: number;
    error?: string;
    kind?: '' | 'eff' | 'efmi' | 'bem' | 'bem_bundle' | 'unknown' | 'error';
    outcome?: {
        imported?: unknown[];
        staged?: string[];
        queued?: string[];
        converted?: unknown[];
        ecosystem?: string;
        mismatch?: string;
        saved?: string;
        error?: string;
    } | null;
    path?: string;
    createdAt?: number;
    finishedAt?: number;
}

interface DownloadState {
    records: Record<string, DownloadRecord>;
    panelOpen: boolean;
    upsert: (rec: DownloadRecord) => void;
    replaceAll: (recs: DownloadRecord[]) => void;
    removeLocal: (id: string) => void;
    setPanelOpen: (open: boolean) => void;
}

export const useDownloadStore = create<DownloadState>((set) => ({
    records: {},
    panelOpen: false,
    upsert: (rec) => set((state) => ({ records: { ...state.records, [rec.id]: { ...state.records[rec.id], ...rec } } })),
    replaceAll: (recs) =>
        set(() => {
            const records: Record<string, DownloadRecord> = {};
            for (const r of recs) records[r.id] = r;
            return { records };
        }),
    removeLocal: (id) =>
        set((state) => {
            const records = { ...state.records };
            delete records[id];
            return { records };
        }),
    setPanelOpen: (open) => set({ panelOpen: open }),
}));

export function isActiveStatus(status: DownloadStatus | undefined): boolean {
    return status === 'queued' || status === 'downloading' || status === 'verifying' || status === 'processing';
}

export function activeDownloads(records: Record<string, DownloadRecord>): DownloadRecord[] {
    return Object.values(records)
        .filter((r) => isActiveStatus(r.status))
        .sort((a, b) => (a.createdAt ?? 0) - (b.createdAt ?? 0));
}

export function finishedDownloads(records: Record<string, DownloadRecord>): DownloadRecord[] {
    return Object.values(records)
        .filter((r) => !isActiveStatus(r.status))
        .sort((a, b) => (b.finishedAt ?? b.createdAt ?? 0) - (a.finishedAt ?? a.createdAt ?? 0));
}

/** Find the download record for a specific mod file, if any. */
export function recordForFile(
    records: Record<string, DownloadRecord>,
    modId: number,
    fileId: number,
    fileName: string,
): DownloadRecord | undefined {
    const matches = Object.values(records).filter((r) => {
        if (r.modId && modId && r.modId !== modId) return false;
        if (r.fileId && fileId) return r.fileId === fileId;
        return r.file === fileName;
    });
    const active = matches.filter((r) => isActiveStatus(r.status));
    if (active.length) return active[active.length - 1];
    return matches.sort((a, b) => (b.createdAt ?? 0) - (a.createdAt ?? 0))[0];
}

let unsubscribe: (() => void) | null = null;

/** Completion notice text shared by the toast, GbDetailPage, and DownloadCenter. */
export function completionMessage(rec: DownloadRecord): { tone: 'success' | 'warning'; message: string } | null {
    const t = i18next.t.bind(i18next);
    if (rec.status === 'done') {
        if (rec.deployState === 'failed_fallback_ready') {
            const msg = rec.outcome?.mismatch || rec.outcome?.error || (t('gb.deployFailedFallback', '部署或转换失败，可一键改部署到 EFMI 原版') as string);
            return { tone: 'warning', message: msg };
        }
        if (rec.deployState === 'queued_convert') {
            return {
                tone: 'success',
                message: t('gb.queuedForEff', '已加入 EFF 转换队列（{{count}} 项）', { count: rec.outcome?.queued?.length ?? 1 }) as string,
            };
        }
        if (rec.outcome?.ecosystem === 'bem' && (rec.outcome?.converted?.length || rec.outcome?.imported?.length)) {
            const count = rec.outcome?.converted?.length || rec.outcome?.imported?.length || 1;
            return {
                tone: 'success',
                message: t('gb.deployedBem', '已部署 {{count}} 个包到 BEM 模式', { count }) as string,
            };
        }
        if (rec.outcome?.ecosystem === 'efmi' && rec.outcome?.imported?.length) {
            return {
                tone: 'success',
                message: t('gb.deployedEfmi', '已部署 {{count}} 个模组到 EFMI (XXMI)', { count: rec.outcome.imported.length }) as string,
            };
        }
        if (rec.kind === 'eff') {
            return { tone: 'success', message: t('gb.importedEff', { count: rec.outcome?.imported?.length ?? 0 }) as string };
        }
        if (rec.kind === 'bem' || rec.kind === 'bem_bundle') {
            return { tone: 'success', message: t('gb.deployedBem', '已部署 {{count}} 个包到 BEM 模式', { count: rec.outcome?.imported?.length ?? 1 }) as string };
        }
        if (rec.kind === 'efmi') {
            return { tone: 'success', message: t('gb.stagedEfmi', { count: rec.outcome?.staged?.length ?? 0 }) as string };
        }
        if (rec.kind === 'error') {
            return { tone: 'warning', message: (rec.outcome?.error as string) || (t('gb.unknownKind') as string) };
        }
        return { tone: 'warning', message: t('gb.dl.savedOnly', '已下载（内容无法识别，未自动导入）') as string };
    }
    if (rec.status === 'error') {
        return {
            tone: 'warning',
            message: t('gb.dl.failedWith', '下载失败：{{error}}', { error: rec.error || '' }) as string,
        };
    }
    return null;
}

/** Wire the store to backend notifications once per app session. */
export function initDownloadStore(): void {
    if (unsubscribe) return;
    if (typeof window === 'undefined' || !('__TAURI_INTERNALS__' in window)) return;
    unsubscribe = onNotification('gb.download.progress', (params) => {
        if (!params || typeof params !== 'object' || !('id' in params)) return;
        const rec = params as DownloadRecord;
        const prev = useDownloadStore.getState().records[rec.id];
        useDownloadStore.getState().upsert(rec);
        // Toast only on the active -> terminal transition, never on resync.
        if (prev && isActiveStatus(prev.status) && !isActiveStatus(rec.status) && rec.status !== 'cancelled') {
            const notice = completionMessage(rec);
            if (notice) {
                useAppStore.getState().setDropToast({ tone: notice.tone, message: notice.message, ts: Date.now() });
            }
        }
    });
    call<{ downloads: DownloadRecord[] }>('gb.download.list')
        .then((res) => useDownloadStore.getState().replaceAll(res.downloads ?? []))
        .catch(() => undefined);
}

export async function startDownload(input: {
    downloadUrl: string;
    file: string;
    md5?: string;
    modId?: number;
    modName?: string;
    fileId?: number;
    targetEcosystem?: DeployTarget;
}): Promise<void> {
    await call('gb.download.start', input);
}

export async function redeployDownload(id: string, targetEcosystem: 'efmi' | 'eff' | 'bem'): Promise<void> {
    const res = await call<{ download?: DownloadRecord }>('gb.download.redeploy', { id, targetEcosystem });
    if (res?.download) {
        useDownloadStore.getState().upsert(res.download);
        const notice = completionMessage(res.download);
        if (notice) {
            useAppStore.getState().setDropToast({ tone: notice.tone, message: notice.message, ts: Date.now() });
        }
    }
}

export async function cancelDownload(id: string): Promise<void> {
    await call('gb.download.cancel', { id }).catch(() => undefined);
}

export async function removeDownload(id: string): Promise<void> {
    useDownloadStore.getState().removeLocal(id);
    await call('gb.download.remove', { id }).catch(() => undefined);
}

export async function clearFinishedDownloads(): Promise<void> {
    const state = useDownloadStore.getState();
    const remaining: Record<string, DownloadRecord> = {};
    for (const [id, rec] of Object.entries(state.records)) {
        if (isActiveStatus(rec.status)) remaining[id] = rec;
    }
    useDownloadStore.setState({ records: remaining });
    await call('gb.download.clear').catch(() => undefined);
}

export function formatBytes(n: number): string {
    if (!n || n < 0) return '0 B';
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
    if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
    return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

export function formatSpeed(bps: number): string {
    return `${formatBytes(bps)}/s`;
}

export function formatEta(rec: DownloadRecord): string {
    if (!rec.total || !rec.speed || rec.speed <= 0) return '';
    const secs = Math.max(0, Math.round((rec.total - rec.bytes) / rec.speed));
    if (secs < 60) return `${secs}s`;
    return `${Math.floor(secs / 60)}m${secs % 60}s`;
}
