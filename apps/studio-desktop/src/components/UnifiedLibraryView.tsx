/**
 * Shared Unified Mod Library view for EFMI and BEM ecosystems.
 *
 * Visually aligned 1:1 with EFF LibraryPage (`library.css`): full-viewport
 * split workspace with collapsible character rail, segmented status filter,
 * inline search, sort selector, Grid / List virtualized views, click-to-zoom
 * lightbox, and ecosystem-specific actions:
 * - EFMI: DISABLED-prefix toggle, one-click "Convert to EFF" & "Convert to BEM"
 * - BEM: runtime.ini toggle (single-per-character exclusivity), format version
 *        badge, structured BEM 1.1 option-group & BEM 1.5 driver-hotkey editor
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { useVirtualizer } from '@tanstack/react-virtual';
import { invoke } from '@tauri-apps/api/core';
import {
    Button,
    Dialog,
    DialogActions,
    DialogBody,
    DialogContent,
    DialogSurface,
    DialogTitle,
    Input,
    Menu,
    MenuItem,
    MenuList,
    MenuPopover,
    MenuTrigger,
    Spinner,
    Text,
} from '@fluentui/react-components';
import { call, onNotification } from '../rpc/client';
import { studioFileUrl } from '../files/studioFileUrl';
import { useAppStore } from '../stores/appStore';
import type { EcosystemScanResult, UnifiedModEntry } from '../ecosystems/types';
import { PageContainer, PageHeader, StatusPill, StudioCard, StudioSelect } from './StudioPrimitives';
import {
    LibraryProfileBar,
    useExclusivePerCharacter,
    type LibraryConflicts,
} from './LibraryProfileBar';
import {
    CloseIcon,
    ConvertIcon,
    ExternalLinkIcon,
    FolderIcon,
    GridIcon,
    ListIcon,
    PlusIcon,
    RefreshIcon,
    SearchIcon,
    SidebarToggleIcon,
    SlidersIcon,
    TrashIcon,
    ViewerIcon,
} from './Icons';
import '../pages/library/library.css';

const isTauri = () => typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;

const GRID_GAP = 12;
const CARD_TARGET_WIDTH = 208;
const CARD_BODY_HEIGHT = 118;
const GRID_ROW_PADDING = 14;
const LIST_ROW_HEIGHT = 58;

type StatusFilter = 'all' | 'active' | 'archived';
type SortMode = 'active' | 'name' | 'size' | 'switches';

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

interface AppearanceOption {
    id: string;
    name: string;
}

interface BemOptionGroup {
    id: string;
    name: string;
    default: string;
    choices: Array<{ id: string; name: string }>;
}

interface BemDriverMeta {
    id: string;
    name: string;
    default_hotkey?: string;
}

function parseKvPairs(raw: string): Record<string, string> {
    const out: Record<string, string> = {};
    for (const seg of raw.split('&')) {
        const trimmed = seg.trim();
        if (!trimmed) continue;
        const idx = trimmed.indexOf(':');
        if (idx <= 0) continue;
        out[trimmed.slice(0, idx).trim()] = trimmed.slice(idx + 1).trim();
    }
    return out;
}

function serializeKvPairs(entries: Array<[string, string]>): string {
    return entries
        .filter(([k, v]) => k.trim() !== '' && v.trim() !== '')
        .map(([k, v]) => `${k.trim()}:${v.trim()}`)
        .join('&');
}

function hasBemPresetOptions(entry: UnifiedModEntry): boolean {
    return (
        ((entry.meta?.appearances as AppearanceOption[] | undefined)?.length ?? 0) > 1 ||
        ((entry.meta?.option_groups as BemOptionGroup[] | undefined)?.length ?? 0) > 0 ||
        ((entry.meta?.drivers as BemDriverMeta[] | undefined)?.length ?? 0) > 0
    );
}

export function UnifiedLibraryView({ ecosystem }: { ecosystem: 'efmi' | 'bem' }) {
    const { t, i18n } = useTranslation();
    const navigate = useNavigate();
    const settings = useAppStore((s) => s.settings);
    const updateSettings = useAppStore((s) => s.updateSettings);
    const setViewerTarget = useAppStore((s) => s.setViewerTarget);
    const setPendingWorkspaceMod = useAppStore((s) => s.setPendingWorkspaceMod);
    const setPendingBemMod = useAppStore((s) => s.setPendingBemMod);
    const setActiveEcosystem = useAppStore((s) => s.setActiveEcosystem);

    const [scan, setScan] = useState<EcosystemScanResult | null>(null);
    const [scanning, setScanning] = useState(false);
    const [query, setQuery] = useState('');
    const [charFilter, setCharFilter] = useState('');
    const [charSearch, setCharSearch] = useState('');
    const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
    const [sortMode, setSortMode] = useState<SortMode>('active');
    const [showCharRail, setShowCharRail] = useState(true);
    const [selectedId, setSelectedId] = useState('');
    const [viewMode, setViewMode] = useState<'grid' | 'list'>(
        settings.library_view_mode === 'list' ? 'list' : 'grid',
    );
    const [pendingIds, setPendingIds] = useState<Record<string, boolean>>({});
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [deleteTarget, setDeleteTarget] = useState<UnifiedModEntry | null>(null);
    const [lightbox, setLightbox] = useState<{ title: string; url: string } | null>(null);
    const [bemPresetTarget, setBemPresetTarget] = useState<UnifiedModEntry | null>(null);
    const [bemSelectedVal, setBemSelectedVal] = useState('');
    const [bemGroupSelections, setBemGroupSelections] = useState<Record<string, string>>({});
    const [bemDriverHotkeys, setBemDriverHotkeys] = useState<Record<string, string>>({});

    const [gridEl, setGridEl] = useState<HTMLDivElement | null>(null);
    const listScrollRef = useRef<HTMLDivElement>(null);
    const [gridLayout, setGridLayout] = useState({ columns: 4, coverHeight: 168 });

    const refresh = useCallback(
        (force = false) => {
            setScanning(true);
            setError('');
            call<EcosystemScanResult>('ecosystem.mods.scan', { ecosystem, force })
                .then((res) => setScan(res))
                .catch((err) => setError(String(err)))
                .finally(() => setScanning(false));
        },
        [ecosystem],
    );

    useEffect(() => {
        refresh(false);
    }, [refresh]);

    useEffect(() => {
        return onNotification('ecosystem.mods.changed', (params) => {
            const p = params as { ecosystem?: string; scan?: EcosystemScanResult } | undefined;
            if (p?.ecosystem === ecosystem && p.scan) {
                setScan(p.scan);
                setScanning(false);
            }
        });
    }, [ecosystem]);

    // Callback-ref driven ResizeObserver matching LibraryPage proportions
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

    const entries = scan?.entries ?? [];
    const displayCharOf = useCallback(
        (e: UnifiedModEntry) => e.char_display || t('library.otherChar', '未归类'),
        [t],
    );

    const charStats = useMemo(() => {
        const map = new Map<string, { count: number; hasActive: boolean }>();
        for (const e of entries) {
            const label = displayCharOf(e);
            const cur = map.get(label) ?? { count: 0, hasActive: false };
            cur.count += 1;
            if (e.enabled) cur.hasActive = true;
            map.set(label, cur);
        }
        const all = [...map.entries()].sort((a, b) => a[0].localeCompare(b[0], i18n.language));
        const q = charSearch.trim().toLowerCase();
        if (!q) return all;
        return all.filter(([name]) => name.toLowerCase().includes(q));
    }, [entries, displayCharOf, charSearch, i18n.language]);

    const scopedByCharAndQuery = useMemo(() => {
        let list = entries;
        if (charFilter) list = list.filter((e) => displayCharOf(e) === charFilter);
        const needle = query.trim().toLowerCase();
        if (needle) {
            list = list.filter(
                (e) =>
                    e.name.toLowerCase().includes(needle) ||
                    displayCharOf(e).toLowerCase().includes(needle) ||
                    e.id.toLowerCase().includes(needle),
            );
        }
        return list;
    }, [entries, charFilter, query, displayCharOf]);

    const statusCounts = useMemo(() => {
        let active = 0;
        for (const e of scopedByCharAndQuery) {
            if (e.enabled) active++;
        }
        return {
            all: scopedByCharAndQuery.length,
            active,
            archived: scopedByCharAndQuery.length - active,
        };
    }, [scopedByCharAndQuery]);

    const filtered = useMemo(() => {
        let list = scopedByCharAndQuery;
        if (statusFilter === 'active') list = list.filter((e) => e.enabled);
        else if (statusFilter === 'archived') list = list.filter((e) => !e.enabled);

        const sorted = [...list];
        sorted.sort((a, b) => {
            if (sortMode === 'active') {
                if (a.enabled !== b.enabled) return a.enabled ? -1 : 1;
                const ch = displayCharOf(a).localeCompare(displayCharOf(b), i18n.language);
                return ch !== 0 ? ch : a.name.localeCompare(b.name, i18n.language);
            }
            if (sortMode === 'size') return b.size_mb - a.size_mb;
            if (sortMode === 'switches') {
                return b.switch_count - a.switch_count || a.name.localeCompare(b.name, i18n.language);
            }
            return a.name.localeCompare(b.name, i18n.language);
        });
        return sorted;
    }, [scopedByCharAndQuery, statusFilter, sortMode, displayCharOf, i18n.language]);

    const { columns, coverHeight } = gridLayout;
    const rowHeight = coverHeight + CARD_BODY_HEIGHT + GRID_ROW_PADDING;

    const rows = useMemo(() => {
        const result: UnifiedModEntry[][] = [];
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

    const switchViewMode = (mode: 'grid' | 'list') => {
        setViewMode(mode);
        updateSettings({ library_view_mode: mode });
        void call('settings.set', { patch: { library_view_mode: mode } }).catch(() => undefined);
    };

    const [exclusivePerChar, setExclusivePerChar] = useExclusivePerCharacter();

    const onToggleMod = async (entry: UnifiedModEntry, enabled: boolean) => {
        setPendingIds((p) => ({ ...p, [entry.id]: true }));
        setError('');
        setNotice('');
        try {
            const res = await call<{ scan?: EcosystemScanResult; result?: { disabledPeers?: string[] } }>(
                'ecosystem.mods.toggle',
                {
                    ecosystem,
                    modId: entry.id,
                    enabled,
                    inActiveDir: entry.in_active_dir,
                    exclusive: exclusivePerChar,
                },
            );
            if (res.scan) setScan(res.scan);
            if (res.result?.disabledPeers?.length) {
                setNotice(
                    t('bem.autoDisabledPeers', '已自动停用同角色的其他 {{count}} 个 BEM 包以避免冲突', {
                        count: res.result.disabledPeers.length,
                    }),
                );
            }
        } catch (err) {
            setError(String(err));
        } finally {
            setPendingIds((p) => {
                const next = { ...p };
                delete next[entry.id];
                return next;
            });
        }
    };

    const onConfirmDelete = async () => {
        if (!deleteTarget) return;
        const target = deleteTarget;
        setDeleteTarget(null);
        setPendingIds((p) => ({ ...p, [target.id]: true }));
        setError('');
        try {
            const res = await call<{ scan?: EcosystemScanResult }>('ecosystem.mods.delete', {
                ecosystem,
                modId: target.id,
                inActiveDir: target.in_active_dir,
                confirm: true,
            });
            if (res.scan) setScan(res.scan);
        } catch (err) {
            setError(String(err));
        } finally {
            setPendingIds((p) => {
                const next = { ...p };
                delete next[target.id];
                return next;
            });
        }
    };

    const onImport = async () => {
        try {
            const picked =
                ecosystem === 'bem'
                    ? await call<{ path: string }>('app.pickFile', {
                          title: t('bem.pickFileTitle', '选择 .bem 或 BEM 压缩包'),
                          filter: 'BEM packages (*.bem;*.zip)|*.bem;*.zip|All files (*.*)|*.*',
                      })
                    : await call<{ path: string }>('app.pickDirectory', {
                          title: t('efmi.pickFolderTitle', '选择 EFMI 模组文件夹'),
                      });
            if (!picked?.path) return;
            setScanning(true);
            setError('');
            const res = await call<{ scan?: EcosystemScanResult }>('ecosystem.mods.import', {
                ecosystem,
                sourcePath: picked.path,
            });
            if (res.scan) setScan(res.scan);
            setNotice(t('library.importOk', '导入完成'));
        } catch (err) {
            setError(String(err));
        } finally {
            setScanning(false);
        }
    };

    const onPreview = (entry: UnifiedModEntry) => {
        setViewerTarget({ path: entry.path, name: entry.name, ecosystem });
        void navigate({ to: '/viewer' });
    };

    const onSendToConvert = (entry: UnifiedModEntry, targetEco: 'eff' | 'bem') => {
        if (targetEco === 'bem') {
            setPendingBemMod(entry.path);
            setActiveEcosystem('bem');
            void navigate({ to: '/eco/bem/convert' as '/' });
        } else {
            setPendingWorkspaceMod(entry.path);
            setActiveEcosystem('eff');
            void navigate({ to: '/workspace' });
        }
    };

    const openBemPresetModal = (entry: UnifiedModEntry) => {
        setBemPresetTarget(entry);
        const groups = (entry.meta?.option_groups as BemOptionGroup[] | undefined) ?? [];
        const drivers = (entry.meta?.drivers as BemDriverMeta[] | undefined) ?? [];
        const curRaw = String(entry.meta?.selected_options || entry.meta?.default_appearance_id || '');
        setBemSelectedVal(curRaw);

        const parsedOpts = parseKvPairs(curRaw);
        const nextGroups: Record<string, string> = {};
        for (const g of groups) {
            const validChoiceIds = new Set(g.choices.map((c) => c.id));
            const existing = parsedOpts[g.id];
            nextGroups[g.id] =
                existing && validChoiceIds.has(existing)
                    ? existing
                    : g.default || g.choices[0]?.id || '';
        }
        setBemGroupSelections(nextGroups);

        const parsedHotkeys = parseKvPairs(String(entry.meta?.driver_hotkeys || ''));
        const nextHotkeys: Record<string, string> = {};
        for (const d of drivers) {
            nextHotkeys[d.id] = parsedHotkeys[d.id] ?? d.default_hotkey ?? '';
        }
        setBemDriverHotkeys(nextHotkeys);
    };

    const resetBemOptionDefaults = () => {
        if (!bemPresetTarget) return;
        const groups = (bemPresetTarget.meta?.option_groups as BemOptionGroup[] | undefined) ?? [];
        const nextGroups: Record<string, string> = {};
        for (const g of groups) {
            nextGroups[g.id] = g.default || g.choices[0]?.id || '';
        }
        setBemGroupSelections(nextGroups);
    };

    const saveBemPreset = async () => {
        if (!bemPresetTarget) return;
        const groups = (bemPresetTarget.meta?.option_groups as BemOptionGroup[] | undefined) ?? [];
        const drivers = (bemPresetTarget.meta?.drivers as BemDriverMeta[] | undefined) ?? [];
        const appearances = (bemPresetTarget.meta?.appearances as AppearanceOption[] | undefined) ?? [];
        const payload: Record<string, unknown> = { packageId: bemPresetTarget.id };

        if (groups.length > 0) {
            payload.options = serializeKvPairs(
                groups.map((g) => [g.id, bemGroupSelections[g.id] ?? g.default ?? g.choices[0]?.id ?? '']),
            );
        } else if (appearances.length > 1) {
            payload.appearance = bemSelectedVal;
        }
        if (drivers.length > 0) {
            payload.driverHotkeys = serializeKvPairs(
                drivers.map((d) => [d.id, (bemDriverHotkeys[d.id] ?? '').toUpperCase()]),
            );
        }

        try {
            const res = await call<{ scan?: EcosystemScanResult }>('ecosystem.bem.saveSelection', payload);
            if (res.scan) setScan(res.scan);
            setBemPresetTarget(null);
            setNotice(t('bem.selectionSaved', '已保存到 runtime.ini'));
        } catch (err) {
            setError(String(err));
        }
    };

    return (
        <PageContainer fullHeight>
            <PageHeader
                title={
                    ecosystem === 'efmi'
                        ? t('nav.efmiLibrary', 'EFMI 模组管理')
                        : t('nav.bemLibrary', 'BEM 模组库')
                }
                badge={
                    scan ? (
                        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                            <StatusPill tone="neutral">
                                {filtered.length === entries.length
                                    ? entries.length
                                    : `${filtered.length} / ${entries.length}`}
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
                            ecosystem={ecosystem}
                            conflicts={(scan as (EcosystemScanResult & { conflicts?: LibraryConflicts }) | null)?.conflicts}
                            exclusive={exclusivePerChar}
                            onChangeExclusive={setExclusivePerChar}
                            onApplied={() => void refresh(true)}
                            onSelectConflictChar={(ch) => setCharFilter(ch)}
                        />
                        {ecosystem === 'bem' ? (
                            <Button
                                size="small"
                                icon={<ConvertIcon size={14} />}
                                onClick={() => void navigate({ to: '/eco/bem/convert' as '/' })}
                            >
                                {t('nav.bemConvert', 'BEM 转换')}
                            </Button>
                        ) : null}
                        {scan?.dir ? (
                            <Button size="small" icon={<FolderIcon size={14} />} onClick={() => void openLocalPath(scan.dir!)}>
                                {t('common.openDir', '打开目录')}
                            </Button>
                        ) : null}
                        <Button
                            size="small"
                            icon={<RefreshIcon size={14} className={scanning ? 'lib-spin' : undefined} />}
                            onClick={() => refresh(true)}
                            disabled={scanning}
                            title={t('deps.probe', '刷新')}
                        />
                        <Button size="small" appearance="primary" icon={<PlusIcon size={14} />} onClick={() => void onImport()}>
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

            {/* Unified Filter Toolbar matching EFF LibraryPage */}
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

            {ecosystem === 'bem' && scan?.isLiveBeDir === false && scan?.dir ? (
                <StudioCard tone="info" padding="7px 12px" style={{ marginBottom: 10, flexShrink: 0 }}>
                    <Text size={200}>
                        {t('bem.localLibraryHint', '未检测到本机 Better Endfield，当前使用本地 BEM 库目录')}：{scan.dir}
                    </Text>
                </StudioCard>
            ) : null}

            {notice ? (
                <StudioCard tone="ok" padding="8px 12px" style={{ marginBottom: 10, flexShrink: 0 }}>
                    <Text size={200}>{notice}</Text>
                </StudioCard>
            ) : null}

            {error ? (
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
                                <span className="lib-char-count">{entries.length}</span>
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
                                {entries.length === 0
                                    ? ecosystem === 'efmi'
                                        ? t('efmi.emptyTitle', '未扫描到 EFMI 模组')
                                        : t('bem.emptyTitle', '当前还没有 BEM 模组')
                                    : t('library.emptyFilter', '没有符合当前筛选条件的模组')}
                            </Text>
                            {entries.length === 0 ? (
                                <Text size={200} style={{ color: 'var(--studio-text-muted)', maxWidth: 420, textAlign: 'center' }}>
                                    {ecosystem === 'efmi'
                                        ? t('efmi.emptyHint', '可在依赖与设置页指定 XXMI EFMI Mods 目录，或直接将模组压缩包拖入窗口。')
                                        : t('bem.emptyHint', '点击右上角「BEM 转换」把 EFMI 模组转成 .bem，或直接拖入 .bem 文件。')}
                                </Text>
                            ) : hasActiveFilters ? (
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
                                                <UnifiedModCard
                                                    key={entry.id}
                                                    ecosystem={ecosystem}
                                                    entry={entry}
                                                    charLabel={displayCharOf(entry)}
                                                    coverHeight={coverHeight}
                                                    selected={selectedId === entry.id}
                                                    pending={Boolean(pendingIds[entry.id])}
                                                    onSelect={() => setSelectedId(entry.id)}
                                                    onToggle={() => void onToggleMod(entry, !entry.enabled)}
                                                    onPreview3d={() => onPreview(entry)}
                                                    onSendToConvert={(targetEco) => onSendToConvert(entry, targetEco)}
                                                    onOpenBemOptions={() => openBemPresetModal(entry)}
                                                    onOpenDir={() => void openLocalPath(entry.path)}
                                                    onDelete={() => setDeleteTarget(entry)}
                                                    onLightbox={(url) => setLightbox({ title: entry.name, url })}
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
                                <span>{ecosystem === 'bem' ? t('bem.optionsBtn', '选项') : t('library.keybinds', '键位')}</span>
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
                                        const fullUrl = entry.preview_full
                                            ? studioFileUrl(entry.preview_full.rootId, entry.preview_full.relativePath)
                                            : previewUrl;
                                        const pending = Boolean(pendingIds[entry.id]);
                                        const hasBemOpts = ecosystem === 'bem' && hasBemPresetOptions(entry);
                                        return (
                                            <div
                                                key={entry.id}
                                                className="lib-list-row"
                                                style={{
                                                    transform: `translateY(${vRow.start}px)`,
                                                    backgroundColor: entry.enabled
                                                        ? 'rgba(16, 185, 129, 0.06)'
                                                        : vRow.index % 2 === 1
                                                          ? 'var(--studio-card-subtle)'
                                                          : undefined,
                                                }}
                                            >
                                                <div>
                                                    <UnifiedListThumb
                                                        url={previewUrl}
                                                        onClick={() => fullUrl && setLightbox({ title: entry.name, url: fullUrl })}
                                                    />
                                                </div>
                                                <div className="lib-ellipsis" title={displayCharOf(entry)}>
                                                    <span style={{ fontSize: 12.5 }}>{displayCharOf(entry)}</span>
                                                </div>
                                                <div className="lib-ellipsis" title={entry.name}>
                                                    <span style={{ fontSize: 12.5, fontWeight: 600 }}>{entry.name}</span>
                                                </div>
                                                <div style={{ display: 'flex', gap: 4, alignItems: 'center', minWidth: 0 }}>
                                                    <StatusPill tone={entry.enabled ? 'success' : 'neutral'}>
                                                        {entry.enabled
                                                            ? t('library.active', '已激活')
                                                            : t('loader.disabled', '已停用')}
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
                                                        data-active={entry.enabled}
                                                        disabled={pending}
                                                        style={{ flex: 'none', minWidth: 66 }}
                                                        onClick={() => void onToggleMod(entry, !entry.enabled)}
                                                    >
                                                        {pending ? (
                                                            <Spinner size="extra-tiny" />
                                                        ) : entry.enabled ? (
                                                            t('library.deactivate', '停用')
                                                        ) : (
                                                            t('library.activate', '激活')
                                                        )}
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="lib-icon-action"
                                                        onClick={() => onPreview(entry)}
                                                        title={t('library.preview3d', '在 3D 查看器中打开')}
                                                        aria-label={t('library.preview3d', '在 3D 查看器中打开')}
                                                    >
                                                        <ViewerIcon size={14} />
                                                    </button>
                                                    {ecosystem === 'bem' ? (
                                                        <button
                                                            type="button"
                                                            className="lib-icon-action"
                                                            disabled={!hasBemOpts}
                                                            onClick={() => openBemPresetModal(entry)}
                                                            title={t('bem.optionsBtn', '选项')}
                                                            aria-label={t('bem.optionsBtn', '选项')}
                                                        >
                                                            <SlidersIcon size={14} />
                                                        </button>
                                                    ) : (
                                                        <Menu>
                                                            <MenuTrigger disableButtonEnhancement>
                                                                <button
                                                                    type="button"
                                                                    className="lib-icon-action"
                                                                    title={t('home.goConvert', '转换')}
                                                                    aria-label={t('home.goConvert', '转换')}
                                                                >
                                                                    <ConvertIcon size={14} />
                                                                </button>
                                                            </MenuTrigger>
                                                            <MenuPopover>
                                                                <MenuList>
                                                                    <MenuItem onClick={() => onSendToConvert(entry, 'eff')}>
                                                                        {t('efmi.convertToEff', '发送到 EFF 转换工作台')}
                                                                    </MenuItem>
                                                                    <MenuItem onClick={() => onSendToConvert(entry, 'bem')}>
                                                                        {t('efmi.convertToBem', '转换为 BEM')}
                                                                    </MenuItem>
                                                                </MenuList>
                                                            </MenuPopover>
                                                        </Menu>
                                                    )}
                                                    <button
                                                        type="button"
                                                        className="lib-icon-action"
                                                        disabled={!entry.path}
                                                        onClick={() => void openLocalPath(entry.path)}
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

            {/* Delete confirmation */}
            <Dialog open={deleteTarget != null} onOpenChange={(_, d) => { if (!d.open) setDeleteTarget(null); }}>
                <DialogSurface>
                    <DialogBody>
                        <DialogTitle>{t('library.deleteTitle', '删除模组')}</DialogTitle>
                        <DialogContent>
                            {t('library.deleteConfirmBody', '将永久删除 {{name}}，此操作不可撤销。', {
                                name: deleteTarget?.name ?? '',
                            })}
                        </DialogContent>
                        <DialogActions>
                            <Button appearance="secondary" onClick={() => setDeleteTarget(null)}>
                                {t('common.cancel', '取消')}
                            </Button>
                            <Button appearance="primary" onClick={() => void onConfirmDelete()}>
                                {t('library.deleteTitle', '删除模组')}
                            </Button>
                        </DialogActions>
                    </DialogBody>
                </DialogSurface>
            </Dialog>

            {/* Full-size preview lightbox */}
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
                            <Button onClick={() => setLightbox(null)}>{t('common.close', '关闭')}</Button>
                        </DialogActions>
                    </DialogBody>
                </DialogSurface>
            </Dialog>

            {/* BEM appearance / option-group / driver-hotkey preset editor */}
            <Dialog open={bemPresetTarget != null} onOpenChange={(_, d) => { if (!d.open) setBemPresetTarget(null); }}>
                <DialogSurface style={{ maxWidth: 520 }}>
                    <DialogBody>
                        <DialogTitle>{bemPresetTarget?.name}</DialogTitle>
                        <DialogContent>
                            {(() => {
                                const appearances = (bemPresetTarget?.meta?.appearances as AppearanceOption[] | undefined) ?? [];
                                const groups = (bemPresetTarget?.meta?.option_groups as BemOptionGroup[] | undefined) ?? [];
                                const drivers = (bemPresetTarget?.meta?.drivers as BemDriverMeta[] | undefined) ?? [];
                                return (
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                                        <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                                            {t('bem.presetHint', '选择保存在 runtime.ini 中的默认外观、选项或快捷键绑定：')}
                                        </Text>

                                        {groups.length > 0 ? (
                                            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                                                    <Text size={200} weight="semibold">
                                                        {t('bem.optionsSection', 'BEM 选项组')} ({groups.length})
                                                    </Text>
                                                    <Button size="small" appearance="subtle" onClick={resetBemOptionDefaults}>
                                                        {t('bem.resetDefaults', '恢复默认')}
                                                    </Button>
                                                </div>
                                                <div
                                                    style={{
                                                        maxHeight: 280,
                                                        overflowY: 'auto',
                                                        display: 'flex',
                                                        flexDirection: 'column',
                                                        gap: 8,
                                                        paddingRight: 4,
                                                    }}
                                                >
                                                    {groups.map((grp) => (
                                                        <div
                                                            key={grp.id}
                                                            style={{
                                                                display: 'grid',
                                                                gridTemplateColumns: 'minmax(120px, 1fr) minmax(150px, 1.2fr)',
                                                                alignItems: 'center',
                                                                gap: 8,
                                                            }}
                                                        >
                                                            <Text
                                                                size={200}
                                                                title={grp.id}
                                                                style={{
                                                                    overflow: 'hidden',
                                                                    textOverflow: 'ellipsis',
                                                                    whiteSpace: 'nowrap',
                                                                }}
                                                            >
                                                                {grp.name || grp.id}
                                                            </Text>
                                                            <StudioSelect
                                                                size="small"
                                                                value={bemGroupSelections[grp.id] ?? grp.default ?? grp.choices[0]?.id ?? ''}
                                                                onChange={(val) =>
                                                                    setBemGroupSelections((prev) => ({ ...prev, [grp.id]: val }))
                                                                }
                                                                options={grp.choices.map((c) => ({
                                                                    value: c.id,
                                                                    label: c.name || c.id,
                                                                }))}
                                                            />
                                                        </div>
                                                    ))}
                                                </div>
                                            </div>
                                        ) : appearances.length > 1 ? (
                                            <StudioSelect
                                                value={bemSelectedVal}
                                                onChange={setBemSelectedVal}
                                                options={appearances.map((a) => ({
                                                    value: a.id,
                                                    label: a.name || a.id,
                                                }))}
                                            />
                                        ) : null}

                                        {drivers.length > 0 ? (
                                            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                                <Text size={200} weight="semibold">
                                                    {t('bem.driverHotkeysSection', 'BEM 1.5 驱动快捷键 (driver_hotkeys)')}
                                                </Text>
                                                <div
                                                    style={{
                                                        maxHeight: 200,
                                                        overflowY: 'auto',
                                                        display: 'flex',
                                                        flexDirection: 'column',
                                                        gap: 8,
                                                        paddingRight: 4,
                                                    }}
                                                >
                                                    {drivers.map((drv) => (
                                                        <div
                                                            key={drv.id}
                                                            style={{
                                                                display: 'grid',
                                                                gridTemplateColumns: 'minmax(120px, 1fr) 150px',
                                                                alignItems: 'center',
                                                                gap: 8,
                                                            }}
                                                        >
                                                            <Text
                                                                size={200}
                                                                title={drv.id}
                                                                style={{
                                                                    overflow: 'hidden',
                                                                    textOverflow: 'ellipsis',
                                                                    whiteSpace: 'nowrap',
                                                                }}
                                                            >
                                                                {drv.name || drv.id}
                                                            </Text>
                                                            <Input
                                                                size="small"
                                                                value={bemDriverHotkeys[drv.id] ?? ''}
                                                                placeholder={t('bem.hotkeyPlaceholder', '例如 F7 / CTRL+1')}
                                                                onChange={(_, d) =>
                                                                    setBemDriverHotkeys((prev) => ({ ...prev, [drv.id]: d.value }))
                                                                }
                                                            />
                                                        </div>
                                                    ))}
                                                </div>
                                            </div>
                                        ) : null}
                                    </div>
                                );
                            })()}
                        </DialogContent>
                        <DialogActions>
                            <Button onClick={() => setBemPresetTarget(null)}>{t('common.cancel', '取消')}</Button>
                            <Button appearance="primary" onClick={() => void saveBemPreset()}>
                                {t('common.save', '保存')}
                            </Button>
                        </DialogActions>
                    </DialogBody>
                </DialogSurface>
            </Dialog>
        </PageContainer>
    );
}

function UnifiedListThumb({ url, onClick }: { url: string | null; onClick: () => void }) {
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

function UnifiedModCard({
    ecosystem,
    entry,
    charLabel,
    coverHeight,
    selected,
    pending,
    onSelect,
    onToggle,
    onPreview3d,
    onSendToConvert,
    onOpenBemOptions,
    onOpenDir,
    onDelete,
    onLightbox,
}: {
    ecosystem: 'efmi' | 'bem';
    entry: UnifiedModEntry;
    charLabel: string;
    coverHeight: number;
    selected: boolean;
    pending: boolean;
    onSelect: () => void;
    onToggle: () => void;
    onPreview3d: () => void;
    onSendToConvert: (targetEco: 'eff' | 'bem') => void;
    onOpenBemOptions: () => void;
    onOpenDir: () => void;
    onDelete: () => void;
    onLightbox: (url: string) => void;
}) {
    const { t } = useTranslation();
    const [imgError, setImgError] = useState(false);
    const previewUrl = entry.preview && !imgError ? studioFileUrl(entry.preview.rootId, entry.preview.relativePath) : null;
    const fullUrl =
        entry.preview_full && !imgError
            ? studioFileUrl(entry.preview_full.rootId, entry.preview_full.relativePath)
            : previewUrl;
    const bemVer = typeof entry.meta?.format_version === 'string' ? entry.meta.format_version : '';
    const hasBemOpts = ecosystem === 'bem' && hasBemPresetOptions(entry);

    return (
        <div
            className="lib-card"
            data-active={entry.enabled}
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
                    <span className="lib-cover-pill lib-cover-pill-char">{charLabel}</span>
                    <div className="lib-cover-badges">
                        {entry.enabled ? (
                            <span className="lib-cover-pill lib-cover-pill-active">
                                <span className="lib-cover-active-dot" aria-hidden="true" />
                                {t('library.active', '已激活')}
                            </span>
                        ) : null}
                        {ecosystem === 'bem' && bemVer ? (
                            <span className="lib-cover-pill lib-cover-pill-char">v{bemVer}</span>
                        ) : null}
                    </div>
                </div>
                {previewUrl ? (
                    <span className="lib-cover-zoom">{t('library.quickPreview', '点击放大')}</span>
                ) : null}
            </div>

            <div className="lib-card-body">
                <div className="lib-card-title" title={entry.name}>
                    {entry.name}
                </div>
                <div className="lib-card-meta">
                    <span>{entry.size_mb.toFixed(1)} MB</span>
                    {entry.switch_count > 0 ? (
                        <span>
                            · {entry.switch_count} {ecosystem === 'bem' ? t('bem.optionsBtn', '选项') : t('library.keybinds', '键位')}
                        </span>
                    ) : null}
                </div>

                <div className="lib-card-actions" onClick={(e) => e.stopPropagation()}>
                    <button
                        type="button"
                        className="lib-toggle-btn"
                        data-active={entry.enabled}
                        disabled={pending}
                        onClick={onToggle}
                    >
                        {pending ? (
                            <Spinner size="extra-tiny" />
                        ) : entry.enabled ? (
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
                    {ecosystem === 'bem' ? (
                        <button
                            type="button"
                            className="lib-icon-action"
                            disabled={!hasBemOpts}
                            onClick={onOpenBemOptions}
                            title={t('bem.optionsBtn', '选项')}
                            aria-label={t('bem.optionsBtn', '选项')}
                        >
                            <SlidersIcon size={14} />
                        </button>
                    ) : (
                        <Menu>
                            <MenuTrigger disableButtonEnhancement>
                                <button
                                    type="button"
                                    className="lib-icon-action"
                                    title={t('home.goConvert', '转换')}
                                    aria-label={t('home.goConvert', '转换')}
                                >
                                    <ConvertIcon size={14} />
                                </button>
                            </MenuTrigger>
                            <MenuPopover>
                                <MenuList>
                                    <MenuItem onClick={() => onSendToConvert('eff')}>
                                        {t('efmi.convertToEff', '发送到 EFF 转换工作台')}
                                    </MenuItem>
                                    <MenuItem onClick={() => onSendToConvert('bem')}>
                                        {t('efmi.convertToBem', '转换为 BEM')}
                                    </MenuItem>
                                </MenuList>
                            </MenuPopover>
                        </Menu>
                    )}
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
                                {ecosystem === 'efmi' ? (
                                    <>
                                        <MenuItem onClick={() => onSendToConvert('eff')}>
                                            {t('efmi.convertToEff', '发送到 EFF 转换工作台')}
                                        </MenuItem>
                                        <MenuItem onClick={() => onSendToConvert('bem')}>
                                            {t('efmi.convertToBem', '转换为 BEM')}
                                        </MenuItem>
                                    </>
                                ) : hasBemOpts ? (
                                    <MenuItem onClick={onOpenBemOptions}>{t('bem.optionsBtn', '选项')}</MenuItem>
                                ) : null}
                                {entry.path ? (
                                    <MenuItem onClick={onOpenDir}>{t('library.openDir', '打开目录')}</MenuItem>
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
