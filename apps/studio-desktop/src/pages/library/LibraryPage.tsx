/**
 * EFF Mod Library: Full-viewport split workspace — collapsible character rail,
 * proportional crisp 4:3 grid cards with ResizeObserver-backed virtualization,
 * calm status toggles, inline search clear, and virtualized list view.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useVirtualizer } from '@tanstack/react-virtual';
import { invoke } from '@tauri-apps/api/core';
import {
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
    LibraryProfileBar,
    useExclusivePerCharacter,
    type LibraryConflicts,
} from '../../components/LibraryProfileBar';
import {
    CloseIcon,
    ConvertIcon,
    ExternalLinkIcon,
    FolderIcon,
    GridIcon,
    KeyIcon,
    ListIcon,
    PlusIcon,
    RefreshIcon,
    SearchIcon,
    SidebarToggleIcon,
    SparklesIcon,
    TrashIcon,
    ViewerIcon,
} from '../../components/Icons';
import './library.css';

const isTauri = () => typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;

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
    previewFull?: { rootId: string; relativePath: string } | null;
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
            className="lib-cover-pill"
            style={{
                background: critical ? 'rgba(185, 28, 28, 0.92)' : 'rgba(180, 83, 9, 0.92)',
                color: '#FFF7ED',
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
    conflicts?: LibraryConflicts;
    pluginRootId: string | null;
}

type StatusFilter = 'all' | 'active' | 'archived';
type SortMode = 'active' | 'name' | 'size' | 'switches';

const GRID_GAP = 12;
const CARD_TARGET_WIDTH = 208;
const CARD_BODY_HEIGHT = 118;
const GRID_ROW_PADDING = 14;
const LIST_ROW_HEIGHT = 58;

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
    const { t, i18n } = useTranslation();
    const navigate = useNavigate();
    const settings = useAppStore((s) => s.settings);
    const updateSettings = useAppStore((s) => s.updateSettings);
    const setViewerTarget = useAppStore((s) => s.setViewerTarget);
    const setPendingBemMod = useAppStore((s) => s.setPendingBemMod);
    const setActiveEcosystem = useAppStore((s) => s.setActiveEcosystem);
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

    const [gridEl, setGridEl] = useState<HTMLDivElement | null>(null);
    const listScrollRef = useRef<HTMLDivElement>(null);
    const [gridLayout, setGridLayout] = useState({ columns: 4, coverHeight: 168 });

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

    // Callback-ref driven ResizeObserver guarantees measurement even after async scan mounts the grid.
    useEffect(() => {
        if (!gridEl || viewMode !== 'grid') return undefined;
        const measure = () => {
            const width = Math.max(320, gridEl.clientWidth - 6);
            const nextCols = Math.max(2, Math.floor((width + GRID_GAP) / (CARD_TARGET_WIDTH + GRID_GAP)));
            const cardW = (width - GRID_GAP * (nextCols - 1)) / nextCols;
            const nextCoverH = Math.round(Math.max(150, Math.min(206, cardW * 0.76)));
            setGridLayout((prev) =>
                prev.columns === nextCols && prev.coverHeight === nextCoverH
                    ? prev
                    : { columns: nextCols, coverHeight: nextCoverH },
            );
        };
        measure();
        const observer = new ResizeObserver(measure);
        observer.observe(gridEl);
        return () => observer.disconnect();
    }, [gridEl, viewMode]);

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
        const all = [...map.entries()].sort((a, b) => a[0].localeCompare(b[0], i18n.language));
        const q = charSearch.trim().toLowerCase();
        if (!q) return all;
        return all.filter(([name]) => name.toLowerCase().includes(q));
    }, [scan, charSearch, i18n.language]);

    const scopedByCharAndQuery = useMemo(() => {
        let entries = scan?.entries ?? [];
        if (charFilter) entries = entries.filter((e) => e.char_display === charFilter);
        const q = query.trim().toLowerCase();
        if (q) {
            entries = entries.filter(
                (e) => e.folder_name.toLowerCase().includes(q) || e.char_display.toLowerCase().includes(q),
            );
        }
        return entries;
    }, [scan, charFilter, query]);

    const statusCounts = useMemo(() => {
        let active = 0;
        for (const e of scopedByCharAndQuery) {
            if (e.active) active++;
        }
        return {
            all: scopedByCharAndQuery.length,
            active,
            archived: scopedByCharAndQuery.length - active,
        };
    }, [scopedByCharAndQuery]);

    const filtered = useMemo(() => {
        let entries = scopedByCharAndQuery;
        if (statusFilter === 'active') entries = entries.filter((e) => e.active);
        else if (statusFilter === 'archived') entries = entries.filter((e) => !e.active);

        const sorted = [...entries];
        sorted.sort((a, b) => {
            if (sortMode === 'active') {
                if (a.active !== b.active) return a.active ? -1 : 1;
                const ch = a.char_display.localeCompare(b.char_display, i18n.language);
                return ch !== 0 ? ch : a.folder_name.localeCompare(b.folder_name, i18n.language);
            }
            if (sortMode === 'size') return b.size_mb - a.size_mb;
            if (sortMode === 'switches') {
                return b.switch_count - a.switch_count || a.folder_name.localeCompare(b.folder_name, i18n.language);
            }
            return a.folder_name.localeCompare(b.folder_name, i18n.language);
        });
        return sorted;
    }, [scopedByCharAndQuery, statusFilter, sortMode, i18n.language]);

    const { columns, coverHeight } = gridLayout;
    const rowHeight = coverHeight + CARD_BODY_HEIGHT + GRID_ROW_PADDING;

    const rows = useMemo(() => {
        const result: ModEntry[][] = [];
        for (let i = 0; i < filtered.length; i += columns) {
            result.push(filtered.slice(i, i + columns));
        }
        return result;
    }, [filtered, columns]);

    const gridVirtualizer = useVirtualizer({
        count: rows.length,
        getScrollElement: () => gridEl,
        estimateSize: () => rowHeight,
        overscan: 4,
    });

    useEffect(() => {
        gridVirtualizer.measure();
    }, [rowHeight, columns, gridVirtualizer]);

    const listVirtualizer = useVirtualizer({
        count: filtered.length,
        getScrollElement: () => listScrollRef.current,
        estimateSize: () => LIST_ROW_HEIGHT,
        overscan: 10,
    });

    const hasActiveFilters = Boolean(query.trim() || charFilter || statusFilter !== 'all');
    const resetFilters = () => {
        setQuery('');
        setCharFilter('');
        setCharSearch('');
        setStatusFilter('all');
    };

    const [exclusivePerChar, setExclusivePerChar] = useExclusivePerCharacter();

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
                    exclusivePerChar &&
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
                ...(method === 'library.activate' ? { exclusive: exclusivePerChar } : {}),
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
                            <StatusPill tone="neutral">
                                {filtered.length === scan.entries.length
                                    ? scan.entries.length
                                    : `${filtered.length} / ${scan.entries.length}`}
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
                        <LibraryProfileBar
                            ecosystem="eff"
                            conflicts={scan?.conflicts}
                            exclusive={exclusivePerChar}
                            onChangeExclusive={setExclusivePerChar}
                            onApplied={() => refresh(true)}
                            onSelectConflictChar={(ch) => setCharFilter(ch)}
                        />
                        <Button size="small" icon={<SparklesIcon size={14} />} disabled={busy} onClick={() => void runTextureOptimize()}>
                            {t('library.texopt', '优化纹理')}
                        </Button>
                        <Button size="small" icon={<ConvertIcon size={14} />} disabled={busy} onClick={() => void runEfmiBatch()}>
                            {t('library.efmiBatch', '批量转换 EFMI')}
                        </Button>
                        <Button
                            size="small"
                            icon={<RefreshIcon size={14} className={scanning ? 'lib-spin' : undefined} />}
                            onClick={() => refresh(true)}
                            disabled={scanning}
                            title={t('deps.probe', '刷新')}
                        />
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
            <div className="lib-toolbar">
                <button
                    type="button"
                    className="lib-rail-toggle"
                    aria-pressed={showCharRail}
                    title={showCharRail ? t('library.hideChars', '收起角色') : t('library.showChars', '展开角色')}
                    aria-label={showCharRail ? t('library.hideChars', '收起角色') : t('library.showChars', '展开角色')}
                    onClick={() => setShowCharRail((v) => !v)}
                >
                    <SidebarToggleIcon size={15} />
                </button>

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
                                <span>{label}</span>
                                <span className="lib-seg-count">{statusCounts[st]}</span>
                            </button>
                        );
                    })}
                </div>

                <label className="lib-search-box">
                    <SearchIcon size={13} className="lib-search-icon" />
                    <input
                        type="text"
                        aria-label={t('library.search', '搜索模组…')}
                        placeholder={t('library.search', '搜索模组…')}
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                        onKeyDown={(e) => {
                            if (e.key === 'Escape' && query) {
                                e.preventDefault();
                                setQuery('');
                            }
                        }}
                    />
                    {query ? (
                        <button
                            type="button"
                            className="lib-search-clear"
                            aria-label={t('common.clear', '清除')}
                            onClick={() => setQuery('')}
                        >
                            <CloseIcon size={12} />
                        </button>
                    ) : null}
                </label>

                <div className="lib-toolbar-spacer" />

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
            <div className="lib-split">
                {showCharRail ? (
                    <aside className="lib-char-rail">
                        <label className="lib-char-search">
                            <SearchIcon size={12} className="lib-search-icon" />
                            <input
                                type="text"
                                aria-label={t('library.searchChar', '筛选角色…')}
                                placeholder={t('library.searchChar', '筛选角色…')}
                                value={charSearch}
                                onChange={(e) => setCharSearch(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === 'Escape' && charSearch) {
                                        e.preventDefault();
                                        setCharSearch('');
                                    }
                                }}
                            />
                            {charSearch ? (
                                <button
                                    type="button"
                                    className="lib-search-clear"
                                    aria-label={t('common.clear', '清除')}
                                    onClick={() => setCharSearch('')}
                                >
                                    <CloseIcon size={11} />
                                </button>
                            ) : null}
                        </label>
                        <div className="lib-char-list">
                            <button
                                type="button"
                                className="lib-char-item"
                                aria-pressed={charFilter === ''}
                                onClick={() => setCharFilter('')}
                            >
                                <span className="lib-char-item-main">
                                    <span className="lib-char-item-name">{t('library.allChars', '全部角色')}</span>
                                </span>
                                <span className="lib-char-count">{scan?.entries.length ?? 0}</span>
                            </button>
                            {charStats.map(([name, info]) => (
                                <button
                                    key={name}
                                    type="button"
                                    className="lib-char-item"
                                    title={name}
                                    aria-pressed={charFilter === name}
                                    onClick={() => setCharFilter(name)}
                                >
                                    <span className="lib-char-item-main">
                                        {info.hasActive ? <span className="lib-char-dot" aria-hidden="true" /> : null}
                                        <span className="lib-char-item-name">{name}</span>
                                    </span>
                                    <span className="lib-char-count">{info.count}</span>
                                </button>
                            ))}
                        </div>
                    </aside>
                ) : null}

                <div className="lib-right-col">
                    {scan == null ? (
                        <div style={{ padding: 56, textAlign: 'center' }}>
                            <Spinner />
                        </div>
                    ) : filtered.length === 0 ? (
                        <StudioCard padding="0" className="lib-empty-card">
                            <Text size={300} style={{ color: 'var(--studio-text-muted)' }}>
                                {t('library.emptyFilter', '没有符合当前筛选条件的模组')}
                            </Text>
                            {hasActiveFilters ? (
                                <Button size="small" onClick={resetFilters}>
                                    {t('library.clearFilters', '重置筛选')}
                                </Button>
                            ) : null}
                        </StudioCard>
                    ) : viewMode === 'grid' ? (
                        <div className="lib-scroll-area" ref={setGridEl}>
                            <div style={{ height: gridVirtualizer.getTotalSize(), position: 'relative' }}>
                                {gridVirtualizer.getVirtualItems().map((vRow) => {
                                    const rowEntries = rows[vRow.index];
                                    return (
                                        <div
                                            key={vRow.key}
                                            className="lib-grid-row"
                                            style={{ transform: `translateY(${vRow.start}px)`, height: rowHeight }}
                                        >
                                            {rowEntries.map((entry) => (
                                                <ModCard
                                                    key={entry.folder_name}
                                                    entry={entry}
                                                    coverHeight={coverHeight}
                                                    selected={selectedFolder === entry.folder_name}
                                                    pending={Boolean(pendingFolders[entry.folder_name])}
                                                    onSelect={() => setSelectedFolder(entry.folder_name)}
                                                    onActivate={() => void act('library.activate', entry)}
                                                    onDeactivate={() => void act('library.deactivate', entry)}
                                                    onArchive={() => void act('library.archive', entry)}
                                                    onDelete={() => setDeleteTarget(entry)}
                                                    onKeybind={() => setKeybindTarget(entry)}
                                                    onPreview3d={() => openInViewer(entry)}
                                                    onConvertBem={entry.path ? () => {
                                                        setPendingBemMod(entry.path || '');
                                                        setActiveEcosystem('bem');
                                                        void navigate({ to: '/eco/bem/convert' as '/' });
                                                    } : undefined}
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
                        <StudioCard padding="0" className="lib-list-card">
                            <div className="lib-list-header">
                                <span>{t('library.colPreview', '预览')}</span>
                                <span>{t('workspace.character', '角色')}</span>
                                <span>{t('library.colName', '模组名称')}</span>
                                <span>{t('home.colStatus', '状态')}</span>
                                <span>{t('library.keybinds', '键位')}</span>
                                <span>{t('library.colSize', '大小')}</span>
                                <span>{t('home.colAction', '操作')}</span>
                            </div>
                            <div className="lib-list-scroll" ref={listScrollRef}>
                                <div style={{ height: listVirtualizer.getTotalSize(), position: 'relative' }}>
                                    {listVirtualizer.getVirtualItems().map((vRow) => {
                                        const entry = filtered[vRow.index];
                                        const previewUrl = entry.preview
                                            ? studioFileUrl(entry.preview.rootId, entry.preview.relativePath)
                                            : null;
                                        const fullUrl = entry.previewFull
                                            ? studioFileUrl(entry.previewFull.rootId, entry.previewFull.relativePath)
                                            : previewUrl;
                                        const pending = Boolean(pendingFolders[entry.folder_name]);
                                        return (
                                            <div
                                                key={entry.folder_name}
                                                className="lib-list-row"
                                                style={{
                                                    transform: `translateY(${vRow.start}px)`,
                                                    backgroundColor: entry.active
                                                        ? 'rgba(16, 185, 129, 0.06)'
                                                        : vRow.index % 2 === 1
                                                          ? 'var(--studio-card-subtle)'
                                                          : undefined,
                                                }}
                                            >
                                                <div>
                                                    <ListThumb
                                                        url={previewUrl}
                                                        onClick={() => fullUrl && setLightbox({ title: entry.folder_name, url: fullUrl })}
                                                    />
                                                </div>
                                                <div className="lib-ellipsis" title={entry.char_display}>
                                                    <span style={{ fontSize: 12.5 }}>{entry.char_display}</span>
                                                </div>
                                                <div className="lib-ellipsis" title={entry.folder_name}>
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
                                                <div className="lib-tabular" style={{ fontSize: 12 }}>
                                                    {entry.switch_count || '—'}
                                                </div>
                                                <div className="lib-tabular" style={{ fontSize: 12 }}>
                                                    {entry.size_mb.toFixed(1)} MB
                                                </div>
                                                <div style={{ display: 'flex', gap: 5, alignItems: 'center', whiteSpace: 'nowrap' }}>
                                                    <button
                                                        type="button"
                                                        className="lib-toggle-btn"
                                                        data-active={entry.active}
                                                        disabled={pending}
                                                        style={{ flex: 'none', minWidth: 66 }}
                                                        onClick={() => void act(entry.active ? 'library.deactivate' : 'library.activate', entry)}
                                                    >
                                                        {pending ? (
                                                            <Spinner size="extra-tiny" />
                                                        ) : entry.active ? (
                                                            t('library.deactivate', '停用')
                                                        ) : (
                                                            t('library.activate', '激活')
                                                        )}
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="lib-icon-action"
                                                        onClick={() => openInViewer(entry)}
                                                        title={t('library.preview3d', '在 3D 查看器中打开')}
                                                        aria-label={t('library.preview3d', '在 3D 查看器中打开')}
                                                    >
                                                        <ViewerIcon size={14} />
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="lib-icon-action"
                                                        disabled={entry.switch_count <= 0}
                                                        onClick={() => setKeybindTarget(entry)}
                                                        title={t('library.keybinds', '键位')}
                                                        aria-label={t('library.keybinds', '键位')}
                                                    >
                                                        <KeyIcon size={14} />
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="lib-icon-action"
                                                        disabled={!entry.path}
                                                        onClick={() => void openLocalPath(entry.path || '')}
                                                        title={t('library.openDir', '打开目录')}
                                                        aria-label={t('library.openDir', '打开目录')}
                                                    >
                                                        <ExternalLinkIcon size={14} />
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="lib-icon-action"
                                                        onClick={() => setDeleteTarget(entry)}
                                                        title={t('library.deleteTitle', '删除')}
                                                        aria-label={t('library.deleteTitle', '删除')}
                                                    >
                                                        <TrashIcon size={14} />
                                                    </button>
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
                <DialogSurface style={{ maxWidth: 880, width: '90vw' }}>
                    <DialogBody>
                        <DialogTitle>{lightbox?.title}</DialogTitle>
                        <DialogContent style={{ textAlign: 'center' }}>
                            {lightbox ? (
                                <img
                                    src={lightbox.url}
                                    alt={lightbox.title}
                                    style={{ maxWidth: '100%', maxHeight: '72vh', borderRadius: 10 }}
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
                    width: 42,
                    height: 42,
                    borderRadius: 7,
                    backgroundColor: 'var(--studio-card-subtle)',
                    border: '1px solid var(--studio-border)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'var(--studio-text-muted)',
                }}
            >
                <FolderIcon size={16} />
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
                width: 42,
                height: 42,
                borderRadius: 7,
                border: '1px solid var(--studio-border)',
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
    coverHeight,
    selected,
    pending,
    onSelect,
    onActivate,
    onDeactivate,
    onArchive,
    onDelete,
    onKeybind,
    onPreview3d,
    onConvertBem,
    onOpenDir,
    onLightbox,
}: {
    entry: ModEntry;
    coverHeight: number;
    selected: boolean;
    pending: boolean;
    onSelect: () => void;
    onActivate: () => void;
    onDeactivate: () => void;
    onArchive: () => void;
    onDelete: () => void;
    onKeybind: () => void;
    onPreview3d: () => void;
    onConvertBem?: () => void;
    onOpenDir: () => void;
    onLightbox: (url: string) => void;
}) {
    const { t } = useTranslation();
    const [imgError, setImgError] = useState(false);
    const previewUrl = entry.preview && !imgError ? studioFileUrl(entry.preview.rootId, entry.preview.relativePath) : null;
    const fullUrl = entry.previewFull && !imgError
        ? studioFileUrl(entry.previewFull.rootId, entry.previewFull.relativePath)
        : previewUrl;

    return (
        <div
            className="lib-card"
            data-active={entry.active}
            data-selected={selected}
            onClick={onSelect}
        >
            <div
                className="lib-cover"
                style={{ height: coverHeight }}
                onClick={(e) => {
                    if (fullUrl) {
                        e.stopPropagation();
                        onLightbox(fullUrl);
                    }
                }}
            >
                {previewUrl ? (
                    <img
                        className="lib-cover-img"
                        src={previewUrl}
                        loading="lazy"
                        decoding="async"
                        onError={() => setImgError(true)}
                        alt=""
                    />
                ) : (
                    <div className="lib-cover-empty">
                        <FolderIcon size={24} />
                        <span>{t('library.noPreview', '暂无预览图')}</span>
                    </div>
                )}
                <div className="lib-cover-top">
                    <span className="lib-cover-pill lib-cover-pill-char">{entry.char_display}</span>
                    <div className="lib-cover-badges">
                        {entry.active ? (
                            <span className="lib-cover-pill lib-cover-pill-active">
                                <span className="lib-cover-active-dot" aria-hidden="true" />
                                {t('library.active', '已激活')}
                            </span>
                        ) : null}
                        <ExportStaleBadge entry={entry} t={t} />
                    </div>
                </div>
                {previewUrl ? (
                    <span className="lib-cover-zoom">{t('library.quickPreview', '点击放大')}</span>
                ) : null}
            </div>

            <div className="lib-card-body">
                <div className="lib-card-title" title={entry.folder_name}>
                    {entry.folder_name}
                </div>
                <div className="lib-card-meta">
                    <span>{entry.size_mb.toFixed(1)} MB</span>
                    {entry.switch_count > 0 ? (
                        <span>· {entry.switch_count} {t('library.keybinds', '键位')}</span>
                    ) : null}
                    {!entry.active && entry.in_mods ? (
                        <span>· {t('library.inMods', '已安装')}</span>
                    ) : null}
                </div>

                <div className="lib-card-actions" onClick={(e) => e.stopPropagation()}>
                    <button
                        type="button"
                        className="lib-toggle-btn"
                        data-active={entry.active}
                        disabled={pending}
                        onClick={entry.active ? onDeactivate : onActivate}
                    >
                        {pending ? (
                            <Spinner size="extra-tiny" />
                        ) : entry.active ? (
                            t('library.deactivate', '停用')
                        ) : (
                            t('library.activate', '激活')
                        )}
                    </button>
                    <button
                        type="button"
                        className="lib-icon-action"
                        onClick={onPreview3d}
                        title={t('library.preview3d', '在 3D 查看器中打开')}
                        aria-label={t('library.preview3d', '在 3D 查看器中打开')}
                    >
                        <ViewerIcon size={14} />
                    </button>
                    <button
                        type="button"
                        className="lib-icon-action"
                        disabled={entry.switch_count <= 0}
                        onClick={onKeybind}
                        title={t('library.keybinds', '键位')}
                        aria-label={t('library.keybinds', '键位')}
                    >
                        <KeyIcon size={14} />
                    </button>
                    <Menu>
                        <MenuTrigger disableButtonEnhancement>
                            <button
                                type="button"
                                className="lib-icon-action"
                                aria-label={t('common.more', '更多')}
                                title={t('common.more', '更多')}
                            >
                                ⋯
                            </button>
                        </MenuTrigger>
                        <MenuPopover>
                            <MenuList>
                                <MenuItem onClick={onPreview3d}>{t('library.preview3d', '在 3D 查看器中打开')}</MenuItem>
                                {onConvertBem ? (
                                    <MenuItem onClick={onConvertBem}>{t('library.convertToBem', '转换为 BEM')}</MenuItem>
                                ) : null}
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
