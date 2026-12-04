/**
 * Dependencies & Preferences page: organized into shared Game Dir +
 * 3-ecosystem tabs (EFMI / EFF / BEM) with live component version & update status,
 * native Browse & Open-Directory buttons, live progress bars, cache manager, and Preferences card.
 */
import { useTranslation } from 'react-i18next';
import { Button, makeStyles, Spinner, Text } from '@fluentui/react-components';
import { DownloadIcon, ExternalLinkIcon, RefreshIcon } from '../../components/Icons';
import { PageHeader, StatusPill, StudioCard } from '../../components/StudioPrimitives';
import { ECOSYSTEM_ORDER, ECOSYSTEM_SPECS } from '../../ecosystems/registry';
import { DepComponentCard, EcoRuntimePathsCard } from './DepComponentCard';
import {
  ECO_DEP_CARDS,
  GAME_DIR_CARD,
  IS_WINDOWS_HOST,
  type DepCardSpec,
} from './depsSpecs';
import {
  CacheStorageCard,
  StudioPreferencesCard,
  WineRuntimeCard,
} from './DepsStoragePrefsCards';
import { useDepsController } from './useDepsController';

const useStyles = makeStyles({
  stack: {
    display: 'flex',
    flexDirection: 'column',
    gap: '10px',
  },
  tabBar: {
    display: 'grid',
    gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
    gap: '8px',
    padding: '4px',
    borderRadius: '10px',
    backgroundColor: 'var(--studio-card-subtle)',
    border: '1px solid var(--studio-border)',
  },
  tabBtn: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    gap: '8px',
    padding: '8px 12px',
    borderRadius: '8px',
    border: '1px solid transparent',
    background: 'transparent',
    color: 'var(--studio-text-muted)',
    fontWeight: 600,
    fontSize: '13px',
    cursor: 'pointer',
    transition: 'background-color 0.14s ease, color 0.14s ease, border-color 0.14s ease',
  },
});

export function DepsPage() {
  const styles = useStyles();
  const { t } = useTranslation();
  const ctl = useDepsController();

  const renderCard = (card: DepCardSpec) => {
    const jobId = ctl.installJobs[card.key];
    return (
      <DepComponentCard
        key={card.key}
        card={card}
        depsLoaded={ctl.deps != null}
        entry={ctl.deps?.[card.key]}
        modUpdate={ctl.updatesByKey[card.key]}
        checkingUpdates={ctl.checkingUpdates}
        job={jobId ? ctl.jobs[jobId] : undefined}
        settings={ctl.settings}
        isEditing={ctl.editingKey === card.key}
        pathDraft={ctl.pathDraft}
        onChangePathDraft={ctl.setPathDraft}
        onStartEditing={(initial) => {
          ctl.setEditingKey(card.key);
          ctl.setPathDraft(initial);
        }}
        onCancelEditing={() => ctl.setEditingKey(null)}
        onSaveCustomPath={(settingKey) => void ctl.saveCustomPath(settingKey)}
        onBrowseForCard={(c, cur) => void ctl.browseForCard(c, cur)}
        onRunAction={(cardKey, action) => void ctl.runAction(cardKey, action)}
        onCancelJob={(cardKey) => void ctl.cancel(cardKey)}
      />
    );
  };

  return (
    <div>
      <PageHeader
        title={t('deps.title')}
        badge={
          ctl.totalUpdateCount > 0 ? (
            <StatusPill tone="info">
              {t('home.updatesAvailable', '{{count}} 个可用更新', {
                count: ctl.totalUpdateCount,
              })}
            </StatusPill>
          ) : ctl.updateReport?.checked_at ? (
            <StatusPill tone="success">
              {t('deps.allUpToDate', '组件均为最新')} · {ctl.updateReport.checked_at}
            </StatusPill>
          ) : undefined
        }
        actions={
          <>
            <Button
              icon={
                ctl.checkingUpdates ? (
                  <Spinner size="extra-small" />
                ) : (
                  <RefreshIcon size={14} />
                )
              }
              disabled={ctl.checkingUpdates}
              onClick={() => ctl.checkUpdates(true)}
            >
              {t('home.checkUpdates', '检查更新')}
            </Button>
            <Button icon={<RefreshIcon size={14} />} onClick={ctl.probe}>
              {t('deps.probe')}
            </Button>
            {ctl.activeCards.some((c) => c.installAllAction) ? (
              <Button
                appearance="primary"
                icon={<DownloadIcon size={14} />}
                disabled={!ctl.anyMissingInTab}
                onClick={() => void ctl.installAll()}
              >
                {t('deps.installAll')}
              </Button>
            ) : null}
          </>
        }
      />

      {ctl.studioUpdate?.has_update ? (
        <StudioCard tone="info" padding="10px 14px" style={{ marginBottom: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <Text size={200} weight="semibold">
              {ctl.studioUpdate.name}: {ctl.studioUpdate.local_version} →{' '}
              {ctl.studioUpdate.remote_version}
            </Text>
            <StatusPill tone="info">{ctl.studioUpdate.status_text}</StatusPill>
            <div style={{ flex: 1 }} />
            {ctl.studioUpdate.url ? (
              <Button
                size="small"
                appearance="primary"
                icon={<ExternalLinkIcon size={13} />}
                onClick={() => window.open(ctl.studioUpdate?.url, '_blank', 'noopener')}
              >
                {t('deps.openRelease', '前往下载')}
              </Button>
            ) : null}
          </div>
        </StudioCard>
      ) : null}

      <div className={styles.stack}>
        {renderCard(GAME_DIR_CARD)}

        <div
          className={styles.tabBar}
          role="tablist"
          aria-label={t('deps.ecoTabsLabel', '按生态查看依赖')}
        >
          {ECOSYSTEM_ORDER.map((eco) => {
            const spec = ECOSYSTEM_SPECS[eco];
            const active = ctl.tab === eco;
            const upd = ctl.ecoUpdateCount(eco);
            const rt = ctl.runtimes?.ecosystems?.[eco];
            return (
              <button
                key={eco}
                type="button"
                role="tab"
                aria-selected={active}
                className={styles.tabBtn}
                onClick={() => ctl.setTab(eco)}
                style={
                  active
                    ? {
                        backgroundColor: 'var(--studio-card-bg)',
                        color: 'var(--studio-text)',
                        borderColor: spec.accentColor + '88',
                        boxShadow: '0 1px 3px rgba(0,0,0,0.08)',
                      }
                    : undefined
                }
              >
                <span
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: '50%',
                    background: rt?.installed ? spec.accentColor : 'var(--studio-text-muted)',
                    opacity: rt?.installed ? 1 : 0.45,
                  }}
                />
                <span>{spec.shortLabel}</span>
                {upd > 0 ? <StatusPill tone="info">{upd}</StatusPill> : null}
              </button>
            );
          })}
        </div>

        {ctl.tab === 'efmi' ? (
          <>
            {ECO_DEP_CARDS.efmi.map(renderCard)}
            <EcoRuntimePathsCard
              eco="efmi"
              runtimeStatus={ctl.runtimes?.ecosystems?.efmi}
              settings={ctl.settings}
              onPatchSetting={(patch) => void ctl.patchSetting(patch)}
            />
            <StudioCard padding="12px 16px">
              <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
                {t(
                  'deps.efmiNoExtraTools',
                  'EFMI 生态为原生源模组模式，仅需 XXMI Launcher 与 EFMI Mods 目录，无需安装 Blender 或转换工具。',
                )}
              </Text>
            </StudioCard>
          </>
        ) : ctl.tab === 'eff' ? (
          <>{ECO_DEP_CARDS.eff.map(renderCard)}</>
        ) : (
          <>
            {ECO_DEP_CARDS.bem.map(renderCard)}
            <EcoRuntimePathsCard
              eco="bem"
              runtimeStatus={ctl.runtimes?.ecosystems?.bem}
              settings={ctl.settings}
              onPatchSetting={(patch) => void ctl.patchSetting(patch)}
            />
          </>
        )}

        {!IS_WINDOWS_HOST ? (
          <WineRuntimeCard
            wine={ctl.wine}
            settings={ctl.settings}
            isEditing={ctl.editingKey === 'wine_prefix'}
            pathDraft={ctl.pathDraft}
            onChangePathDraft={ctl.setPathDraft}
            onToggleEdit={(initial) => {
              ctl.setEditingKey(ctl.editingKey === 'wine_prefix' ? null : 'wine_prefix');
              ctl.setPathDraft(initial);
            }}
            onCancelEdit={() => ctl.setEditingKey(null)}
            onBrowsePrefix={() => void ctl.browseWinePrefix()}
            onSavePrefix={(val) => void ctl.saveWinePrefix(val)}
            onUseAuto={() => void ctl.patchSetting({ wine_prefix: null })}
            onRefresh={ctl.refreshWine}
          />
        ) : null}

        <CacheStorageCard
          cacheSummary={ctl.cacheSummary}
          cacheLoading={ctl.cacheLoading}
          clearingBucket={ctl.clearingBucket}
          onRefresh={ctl.refreshCache}
          onClearCache={(buckets, key) => void ctl.clearCache(buckets, key)}
        />

        <StudioPreferencesCard
          settings={ctl.settings}
          onPatchSetting={(patch) => void ctl.patchSetting(patch)}
        />
      </div>
    </div>
  );
}
