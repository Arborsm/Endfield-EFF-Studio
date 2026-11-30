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
    const { t, i18n } = useTranslation();
    const zh = i18n.language.startsWith('zh');
    const current = packages.find(item => item.path === currentPath);
    const [section, setSection] = useState<'official' | 'custom'>(current && current.source !== 'official' ? 'custom' : 'official');
    const [source, setSource] = useState<keyof typeof sources>('all');
    const [character, setCharacter] = useState('');
    const [category, setCategory] = useState(current?.category ?? 'operator');
    const official = section === 'official';
    const categories = {operator: ['干员','Operators'], npc: ['主要 NPC','Main NPCs'], minor: ['次要 NPC','Minor NPCs'], generic: ['通用 NPC','Generic NPCs'], weapon: ['武器','Weapons'], prop: ['道具','Props'], enemy: ['敌人','Enemies'], facility: ['设备','Facilities'], animal: ['动物','Animals']};
    const categoryNames = categories[category as keyof typeof categories] ?? categories.operator;
    const searchLabel = official
        ? (zh ? '搜索' + categoryNames[0].replace(' NPC', 'NPC') : 'Search ' + categoryNames[1])
        : t('viewer.searchPackages');
    const counts = {all: packages.length, official: 0, mods: 0, library: 0, exports: 0};
    for (const item of packages) counts[item.source]++;
    const [query, setQuery] = useState('');
    const [manual, setManual] = useState(false);
    const candidates = packages.filter(p => official
        ? p.source === 'official' && (p.category ?? 'operator') === category
        : p.source !== 'official' && (source === 'all' || p.source === source));
    const characters = official ? [] : Array.from(new Set(candidates.map(p => p.charDisplay))).filter(Boolean).sort((a,b) => a.localeCompare(b, i18n.language));
    const filtered = candidates.filter(p => (official || !character || p.charDisplay === character)
        && [p.charDisplay, p.name].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
    const pageSize = 120;
    const [page, setPage] = useState(0);
    const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
    const currentPage = Math.min(page, pageCount - 1);
    const visible = filtered.slice(currentPage * pageSize, (currentPage + 1) * pageSize);
    useEffect(() => setPage(0), [section, source, category, character, query, packages]);
    const portraits = useRef<HTMLDivElement>(null);
    const hasPortraits = filtered.length > 0;
    useEffect(() => {
        const grid = portraits.current;
        if (!grid) return;
        const scrollWithWheel = (event: WheelEvent) => {
            if (event.ctrlKey || event.shiftKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
            if (grid.scrollWidth <= grid.clientWidth || grid.scrollHeight > grid.clientHeight + 1) return;
            const unit = event.deltaMode === WheelEvent.DOM_DELTA_PAGE ? grid.clientWidth
                : event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1;
            event.preventDefault();
            grid.scrollLeft += event.deltaY * unit;
        };
        grid.addEventListener('wheel', scrollWithWheel, { passive: false });
        return () => grid.removeEventListener('wheel', scrollWithWheel);
    }, [hasPortraits]);
    useEffect(() => {
        const grid = portraits.current;
        const selected = grid?.querySelector<HTMLButtonElement>('[aria-pressed=true]');
        if (!grid) return;
        if (grid.closest('.wf-entry-catalog')) {
            grid.scrollTop = selected ? grid.scrollTop + selected.getBoundingClientRect().top - grid.getBoundingClientRect().top : 0;
        } else {
            grid.scrollLeft = selected ? grid.scrollLeft + selected.getBoundingClientRect().left - grid.getBoundingClientRect().left - grid.clientWidth / 2 + selected.offsetWidth / 2 : 0;
        }
    }, [section, source, category, character, query, currentPath, packages]);
    return (
        <div className="wf-roster" data-section={section}>
            <div className="wf-model-sections">
                {(['official','custom'] as const).map(id => <button key={id} type="button" aria-pressed={section === id}
                    onClick={() => {setSection(id); setQuery('');}}>{id === 'official' ? (zh ? '官方' : 'Official') : (zh ? '模组' : 'Mods')}</button>)}
                {onClose && <button type="button" className="wf-icon-btn wf-model-close" onClick={onClose} aria-label={t('common.close')}><CloseIcon size={15} /></button>}
            </div>
            <div className="wf-catalog-toolbar">
                <div className="wf-filters">
                    {official ? Object.entries(categories).map(([id,labels]) => <button type="button" key={id} aria-pressed={category === id}
                        onClick={() => {setCategory(id); setQuery('');}}>{labels[zh ? 0 : 1]}</button>) : (['all','library','mods','exports'] as const).map(id => (
                        <button key={id} type="button" aria-label={t(sources[id])} aria-pressed={source === id} onClick={() => {setSource(id);setCharacter('');}}>{t(sources[id])} <small>{id === 'all' ? counts.all-counts.official : counts[id]}</small></button>
                    ))}
                </div>
            <div className="wf-roster-bar">
                {!official && <select className="wf-character-filter" aria-label={zh ? '按角色筛选' : 'Filter by character'} value={character} onChange={e => setCharacter(e.target.value)}>
                    <option value="">{zh ? '全部角色' : 'All characters'}</option>
                    {characters.map(name => <option key={name}>{name}</option>)}
                </select>}
                <label className="wf-search"><SearchIcon size={14} />
                    <input type="search" aria-label={searchLabel} placeholder={searchLabel} value={query} onChange={e => setQuery(e.target.value)} />
                </label>
                {([-1, 1] as const).map(direction => <button type="button" className="wf-icon-btn wf-scroll" key={direction}
                    title={`${t(direction < 0 ? 'viewer.previousPackages' : 'viewer.nextPackages')}${pageCount > 1 ? ` ${currentPage + 1}/${pageCount}` : ''}`}
                    onClick={() => {
                        if (pageCount > 1) {
                            setPage((currentPage + direction + pageCount) % pageCount);
                            portraits.current?.scrollTo(0, 0);
                        } else if (portraits.current?.closest('.wf-entry-catalog')) {
                            portraits.current.scrollBy({top: direction * portraits.current.clientHeight, behavior: 'smooth'});
                        } else {
                            portraits.current?.scrollBy({ left: direction * portraits.current.clientWidth, behavior: 'smooth' });
                        }
                    }}>
                    <span style={{ display: 'inline-flex', transform: direction < 0 ? 'rotate(180deg)' : undefined }}><ChevronRightIcon size={14} /></span>
                </button>)}
            </div>
            </div>
            {filtered.length ? (
                <div className="wf-portraits" ref={portraits}>
                    {visible.map(p => {
                        const label = official ? p.charDisplay : p.name;
                        return (
                            <button type="button" className="wf-portrait" key={`${p.source}:${p.category}:${p.name}:${p.path}`} title={p.name} aria-label={label}
                                aria-pressed={p.path === currentPath} onClick={() => onLoadPackageItem(p)}>
                                <span className="wf-portrait-image">
                                    {p.preview ? <img loading="lazy" alt="" src={studioFileUrl(p.preview.rootId, p.preview.relativePath)} /> : <FolderIcon size={24} />}
                                </span>
                                <span className="wf-portrait-name">{label}</span>
                                {!official && <span className="wf-portrait-detail" title={p.charDisplay}>{p.charDisplay}</span>}
                                {!official && <span className="wf-portrait-detail">{[typeof p.sizeMb === 'number' ? p.sizeMb.toFixed(1) + ' MB' : '', p.active ? t('library.active') : ''].filter(Boolean).join(' · ')}</span>}
                            </button>
                        );
                    })}
                </div>
            ) : <div className="wf-empty" role="status">{loadingPackages ? t('viewer.loadingPkg') : packages.length ? t('viewer.noMatches') : t('viewer.noPackages')}</div>}
            <div className="wf-roster-tools">
                {!official && <button type="button" onClick={onPickFolder}><FolderIcon size={14} />{t('viewer.pickFolder')}</button>}
                {!official && <button type="button" aria-expanded={manual} onClick={() => setManual(!manual)}>{t('viewer.manualPath')}</button>}
                <button type="button" className="wf-icon-btn" title={t('deps.probe')} onClick={onRefreshPackages} disabled={loadingPackages}><RefreshIcon size={14} /></button>
            </div>
            {!official && manual && <form className="wf-path" onSubmit={e => { e.preventDefault(); if (pathInput.trim()) onLoadPath(pathInput); }}>
                <input autoFocus aria-label={t('viewer.packagePath')} placeholder={t('viewer.packagePath')} value={pathInput} onChange={e => onPathInputChange(e.target.value)} />
                <button type="submit" disabled={!pathInput.trim()}>{t('viewer.load')}</button>
            </form>}
        </div>
    );
}
