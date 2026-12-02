/** Left category and operator filter rail for the GameBanana browser page. */
import { useTranslation } from 'react-i18next';
import { Input, makeStyles } from '@fluentui/react-components';
import { SearchIcon } from '../../components/Icons';
import type { GbCategoryRecord } from '../../rpc/schema';

const useStyles = makeStyles({
  rail: {
    width: '236px',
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
  railTopScroll: {
    display: 'flex',
    flexDirection: 'column',
    gap: '2px',
    maxHeight: '42%',
    overflowY: 'auto',
    flexShrink: 0,
    paddingRight: '2px',
  },
  railSectionTitle: {
    fontSize: '11px',
    fontWeight: 700,
    color: 'var(--studio-text-muted)',
    letterSpacing: '0.03em',
    padding: '4px 6px 2px',
  },
  opList: {
    flex: 1,
    minHeight: 0,
    overflowY: 'auto',
    display: 'flex',
    flexDirection: 'column',
    gap: '2px',
    paddingRight: '2px',
  },
});

export function GbFilterRail({
  categories,
  filteredOperators,
  categoryId,
  onSelectCategory,
  charSearch,
  onChangeCharSearch,
}: {
  categories: {
    root: GbCategoryRecord[];
    skinsSubcategories: GbCategoryRecord[];
    operators: GbCategoryRecord[];
  };
  filteredOperators: GbCategoryRecord[];
  categoryId: number;
  onSelectCategory: (id: number) => void;
  charSearch: string;
  onChangeCharSearch: (next: string) => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();

  return (
    <aside className={styles.rail}>
      <div className={styles.railTopScroll}>
        <span className={styles.railSectionTitle}>{t('gb.categories', '分类筛选')}</span>
        <button
          type="button"
          className={`studio-rail-btn ${categoryId === 0 ? 'studio-rail-btn-active' : ''}`}
          onClick={() => onSelectCategory(0)}
        >
          <span style={{ flex: 1 }}>{t('gb.allMods', '全部模组')}</span>
        </button>
        {categories.root.map((c) => (
          <button
            key={c.id}
            type="button"
            className={`studio-rail-btn ${categoryId === c.id ? 'studio-rail-btn-active' : ''}`}
            onClick={() => onSelectCategory(c.id)}
          >
            {c.iconUrl ? (
              <img
                src={c.iconUrl}
                alt=""
                style={{ width: 16, height: 16, borderRadius: 4, flexShrink: 0 }}
                referrerPolicy="no-referrer"
              />
            ) : null}
            <span
              style={{
                flex: 1,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
            >
              {c.name}
            </span>
            <span style={{ fontSize: 11, color: 'var(--studio-text-muted)' }}>
              {c.count}
            </span>
          </button>
        ))}

        {categories.skinsSubcategories.length > 0 ? (
          <>
            <span className={styles.railSectionTitle} style={{ marginTop: 4 }}>
              {t('gb.skinsSubcats', '外观细分')}
            </span>
            {categories.skinsSubcategories.map((c) => (
              <button
                key={c.id}
                type="button"
                className={`studio-rail-btn ${categoryId === c.id ? 'studio-rail-btn-active' : ''}`}
                onClick={() => onSelectCategory(c.id)}
              >
                <span
                  style={{
                    flex: 1,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {c.name}
                </span>
                <span style={{ fontSize: 11, color: 'var(--studio-text-muted)' }}>
                  {c.count}
                </span>
              </button>
            ))}
          </>
        ) : null}
      </div>

      {categories.operators.length > 0 ? (
        <>
          <div style={{ height: 1, backgroundColor: 'var(--studio-border)', flexShrink: 0 }} />
          <span className={styles.railSectionTitle}>
            {t('gb.operators', '按干员筛选')} ({categories.operators.length})
          </span>
          <Input
            size="small"
            contentBefore={<SearchIcon size={12} />}
            placeholder={t('gb.searchOperator', '搜索干员…')}
            value={charSearch}
            onChange={(e) => onChangeCharSearch(e.target.value)}
            style={{ flexShrink: 0 }}
          />
          <div className={styles.opList}>
            {filteredOperators.map((op) => (
              <button
                key={op.id}
                type="button"
                className={`studio-rail-btn ${categoryId === op.id ? 'studio-rail-btn-active' : ''}`}
                style={{ padding: '5px 7px' }}
                onClick={() => onSelectCategory(op.id)}
              >
                {op.iconUrl ? (
                  <img
                    src={op.iconUrl}
                    alt=""
                    style={{
                      width: 20,
                      height: 20,
                      borderRadius: 5,
                      objectFit: 'cover',
                      flexShrink: 0,
                    }}
                    referrerPolicy="no-referrer"
                  />
                ) : null}
                <span
                  style={{
                    flex: 1,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {op.name}
                </span>
                <span style={{ fontSize: 11, color: 'var(--studio-text-muted)' }}>
                  {op.count}
                </span>
              </button>
            ))}
          </div>
        </>
      ) : null}
    </aside>
  );
}
