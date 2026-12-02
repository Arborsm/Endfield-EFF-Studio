/** Card 3 of the EFF Conversion Workspace: 8-stage execution timeline, health pills, and live log stream. */
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { Button, makeStyles, ProgressBar, Text } from '@fluentui/react-components';
import {
  CloseIcon,
  ExternalLinkIcon,
  FolderIcon,
  PlayIcon,
  ViewerIcon,
} from '../../components/Icons';
import {
  GoldButton,
  StatusPill,
  StudioCard,
  type PillTone,
} from '../../components/StudioPrimitives';
import type { JobEntry, LogLine } from '../../stores/jobStore';

const PIPELINE_STAGES: Array<[string, string]> = [
  ['source', 'workspace.stage.source'],
  ['slotmap', 'workspace.stage.slotmap'],
  ['reconstruct', 'workspace.stage.reconstruct'],
  ['bones', 'workspace.stage.bones'],
  ['attach', 'workspace.stage.attach'],
  ['physics', 'workspace.stage.physics'],
  ['export', 'workspace.stage.export'],
  ['install', 'workspace.stage.install'],
];

const useStyles = makeStyles({
  execCard: {
    display: 'flex',
    flexDirection: 'column',
    gap: '10px',
    flex: 1,
    minHeight: '220px',
  },
  stageStrip: {
    display: 'grid',
    gridTemplateColumns: 'repeat(8, minmax(0, 1fr))',
    gap: '6px',
  },
  logBox: {
    backgroundColor: 'var(--studio-card-subtle)',
    border: '1px solid var(--studio-border)',
    borderRadius: '8px',
    padding: '8px 10px',
    fontFamily: 'Consolas, "Cascadia Mono", monospace',
    fontSize: '12px',
    lineHeight: 1.5,
    flex: 1,
    minHeight: '110px',
    overflow: 'auto',
    whiteSpace: 'pre-wrap',
    wordBreak: 'break-all',
  },
});

function logColor(line: string): string | undefined {
  const up = line.toUpperCase();
  if (
    up.includes('[ERROR]') ||
    up.includes('TRACEBACK') ||
    up.includes('EXCEPTION') ||
    up.includes('EXIT CODE')
  ) {
    return '#F87171';
  }
  if (up.includes('[WARN') || up.includes('WARNING:')) {
    return '#FBBF24';
  }
  if (line.startsWith('DONE ') || line.startsWith('INSTALLED ')) {
    return '#4ADE80';
  }
  if (line.startsWith('+ ') || line.startsWith('$ ')) {
    return '#60A5FA';
  }
  return undefined;
}

export function WorkspaceExecDeck({
  canConvert,
  convertJob,
  jobLogs,
  physicsMode,
  installDir,
  onStartConvert,
  onCancelConvert,
  onOpenDir,
  onOpenViewer,
}: {
  canConvert: boolean;
  convertJob: JobEntry | undefined;
  jobLogs: LogLine[];
  physicsMode: string | undefined;
  installDir: string | undefined;
  onStartConvert: () => void;
  onCancelConvert: () => void;
  onOpenDir: (path: string) => void;
  onOpenViewer: (targetPath: string) => void;
}) {
  const styles = useStyles();
  const { t } = useTranslation();

  const convertRunning = convertJob?.status === 'running';
  const progress = convertJob?.progress as
    | { percent?: number; name?: string; step?: string }
    | undefined;

  const stageTones = useMemo(() => {
    const order = PIPELINE_STAGES.map(([k]) => k);
    const currentStep = progress?.step;
    const currentIdx = currentStep ? order.indexOf(currentStep) : -1;
    const map: Record<string, PillTone> = {};
    for (let i = 0; i < order.length; i++) {
      const key = order[i];
      if (convertJob?.status === 'done') {
        if (key === 'physics' && physicsMode !== 'inherit') {
          map[key] = 'neutral';
        } else {
          map[key] = 'success';
        }
      } else if (convertRunning && currentIdx >= 0) {
        if (i < currentIdx) {
          map[key] = 'success';
        } else if (i === currentIdx) {
          map[key] = 'accent';
        } else {
          map[key] = 'neutral';
        }
      } else if (convertJob?.status === 'error' && currentIdx === i) {
        map[key] = 'error';
      } else {
        map[key] = 'neutral';
      }
    }
    return map;
  }, [convertJob?.status, convertRunning, progress?.step, physicsMode]);

  const healthPills = useMemo(() => {
    if (convertJob?.status !== 'done' || !convertJob.artifacts?.health) {
      return [];
    }
    try {
      const raw = convertJob.artifacts.health;
      const h = (typeof raw === 'string' ? JSON.parse(raw) : raw) as Record<string, unknown>;
      if (!h || typeof h !== 'object') {
        return [];
      }
      const items: string[] = [];
      if (typeof h.meshes === 'number') {
        items.push(
          t('workspace.healthMeshes', {
            count: h.meshes,
            defaultValue: `${h.meshes} 网格`,
          }),
        );
      }
      if (typeof h.textures === 'number') {
        items.push(
          t('workspace.healthTextures', {
            count: h.textures,
            defaultValue: `${h.textures} 贴图`,
          }),
        );
      }
      if (typeof h.switches === 'number' && h.switches > 0) {
        items.push(
          t('workspace.healthSwitches', {
            count: h.switches,
            defaultValue: `${h.switches} 开关`,
          }),
        );
      }
      if (typeof h.controls === 'number' && h.controls > 0) {
        items.push(
          t('workspace.healthControls', {
            count: h.controls,
            defaultValue: `${h.controls} 滑条`,
          }),
        );
      }
      if (h.physics) {
        items.push(t('workspace.summaryPhysics', '物理'));
      }
      if (typeof h.repairedTriangles === 'number' && h.repairedTriangles > 0) {
        items.push(
          t('workspace.healthRepaired', {
            count: h.repairedTriangles,
            defaultValue: `修复 ${h.repairedTriangles} 退化面`,
          }),
        );
      }
      return items;
    } catch {
      return [];
    }
  }, [convertJob?.artifacts?.health, convertJob?.status, t]);

  const previewTarget = convertJob?.artifacts?.installed || convertJob?.artifacts?.out;

  return (
    <StudioCard padding="14px 16px" className={styles.execCard}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        {convertRunning ? (
          <GoldButton danger icon={<CloseIcon size={14} />} onClick={onCancelConvert}>
            {t('deps.cancel')}
          </GoldButton>
        ) : (
          <GoldButton
            icon={<PlayIcon size={14} />}
            disabled={!canConvert}
            onClick={onStartConvert}
          >
            {t('workspace.convert', 'Convert')}
          </GoldButton>
        )}
        {convertJob && !convertRunning ? (
          <StatusPill
            tone={
              convertJob.status === 'done'
                ? 'success'
                : convertJob.status === 'cancelled'
                  ? 'warning'
                  : 'error'
            }
          >
            {t(`jobs.${convertJob.status}`)}
          </StatusPill>
        ) : null}
        {healthPills.length > 0 ? (
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 5,
              flexWrap: 'wrap',
            }}
          >
            {healthPills.map((label) => (
              <StatusPill key={label} tone="neutral">
                {label}
              </StatusPill>
            ))}
          </span>
        ) : null}
        {progress?.name ? (
          <Text size={200} style={{ color: 'var(--studio-text-muted)' }}>
            {progress.name}
          </Text>
        ) : null}
        <div style={{ flex: 1 }} />
        {installDir?.trim() ? (
          <Button
            size="small"
            icon={<FolderIcon size={13} />}
            onClick={() => onOpenDir(installDir)}
          >
            {t('workspace.openInstallDir', '打开安装目录')}
          </Button>
        ) : null}
        {convertJob?.artifacts?.out ? (
          <Button
            size="small"
            icon={<ExternalLinkIcon size={13} />}
            onClick={() => onOpenDir(convertJob.artifacts?.out || '')}
          >
            {t('workspace.openOutDir', '打开导出目录')}
          </Button>
        ) : null}
        {convertJob?.status === 'done' && previewTarget ? (
          <Button
            size="small"
            appearance="primary"
            icon={<ViewerIcon size={14} />}
            onClick={() => onOpenViewer(previewTarget)}
          >
            {t('workspace.openInViewer', '在 3D 查看器中预览')}
          </Button>
        ) : null}
      </div>

      {convertRunning ? (
        <ProgressBar
          value={
            typeof progress?.percent === 'number' ? progress.percent / 100 : undefined
          }
        />
      ) : null}

      <div className={styles.stageStrip}>
        {PIPELINE_STAGES.map(([key, labelKey]) => (
          <StatusPill key={key} tone={stageTones[key]} style={{ width: '100%' }}>
            {t(labelKey)}
          </StatusPill>
        ))}
      </div>

      <div className={styles.logBox}>
        {jobLogs.length === 0 ? (
          <span style={{ color: 'var(--studio-text-muted)' }}>
            {t('workspace.miniLogEmpty', '等待启动转换任务…')}
          </span>
        ) : (
          jobLogs.map((entry, i) => (
            <div key={i} style={{ color: logColor(entry.line) }}>
              {entry.line}
            </div>
          ))
        )}
      </div>
    </StudioCard>
  );
}
