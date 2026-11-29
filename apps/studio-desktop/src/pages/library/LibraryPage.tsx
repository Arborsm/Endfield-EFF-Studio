/**
 * EFF mod library: virtualized card grid over plugin/mods + plugin/mod_library.
 * Covers activation/deactivation/archive/delete (with confirm), keybind
 * editing, texture optimization, EFMI batch conversion entry and drag import.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useVirtualizer } from '@tanstack/react-virtual';
import {
    makeStyles,
    tokens,
    Text,
    Button,
    Badge,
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
import { getCurrentWebviewWindow } from '@tauri-apps/api/webviewWindow';
import { useNavigate } from '@tanstack/react-router';
import { call, onNotification } from '../../rpc/client';
import { studioFileUrl } from '../../files/studioFileUrl';
import { useAppStore } from '../../stores/appStore';
import { KeybindEditor } from './KeybindEditor';

const useStyles = makeStyles({
    toolbar: { display: 'flex', gap: '8px', alignItems: 'center', margin: '12px 0', flexWrap: 'wrap' },
    scrollArea: { height: 'calc(100vh - 170px)', overflow: 'auto', position: 'relative' },
    row: { position: 'absolute', top: 0, left: 0, width: '100%', display: 'flex', gap: '10px', padding: '4px 0' },
    card: {
        flex: '1 1 0',
        minWidth: 0,
        borderRadius: tokens.borderRadiusMedium,
        backgroundColor: tokens.colorNeutralBackground2,
        overflow: 'hidden',
        display: 'flex',
        flexDirection: 'column',
    },
    preview: {
        width: '100%',
        aspectRatio: '1',
        objectFit: 'cover',
        backgroundColor: tokens.colorNeutralBackground3,
        display: 'block',
    },
    cardBody: { padding: '6px 8px 8px', display: 'flex', flexDirection: 'column', gap: '4px' },
    cardTitle: {
        fontSize: '12px',
        fontWeight: 600,
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
    },
    cardActions: { display: 'flex', gap: '4px', marginTop: '2px', flexWrap: 'wrap' },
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
}

interface ScanResult {
    entries: ModEntry[];
    active_count: number;
    library_count: number;
    unmanaged_count?: number;
    conflict_chars: string[];
    pluginRootId: string | null;
}

const CARD_MIN_WIDTH = 170;
const ROW_HEIGHT = 260;

export function LibraryPage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const gameDir = useAppStore((s) => s.settings.game_dir) as string | undefined;
    const [scan, setScan] = useState<ScanResult | null>(null);
    const [scanning, setScanning] = useState(false);
    const [query, setQuery] = useState('');
    const [deleteTarget, setDeleteTarget] = useState<ModEntry | null>(null);
    const [keybindTarget, setKeybindTarget] = useState<ModEntry | null>(null);
    const [error, setError] = useState<string>('');
    const [notice, setNotice] = useState<string>('');
    const [importOpen, setImportOpen] = useState(false);
    const [importPath, setImportPath] = useState('');
    const [busy, setBusy] = useState(false);
    const [dragOver, setDragOver] = useState(false);
    const scrollRef = useRef<HTMLDivElement>(null);
    const [columns, setColumns] = useState(4);
    const navigate = useNavigate();

    const refresh = useCallback(() => {
        setScanning(true);
        setError('');
        call<ScanResult>('library.scan', {})
            .then((result) => setScan(result))
            .catch((err) => setError(String(err)))
            .finally(() => setScanning(false));
    }, [gameDir]);

    useEffect(refresh, [refresh]);

    // Rescan on backend-driven mutations.
    useEffect(() => onNotification('mods.changed', () => refresh()), [refresh]);

    // Responsive column count from container width.
    useEffect(() => {
        const el = scrollRef.current;
        if (!el) return;
        const observer = new ResizeObserver(() => {
            setColumns(Math.max(2, Math.floor(el.clientWidth / CARD_MIN_WIDTH)));
        });
        observer.observe(el);
        return () => observer.disconnect();
    }, []);

    // File drag-drop import: EFF packages import into the library directly;
    // EFMI payloads stage under inputs/efmi-mods/_staging and join the queue.
    useEffect(() => {
        let unlisten: (() => void) | undefined;
        getCurrentWebviewWindow()
            .onDragDropEvent((event) => {
                if (event.payload.type === 'over') {
                    setDragOver(true);
                } else if (event.payload.type === 'leave') {
                    setDragOver(false);
                } else if (event.payload.type === 'drop') {
                    setDragOver(false);
                    void handleDrop(event.payload.paths);
                }
            })
            .then((fn) => { unlisten = fn; });
        return () => { unlisten?.(); };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const handleDrop = async (paths: string[]) => {
        if (!paths.length) return;
        setBusy(true);
        setNotice('');
        try {
            const result = await call<{ outcomes: Array<{ kind: string; path: string; staged?: string[]; imported?: string[]; error?: string }> }>(
                'library.drop',
                { paths },
            );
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
                        } catch { failures.push(dir); }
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
            setNotice(t('library.texoptStarted', 'texture optimization started for {{count}} mod(s) ({{job}})', {
                count: result.modCount,
                job: result.jobId,
            }));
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

    const filtered = useMemo(() => {
        const entries = scan?.entries ?? [];
        const q = query.trim().toLowerCase();
        if (!q) return entries;
        return entries.filter(
            (e) => e.folder_name.toLowerCase().includes(q) || e.char_display.toLowerCase().includes(q),
        );
    }, [scan, query]);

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

    if (error.includes('game directory is not configured')) {
        return (
            <div>
                <Text as="h1" size={600} weight="semibold">{t('nav.library')}</Text>
                <Text size={300} style={{ display: 'block', marginTop: 12, opacity: 0.7 }}>
                    {t('library.noGameDir', 'Game directory is not configured. Set it in the dependencies page or settings.')}
                </Text>
            </div>
        );
    }

    return (
        <div>
            <Text as="h1" size={600} weight="semibold">{t('nav.library')}</Text>
            <div className={styles.toolbar}>
                <Input
                    size="small"
                    placeholder={t('library.search', 'Search mods…')}
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    style={{ width: 220 }}
                />
                <Button size="small" onClick={refresh} disabled={scanning}>
                    {scanning ? '…' : '↻'}
                </Button>
                <Button size="small" disabled={busy} onClick={() => setImportOpen((v) => !v)}>
                    {t('library.import', 'Import')}
                </Button>
                <Button size="small" disabled={busy} onClick={() => void runTextureOptimize()}>
                    {t('library.texopt', 'Optimize textures')}
                </Button>
                <Button size="small" disabled={busy} onClick={() => void runEfmiBatch()}>
                    {t('library.efmiBatch', 'Convert all EFMI')}
                </Button>
                {scan ? (
                    <Text size={200} style={{ opacity: 0.7 }}>
                        {filtered.length} / {scan.entries.length} · {t('library.activeCount', 'active')}: {scan.active_count}
                        {scan.conflict_chars.length > 0 ? ` · ⚠ ${scan.conflict_chars.length} conflicts` : ''}
                    </Text>
                ) : null}
                {error && error !== 'game-dir-missing' ? (
                    <Text size={200} style={{ color: tokens.colorPaletteRedForeground1 }}>{error.slice(0, 120)}</Text>
                ) : null}
            </div>

            {importOpen ? (
                <div className={styles.toolbar} style={{ marginTop: 0 }}>
                    <Input
                        size="small"
                        placeholder={t('library.importPath', 'Path to .zip/.7z archive or mod folder')}
                        value={importPath}
                        onChange={(e) => setImportPath(e.target.value)}
                        style={{ width: 420 }}
                        onKeyDown={(e) => { if (e.key === 'Enter') void runImport(); }}
                    />
                    <Button size="small" appearance="primary" disabled={busy || !importPath.trim()} onClick={() => void runImport()}>
                        {t('library.importRun', 'Run import')}
                    </Button>
                </div>
            ) : null}
            {notice ? (
                <Text size={200} style={{ display: 'block', marginBottom: 6, color: tokens.colorPaletteGreenForeground1 }}>
                    {notice}
                </Text>
            ) : null}

            <div
                className={styles.scrollArea}
                ref={scrollRef}
                style={dragOver ? { outline: `2px dashed ${tokens.colorBrandStroke1}`, outlineOffset: -4 } : undefined}
            >
                {scan == null ? (
                    <Spinner style={{ marginTop: 40 }} />
                ) : (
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
                                            onActivate={() => void act('library.activate', entry)}
                                            onDeactivate={() => void act('library.deactivate', entry)}
                                            onArchive={() => void act('library.archive', entry)}
                                            onDelete={() => setDeleteTarget(entry)}
                                            onKeybind={() => setKeybindTarget(entry)}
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

            {keybindTarget ? (
                <KeybindEditor entry={keybindTarget} onClose={() => setKeybindTarget(null)} />
            ) : null}
        </div>
    );
}

function ModCard({
    entry,
    styles,
    onActivate,
    onDeactivate,
    onArchive,
    onDelete,
    onKeybind,
}: {
    entry: ModEntry;
    styles: Record<string, string>;
    onActivate: () => void;
    onDeactivate: () => void;
    onArchive: () => void;
    onDelete: () => void;
    onKeybind: () => void;
}) {
    const { t } = useTranslation();
    const [imgError, setImgError] = useState(false);
    const previewUrl = entry.preview && !imgError ? studioFileUrl(entry.preview.rootId, entry.preview.relativePath) : null;

    return (
        <div className={styles.card}>
            {previewUrl ? (
                <img className={styles.preview} src={previewUrl} loading="lazy" decoding="async" onError={() => setImgError(true)} alt="" />
            ) : (
                <div className={styles.preview} style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', opacity: 0.4 }}>
                    <Text size={100}>no preview</Text>
                </div>
            )}
            <div className={styles.cardBody}>
                <div className={styles.cardTitle} title={entry.folder_name}>{entry.folder_name}</div>
                <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                    <Badge size="small" color={entry.active ? 'success' : entry.in_mods ? 'warning' : 'informative'}>
                        {entry.active ? t('library.active', 'active') : entry.in_mods ? t('library.inMods', 'in mods') : t('library.archived', 'archived')}
                    </Badge>
                    <Text size={100} style={{ opacity: 0.65 }}>
                        {entry.char_display} · {entry.size_mb.toFixed(0)}MB
                    </Text>
                </div>
                <div className={styles.cardActions}>
                    {entry.active ? (
                        <Button size="small" onClick={onDeactivate}>{t('library.deactivate', 'Deactivate')}</Button>
                    ) : (
                        <Button size="small" appearance="primary" onClick={onActivate}>{t('library.activate', 'Activate')}</Button>
                    )}
                    <Menu>
                        <MenuTrigger disableButtonEnhancement>
                            <Button size="small">⋯</Button>
                        </MenuTrigger>
                        <MenuPopover>
                            <MenuList>
                                {entry.in_mods ? (
                                    <MenuItem onClick={onArchive}>{t('library.archive', 'Archive')}</MenuItem>
                                ) : null}
                                <MenuItem onClick={onKeybind}>{t('library.keybinds', 'Keybinds')}</MenuItem>
                                <MenuItem onClick={onDelete}>{t('library.deleteTitle', 'Delete')}</MenuItem>
                            </MenuList>
                        </MenuPopover>
                    </Menu>
                </div>
            </div>
        </div>
    );
}
