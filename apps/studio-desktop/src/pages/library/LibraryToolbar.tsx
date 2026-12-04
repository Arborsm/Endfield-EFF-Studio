/** Shared filter toolbar and collapsible character rail for the unified Mod Library. */
import { useTranslation } from 'react-i18next';
import {
  CloseIcon,
  GridIcon,
  ListIcon,
  SearchIcon,
  SidebarToggleIcon,
} from '../../components/Icons';
import { StudioSelect } from '../../components/StudioPrimitives';
import type { SortMode, StatusFilter } from './libraryTypes';

export function LibraryToolbar({
  showCharRail,
  onToggleCharRail,
  statusFilter,
  onChangeStatusFilter,
  statusCounts,
  query,
  onChangeQuery,
  sortMode,
  onChangeSortMode,
  viewMode,
  onChangeViewMode,
}: {
  showCharRail: boolean;
  onToggleCharRail: () => void;
  statusFilter: StatusFilter;
  onChangeStatusFilter: (next: StatusFilter) => void;
  statusCounts: Record<StatusFilter, number>;
  query: string;
  onChangeQuery: (next: string) => void;
  sortMode: SortMode;
  onChangeSortMode: (next: SortMode) => void;
  viewMode: 'grid' | 'list';
  onChangeViewMode: (next: 'grid' | 'list') => void;
}) {
  const { t } = useTranslation();

  return (
    <div className="lib-toolbar">
      <button
        type="button"
        className="lib-rail-toggle"
        aria-pressed={showCharRail}
        title={
          showCharRail
            ? t('library.hideChars', '收起角色')
            : t('library.showChars', '展开角色')
        }
        aria-label={
          showCharRail
            ? t('library.hideChars', '收起角色')
            : t('library.showChars', '展开角色')
        }
        onClick={onToggleCharRail}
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
              onClick={() => onChangeStatusFilter(st)}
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
          onChange={(e) => onChangeQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Escape' && query) {
              e.preventDefault();
              onChangeQuery('');
            }
          }}
        />
        {query ? (
          <button
            type="button"
            className="lib-search-clear"
            aria-label={t('common.clear', '清除')}
            onClick={() => onChangeQuery('')}
          >
            <CloseIcon size={12} />
          </button>
        ) : null}
      </label>

      <div className="lib-toolbar-spacer" />

      <StudioSelect
        size="small"
        value={sortMode}
        onChange={(val) => onChangeSortMode(val as SortMode)}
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
          onClick={() => onChangeViewMode('grid')}
          title={t('library.gridView', '网格视图')}
        >
          <GridIcon size={13} />
        </button>
        <button
          type="button"
          className={`studio-seg-btn ${viewMode === 'list' ? 'studio-seg-btn-active' : ''}`}
          onClick={() => onChangeViewMode('list')}
          title={t('library.listView', '列表视图')}
        >
          <ListIcon size={13} />
        </button>
      </div>
    </div>
  );
}

export function LibraryCharRail({
  totalCount,
  charStats,
  charFilter,
  onSelectChar,
  charSearch,
  onChangeCharSearch,
}: {
  totalCount: number;
  charStats: Array<[string, { count: number; hasActive: boolean }]>;
  charFilter: string;
  onSelectChar: (charName: string) => void;
  charSearch: string;
  onChangeCharSearch: (next: string) => void;
}) {
  const { t } = useTranslation();

  return (
    <aside className="lib-char-rail">
      <label className="lib-char-search">
        <SearchIcon size={12} className="lib-search-icon" />
        <input
          type="text"
          aria-label={t('library.searchChar', '筛选角色…')}
          placeholder={t('library.searchChar', '筛选角色…')}
          value={charSearch}
          onChange={(e) => onChangeCharSearch(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Escape' && charSearch) {
              e.preventDefault();
              onChangeCharSearch('');
            }
          }}
        />
        {charSearch ? (
          <button
            type="button"
            className="lib-search-clear"
            aria-label={t('common.clear', '清除')}
            onClick={() => onChangeCharSearch('')}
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
          onClick={() => onSelectChar('')}
        >
          <span className="lib-char-item-main">
            <span className="lib-char-item-name">{t('library.allChars', '全部角色')}</span>
          </span>
          <span className="lib-char-count">{totalCount}</span>
        </button>
        {charStats.map(([name, info]) => (
          <button
            key={name}
            type="button"
            className="lib-char-item"
            title={name}
            aria-pressed={charFilter === name}
            onClick={() => onSelectChar(name)}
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
  );
}
