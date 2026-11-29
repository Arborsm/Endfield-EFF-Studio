/**
 * Visual package selector for the EFF 3D Viewer: browsable thumbnail grid over
 * installed mods + local exports, native OS folder picker button, and a
 * secondary collapsible manual-path input.
 */
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button, Input, Text } from '@fluentui/react-components';
import { studioFileUrl } from '../../files/studioFileUrl';
import { StatusPill } from '../../components/StudioPrimitives';
import { CloseIcon, FolderIcon, RefreshIcon, SearchIcon } from '../../components/Icons';
import type { ViewerPackageItem } from './types';

type SourceFilter = 'all' | 'mods' | 'library' | 'exports' | 'official';

export function PackageSelectorContent({
    darkGlass,
    packages,
    loadingPackages,
    pathInput,
    onPathInputChange,
    onLoadPath,
    onLoadPackageItem,
    onPickFolder,
    onRefreshPackages,
    maxGridHeight = 360,
}: {
    darkGlass: boolean;
    packages: ViewerPackageItem[];
    loadingPackages?: boolean;
    pathInput: string;
    onPathInputChange: (val: string) => void;
    onLoadPath: (path: string) => void;
    onLoadPackageItem: (item: ViewerPackageItem) => void;
    onPickFolder: () => void;
    onRefreshPackages: () => void;
    maxGridHeight?: number;
}) {
    const { t } = useTranslation();
    const [search, setSearch] = useState('');
    const [source, setSource] = useState<SourceFilter>('all');
    const [manualOpen, setManualOpen] = useState(false);

    const counts = useMemo(() => {
        const c = { all: packages.length, mods: 0, library: 0, exports: 0, official: 0 };
        for (const p of packages) c[p.source] += 1;
        return c;
    }, [packages]);

    const filtered = useMemo(() => {
        const q = search.trim().toLowerCase();
        return packages.filter((p) => {
            if (source !== 'all' && p.source !== source) return false;
            if (q && !p.name.toLowerCase().includes(q) && !p.charDisplay.toLowerCase().includes(q)) return false;
            return true;
        });
    }, [packages, source, search]);

    const sourceTabs: Array<{ id: SourceFilter; label: string; count: number }> = [
        { id: 'all', label: t('viewer.sourceAll', '全部'), count: counts.all },
        { id: 'mods', label: t('viewer.sourceMods', '已激活'), count: counts.mods },
        { id: 'exports', label: t('viewer.sourceExports', '本地导出'), count: counts.exports },
        { id: 'library', label: t('viewer.sourceLibrary', '模组库'), count: counts.library },
        { id: 'official', label: t('viewer.sourceOfficial', '官方解包'), count: counts.official },
    ];

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, minHeight: 0 }}>
            {/* Top Action Row: Native Folder Picker + Search + Refresh */}
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <Button appearance="primary" icon={<FolderIcon size={14} />} onClick={onPickFolder}>
                    {t('viewer.pickFolder', '选择文件夹…')}
                </Button>
                <Input
                    size="small"
                    style={{ flex: 1, minWidth: 160 }}
                    contentBefore={<SearchIcon size={13} />}
                    placeholder={t('library.search', 'Search mods…')}
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                />
                <Button
                    size="small"
                    icon={<RefreshIcon size={13} />}
                    disabled={loadingPackages}
                    onClick={onRefreshPackages}
                    title={t('deps.probe', '刷新')}
                />
            </div>

            {/* Source Filter Chips */}
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                {sourceTabs.map((tab) => (
                    <Button
                        key={tab.id}
                        size="small"
                        appearance={source === tab.id ? 'primary' : 'subtle'}
                        onClick={() => setSource(tab.id)}
                    >
                        {tab.label} ({tab.count})
                    </Button>
                ))}
                <div style={{ flex: 1 }} />
                <Button size="small" appearance="subtle" onClick={() => setManualOpen((v) => !v)}>
                    {t('viewer.manualPath', '手动输入路径')}
                </Button>
            </div>

            {manualOpen ? (
                <div style={{ display: 'flex', gap: 8 }}>
                    <Input
                        size="small"
                        style={{ flex: 1 }}
                        placeholder={t('viewer.packagePath', 'Path to an exported EFF package directory')}
                        value={pathInput}
                        onChange={(e) => onPathInputChange(e.target.value)}
                        onKeyDown={(e) => {
                            if (e.key === 'Enter' && pathInput.trim()) onLoadPath(pathInput);
                        }}
                    />
                    <Button
                        size="small"
                        appearance="primary"
                        disabled={!pathInput.trim()}
                        onClick={() => onLoadPath(pathInput)}
                    >
                        {t('viewer.load', 'Load')}
                    </Button>
                </div>
            ) : null}

            {/* Visual Thumbnail Cards Grid */}
            {filtered.length > 0 ? (
                <div
                    style={{
                        display: 'grid',
                        gridTemplateColumns: 'repeat(auto-fill, minmax(168px, 1fr))',
                        gap: 10,
                        maxHeight: maxGridHeight,
                        overflowY: 'auto',
                        paddingRight: 2,
                    }}
                >
                    {filtered.map((item) => {
                        const thumb = item.preview ? studioFileUrl(item.preview.rootId, item.preview.relativePath) : null;
                        return (
                            <button
                                key={`${item.source}-${item.path}`}
                                type="button"
                                onClick={() => onLoadPackageItem(item)}
                                style={{
                                    textAlign: 'left',
                                    padding: 0,
                                    borderRadius: 10,
                                    overflow: 'hidden',
                                    border: item.active
                                        ? '1.5px solid #22C55E'
                                        : '1px solid rgba(128,140,160,0.28)',
                                    background: darkGlass ? 'rgba(255,255,255,0.05)' : 'rgba(255,255,255,0.78)',
                                    color: 'inherit',
                                    cursor: 'pointer',
                                    display: 'flex',
                                    flexDirection: 'column',
                                }}
                            >
                                <div
                                    style={{
                                        height: 108,
                                        width: '100%',
                                        background: 'rgba(128,140,160,0.12)',
                                        position: 'relative',
                                        overflow: 'hidden',
                                    }}
                                >
                                    {thumb ? (
                                        <img
                                            src={thumb}
                                            alt=""
                                            loading="lazy"
                                            style={{
                                                width: '100%',
                                                height: '100%',
                                                objectFit: 'cover',
                                                objectPosition: '50% 18%',
                                            }}
                                        />
                                    ) : (
                                        <div
                                            style={{
                                                width: '100%',
                                                height: '100%',
                                                display: 'flex',
                                                alignItems: 'center',
                                                justifyContent: 'center',
                                                fontSize: 11,
                                                opacity: 0.5,
                                            }}
                                        >
                                            {item.source === 'exports'
                                                ? t('viewer.sourceExports', '本地导出')
                                                : item.source === 'official'
                                                    ? t('viewer.sourceOfficial', '官方解包')
                                                    : t('library.noPreview', '暂无预览图')}
                                        </div>
                                    )}
                                    <span
                                        style={{
                                            position: 'absolute',
                                            top: 6,
                                            left: 6,
                                            background: 'rgba(15,23,42,0.76)',
                                            color: '#F8FAFC',
                                            fontSize: 10,
                                            fontWeight: 600,
                                            borderRadius: 5,
                                            padding: '2px 6px',
                                        }}
                                    >
                                        {item.charDisplay}
                                    </span>
                                </div>
                                <div style={{ padding: '7px 9px', display: 'flex', flexDirection: 'column', gap: 3 }}>
                                    <span
                                        style={{
                                            fontSize: 12,
                                            fontWeight: 600,
                                            overflow: 'hidden',
                                            textOverflow: 'ellipsis',
                                            whiteSpace: 'nowrap',
                                        }}
                                        title={item.name}
                                    >
                                        {item.name}
                                    </span>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                                        {typeof item.sizeMb === 'number' ? (
                                            <span style={{ fontSize: 11, opacity: 0.7 }}>{item.sizeMb.toFixed(1)} MB</span>
                                        ) : null}
                                        {item.active ? (
                                            <StatusPill tone="success" style={{ height: 18, fontSize: 10 }}>
                                                {t('library.active', 'active')}
                                            </StatusPill>
                                        ) : null}
                                    </div>
                                </div>
                            </button>
                        );
                    })}
                </div>
            ) : (
                <div
                    style={{
                        padding: '22px 14px',
                        textAlign: 'center',
                        borderRadius: 10,
                        border: '1px dashed rgba(128,140,160,0.32)',
                    }}
                >
                    <Text size={200} style={{ opacity: 0.72 }}>
                        {t('viewer.noPackages', '暂未发现已安装或已导出的 EFF 模组，请点击上方「选择文件夹…」或从模组库跳转预览。')}
                    </Text>
                </div>
            )}
        </div>
    );
}

export function PackagePickerModal({
    open,
    darkGlass,
    packages,
    loadingPackages,
    pathInput,
    onPathInputChange,
    onLoadPath,
    onLoadPackageItem,
    onPickFolder,
    onRefreshPackages,
    onClose,
}: {
    open: boolean;
    darkGlass: boolean;
    packages: ViewerPackageItem[];
    loadingPackages?: boolean;
    pathInput: string;
    onPathInputChange: (val: string) => void;
    onLoadPath: (path: string) => void;
    onLoadPackageItem: (item: ViewerPackageItem) => void;
    onPickFolder: () => void;
    onRefreshPackages: () => void;
    onClose: () => void;
}) {
    const { t } = useTranslation();

    if (!open) return null;

    return (
        <div
            onClick={onClose}
            style={{
                position: 'absolute',
                inset: 0,
                zIndex: 40,
                backgroundColor: 'rgba(10, 14, 22, 0.45)',
                backdropFilter: 'blur(4px)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                padding: 24,
                pointerEvents: 'auto',
            }}
        >
            <div
                className={darkGlass ? 'wf-glass-dark' : 'wf-glass'}
                onClick={(e) => e.stopPropagation()}
                style={{
                    width: 'min(780px, 100%)',
                    maxHeight: '82vh',
                    borderRadius: 16,
                    padding: 18,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 12,
                }}
            >
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <Text size={400} weight="semibold" style={{ flex: 1 }}>
                        {t('viewer.pickerTitle', '选择 EFF 模组包')}
                    </Text>
                    <button type="button" className="wf-icon-btn" onClick={onClose} aria-label={t('common.close')}>
                        <CloseIcon size={16} />
                    </button>
                </div>

                <PackageSelectorContent
                    darkGlass={darkGlass}
                    packages={packages}
                    loadingPackages={loadingPackages}
                    pathInput={pathInput}
                    onPathInputChange={onPathInputChange}
                    onLoadPath={onLoadPath}
                    onLoadPackageItem={onLoadPackageItem}
                    onPickFolder={onPickFolder}
                    onRefreshPackages={onRefreshPackages}
                    maxGridHeight={420}
                />
            </div>
        </div>
    );
}
