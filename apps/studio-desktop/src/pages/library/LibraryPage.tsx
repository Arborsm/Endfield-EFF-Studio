/**
 * EFF Mod Library: Modern full-viewport split workspace — collapsible character rail,
 * optimistic instant activate/deactivate, segmented status/sort/view toolbar,
 * virtualized 16:10 grid cards & fixed-column virtualized list rows.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useVirtualizer } from '@tanstack/react-virtual';
import { invoke } from '@tauri-apps/api/core';
import {
    makeStyles,
    Text,
    Button,
    Input,
    Spinner,
    Dialog,
    DialogSurface,
    DialogBody,
    DialogTitle,
    DialogContent,
    DialogActions,
    Menu,
    MenuTrigger,
    MenuPopover,
    MenuList,
    MenuItem,
} from '@fluentui/react-components';
import { useNavigate } from '@tanstack/react-router';
import { call, onNotification } from '../../rpc/client';
import { studioFileUrl } from '../../files/studioFileUrl';
import { useAppStore } from '../../stores/appStore';
import { KeybindEditor } from './KeybindEditor';
import { PageContainer, StudioCard, StatusPill, PageHeader, StudioSelect } from '../../components/StudioPrimitives';
import {
    ExternalLinkIcon,
    FolderIcon,
    GridIcon,
    KeyIcon,
    ListIcon,
    PlusIcon,
    RefreshIcon,
    SearchIcon,
    SparklesIcon,
    TrashIcon,
    ViewerIcon,
    ConvertIcon,
} from '../../components/Icons';

const isTauri = () => typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;

const LIST_GRID_COLS = '48px 96px minmax(0, 1fr) 104px 58px 80px 212px';

const useStyles = makeStyles({
    toolbar: {
        display: 'flex',
        gap: '8px',
        alignItems: 'center',
        marginBottom: '12px',
        flexWrap: 'wrap',
        flexShrink: 0,
    },
    split: {
        display: 'flex',
        gap: '14px',
        flex: 1,
        minHeight: 0,
        overflow: 'hidden',
    },
    charRail: {
        width: '212px',
        flexShrink: 0,
        height: '100%',
        minHeight: 0,
        display: 'flex',
        flexDirection: 'column',
        gap: '8px',
        backgroundColor: 'var(--studio-card-bg)',
        border: '1px solid var(--studio-border)',
        borderRadius: '12px',
        padding: '10px',
        overflow: 'hidden',
    },
    charList: {
        flex: 1,
        minHeight: 0,
        overflowY: 'auto',
        display: 'flex',
        flexDirection: 'column',
        gap: '2px',
        paddingRight: '2px',
    },
    rightCol: {
        flex: 1,
        minWidth: 0,
        minHeight: 0,
        display: 'flex',
        flexDirection: 'column',
    },
    scrollArea: {
        flex: 1,
        minHeight: 0,
        overflowY: 'auto',
        position: 'relative',
        paddingRight: '2px',
    },
    gridRow: {
        position: 'absolute',
        top: 0,
        left: 0,
        width: '100%',
        display: 'flex',
        gap: '12px',
        padding: '2px 2px 10px',
    },
    cover: {
        position: 'relative',
        height: '160px',
        backgroundColor: 'var(--studio-card-subtle)',
        overflow: 'hidden',
        flexShrink: 0,
        cursor: 'pointer',
    },
    previewImg: {
        width: '100%',
        height: '100%',
        objectFit: 'cover',
        objectPosition: '50% 18%',
        display: 'block',
    },
    coverTop: {
        position: 'absolute',
        top: '8px',
        left: '8px',
        right: '8px',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        pointerEvents: 'none',
        gap: '6px',
    },
    coverScrim: {
        position: 'absolute',
        left: 0,
        right: 0,
        bottom: 0,
        height: '36px',
        background: 'linear-gradient(to top, rgba(10, 14, 23, 0.56) 0%, rgba(10, 14, 23, 0) 100%)',
        pointerEvents: 'none',
    },
    coverHoverBadge: {
        position: 'absolute',
        right: '8px',
        bottom: '8px',
        background: 'rgba(15, 23, 42, 0.82)',
        color: '#F8FAFC',
        borderRadius: '6px',
        padding: '2px 7px',
        fontSize: '11px',
        fontWeight: 600,
        pointerEvents: 'none',
    },
    cardBody: {
        padding: '10px 11px',
        display: 'flex',
        flexDirection: 'column',
        gap: '5px',
        flex: 1,
    },
    cardTitle: {
        fontSize: '13px',
        fontWeight: 600,
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
        color: 'var(--studio-text)',
    },
    cardActions: {
        display: 'flex',
        gap: '5px',
        marginTop: 'auto',
        paddingTop: '4px',
        alignItems: 'center',
        whiteSpace: 'nowrap',
    },
    listCard: {
        flex: 1,
        minHeight: 0,
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
    },
    listHeader: {
        display: 'grid',
        gridTemplateColumns: LIST_GRID_COLS,
        gap: '10px',
        alignItems: 'center',
        padding: '8px 12px',
        borderBottom: '1px solid var(--studio-border)',
        fontSize: '12px',
        fontWeight: 600,
        color: 'var(--studio-text-muted)',
        flexShrink: 0,
    },
    listScroll: {
        flex: 1,
        minHeight: 0,
        overflowY: 'auto',
        position: 'relative',
    },
    listRow: {
        position: 'absolute',
        top: 0,
        left: 0,
        width: '100%',
        height: '56px',
        display: 'grid',
        gridTemplateColumns: LIST_GRID_COLS,
        gap: '10px',
        alignItems: 'center',
        padding: '0 12px',
        borderBottom: '1px solid var(--studio-border)',
    },
    ellipsisCell: {
        minWidth: 0,
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
    },
});

export interface ModEntry {
    folder_name: string;
    path?: string;
    in_mods: boolean;
    active: boolean;
    managed: boolean;
    char_id?: string;
    char_display: string;
    switch_count: number;
    size_mb: number;
    preview: { rootId: string; relativePath: string } | null;
    export_state?: string;
    export_stale_reason?: string;
    export_severity?: string;
    export_studio_version?: string;
    exported_at?: string;
}

function ExportStaleBadge({ entry, t }: { entry: ModEntry; t: (key: string, fallback: string) => string }) {
    if (!entry.export_severity) return null;
    const critical = entry.export_severity === 'critical';
    return (
        <span
            title={`${entry.export_stale_reason || ''}${entry.exported_at ? ` · exported ${entry.exported_at}` : ''}`}
            style={{
                background: critical ? 'rgba(185, 28, 28, 0.92)' : 'rgba(180, 83, 9, 0.92)',
                color: '#FFF7ED',
                borderRadius: 6,
                padding: '2px 7px',
                fontSize: 11,
                fontWeight: 600,
                whiteSpace: 'nowrap',
            }}
        >
            {critical ? t('library.exportStaleCritical', '需重建') : t('library.exportStaleInfo', '建议重建')}
        </span>
    );
}

interface ScanResult {
    entries: ModEntry[];
    active_count: number;
    library_count: number;
    unmanaged_count?: number;
    conflict_chars: string[];
    pluginRootId: string | null;
}

type StatusFilter = 'all' | 'active' | 'archived';
type SortMode = 'active' | 'name' | 'size' | 'switches';

const CARD_MIN_WIDTH = 228;
const CARD_ROW_HEIGHT = 272;
const LIST_ROW_HEIGHT = 56;

async function openLocalPath(path: string): Promise<void> {
    if (!path.trim()) return;
    if (isTauri()) {
        try {
            await invoke('open_path', { path });
            return;
        } catch {
            // fallback
        }
    }
    await call('app.openPath', { path }).catch(() => undefined);
}

function recomputeScanSummary(base: ScanResult, entries: ModEntry[]): ScanResult {
    const activeByChar = new Map<string, number>();
    let activeCount = 0;
    let libraryCount = 0;
    for (const e of entries) {
        if (e.active) {
            activeCount++;
            if (e.char_id && e.char_id !== 'other') {
                activeByChar.set(e.char_id, (activeByChar.get(e.char_id) ?? 0) + 1);
            }
        }
        if (!e.in_mods) libraryCount++;
    }
    const conflicts = [...activeByChar.entries()].filter(([, cnt]) => cnt > 1).map(([cid]) => cid);
    return {
        ...base,
        entries,
        active_count: activeCount,
        library_count: libraryCount,
        conflict_chars: conflicts,
    };
}

export function LibraryPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const navigate = useNavigate();
    const settings = useAppStore((s) => s.settings);
    const updateSettings = useAppStore((s) => s.updateSettings);
    const setViewerTarget = useAppStore((s) => s.setViewerTarget);
    const gameDir = settings.game_dir as string | undefined;

    const [scan, setScan] = useState<ScanResult | null>(null);
    const [scanning, setScanning] = useState(false);
    const [query, setQuery] = useState('');
    const [charFilter, setCharFilter] = useState('');
    const [charSearch, setCharSearch] = useState('');
    const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
    const [sortMode, setSortMode] = useState<SortMode>('active');
    const [showCharRail, setShowCharRail] = useState(true);
    const [selectedFolder, setSelectedFolder] = useState('');
    const [viewMode, setViewMode] = useState<'grid' | 'list'>(
        settings.library_view_mode === 'list' ? 'list' : 'grid',
    );
    const [pendingFolders, setPendingFolders] = useState<Record<string, boolean>>({});
    const [deleteTarget, setDeleteTarget] = useState<ModEntry | null>(null);
    const [keybindTarget, setKeybindTarget] = useState<ModEntry | null>(null);
    const [lightbox, setLightbox] = useState<{ title: string; url: string } | null>(null);
    const [error, setError] = useState<string>('');
    const [notice, setNotice] = useState<string>('');
    const [importOpen, setImportOpen] = useState(false);
    const [importPath, setImportPath] = useState('');
    const [busy, setBusy] = useState(false);
    const scrollRef = useRef<HTMLDivElement>(null);
    const listScrollRef = useRef<HTMLDivElement>(null);
    const [columns, setColumns] = useState(4);

    const refresh = useCallback(
        (force = false) => {
            setScanning(true);
            setError('');
            call<ScanResult>('library.scan', force ? { force: true } : {})
                .then((result) => setScan(result))
                .catch((err) => setError(String(err)))
                .finally(() => setScanning(false));
        },
        [gameDir],
    );

    useEffect(() => {
        refresh(false);
    }, [refresh]);

    // Apply backend-pushed snapshot directly without triggering a redundant round-trip rescan!
    useEffect(() => {
        return onNotification('mods.changed', (payload) => {
            const data = payload as Partial<ScanResult> | undefined;
            if (data && Array.isArray(data.entries)) {
                setScan(data as ScanResult);
                setScanning(false);
            } else {
                refresh(false);
            }
        });
    }, [refresh]);

    useEffect(() => {
        const el = scrollRef.current;
        if (!el || viewMode !== 'grid') return;
        const updateCols = () => setColumns(Math.max(2, Math.min(6, Math.floor(el.clientWidth / CARD_MIN_WIDTH))));
        updateCols();
        const observer = new ResizeObserver(updateCols);
        observer.observe(el);
        return () => observer.disconnect();
    }, [viewMode, showCharRail]);

    const runImport = async () => {
        const trimmed = importPath.trim().replace(/^"|"$/g, '');
        if (!trimmed) return;
        setBusy(true);
        try {
            await call('library.import', { sourcePath: trimmed });
            setImportPath('');
            setImportOpen(false);
        } catch (err) {
            setError(String(err));
        } finally {
            setBusy(false);
        }
    };

    const pickImportFolder = async () => {
        const res = await call<{ path: string }>('app.pickDirectory', {
            title: t('library.import', '导入'),
        }).catch(() => ({ path: '' }));
        if (res.path) setImportPath(res.path);
    };

    const pickImportArchive = async () => {
        const res = await call<{ path: string }>('app.pickFile', {
            title: t('library.import', '导入'),
            filter: 'Mod archives (*.zip;*.7z;*.rar)|*.zip;*.7z;*.rar|All files (*.*)|*.*',
        }).catch(() => ({ path: '' }));
        if (res.path) setImportPath(res.path);
    };

    const runTextureOptimize = async () => {
        const targets = (scan?.entries ?? []).filter((e) => e.in_mods);
        if (!targets.length) {
            setNotice(t('library.texoptNone', '当前安装目录没有可优化的模组'));
            return;
        }
        setBusy(true);
        try {
            const result = await call<{ jobId: string; modCount: number }>('library.optimizeTextures', {
                folders: targets.map((e) => ({ folder: e.folder_name, inMods: e.in_mods })),
            });
            setNotice(
                t('library.texoptStarted', '纹理优化已启动，共 {{count}} 个模组（{{job}}）', {
                    count: result.modCount,
                    job: result.jobId,
                }),
            );
        } catch (err) {
            setError(String(err));
        } finally {
            setBusy(false);
        }
    };

    const runEfmiBatch = async () => {
        setBusy(true);
        try {
            const result = await call<{ added: unknown[] }>('library.efmiBatch', {});
            if (result.added.length) {
                setNotice(t('library.batchAdded', '已入队 {{count}} 个模组', { count: result.added.length }));
                void navigate({ to: '/queue' });
            } else {
                setNotice(t('library.batchNone', '没有找到可转换的 EFMI 模组'));
            }
        } catch (err) {
            setError(String(err));
        } finally {
            setBusy(false);
        }
    };

    const charStats = useMemo(() => {
        const map = new Map<string, { count: number; hasActive: boolean }>();
        for (const e of scan?.entries ?? []) {
            const cur = map.get(e.char_display) ?? { count: 0, hasActive: false };
            cur.count += 1;
            if (e.active) cur.hasActive = true;
            map.set(e.char_display, cur);
        }
        const all = [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
        const q = charSearch.trim().toLowerCase();
        if (!q) return all;
        return all.filter(([name]) => name.toLowerCase().includes(q));
    }, [scan, charSearch]);

    const filtered = useMemo(() => {
        let entries = scan?.entries ?? [];
        if (charFilter) entries = entries.filter((e) => e.char_display === charFilter);
        if (statusFilter === 'active') entries = entries.filter((e) => e.active);
        else if (statusFilter === 'archived') entries = entries.filter((e) => !e.active);

        const q = query.trim().toLowerCase();
        if (q) {
            entries = entries.filter(
                (e) => e.folder_name.toLowerCase().includes(q) || e.char_display.toLowerCase().includes(q),
            );
        }

        const sorted = [...entries];
        sorted.sort((a, b) => {
            if (sortMode === 'active') {
                if (a.active !== b.active) return a.active ? -1 : 1;
                const ch = a.char_display.localeCompare(b.char_display);
                return ch !== 0 ? ch : a.folder_name.localeCompare(b.folder_name);
            }
            if (sortMode === 'size') return b.size_mb - a.size_mb;
            if (sortMode === 'switches') return b.switch_count - a.switch_count || a.folder_name.localeCompare(b.folder_name);
            return a.folder_name.localeCompare(b.folder_name);
        });
        return sorted;
    }, [scan, query, charFilter, statusFilter, sortMode]);

    const rows = useMemo(() => {
        const result: ModEntry[][] = [];
        for (let i = 0; i < filtered.length; i += columns) {
            result.push(filtered.slice(i, i + columns));
        }
        return result;
    }, [filtered, columns]);

    const gridVirtualizer = useVirtualizer({
        count: rows.length,
        getScrollElement: () => scrollRef.current,
        estimateSize: () => CARD_ROW_HEIGHT,
        overscan: 4,
    });

    const listVirtualizer = useVirtualizer({
        count: filtered.length,
        getScrollElement: () => listScrollRef.current,
        estimateSize: () => LIST_ROW_HEIGHT,
        overscan: 10,
    });

    const act = async (method: string, entry: ModEntry, extra: Record<string, unknown> = {}) => {
        const key = entry.folder_name;
        setPendingFolders((p) => ({ ...p, [key]: true }));

        if (scan && (method === 'library.activate' || method === 'library.deactivate' || method === 'library.archive')) {
            const nextEntries = scan.entries.map((item) => {
                if (item.folder_name === entry.folder_name) {
                    if (method === 'library.activate') {
                        return { ...item, active: true, in_mods: true, managed: true };
                    }
                    return { ...item, active: false, in_mods: false, managed: false };
                }
                if (
                    method === 'library.activate' &&
                    entry.char_id &&
                    entry.char_id !== 'other' &&
                    item.char_id === entry.char_id &&
                    item.in_mods
                ) {
                    return { ...item, active: false, in_mods: false, managed: false };
                }
                return item;
            });
            setScan(recomputeScanSummary(scan, nextEntries));
        }

        try {
            const res = await call<{ scan?: ScanResult }>(method, {
                folder: entry.folder_name,
                inMods: entry.in_mods,
                ...extra,
            });
            if (res?.scan && Array.isArray(res.scan.entries)) {
                setScan(res.scan);
            }
        } catch (err) {
            setError(String(err));
            refresh(true);
        } finally {
            setPendingFolders((p) => {
                const next = { ...p };
                delete next[key];
                return next;
            });
        }
    };

    const switchViewMode = (mode: 'grid' | 'list') => {
        setViewMode(mode);
        updateSettings({ library_view_mode: mode });
        void call('settings.set', { patch: { library_view_mode: mode } }).catch(() => undefined);
    };

    const openInViewer = (entry: ModEntry) => {
        setViewerTarget({
            folder: entry.folder_name,
            inMods: entry.in_mods,
            name: entry.folder_name,
        });
        void navigate({ to: '/viewer' });
    };

    if (error.includes('game directory is not configured')) {
        return (
            <PageContainer>
                <PageHeader title={t('nav.library')} />
                <StudioCard tone="warn" padding="18px">
                    <Text size={300}>
                        {t('library.noGameDir', 'Game directory is not configured. Set it in the dependencies page or settings.')}
                    </Text>
                    <div style={{ marginTop: 12 }}>
                        <Button appearance="primary" onClick={() => void navigate({ to: '/deps' })}>
                            {t('home.goDeps')}
                        </Button>
                    </div>
                </StudioCard>
            </PageContainer>
        );
    }

    return (
        <PageContainer fullHeight>
            <PageHeader
                title={t('nav.library')}
                badge={
                    scan ? (
                        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                            <StatusPill tone="info">
                                {filtered.length} / {scan.entries.length}
                            </StatusPill>
                            <StatusPill tone={scan.active_count > 0 ? 'success' : 'neutral'}>
                                {t('library.activeCount', '激活中')} {scan.active_count}
                            </StatusPill>
                            {charFilter ? (
                                <StatusPill tone="accent" onClick={() => setCharFilter('')}>
                                    {charFilter} ×
                                </StatusPill>
                            ) : null}
                        </div>
                    ) : null
                }
                actions={
                    <>
                        <Button size="small" icon={<SparklesIcon size={14} />} disabled={busy} onClick={() => void runTextureOptimize()}>
                            {t('library.texopt', '优化纹理')}
                        </Button>
                        <Button size="small" icon={<ConvertIcon size={14} />} disabled={busy} onClick={() => void runEfmiBatch()}>
                            {t('library.efmiBatch', '批量转换 EFMI')}
                        </Button>
                        <Button size="small" onClick={() => setShowCharRail((v) => !v)}>
                            {showCharRail ? t('library.hideChars', '收起角色') : t('library.showChars', '展开角色')}
                        </Button>
                        <Button size="small" icon={<RefreshIcon size={14} />} onClick={() => refresh(true)} disabled={scanning} />
                        <Button
                            size="small"
                            appearance="primary"
                            icon={<PlusIcon size={14} />}
                            disabled={busy}
                            onClick={() => setImportOpen((v) => !v)}
                        >
                            {t('library.import', '导入')}
                        </Button>
                    </>
                }
            />

            {scan && scan.conflict_chars.length > 0 ? (
                <StudioCard tone="warn" padding="9px 14px" style={{ marginBottom: 10, flexShrink: 0 }}>
                    <Text size={200}>
                        {t('library.conflictNotice', '检测到同角色多模组同时激活：{{chars}}', {
                            chars: scan.conflict_chars.join('、'),
                        })}
                    </Text>
                </StudioCard>
            ) : null}

            {/* Unified Filter Toolbar */}
            <div className={styles.toolbar}>
                <div className="studio-seg-group" role="group">
                    {(['all', 'active', 'archived'] as const).map((st) => {
                        const label =
                            st === 'all'
                                ? t('library.filterAll', '全部')
                                : st === 'active'
                                  ? t('library.filterActive', '已激活')
                                  : t('library.filterArchived', '未激活');
                        return (
                            <button
                                key={st}
                                type="button"
                                className={`studio-seg-btn ${statusFilter === st ? 'studio-seg-btn-active' : ''}`}
                                onClick={() => setStatusFilter(st)}
                            >
                                {label}
                            </button>
                        );
                    })}
                </div>

                <Input
                    size="small"
                    contentBefore={<SearchIcon size={13} />}
                    placeholder={t('library.search', '搜索模组…')}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    style={{ flex: '1 1 200px', minWidth: 180, maxWidth: 340 }}
                />

                <StudioSelect
                    size="small"
                    value={sortMode}
                    onChange={(val) => setSortMode(val as SortMode)}
                    style={{ width: 146 }}
                    options={[
                        { value: 'active', label: t('library.sortActive', '激活优先') },
                        { value: 'name', label: t('library.sortName', '按名称') },
                        { value: 'size', label: t('library.sortSize', '体积从大到小') },
                        { value: 'switches', label: t('library.sortSwitches', '按键最多') },
                    ]}
                />

                <div style={{ flex: 1 }} />

                <div className="studio-seg-group" role="group">
                    <button
                        type="button"
                        className={`studio-seg-btn ${viewMode === 'grid' ? 'studio-seg-btn-active' : ''}`}
                        onClick={() => switchViewMode('grid')}
                        title={t('library.gridView', '网格视图')}
                    >
                        <GridIcon size={13} />
                    </button>
                    <button
                        type="button"
                        className={`studio-seg-btn ${viewMode === 'list' ? 'studio-seg-btn-active' : ''}`}
                        onClick={() => switchViewMode('list')}
                        title={t('library.listView', '列表视图')}
                    >
                        <ListIcon size={13} />
                    </button>
                </div>
            </div>

            {importOpen ? (
                <StudioCard padding="10px 12px" style={{ marginBottom: 10, flexShrink: 0 }}>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Input
                            size="small"
                            placeholder={t('library.importPath', '.zip/.7z 压缩包或模组目录路径')}
                            value={importPath}
                            onChange={(e) => setImportPath(e.target.value)}
                            style={{ flex: 1, minWidth: 260 }}
                            onKeyDown={(e) => {
                                if (e.key === 'Enter') void runImport();
                            }}
                        />
                        <Button size="small" icon={<FolderIcon size={13} />} onClick={() => void pickImportFolder()}>
                            {t('workspace.browseFolder', '选择目录')}
                        </Button>
                        <Button size="small" icon={<PlusIcon size={13} />} onClick={() => void pickImportArchive()}>
                            {t('workspace.browseArchive', '选择压缩包')}
                        </Button>
                        <Button
                            size="small"
                            appearance="primary"
                            disabled={busy || !importPath.trim()}
                            onClick={() => void runImport()}
                        >
                            {t('library.importRun', '执行导入')}
                        </Button>
                    </div>
                </StudioCard>
            ) : null}

            {notice ? (
                <StudioCard tone="ok" padding="8px 12px" style={{ marginBottom: 10, flexShrink: 0 }}>
                    <Text size={200}>{notice}</Text>
                </StudioCard>
            ) : null}

            {error && error !== 'game-dir-missing' ? (
                <StudioCard tone="warn" padding="8px 12px" style={{ marginBottom: 10, flexShrink: 0 }}>
                    <Text size={200} style={{ color: '#F87171' }}>
                        {error.slice(0, 180)}
                    </Text>
                </StudioCard>
            ) : null}

            {/* Split Workspace: Left Character Rail + Right Virtualized Content */}
            <div className={styles.split}>
                {showCharRail ? (
                    <aside className={styles.charRail}>
                        <Input
                            size="small"
                            contentBefore={<SearchIcon size={12} />}
                            placeholder={t('library.searchChar', '筛选角色…')}
                            value={charSearch}
                            onChange={(e) => setCharSearch(e.target.value)}
                            style={{ flexShrink: 0 }}
                        />
                        <div className={styles.charList}>
                            <button
                                type="button"
                                className={`studio-rail-btn ${charFilter === '' ? 'studio-rail-btn-active' : ''}`}
                                onClick={() => setCharFilter('')}
                            >
                                <span style={{ flex: 1 }}>{t('library.allChars', '全部角色')}</span>
                                <span style={{ fontSize: 11, color: 'var(--studio-text-muted)' }}>
                                    {scan?.entries.length ?? 0}
                                </span>
                            </button>
                            {charStats.map(([name, info]) => (
                                <button
                                    key={name}
                                    type="button"
                                    className={`studio-rail-btn ${charFilter === name ? 'studio-rail-btn-active' : ''}`}
                                    onClick={() => setCharFilter(name)}
                                >
                                    {info.hasActive ? (
                                        <span
                                            style={{
                                                width: 7,
                                                height: 7,
                                                borderRadius: '50%',
                                                backgroundColor: '#22C55E',
                                                flexShrink: 0,
                                            }}
                                        />
                                    ) : null}
                                    <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                        {name}
                                    </span>
                                    <span style={{ fontSize: 11, color: 'var(--studio-text-muted)' }}>{info.count}</span>
                                </button>
                            ))}
                        </div>
                    </aside>
                ) : null}

                <div className={styles.rightCol}>
                    {scan == null ? (
                        <div style={{ padding: 56, textAlign: 'center' }}>
                            <Spinner />
                        </div>
                    ) : filtered.length === 0 ? (
                        <StudioCard padding="40px 20px" style={{ textAlign: 'center' }}>
                            <Text size={300} style={{ color: 'var(--studio-text-muted)' }}>
                                {t('library.emptyFilter', '没有符合当前筛选条件的模组')}
                            </Text>
                        </StudioCard>
                    ) : viewMode === 'grid' ? (
                        <div className={styles.scrollArea} ref={scrollRef}>
                            <div style={{ height: gridVirtualizer.getTotalSize(), position: 'relative' }}>
                                {gridVirtualizer.getVirtualItems().map((vRow) => {
                                    const rowEntries = rows[vRow.index];
                                    return (
                                        <div
                                            key={vRow.key}
                                            className={styles.gridRow}
                                            style={{ transform: `translateY(${vRow.start}px)`, height: CARD_ROW_HEIGHT }}
                                        >
                                            {rowEntries.map((entry) => (
                                                <ModCard
                                                    key={entry.folder_name}
                                                    entry={entry}
                                                    styles={styles}
                                                    selected={selectedFolder === entry.folder_name}
                                                    pending={Boolean(pendingFolders[entry.folder_name])}
                                                    onSelect={() => setSelectedFolder(entry.folder_name)}
                                                    onActivate={() => void act('library.activate', entry)}
                                                    onDeactivate={() => void act('library.deactivate', entry)}
                                                    onArchive={() => void act('library.archive', entry)}
                                                    onDelete={() => setDeleteTarget(entry)}
                                                    onKeybind={() => setKeybindTarget(entry)}
                                                    onPreview3d={() => openInViewer(entry)}
                                                    onOpenDir={() => void openLocalPath(entry.path || '')}
                                                    onLightbox={(url) => setLightbox({ title: entry.folder_name, url })}
                                                />
                                            ))}
                                            {rowEntries.length < columns
                                                ? Array.from({ length: columns - rowEntries.length }).map((_, i) => (
                                                      <div key={`pad-${i}`} style={{ flex: '1 1 0' }} />
                                                  ))
                                                : null}
                                        </div>
                                    );
                                })}
                            </div>
                        </div>
                    ) : (
                        <StudioCard padding="0" className={styles.listCard}>
                            <div className={styles.listHeader}>
                                <span>{t('library.colPreview', '预览')}</span>
                                <span>{t('workspace.character', '角色')}</span>
                                <span>{t('library.colName', '模组名称')}</span>
                                <span>{t('home.colStatus', '状态')}</span>
                                <span>{t('library.keybinds', '键位')}</span>
                                <span>{t('library.colSize', '大小')}</span>
                                <span>{t('home.colAction', '操作')}</span>
                            </div>
                            <div className={styles.listScroll} ref={listScrollRef}>
                                <div style={{ height: listVirtualizer.getTotalSize(), position: 'relative' }}>
                                    {listVirtualizer.getVirtualItems().map((vRow) => {
                                        const entry = filtered[vRow.index];
                                        const previewUrl = entry.preview
                                            ? studioFileUrl(entry.preview.rootId, entry.preview.relativePath)
                                            : null;
                                        const pending = Boolean(pendingFolders[entry.folder_name]);
                                        return (
                                            <div
                                                key={entry.folder_name}
                                                className={styles.listRow}
                                                style={{
                                                    transform: `translateY(${vRow.start}px)`,
                                                    backgroundColor: entry.active
                                                        ? 'rgba(34, 197, 94, 0.06)'
                                                        : vRow.index % 2 === 1
                                                          ? 'var(--studio-card-subtle)'
                                                          : undefined,
                                                }}
                                            >
                                                <div>
                                                    <ListThumb
                                                        url={previewUrl}
                                                        onClick={() => previewUrl && setLightbox({ title: entry.folder_name, url: previewUrl })}
                                                    />
                                                </div>
                                                <div className={styles.ellipsisCell} title={entry.char_display}>
                                                    <span style={{ fontSize: 12.5 }}>{entry.char_display}</span>
                                                </div>
                                                <div className={styles.ellipsisCell} title={entry.folder_name}>
                                                    <span style={{ fontSize: 12.5, fontWeight: 600 }}>{entry.folder_name}</span>
                                                </div>
                                                <div style={{ display: 'flex', gap: 4, alignItems: 'center', minWidth: 0 }}>
                                                    <StatusPill tone={entry.active ? 'success' : entry.in_mods ? 'warning' : 'neutral'}>
                                                        {entry.active
                                                            ? t('library.active', '已激活')
                                                            : entry.in_mods
                                                              ? t('library.inMods', '已安装')
                                                              : t('library.archived', '已归档')}
                                                    </StatusPill>
                                                </div>
                                                <div style={{ fontSize: 12 }}>{entry.switch_count || '—'}</div>
                                                <div style={{ fontSize: 12 }}>{entry.size_mb.toFixed(1)} MB</div>
                                                <div style={{ display: 'flex', gap: 5, alignItems: 'center', whiteSpace: 'nowrap' }}>
                                                    {entry.active ? (
                                                        <Button
                                                            size="small"
                                                            disabled={pending}
                                                            onClick={() => void act('library.deactivate', entry)}
                                                            style={{ minWidth: 64, whiteSpace: 'nowrap' }}
                                                        >
                                                            {pending ? <Spinner size="extra-tiny" /> : t('library.deactivate', '停用')}
                                                        </Button>
                                                    ) : (
                                                        <Button
                                                            size="small"
                                                            appearance="primary"
                                                            disabled={pending}
                                                            onClick={() => void act('library.activate', entry)}
                                                            style={{ minWidth: 64, whiteSpace: 'nowrap' }}
                                                        >
                                                            {pending ? <Spinner size="extra-tiny" /> : t('library.activate', '激活')}
                                                        </Button>
                                                    )}
                                                    <Button
                                                        size="small"
                                                        icon={<ViewerIcon size={13} />}
                                                        onClick={() => openInViewer(entry)}
                                                        title={t('library.preview3d', '在 3D 查看器中打开')}
                                                    />
                                                    <Button
                                                        size="small"
                                                        icon={<KeyIcon size={13} />}
                                                        disabled={entry.switch_count <= 0}
                                                        onClick={() => setKeybindTarget(entry)}
                                                        title={t('library.keybinds', '键位')}
                                                    />
                                                    <Button
                                                        size="small"
                                                        icon={<ExternalLinkIcon size={13} />}
                                                        disabled={!entry.path}
                                                        onClick={() => void openLocalPath(entry.path || '')}
                                                        title={t('library.openDir', '打开目录')}
                                                    />
                                                    <Button
                                                        size="small"
                                                        icon={<TrashIcon size={13} />}
                                                        onClick={() => setDeleteTarget(entry)}
                                                        title={t('library.deleteTitle', '删除')}
                                                    />
                                                </div>
                                            </div>
                                        );
                                    })}
                                </div>
                            </div>
                        </StudioCard>
                    )}
                </div>
            </div>

            <Dialog open={deleteTarget != null} onOpenChange={(_, d) => !d.open && setDeleteTarget(null)}>
                <DialogSurface>
                    <DialogBody>
                        <DialogTitle>{t('library.deleteTitle', '删除模组')}</DialogTitle>
                        <DialogContent>
                            {t('library.deleteConfirm', '永久删除该模组文件夹？此操作无法撤销。')}
                            <br />
                            <strong>{deleteTarget?.folder_name}</strong>
                        </DialogContent>
                        <DialogActions>
                            <Button appearance="secondary" onClick={() => setDeleteTarget(null)}>
                                {t('common.cancel')}
                            </Button>
                            <Button
                                appearance="primary"
                                onClick={() => {
                                    if (deleteTarget) {
                                        void act('library.delete', deleteTarget, { confirm: true });
                                    }
                                    setDeleteTarget(null);
                                }}
                            >
                                {t('library.deleteTitle', '删除模组')}
                            </Button>
                        </DialogActions>
                    </DialogBody>
                </DialogSurface>
            </Dialog>

            <Dialog open={lightbox != null} onOpenChange={(_, d) => !d.open && setLightbox(null)}>
                <DialogSurface style={{ maxWidth: 860, width: '90vw' }}>
                    <DialogBody>
                        <DialogTitle>{lightbox?.title}</DialogTitle>
                        <DialogContent style={{ textAlign: 'center' }}>
                            {lightbox ? (
                                <img
                                    src={lightbox.url}
                                    alt={lightbox.title}
                                    style={{ maxWidth: '100%', maxHeight: '70vh', borderRadius: 8 }}
                                />
                            ) : null}
                        </DialogContent>
                        <DialogActions>
                            <Button onClick={() => setLightbox(null)}>{t('common.close')}</Button>
                        </DialogActions>
                    </DialogBody>
                </DialogSurface>
            </Dialog>

            {keybindTarget ? <KeybindEditor entry={keybindTarget} onClose={() => setKeybindTarget(null)} /> : null}
        </PageContainer>
    );
}

function ListThumb({ url, onClick }: { url: string | null; onClick: () => void }) {
    const [err, setErr] = useState(false);
    useEffect(() => {
        setErr(false);
    }, [url]);
    if (!url || err) {
        return (
            <div
                style={{
                    width: 38,
                    height: 38,
                    borderRadius: 6,
                    backgroundColor: 'var(--studio-card-subtle)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'var(--studio-text-muted)',
                    fontSize: 11,
                }}
            >
                —
            </div>
        );
    }
    return (
        <img
            src={url}
            alt=""
            loading="lazy"
            onError={() => setErr(true)}
            onClick={onClick}
            style={{
                width: 38,
                height: 38,
                borderRadius: 6,
                objectFit: 'cover',
                objectPosition: '50% 18%',
                cursor: 'pointer',
                display: 'block',
            }}
        />
    );
}

function ModCard({
    entry,
    styles,
    selected,
    pending,
    onSelect,
    onActivate,
    onDeactivate,
    onArchive,
    onDelete,
    onKeybind,
    onPreview3d,
    onOpenDir,
    onLightbox,
}: {
    entry: ModEntry;
    styles: Record<string, string>;
    selected: boolean;
    pending: boolean;
    onSelect: () => void;
    onActivate: () => void;
    onDeactivate: () => void;
    onArchive: () => void;
    onDelete: () => void;
    onKeybind: () => void;
    onPreview3d: () => void;
    onOpenDir: () => void;
    onLightbox: (url: string) => void;
}) {
    const { t } = useTranslation();
    const [imgError, setImgError] = useState(false);
    const previewUrl = entry.preview && !imgError ? studioFileUrl(entry.preview.rootId, entry.preview.relativePath) : null;

    const border = selected
        ? '2px solid #3B82F6'
        : entry.active
          ? '1.5px solid #22C55E'
          : '1px solid var(--studio-border)';

    return (
        <div
            className="studio-mod-card"
            style={{ flex: '1 1 0', minWidth: 0, border }}
            onClick={onSelect}
        >
            <div
                className={styles.cover}
                onClick={(e) => {
                    if (previewUrl) {
                        e.stopPropagation();
                        onLightbox(previewUrl);
                    }
                }}
            >
                {previewUrl ? (
                    <img
                        className={`${styles.previewImg} studio-cover-img`}
                        src={previewUrl}
                        loading="lazy"
                        decoding="async"
                        onError={() => setImgError(true)}
                        alt=""
                    />
                ) : (
                    <div
                        style={{
                            width: '100%',
                            height: '100%',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            color: 'var(--studio-text-muted)',
                            fontSize: 12,
                        }}
                    >
                        {t('library.noPreview', '暂无预览图')}
                    </div>
                )}
                <div className={styles.coverScrim} />
                <div className={styles.coverTop}>
                    <span
                        style={{
                            background: 'rgba(15, 23, 42, 0.78)',
                            backdropFilter: 'blur(6px)',
                            color: '#F8FAFC',
                            borderRadius: 6,
                            padding: '2px 7px',
                            fontSize: 11,
                            fontWeight: 600,
                        }}
                    >
                        {entry.char_display}
                    </span>
                    <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                        {entry.active ? (
                            <span
                                style={{
                                    background: 'rgba(21, 128, 61, 0.92)',
                                    color: '#ECFDF5',
                                    borderRadius: 6,
                                    padding: '2px 7px',
                                    fontSize: 11,
                                    fontWeight: 600,
                                }}
                            >
                                {t('library.active', '已激活')}
                            </span>
                        ) : null}
                        <ExportStaleBadge entry={entry} t={t} />
                    </div>
                </div>
                {previewUrl ? (
                    <span className={`${styles.coverHoverBadge} studio-cover-hover`}>
                        {t('library.quickPreview', '点击放大')}
                    </span>
                ) : null}
            </div>

            <div className={styles.cardBody}>
                <div className={styles.cardTitle} title={entry.folder_name}>
                    {entry.folder_name}
                </div>
                <Text size={100} style={{ color: 'var(--studio-text-muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {entry.size_mb.toFixed(1)} MB
                    {entry.switch_count > 0 ? ` · ${entry.switch_count} ${t('library.keybinds', '键位')}` : ''}
                    {!entry.active && entry.in_mods ? ` · ${t('library.inMods', '已安装')}` : ''}
                </Text>

                <div className={styles.cardActions} onClick={(e) => e.stopPropagation()}>
                    {entry.active ? (
                        <Button
                            size="small"
                            disabled={pending}
                            style={{ flex: 1, minWidth: 0, whiteSpace: 'nowrap' }}
                            onClick={onDeactivate}
                        >
                            {pending ? <Spinner size="extra-tiny" /> : t('library.deactivate', '停用')}
                        </Button>
                    ) : (
                        <Button
                            size="small"
                            appearance="primary"
                            disabled={pending}
                            style={{ flex: 1, minWidth: 0, whiteSpace: 'nowrap' }}
                            onClick={onActivate}
                        >
                            {pending ? <Spinner size="extra-tiny" /> : t('library.activate', '激活')}
                        </Button>
                    )}
                    <Button
                        size="small"
                        icon={<ViewerIcon size={14} />}
                        onClick={onPreview3d}
                        title={t('library.preview3d', '在 3D 查看器中打开')}
                    />
                    <Button
                        size="small"
                        icon={<KeyIcon size={14} />}
                        disabled={entry.switch_count <= 0}
                        onClick={onKeybind}
                        title={t('library.keybinds', '键位')}
                    />
                    <Menu>
                        <MenuTrigger disableButtonEnhancement>
                            <Button size="small">⋯</Button>
                        </MenuTrigger>
                        <MenuPopover>
                            <MenuList>
                                <MenuItem onClick={onPreview3d}>{t('library.preview3d', '在 3D 查看器中打开')}</MenuItem>
                                {entry.path ? (
                                    <MenuItem onClick={onOpenDir}>{t('library.openDir', '打开目录')}</MenuItem>
                                ) : null}
                                {entry.in_mods ? (
                                    <MenuItem onClick={onArchive}>{t('library.archive', '归档')}</MenuItem>
                                ) : null}
                                <MenuItem onClick={onDelete}>{t('library.deleteTitle', '删除模组')}</MenuItem>
                            </MenuList>
                        </MenuPopover>
                    </Menu>
                </div>
            </div>
        </div>
    );
}
