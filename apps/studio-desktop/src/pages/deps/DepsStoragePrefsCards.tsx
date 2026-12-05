/** Wine runtime card (Linux/macOS), disk cache management card, and Studio preferences card. */
import { useTranslation } from 'react-i18next';
import {
  Button,
  Input,
  makeStyles,
  Spinner,
  Switch,
  Text,
} from '@fluentui/react-components';
import { FolderIcon, RefreshIcon, TrashIcon } from '../../components/Icons';
import {
  StatusPill,
  StudioCard,
  StudioSelect,
} from '../../components/StudioPrimitives';
import type { CacheSummary, WineStatusInfo } from '../../rpc/schema';
import { CACHE_BUCKET_LABELS, formatCacheSize } from './depsSpecs';

const useStyles = makeStyles({
  cardTop: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
    flexWrap: 'wrap',
  },
  prefRow: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: '8px 0',
    gap: '12px',
  },
});

export function WineRuntimeCard({
  wine,
  settings,
  isEditing,
  pathDraft,
  onChangePathDraft,
  onToggleEdit,
  onCancelEdit,
  onBrowsePrefix,
  onSavePrefix,
  onUseAuto,
  onRefresh,
}: {
  wine: WineStatusInfo | null;
  settings: Record<string, unknown>;
  isEditing: boolean;
  pathDraft: string;
  onChangePathDraft: (next: string) => void;
  onToggleEdit: (initial: string) => void;
  onCancelEdit: () => void;
  onBrowsePrefix: () => void;
  onSavePrefix: (value: string) => void;
  onUseAuto: () => void;
  onRefresh: () => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();

  return (
    <StudioCard padding="14px 16px" style={{ marginTop: 4 }}>
      <div className={styles.cardTop}>
        <Text weight="semibold" size={400}>
          {t('deps.wine.title', 'Wine 运行环境')}
        </Text>
        {wine == null ? (
          <Spinner size="extra-small" />
        ) : !wine.valid ? (
          <StatusPill tone="warning">{t('deps.wine.badge.invalid', '前缀无效')}</StatusPill>
        ) : wine.dotnet10 ? (
          <StatusPill tone="success">{t('deps.wine.badge.ready', '前缀就绪')}</StatusPill>
        ) : (
          <StatusPill tone="warning">
            {t('deps.wine.badge.noDotnet10', '缺少 .NET 10')}
          </StatusPill>
        )}
        <div style={{ flex: 1 }} />
        <Button
          size="small"
          appearance="subtle"
          icon={<FolderIcon size={13} />}
          onClick={onBrowsePrefix}
        >
          {t('deps.browse', '浏览…')}
        </Button>
        <Button
          size="small"
          appearance="subtle"
          onClick={() => onToggleEdit(String(settings.wine_prefix || wine?.prefix || ''))}
        >
          {t('deps.customPath', '自定义路径')}
        </Button>
        <Button size="small" appearance="subtle" onClick={onUseAuto}>
          {t('deps.wine.useAuto', '自动检测')}
        </Button>
        <Button
          size="small"
          appearance="subtle"
          icon={<RefreshIcon size={13} />}
          onClick={onRefresh}
        >
          {t('deps.wine.refresh', '重新检测')}
        </Button>
      </div>
      <Text
        size={200}
        style={{
          color: 'var(--studio-text-muted)',
          wordBreak: 'break-all',
          display: 'block',
          marginTop: 5,
        }}
      >
        {wine
          ? `${wine.prefix || '—'}${
              wine.configured
                ? '  (' + t('deps.wine.source.settings', '来自设置') + ')'
                : wine.source === 'auto'
                  ? '  (' + t('deps.wine.source.auto', '自动探测') + ')'
                  : '  (' +
                    t('deps.wine.source.env', '环境变量 {{key}}', { key: wine.source }) +
                    ')'
            }`
          : '—'}
      </Text>
      <Text
        size={200}
        style={{ color: 'var(--studio-text-muted)', display: 'block', marginTop: 3 }}
      >
        {wine?.dotnet10
          ? t('deps.wine.dotnet10Ready', '已检测到 .NET {{version}}（Windows Desktop 运行时）', {
              version: wine.dotnet10Version,
            })
          : wine?.dotnetVersions?.length
            ? t('deps.wine.dotnet10Other', '未检测到 .NET 10（当前运行时：{{versions}}）', {
                versions: wine.dotnetVersions.join(', '),
              })
            : wine?.dotnetFramework
              ? t(
                  'deps.wine.dotnetFrameworkOnly',
                  '未检测到 .NET 10（仅有 .NET Framework {{version}}）',
                  { version: wine.dotnetFramework },
                )
              : wine?.dotnetMono
                ? t('deps.wine.dotnetMono10', '仅检测到 Wine Mono，未检测到 .NET 10')
                : t(
                    'deps.wine.dotnet10Missing',
                    '未检测到 .NET 10 — AnimeStudio 需要 .NET 10 桌面运行时',
                  )}
      </Text>
      {wine && wine.valid && !wine.dotnet10 ? (
        <Text
          size={200}
          style={{ color: 'var(--studio-text-muted)', display: 'block', marginTop: 3 }}
        >
          {t(
            'deps.wine.hint10',
            'AnimeStudio 基于 net10.0-windows，需要 .NET 10 桌面运行时：请选择已安装 .NET 10 的前缀（游戏前缀通常已带），或在当前前缀安装 windowsdesktop-runtime 10.0 后重新检测。',
          )}
        </Text>
      ) : null}
      {wine?.wine ? (
        <Text
          size={200}
          style={{
            color: 'var(--studio-text-muted)',
            wordBreak: 'break-all',
            display: 'block',
            marginTop: 3,
          }}
        >
          {t('deps.wine.binary', 'Wine 命令')}: {wine.wine}
        </Text>
      ) : null}
      {isEditing ? (
        <div style={{ display: 'flex', gap: 8, marginTop: 10, alignItems: 'center' }}>
          <Input
            size="small"
            style={{ flex: 1 }}
            value={pathDraft}
            placeholder="/home/user/Games/endfield"
            onChange={(e) => onChangePathDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                onSavePrefix(pathDraft);
              }
            }}
          />
          <Button
            size="small"
            appearance="primary"
            onClick={() => onSavePrefix(pathDraft)}
          >
            {t('common.confirm')}
          </Button>
          <Button size="small" onClick={onCancelEdit}>
            {t('common.cancel')}
          </Button>
        </div>
      ) : null}
    </StudioCard>
  );
}

export function CacheStorageCard({
  cacheSummary,
  cacheLoading,
  clearingBucket,
  onRefresh,
  onClearCache,
}: {
  cacheSummary: CacheSummary | null;
  cacheLoading: boolean;
  clearingBucket: string | null;
  onRefresh: () => void;
  onClearCache: (buckets?: string[], key?: string) => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();

  return (
    <StudioCard padding="14px 16px" style={{ marginTop: 4 }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 10,
          flexWrap: 'wrap',
          marginBottom: 8,
        }}
      >
        <div>
          <Text weight="semibold" size={400} style={{ display: 'block' }}>
            {t('deps.cacheTitle', '缓存与存储管理')}
          </Text>
          <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
            {cacheSummary
              ? t('deps.cacheSummaryLine', '总计 {{total}} · 可安全清理 {{reclaimable}}', {
                  total: formatCacheSize(cacheSummary.totalBytes),
                  reclaimable: formatCacheSize(cacheSummary.reclaimableBytes),
                })
              : t(
                  'deps.cacheHint',
                  '查看并清理临时解压、贴图缓存、AnimeStudio 包缓存等磁盘占用。',
                )}
          </Text>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Button
            size="small"
            icon={cacheLoading ? <Spinner size="extra-small" /> : <RefreshIcon size={14} />}
            disabled={cacheLoading || clearingBucket !== null}
            onClick={onRefresh}
          >
            {t('common.refresh', '刷新')}
          </Button>
          <Button
            size="small"
            appearance="primary"
            icon={
              clearingBucket === 'safe' ? (
                <Spinner size="extra-small" />
              ) : (
                <TrashIcon size={14} />
              )
            }
            disabled={
              clearingBucket !== null ||
              !cacheSummary ||
              cacheSummary.reclaimableBytes <= 0
            }
            onClick={() => onClearCache(undefined, 'safe')}
          >
            {t('deps.cacheCleanSafe', '一键清理安全缓存')}
          </Button>
        </div>
      </div>

      {cacheSummary ? (
        <div style={{ display: 'flex', flexDirection: 'column' }}>
          {cacheSummary.buckets
            .filter((b) => b.bytes > 0 || b.safeDefault)
            .map((bucket, idx) => {
              const meta = CACHE_BUCKET_LABELS[bucket.id];
              const label = meta ? t(meta.key, meta.fallback) : bucket.id;
              return (
                <div key={bucket.id}>
                  {idx > 0 ? (
                    <div style={{ height: 1, backgroundColor: 'var(--studio-border)' }} />
                  ) : null}
                  <div className={styles.prefRow} style={{ padding: '7px 0', gap: 10 }}>
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <Text size={300} style={{ display: 'block' }}>
                        {label}
                      </Text>
                      <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                        {formatCacheSize(bucket.bytes)} · {bucket.files}{' '}
                        {t('deps.cacheFiles', '个文件')}
                      </Text>
                    </div>
                    <Button
                      size="small"
                      appearance="subtle"
                      icon={
                        clearingBucket === bucket.id ? (
                          <Spinner size="extra-small" />
                        ) : (
                          <TrashIcon size={13} />
                        )
                      }
                      disabled={bucket.bytes <= 0 || clearingBucket !== null}
                      onClick={() => onClearCache([bucket.id], bucket.id)}
                    >
                      {t('deps.cacheClearOne', '清理')}
                    </Button>
                  </div>
                </div>
              );
            })}
        </div>
      ) : null}
    </StudioCard>
  );
}

export function StudioPreferencesCard({
  settings,
  onPatchSetting,
}: {
  settings: Record<string, unknown>;
  onPatchSetting: (patch: Record<string, unknown>) => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();

  const resolvedLangOption = (() => {
    const raw = (typeof settings.language === 'string' ? settings.language : '')
      .trim()
      .toLowerCase();
    if (!raw || raw === 'system' || raw === 'auto') {
      return 'system';
    }
    if (raw === 'en' || raw.startsWith('en-')) {
      return 'en';
    }
    return 'zh-CN';
  })();

  return (
    <StudioCard padding="14px 16px" style={{ marginTop: 4 }}>
      <Text weight="semibold" size={400} style={{ display: 'block', marginBottom: 6 }}>
        {t('deps.prefsTitle', '界面与偏好设置')}
      </Text>
      <div className={styles.prefRow}>
        <Text size={300}>{t('common.theme')}</Text>
        <StudioSelect
          size="small"
          style={{ width: 170 }}
          value={typeof settings.theme === 'string' && settings.theme ? settings.theme : 'dark'}
          onChange={(val) => onPatchSetting({ theme: val })}
          options={[
            { value: 'dark', label: t('common.dark') },
            { value: 'light', label: t('common.light') },
            { value: 'system', label: t('common.system') },
          ]}
        />
      </div>
      <div style={{ height: 1, backgroundColor: 'var(--studio-border)' }} />
      <div className={styles.prefRow}>
        <Text size={300}>{t('common.language')}</Text>
        <StudioSelect
          size="small"
          style={{ width: 170 }}
          value={resolvedLangOption}
          onChange={(val) => onPatchSetting({ language: val })}
          options={[
            { value: 'system', label: t('common.system') },
            { value: 'zh-CN', label: '简体中文' },
            { value: 'en', label: 'English' },
          ]}
        />
      </div>
      <div style={{ height: 1, backgroundColor: 'var(--studio-border)' }} />
      <div className={styles.prefRow} style={{ paddingBottom: 0 }}>
        <Text size={300}>{t('deps.allowDownload', '缺少工具时自动下载')}</Text>
        <Switch
          checked={settings.allow_download !== false}
          onChange={(_ev, d) => onPatchSetting({ allow_download: d.checked })}
        />
      </div>
    </StudioCard>
  );
}
