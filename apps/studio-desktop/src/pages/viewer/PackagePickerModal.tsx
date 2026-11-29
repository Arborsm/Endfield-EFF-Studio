import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronRightIcon, CloseIcon, FolderIcon, RefreshIcon, SearchIcon } from '../../components/Icons';
import { studioFileUrl } from '../../files/studioFileUrl';
import type { ViewerPackageItem } from './types';

const sources = {
    all: 'viewer.sourceAll', official: 'viewer.sourceOfficial', mods: 'viewer.sourceMods',
    library: 'viewer.sourceLibrary', exports: 'viewer.sourceExports',
} as const;

interface PickerProps {
    packages: ViewerPackageItem[];
    loadingPackages: boolean;
    pathInput: string;
    onPathInputChange: (value: string) => void;
    onLoadPath: (path: string) => void;
    onLoadPackageItem: (item: ViewerPackageItem) => void;
    onPickFolder: () => void;
    onRefreshPackages: () => void;
    onClose?: () => void;
    currentPath?: string;
}

export function PackageSelectorContent({
    packages, loadingPackages, pathInput, onPathInputChange, onLoadPath, onLoadPackageItem,
    onPickFolder, onRefreshPackages, currentPath, onClose,
}: PickerProps) {
    const { t } = useTranslation();
    const [selectedSource, setSource] = useState<keyof typeof sources | null>(null);
    const source = selectedSource ?? 'all';
    const counts = {all: packages.length, official: 0, mods: 0, library: 0, exports: 0};
    for (const item of packages) counts[item.source]++;
    const [query, setQuery] = useState('');
    const [manual, setManual] = useState(false);
    const filtered = packages.filter(p => (source === 'all' || p.source === source)
        && (p.charDisplay + ' ' + p.name).toLowerCase().includes(query.trim().toLowerCase()));
    const portraits = useRef<HTMLDivElement>(null);
    useEffect(() => {
        const grid = portraits.current;
        const selected = grid?.querySelector<HTMLButtonElement>('[aria-pressed=true]');
        if (grid && selected) grid.scrollLeft += selected.getBoundingClientRect().left - grid.getBoundingClientRect().left - grid.clientWidth / 2 + selected.offsetWidth / 2;
    }, [source, currentPath, packages]);
    return (
        <div className="wf-roster">
            <div className="wf-roster-bar">
                <div className="wf-filters">
                    {(Object.keys(sources) as Array<keyof typeof sources>).map(id => (
                        <button key={id} type="button" aria-label={t(sources[id])} aria-pressed={source === id} onClick={() => setSource(id)}>{t(sources[id])} <small>{counts[id]}</small></button>
                    ))}
                </div>
                <label className="wf-search"><SearchIcon size={14} />
                    <input type="search" aria-label={t('viewer.searchPackages')} placeholder={t('viewer.searchPackages')} value={query} onChange={e => setQuery(e.target.value)} />
                </label>
                {([-1, 1] as const).map(direction => <button type="button" className="wf-icon-btn wf-scroll" key={direction}
                    title={t(direction < 0 ? 'viewer.previousPackages' : 'viewer.nextPackages')}
                    onClick={() => portraits.current?.scrollBy({ left: direction * portraits.current.clientWidth, behavior: 'smooth' })}>
                    <span style={{ display: 'inline-flex', transform: direction < 0 ? 'rotate(180deg)' : undefined }}><ChevronRightIcon size={14} /></span>
                </button>)}
                {onClose && <button type="button" className="wf-icon-btn" onClick={onClose} aria-label={t('common.close')}><CloseIcon size={15} /></button>}
            </div>
            {filtered.length ? (
                <div className="wf-portraits" ref={portraits}>
                    {filtered.map(p => {
                        const label = p.source === 'official' ? p.charDisplay : p.name;
                        return (
                            <button type="button" className="wf-portrait" key={p.path} title={p.name} aria-label={label}
                                aria-pressed={p.path === currentPath} onClick={() => onLoadPackageItem(p)}>
                                <span className="wf-portrait-image">
                                    {p.preview ? <img loading="lazy" alt="" src={studioFileUrl(p.preview.rootId, p.preview.relativePath)} /> : <FolderIcon size={24} />}
                                </span>
                                <span className="wf-portrait-name">{label}</span>
                                <span className="wf-portrait-detail" title={p.source === 'official' ? p.name : p.charDisplay}>{p.source === 'official' ? p.name : p.charDisplay}</span>
                                <span className="wf-portrait-detail">{[typeof p.sizeMb === 'number' ? p.sizeMb.toFixed(1) + ' MB' : '', p.active ? t('library.active') : ''].filter(Boolean).join(' · ')}</span>
                            </button>
                        );
                    })}
                </div>
            ) : <div className="wf-empty" role="status">{loadingPackages ? t('viewer.loadingPkg') : packages.length ? t('viewer.noMatches') : t('viewer.noPackages')}</div>}
            <div className="wf-roster-tools">
                <button type="button" onClick={onPickFolder}><FolderIcon size={14} />{t('viewer.pickFolder')}</button>
                <button type="button" aria-expanded={manual} onClick={() => setManual(!manual)}>{t('viewer.manualPath')}</button>
                <button type="button" className="wf-icon-btn" title={t('deps.probe')} onClick={onRefreshPackages} disabled={loadingPackages}><RefreshIcon size={14} /></button>
            </div>
            {manual && <form className="wf-path" onSubmit={e => { e.preventDefault(); if (pathInput.trim()) onLoadPath(pathInput); }}>
                <input autoFocus aria-label={t('viewer.packagePath')} placeholder={t('viewer.packagePath')} value={pathInput} onChange={e => onPathInputChange(e.target.value)} />
                <button type="submit" disabled={!pathInput.trim()}>{t('viewer.load')}</button>
            </form>}
        </div>
    );
}
