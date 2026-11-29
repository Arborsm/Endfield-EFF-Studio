/**
 * EFF mod library: PySide6 ModLibraryPage parity — 4:3 visual cards with
 * character/active overlay pills, lightbox preview, list view toggle,
 * character filter, conflict banner, keybind editor, texture optimization,
 * EFMI batch conversion, drag-drop import, and one-click 3D Viewer launch.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useVirtualizer } from '@tanstack/react-virtual';
import {
    makeStyles,
    Text,
    Button,
    Input,
    Select,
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
    Table,
    TableHeader,
    TableRow,
    TableHeaderCell,
    TableBody,
    TableCell,
} from '@fluentui/react-components';
import { getCurrentWebviewWindow } from '@tauri-apps/api/webviewWindow';
import { useNavigate } from '@tanstack/react-router';
import { call, onNotification } from '../../rpc/client';
import { studioFileUrl } from '../../files/studioFileUrl';
import { useAppStore } from '../../stores/appStore';
import { KeybindEditor } from './KeybindEditor';
import { StudioCard, StatusPill, PageHeader } from '../../components/StudioPrimitives';
import {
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

const useStyles = makeStyles({
    toolbar: {
        display: 'flex',
        gap: '8px',
        alignItems: 'center',
        marginBottom: '12px',
        flexWrap: 'wrap',
    },
    scrollArea: {
        height: 'calc(100vh - 210px)',
        overflow: 'auto',
        position: 'relative',
    },
    row: {
        position: 'absolute',
        top: 0,
        left: 0,
        width: '100%',
        display: 'flex',
        gap: '12px',
        padding: '4px 2px',
    },
    card: {
        flex: '1 1 0',
        minWidth: 0,
        borderRadius: '10px',
        backgroundColor: 'var(--studio-card-bg)',
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
        transition: 'border-color 0.14s ease, transform 0.12s ease',
    },
    cover: {
        position: 'relative',
        height: '166px',
        backgroundColor: 'var(--studio-card-subtle)',
        overflow: 'hidden',
        flexShrink: 0,
    },
    previewImg: {
        width: '100%',
        height: '100%',
        objectFit: 'cover',
        objectPosition: '50% 18%',
        display: 'block',
        cursor: 'pointer',
    },
    coverOverlay: {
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
    cardBody: {
        padding: '8px 10px 10px',
        display: 'flex',
        flexDirection: 'column',
        gap: '4px',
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
    },
});

interface ModEntry {
    folder_name: string;
    in_mods: boolean;
    active: boolean;
    managed: boolean;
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
            }}
        >
            {critical
                ? t('library.exportStaleCritical', '需重建')
                : t('library.exportStaleInfo', '建议重建')}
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

const CARD_MIN_WIDTH = 224;
const ROW_HEIGHT = 278;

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
    const [selectedFolder, setSelectedFolder] = useState('');
    const [viewMode, setViewMode] = useState<'grid' | 'list'>(
        settings.library_view_mode === 'list' ? 'list' : 'grid',
    );
    const [deleteTarget, setDeleteTarget] = useState<ModEntry | null>(null);
    const [keybindTarget, setKeybindTarget] = useState<ModEntry | null>(null);
    const [lightbox, setLightbox] = useState<{ title: string; url: string } | null>(null);
    const [error, setError] = useState<string>('');
    const [notice, setNotice] = useState<string>('');
    const [importOpen, setImportOpen] = useState(false);
    const [importPath, setImportPath] = useState('');
    const [busy, setBusy] = useState(false);
    const [dragOver, setDragOver] = useState(false);
    const scrollRef = useRef<HTMLDivElement>(null);
    const [columns, setColumns] = useState(4);

    const refresh = useCallback(() => {
        setScanning(true);
        setError('');
        call<ScanResult>('library.scan', {})
            .then((result) => setScan(result))
            .catch((err) => setError(String(err)))
            .finally(() => setScanning(false));
    }, [gameDir]);

    useEffect(refresh, [refresh]);
    useEffect(() => onNotification('mods.changed', () => refresh()), [refresh]);

    useEffect(() => {
        const el = scrollRef.current;
        if (!el) return;
        const updateCols = () => setColumns(Math.max(2, Math.min(5, Math.floor(el.clientWidth / CARD_MIN_WIDTH))));
        updateCols();
        const observer = new ResizeObserver(updateCols);
        observer.observe(el);
        return () => observer.disconnect();
    }, [viewMode]);

    // Guard Tauri drag-drop listener so plain Vite/Playwright browser previews never throw.
    useEffect(() => {
        if (typeof window === 'undefined' || !('__TAURI_INTERNALS__' in window)) return;
        let unlisten: (() => void) | undefined;
        try {
            getCurrentWebviewWindow()
                .onDragDropEvent((event) => {
                    if (event.payload.type === 'over') setDragOver(true);
                    else if (event.payload.type === 'leave') setDragOver(false);
                    else if (event.payload.type === 'drop') {
                        setDragOver(false);
                        void handleDrop(event.payload.paths);
                    }
                })
                .then((fn) => {
                    unlisten = fn;
                })
                .catch(() => undefined);
        } catch {
            // Non-Tauri context
        }
        return () => {
            unlisten?.();
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const handleDrop = async (paths: string[]) => {
        if (!paths.length) return;
        setBusy(true);
        setNotice('');
        try {
            const result = await call<{
                outcomes: Array<{ kind: string; path: string; staged?: string[]; imported?: string[]; error?: string }>;
            }>('library.drop', { paths });
            let imported = 0;
            let staged = 0;
            const failures: string[] = [];
            for (const outcome of result.outcomes) {
                if (outcome.kind === 'eff') imported += outcome.imported?.length ?? 0;
                else if (outcome.kind === 'efmi') {
                    for (const dir of outcome.staged ?? []) {
                        try {
                            await call('queue.add', { items: [{ modDir: dir, name: dir.replace(/.*[\\/]/, '') }] });
                            staged += 1;
                        } catch {
                            failures.push(dir);
                        }
                    }
                } else if (outcome.kind === 'error') failures.push(outcome.path);
            }
            const parts: string[] = [];
            if (imported) parts.push(t('library.dropImported', 'imported {{count}} EFF package(s)', { count: imported }));
            if (staged) parts.push(t('library.dropStaged', 'queued {{count}} EFMI mod(s) for conversion', { count: staged }));
            if (failures.length) parts.push(t('library.dropFailed', '{{count}} item(s) failed', { count: failures.length }));
            if (!parts.length) parts.push(t('library.dropUnknown', 'nothing recognized in dropped items'));
            setNotice(parts.join(' · '));
        } catch (err) {
            setError(String(err));
        } finally {
            setBusy(false);
        }
    };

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

    const runTextureOptimize = async () => {
        const targets = (scan?.entries ?? []).filter((e) => e.in_mods);
        if (!targets.length) {
            setNotice(t('library.texoptNone', 'no mods in the active folder to optimize'));
            return;
        }
        setBusy(true);
        try {
            const result = await call<{ jobId: string; modCount: number }>('library.optimizeTextures', {
                folders: targets.map((e) => ({ folder: e.folder_name, inMods: e.in_mods })),
            });
            setNotice(
                t('library.texoptStarted', 'texture optimization started for {{count}} mod(s) ({{job}})', {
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
                setNotice(t('library.batchAdded', 'queued {{count}} mod(s)', { count: result.added.length }));
                void navigate({ to: '/queue' });
            } else {
                setNotice(t('library.batchNone', 'no EFMI mods found to convert'));
            }
        } catch (err) {
            setError(String(err));
        } finally {
            setBusy(false);
        }
    };

    const charCounts = useMemo(() => {
        const counts = new Map<string, number>();
        for (const e of scan?.entries ?? []) {
            counts.set(e.char_display, (counts.get(e.char_display) ?? 0) + 1);
        }
        return [...counts.entries()].sort((a, b) => a[0].localeCompare(b[0]));
    }, [scan]);

    const filtered = useMemo(() => {
        let entries = scan?.entries ?? [];
        if (charFilter) entries = entries.filter((e) => e.char_display === charFilter);
        const q = query.trim().toLowerCase();
        if (!q) return entries;
        return entries.filter(
            (e) => e.folder_name.toLowerCase().includes(q) || e.char_display.toLowerCase().includes(q),
        );
    }, [scan, query, charFilter]);

    const rows = useMemo(() => {
        const result: ModEntry[][] = [];
        for (let i = 0; i < filtered.length; i += columns) {
            result.push(filtered.slice(i, i + columns));
        }
        return result;
    }, [filtered, columns]);

    const virtualizer = useVirtualizer({
        count: rows.length,
        getScrollElement: () => scrollRef.current,
        estimateSize: () => ROW_HEIGHT,
        overscan: 4,
    });

    const act = async (method: string, entry: ModEntry, extra: Record<string, unknown> = {}) => {
        try {
            await call(method, { folder: entry.folder_name, inMods: entry.in_mods, ...extra });
        } catch (err) {
            setError(String(err));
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
            <div>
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
            </div>
        );
    }

    return (
        <div>
            <PageHeader
                title={t('nav.library')}
                badge={
                    scan ? (
                        <StatusPill tone="info">
                            {filtered.length} / {scan.entries.length} · {t('library.activeCount', 'active')} {scan.active_count}
                        </StatusPill>
                    ) : null
                }
                actions={
                    <>
                        <Button size="small" icon={<SparklesIcon size={14} />} disabled={busy} onClick={() => void runTextureOptimize()}>
                            {t('library.texopt', 'Optimize textures')}
                        </Button>
                        <Button size="small" icon={<ConvertIcon size={14} />} disabled={busy} onClick={() => void runEfmiBatch()}>
                            {t('library.efmiBatch', 'Convert all EFMI')}
                        </Button>
                        <Button size="small" icon={<RefreshIcon size={14} />} onClick={refresh} disabled={scanning} />
                        <Button
                            size="small"
                            appearance="primary"
                            icon={<PlusIcon size={14} />}
                            disabled={busy}
                            onClick={() => setImportOpen((v) => !v)}
                        >
                            {t('library.import', 'Import')}
                        </Button>
                    </>
                }
            />

            {scan && scan.conflict_chars.length > 0 ? (
                <StudioCard tone="warn" padding="10px 14px" style={{ marginBottom: 10 }}>
                    <Text size={200}>
                        {t('library.conflictNotice', '检测到同角色多模组同时激活：{{chars}}', {
                            chars: scan.conflict_chars.join('、'),
                        })}
                    </Text>
                </StudioCard>
            ) : null}

            <div className={styles.toolbar}>
                <Input
                    size="small"
                    contentBefore={<SearchIcon size={13} />}
                    placeholder={t('library.search', 'Search mods…')}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    style={{ flex: 1, minWidth: 200, maxWidth: 360 }}
                />
                <Select
                    size="small"
                    style={{ minWidth: 160 }}
                    value={charFilter}
                    onChange={(e) => setCharFilter(e.target.value)}
                >
                    <option value="">
                        {t('library.allChars', '全部角色')} ({scan?.entries.length ?? 0})
                    </option>
                    {charCounts.map(([name, cnt]) => (
                        <option key={name} value={name}>
                            {name} ({cnt})
                        </option>
                    ))}
                </Select>
                <div style={{ flex: 1 }} />
                <Button
                    size="small"
                    appearance={viewMode === 'grid' ? 'primary' : 'secondary'}
                    icon={<GridIcon size={14} />}
                    onClick={() => switchViewMode('grid')}
                    title={t('library.gridView', '网格视图')}
                />
                <Button
                    size="small"
                    appearance={viewMode === 'list' ? 'primary' : 'secondary'}
                    icon={<ListIcon size={14} />}
                    onClick={() => switchViewMode('list')}
                    title={t('library.listView', '列表视图')}
                />
            </div>

            {importOpen ? (
                <StudioCard padding="10px 12px" style={{ marginBottom: 10 }}>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Input
                            size="small"
                            placeholder={t('library.importPath', 'Path to .zip/.7z archive or mod folder')}
                            value={importPath}
                            onChange={(e) => setImportPath(e.target.value)}
                            style={{ flex: 1, minWidth: 260 }}
                            onKeyDown={(e) => {
                                if (e.key === 'Enter') void runImport();
                            }}
                        />
                        <Button
                            size="small"
                            appearance="primary"
                            disabled={busy || !importPath.trim()}
                            onClick={() => void runImport()}
                        >
                            {t('library.importRun', 'Run import')}
                        </Button>
                    </div>
                </StudioCard>
            ) : null}

            {notice ? (
                <StudioCard tone="ok" padding="8px 12px" style={{ marginBottom: 10 }}>
                    <Text size={200}>{notice}</Text>
                </StudioCard>
            ) : null}

            {error && error !== 'game-dir-missing' ? (
                <StudioCard tone="warn" padding="8px 12px" style={{ marginBottom: 10 }}>
                    <Text size={200} style={{ color: '#F87171' }}>
                        {error.slice(0, 180)}
                    </Text>
                </StudioCard>
            ) : null}

            <div
                className={styles.scrollArea}
                ref={scrollRef}
                style={dragOver ? { outline: '2px dashed var(--studio-accent)', outlineOffset: -4, borderRadius: 10 } : undefined}
            >
                {scan == null ? (
                    <Spinner style={{ marginTop: 40 }} />
                ) : viewMode === 'grid' ? (
                    <div style={{ height: virtualizer.getTotalSize(), position: 'relative' }}>
                        {virtualizer.getVirtualItems().map((vRow) => {
                            const rowEntries = rows[vRow.index];
                            return (
                                <div
                                    key={vRow.key}
                                    className={styles.row}
                                    style={{ transform: `translateY(${vRow.start}px)`, height: ROW_HEIGHT }}
                                >
                                    {rowEntries.map((entry) => (
                                        <ModCard
                                            key={entry.folder_name}
                                            entry={entry}
                                            styles={styles}
                                            selected={selectedFolder === entry.folder_name}
                                            onSelect={() => setSelectedFolder(entry.folder_name)}
                                            onActivate={() => void act('library.activate', entry)}
                                            onDeactivate={() => void act('library.deactivate', entry)}
                                            onArchive={() => void act('library.archive', entry)}
                                            onDelete={() => setDeleteTarget(entry)}
                                            onKeybind={() => setKeybindTarget(entry)}
                                            onPreview3d={() => openInViewer(entry)}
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
                ) : (
                    <StudioCard padding="6px">
                        <Table size="small">
                            <TableHeader>
                                <TableRow>
                                    <TableHeaderCell style={{ width: 56 }}>{t('library.colPreview', '预览')}</TableHeaderCell>
                                    <TableHeaderCell>{t('workspace.character', '角色')}</TableHeaderCell>
                                    <TableHeaderCell>{t('library.colName', '模组名称')}</TableHeaderCell>
                                    <TableHeaderCell>{t('deps.status', '状态')}</TableHeaderCell>
                                    <TableHeaderCell>{t('library.keybinds', '键位')}</TableHeaderCell>
                                    <TableHeaderCell>{t('library.colSize', '大小')}</TableHeaderCell>
                                    <TableHeaderCell style={{ width: 268 }}>{t('home.colAction', '操作')}</TableHeaderCell>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {filtered.map((entry) => {
                                    const previewUrl = entry.preview
                                        ? studioFileUrl(entry.preview.rootId, entry.preview.relativePath)
                                        : null;
                                    return (
                                        <TableRow key={entry.folder_name}>
                                            <TableCell>
                                                {previewUrl ? (
                                                    <img
                                                        src={previewUrl}
                                                        alt=""
                                                        loading="lazy"
                                                        onClick={() => setLightbox({ title: entry.folder_name, url: previewUrl })}
                                                        style={{
                                                            width: 40,
                                                            height: 40,
                                                            borderRadius: 6,
                                                            objectFit: 'cover',
                                                            objectPosition: '50% 18%',
                                                            cursor: 'pointer',
                                                            display: 'block',
                                                        }}
                                                    />
                                                ) : (
                                                    <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                                                        —
                                                    </Text>
                                                )}
                                            </TableCell>
                                            <TableCell>{entry.char_display}</TableCell>
                                            <TableCell>
                                                <Text weight="medium" size={200}>
                                                    {entry.folder_name}
                                                </Text>
                                            </TableCell>
                                            <TableCell>
                                                <StatusPill tone={entry.active ? 'success' : entry.in_mods ? 'warning' : 'neutral'}>
                                                    {entry.active
                                                        ? t('library.active', 'active')
                                                        : entry.in_mods
                                                          ? t('library.inMods', 'in mods')
                                                          : t('library.archived', 'archived')}
                                                </StatusPill>{' '}
                                                <ExportStaleBadge entry={entry} t={t} />
                                            </TableCell>
                                            <TableCell>{entry.switch_count || '—'}</TableCell>
                                            <TableCell>{entry.size_mb.toFixed(1)} MB</TableCell>
                                            <TableCell>
                                                <div style={{ display: 'flex', gap: 5 }}>
                                                    {entry.active ? (
                                                        <Button size="small" onClick={() => void act('library.deactivate', entry)}>
                                                            {t('library.deactivate', 'Deactivate')}
                                                        </Button>
                                                    ) : (
                                                        <Button size="small" appearance="primary" onClick={() => void act('library.activate', entry)}>
                                                            {t('library.activate', 'Activate')}
                                                        </Button>
                                                    )}
                                                    <Button
                                                        size="small"
                                                        icon={<ViewerIcon size={13} />}
                                                        onClick={() => openInViewer(entry)}
                                                        title={t('library.preview3d', '在 3D 查看器中打开')}
                                                    >
                                                        {t('library.preview3dShort', '3D 预览')}
                                                    </Button>
                                                    <Button
                                                        size="small"
                                                        icon={<KeyIcon size={13} />}
                                                        disabled={entry.switch_count <= 0}
                                                        onClick={() => setKeybindTarget(entry)}
                                                        title={t('library.keybinds', 'Keybinds')}
                                                    />
                                                    <Button
                                                        size="small"
                                                        icon={<TrashIcon size={13} />}
                                                        onClick={() => setDeleteTarget(entry)}
                                                        title={t('library.deleteTitle', 'Delete')}
                                                    />
                                                </div>
                                            </TableCell>
                                        </TableRow>
                                    );
                                })}
                            </TableBody>
                        </Table>
                    </StudioCard>
                )}
            </div>

            <Dialog open={deleteTarget != null} onOpenChange={(_, d) => !d.open && setDeleteTarget(null)}>
                <DialogSurface>
                    <DialogBody>
                        <DialogTitle>{t('library.deleteTitle', 'Delete mod')}</DialogTitle>
                        <DialogContent>
                            {t('library.deleteConfirm', 'Permanently delete this mod folder? This cannot be undone.')}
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
                                {t('library.deleteTitle', 'Delete mod')}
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
        </div>
    );
}

function ModCard({
    entry,
    styles,
    selected,
    onSelect,
    onActivate,
    onDeactivate,
    onArchive,
    onDelete,
    onKeybind,
    onPreview3d,
    onLightbox,
}: {
    entry: ModEntry;
    styles: Record<string, string>;
    selected: boolean;
    onSelect: () => void;
    onActivate: () => void;
    onDeactivate: () => void;
    onArchive: () => void;
    onDelete: () => void;
    onKeybind: () => void;
    onPreview3d: () => void;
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
        <div className={styles.card} style={{ border }} onClick={onSelect}>
            <div className={styles.cover}>
                {previewUrl ? (
                    <img
                        className={styles.previewImg}
                        src={previewUrl}
                        loading="lazy"
                        decoding="async"
                        onError={() => setImgError(true)}
                        onClick={(e) => {
                            e.stopPropagation();
                            onLightbox(previewUrl);
                        }}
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
                <div className={styles.coverOverlay}>
                    <span
                        style={{
                            background: 'rgba(15, 23, 42, 0.78)',
                            color: '#F8FAFC',
                            borderRadius: 6,
                            padding: '2px 7px',
                            fontSize: 11,
                            fontWeight: 600,
                        }}
                    >
                        {entry.char_display}
                    </span>
                    {entry.active ? (
                        <span
                            style={{
                                background: 'rgba(21, 128, 61, 0.90)',
                                color: '#ECFDF5',
                                borderRadius: 6,
                                padding: '2px 7px',
                                fontSize: 11,
                                fontWeight: 600,
                            }}
                        >
                            {t('library.active', 'active')}
                        </span>
                    ) : null}
                    <ExportStaleBadge entry={entry} t={t} />
                </div>
            </div>

            <div className={styles.cardBody}>
                <div className={styles.cardTitle} title={entry.folder_name}>
                    {entry.folder_name}
                </div>
                <Text size={100} style={{ color: 'var(--studio-text-muted)' }}>
                    {entry.size_mb.toFixed(1)} MB
                    {entry.switch_count > 0 ? ` · ${entry.switch_count} ${t('library.keybinds', '键位')}` : ''}
                    {!entry.active && entry.in_mods ? ` · ${t('library.inMods', 'in mods')}` : ''}
                </Text>

                <div className={styles.cardActions} onClick={(e) => e.stopPropagation()}>
                    {entry.active ? (
                        <Button size="small" style={{ flex: 1 }} onClick={onDeactivate}>
                            {t('library.deactivate', 'Deactivate')}
                        </Button>
                    ) : (
                        <Button size="small" appearance="primary" style={{ flex: 1 }} onClick={onActivate}>
                            {t('library.activate', 'Activate')}
                        </Button>
                    )}
                    <Button
                        size="small"
                        icon={<ViewerIcon size={13} />}
                        onClick={onPreview3d}
                        title={t('library.preview3d', '在 3D 查看器中打开')}
                    >
                        {t('library.preview3dShort', '3D 预览')}
                    </Button>
                    <Button
                        size="small"
                        icon={<KeyIcon size={13} />}
                        disabled={entry.switch_count <= 0}
                        onClick={onKeybind}
                        title={t('library.keybinds', 'Keybinds')}
                    />
                    <Menu>
                        <MenuTrigger disableButtonEnhancement>
                            <Button size="small">⋯</Button>
                        </MenuTrigger>
                        <MenuPopover>
                            <MenuList>
                                <MenuItem onClick={onPreview3d}>{t('library.preview3d', '在 3D 查看器中打开')}</MenuItem>
                                {entry.in_mods ? (
                                    <MenuItem onClick={onArchive}>{t('library.archive', 'Archive')}</MenuItem>
                                ) : null}
                                <MenuItem onClick={onDelete}>{t('library.deleteTitle', 'Delete')}</MenuItem>
                            </MenuList>
                        </MenuPopover>
                    </Menu>
                </div>
            </div>
        </div>
    );
}
