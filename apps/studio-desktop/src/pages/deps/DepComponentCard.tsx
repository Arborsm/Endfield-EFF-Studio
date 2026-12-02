/** Individual dependency component card and EFMI/BEM custom runtime path editor card. */
import { useTranslation } from 'react-i18next';
import {
  Button,
  Input,
  makeStyles,
  ProgressBar,
  Spinner,
  Text,
} from '@fluentui/react-components';
import { ExternalLinkIcon, FolderIcon, TrashIcon } from '../../components/Icons';
import {
  StatusPill,
  StudioCard,
  type PillTone,
} from '../../components/StudioPrimitives';
import type { RuntimeStatus } from '../../ecosystems/types';
import { call } from '../../rpc/client';
import type { DepProbeEntry, ModuleUpdateInfo } from '../../rpc/schema';
import type { JobEntry } from '../../stores/jobStore';
import {
  ECO_CUSTOM_PATHS,
  openLocalDir,
  type DepCardSpec,
} from './depsSpecs';

const useStyles = makeStyles({
  cardTop: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
    flexWrap: 'wrap',
  },
  actionsRow: {
    display: 'flex',
    alignItems: 'center',
    gap: '6px',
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

export function DepComponentCard({
  card,
  depsLoaded,
  entry,
  modUpdate,
  checkingUpdates,
  job,
  settings,
  isEditing,
  pathDraft,
  onChangePathDraft,
  onStartEditing,
  onCancelEditing,
  onSaveCustomPath,
  onBrowseForCard,
  onRunAction,
  onCancelJob,
}: {
  card: DepCardSpec;
  depsLoaded: boolean;
  entry?: DepProbeEntry;
  modUpdate?: ModuleUpdateInfo;
  checkingUpdates: boolean;
  job?: JobEntry;
  settings: Record<string, unknown>;
  isEditing: boolean;
  pathDraft: string;
  onChangePathDraft: (next: string) => void;
  onStartEditing: (initial: string) => void;
  onCancelEditing: () => void;
  onSaveCustomPath: (settingKey: string) => void;
  onBrowseForCard: (card: DepCardSpec, currentPath: string) => void;
  onRunAction: (cardKey: string, action: string) => void;
  onCancelJob: (cardKey: string) => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();

  const ok = entry?.ok === true;
  const disabled = entry?.disabled === true;
  const needsUpdate = entry?.needs_update === true || modUpdate?.has_update === true;
  const installed = entry?.installed ?? ok;
  const running = job?.status === 'running';
  const progress = job?.progress as { percent?: number; name?: string } | undefined;
  const titleText = entry?.name || t(card.labelKey, card.fallbackTitle);
  const settingKey = card.settingKey;

  const badgeTone: PillTone = needsUpdate
    ? 'info'
    : disabled
      ? 'neutral'
      : ok
        ? 'success'
        : 'warning';
  const badgeText = needsUpdate
    ? t('deps.status.updateAvailable', '可更新')
    : disabled
      ? t('deps.status.installedDisabled', '已安装（已停用）')
      : ok
        ? t('home.ok', '就绪')
        : card.key === 'eff_switcher' ||
            card.key === 'eff_runtime' ||
            card.key === 'bem_tools' ||
            card.key === 'xxmi_launcher' ||
            card.key === 'be_runtime'
          ? t('deps.status.notInstalled', '未安装')
          : t('deps.status.notReady', '未就绪');

  const versionText = installed
    ? modUpdate?.has_update &&
      modUpdate.remote_version &&
      modUpdate.remote_version !== modUpdate.local_version
      ? `${modUpdate.local_version || entry?.version || '-'} → ${modUpdate.remote_version}`
      : modUpdate?.local_version || entry?.version || ''
    : '';

  const showRemoteLatest = Boolean(
    !installed && modUpdate?.remote_version && modUpdate.remote_version !== '-',
  );
  const showStatusPill = Boolean(
    modUpdate &&
      (modUpdate.has_update ||
        Boolean(modUpdate.error) ||
        (installed && Boolean(modUpdate.status_text))),
  );

  const summaryText =
    entry?.path && entry?.hint && !entry.path.includes(entry.hint)
      ? `${entry.path}  (${entry.hint})`
      : entry?.path || entry?.hint || entry?.version || '—';

  return (
    <StudioCard padding="12px 16px">
      <div className={styles.cardTop}>
        <Text weight="semibold" size={300}>
          {titleText}
        </Text>
        {!depsLoaded ? (
          <Spinner size="extra-small" />
        ) : (
          <StatusPill tone={badgeTone}>{badgeText}</StatusPill>
        )}
        {versionText && versionText !== badgeText ? (
          <StatusPill tone={modUpdate?.has_update ? 'info' : 'neutral'}>
            {versionText}
          </StatusPill>
        ) : null}
        {showRemoteLatest && modUpdate ? (
          <StatusPill tone="neutral">
            {t('deps.remoteLatest', '最新 {{version}}', {
              version: modUpdate.remote_version,
            })}
          </StatusPill>
        ) : null}
        {showStatusPill && modUpdate && modUpdate.status_text !== badgeText ? (
          <StatusPill
            tone={modUpdate.has_update ? 'info' : modUpdate.error ? 'warning' : 'success'}
          >
            {modUpdate.status_text}
          </StatusPill>
        ) : checkingUpdates &&
          (card.key === 'eff_runtime' ||
            card.key === 'eff_addon' ||
            card.key === 'animestudio' ||
            card.key === 'bem_tools' ||
            card.key === 'xxmi_launcher' ||
            card.key === 'be_runtime') ? (
          <Spinner size="extra-small" />
        ) : null}
        <div style={{ flex: 1 }} />

        <div className={styles.actionsRow}>
          <Button
            size="small"
            appearance="subtle"
            icon={<ExternalLinkIcon size={13} />}
            disabled={!entry?.path}
            title={t('deps.openDir', '打开所在目录')}
            onClick={() => void openLocalDir(entry?.path || '')}
          />

          {card.canBrowse && settingKey ? (
            <>
              <Button
                size="small"
                appearance="subtle"
                icon={<FolderIcon size={13} />}
                onClick={() =>
                  onBrowseForCard(
                    card,
                    String(settings[settingKey] || entry?.path || ''),
                  )
                }
              >
                {t('deps.browse', '浏览…')}
              </Button>
              <Button
                size="small"
                appearance="subtle"
                onClick={() => {
                  if (isEditing) {
                    onCancelEditing();
                  } else {
                    onStartEditing(String(settings[settingKey] || entry?.path || ''));
                  }
                }}
              >
                {t('deps.customPath')}
              </Button>
            </>
          ) : null}

          {running ? (
            <Button size="small" onClick={() => onCancelJob(card.key)}>
              {t('deps.cancel')}
            </Button>
          ) : (
            card.actions.map((act) => {
              if (act.destructive && !installed) {
                return null;
              }
              if (act.action === 'uninstall-xxmi' && !entry?.managed) {
                return null;
              }
              let label = t(act.labelKey, act.fallback);
              if (act.action === 'install-switcher') {
                label = needsUpdate
                  ? t('deps.action.updatePlugin', '更新插件')
                  : ok
                    ? t('deps.action.reinstall', '重装')
                    : t('deps.action.install', '安装');
              } else if (act.action === 'install-eff-runtime') {
                label = needsUpdate
                  ? t('home.updateBtn', '更新')
                  : installed
                    ? t('deps.action.checkUpdate', '检查更新')
                    : t('deps.action.install', '安装');
              } else if (needsUpdate && act.primary) {
                label = t('home.updateBtn', '更新');
              }
              const actionDisabled =
                (act.action === 'install-switcher' ||
                  act.action === 'install-eff-runtime') &&
                entry?.installable === false;
              return (
                <Button
                  key={act.action}
                  size="small"
                  appearance={act.primary ? 'primary' : 'secondary'}
                  icon={act.destructive ? <TrashIcon size={13} /> : undefined}
                  disabled={actionDisabled}
                  onClick={() => onRunAction(card.key, act.action)}
                >
                  {label}
                </Button>
              );
            })
          )}
        </div>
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
        {summaryText}
      </Text>

      {running ? (
        <div style={{ marginTop: 8 }}>
          <ProgressBar
            value={
              typeof progress?.percent === 'number' ? progress.percent / 100 : undefined
            }
          />
          {progress?.name ? (
            <Text
              size={100}
              style={{ color: 'var(--studio-text-muted)', marginTop: 3, display: 'block' }}
            >
              {progress.name}
            </Text>
          ) : null}
        </div>
      ) : null}

      {isEditing && settingKey ? (
        <div style={{ display: 'flex', gap: 8, marginTop: 10, alignItems: 'center' }}>
          <Input
            size="small"
            style={{ flex: 1 }}
            value={pathDraft}
            onChange={(e) => onChangePathDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                onSaveCustomPath(settingKey);
              }
            }}
          />
          <Button
            size="small"
            appearance="primary"
            onClick={() => onSaveCustomPath(settingKey)}
          >
            {t('common.confirm')}
          </Button>
          <Button size="small" onClick={onCancelEditing}>
            {t('common.cancel')}
          </Button>
        </div>
      ) : null}
    </StudioCard>
  );
}

export function EcoRuntimePathsCard({
  eco,
  runtimeStatus,
  settings,
  onPatchSetting,
}: {
  eco: 'efmi' | 'bem';
  runtimeStatus?: RuntimeStatus;
  settings: Record<string, unknown>;
  onPatchSetting: (patch: Record<string, unknown>) => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();
  const rows = ECO_CUSTOM_PATHS[eco];

  return (
    <StudioCard padding="14px 16px">
      <div className={styles.cardTop} style={{ marginBottom: 8 }}>
        <Text weight="semibold" size={300}>
          {eco === 'efmi'
            ? t('deps.efmiRuntimeCard', 'XXMI / EFMI 运行环境与路径')
            : t('deps.bemRuntimeCard', 'Better Endfield (BEM) 运行环境与路径')}
        </Text>
        {runtimeStatus ? (
          <StatusPill
            tone={
              runtimeStatus.installed
                ? runtimeStatus.enabled
                  ? 'success'
                  : 'neutral'
                : 'warning'
            }
          >
            {runtimeStatus.installed
              ? runtimeStatus.enabled
                ? t('loader.enabled', '已启用')
                : t('loader.disabled', '已停用')
              : t('loader.notInstalled', '未安装')}
          </StatusPill>
        ) : null}
        {runtimeStatus?.version ? (
          <StatusPill tone="neutral">{runtimeStatus.version}</StatusPill>
        ) : null}
      </div>
      {runtimeStatus?.root_path ? (
        <Text
          size={100}
          style={{
            color: 'var(--studio-text-muted)',
            display: 'block',
            marginBottom: 8,
            wordBreak: 'break-all',
          }}
        >
          {runtimeStatus.root_path}
        </Text>
      ) : null}
      {rows.map(({ key, labelKey, fallback, kind }) => (
        <div key={key} className={styles.prefRow}>
          <Text size={200} style={{ width: 230, flexShrink: 0 }}>
            {t(labelKey, fallback)}
          </Text>
          <Input
            size="small"
            style={{ flex: 1 }}
            value={String(settings[key] ?? '')}
            placeholder={t('deps.autoDetectPlaceholder', '留空自动探测')}
            onChange={(_ev, d) => onPatchSetting({ [key]: d.value })}
          />
          <Button
            size="small"
            icon={<FolderIcon size={13} />}
            onClick={() => {
              void (async () => {
                const picked =
                  kind === 'dir'
                    ? await call('app.pickDirectory', { title: t(labelKey, fallback) })
                    : await call('app.pickFile', {
                        title: t(labelKey, fallback),
                        filter: 'Executables (*.exe)|*.exe|All files (*.*)|*.*',
                      });
                if (picked?.path) {
                  onPatchSetting({ [key]: picked.path });
                }
              })();
            }}
          >
            {t('common.browse', '浏览')}
          </Button>
        </div>
      ))}
    </StudioCard>
  );
}
