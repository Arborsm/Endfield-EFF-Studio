/** EFF-specific toolbar actions, inline folder/archive import strip, and stale-export badge. */
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from '@tanstack/react-router';
import { Button, Input } from '@fluentui/react-components';
import { ConvertIcon, FolderIcon, PlusIcon, SparklesIcon } from '../../components/Icons';
import { StudioCard } from '../../components/StudioPrimitives';
import { call } from '../../rpc/client';
import type { LibraryItem } from './libraryTypes';

export function ExportStaleBadge({ item }: { item: LibraryItem }) {
  const { t } = useTranslation();
  const severity =
    typeof item.meta.export_severity === 'string' ? item.meta.export_severity : '';
  if (!severity) {
    return null;
  }
  const staleReason =
    typeof item.meta.export_stale_reason === 'string' ? item.meta.export_stale_reason : '';
  const exportedAt =
    typeof item.meta.exported_at === 'string' ? item.meta.exported_at : '';
  const critical = severity === 'critical';
  return (
    <span
      title={`${staleReason}${exportedAt ? ` · exported ${exportedAt}` : ''}`}
      className="lib-cover-pill"
      style={{
        background: critical ? 'rgba(185, 28, 28, 0.92)' : 'rgba(180, 83, 9, 0.92)',
        color: '#FFF7ED',
      }}
    >
      {critical
        ? t('library.exportStaleCritical', '需重建')
        : t('library.exportStaleInfo', '建议重建')}
    </span>
  );
}

export function EffHeaderActions({
  entries,
  busy,
  setBusy,
  onNotice,
  onError,
}: {
  entries: LibraryItem[];
  busy: boolean;
  setBusy: (busy: boolean) => void;
  onNotice: (text: string) => void;
  onError: (text: string) => void;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const runTextureOptimize = async () => {
    const targets = entries.filter((e) => e.inActiveDir);
    if (!targets.length) {
      onNotice(t('library.texoptNone', '当前安装目录没有可优化的模组'));
      return;
    }
    setBusy(true);
    try {
      const result = await call('library.optimizeTextures', {
        folders: targets.map((e) => ({ folder: e.id, inMods: e.inActiveDir })),
      });
      onNotice(
        t('library.texoptStarted', '纹理优化已启动，共 {{count}} 个模组（{{job}}）', {
          count: result.modCount,
          job: result.jobId,
        }),
      );
    } catch (err) {
      onError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const runEfmiBatch = async () => {
    setBusy(true);
    try {
      const result = await call('library.efmiBatch', {});
      if (result.added.length) {
        onNotice(
          t('library.batchAdded', '已入队 {{count}} 个模组', {
            count: result.added.length,
          }),
        );
        void navigate({ to: '/queue' });
      } else {
        onNotice(t('library.batchNone', '没有找到可转换的 EFMI 模组'));
      }
    } catch (err) {
      onError(String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Button
        size="small"
        icon={<SparklesIcon size={14} />}
        disabled={busy}
        onClick={() => void runTextureOptimize()}
      >
        {t('library.texopt', '优化纹理')}
      </Button>
      <Button
        size="small"
        icon={<ConvertIcon size={14} />}
        disabled={busy}
        onClick={() => void runEfmiBatch()}
      >
        {t('library.efmiBatch', '批量转换 EFMI')}
      </Button>
    </>
  );
}

export function EffImportCard({
  busy,
  setBusy,
  onImported,
  onError,
}: {
  busy: boolean;
  setBusy: (busy: boolean) => void;
  onImported: () => void;
  onError: (text: string) => void;
}) {
  const { t } = useTranslation();
  const [importPath, setImportPath] = useState('');

  const runImport = async () => {
    const trimmed = importPath.trim().replace(/^"|"$/g, '');
    if (!trimmed) {
      return;
    }
    setBusy(true);
    try {
      await call('library.import', { sourcePath: trimmed });
      setImportPath('');
      onImported();
    } catch (err) {
      onError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const pickImportFolder = async () => {
    const res = await call('app.pickDirectory', {
      title: t('library.import', '导入'),
    }).catch(() => ({ path: '' }));
    if (res.path) {
      setImportPath(res.path);
    }
  };

  const pickImportArchive = async () => {
    const res = await call('app.pickFile', {
      title: t('library.import', '导入'),
      filter: 'Mod archives (*.zip;*.7z;*.rar)|*.zip;*.7z;*.rar|All files (*.*)|*.*',
    }).catch(() => ({ path: '' }));
    if (res.path) {
      setImportPath(res.path);
    }
  };

  return (
    <StudioCard padding="10px 12px" style={{ marginBottom: 10, flexShrink: 0 }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <Input
          size="small"
          placeholder={t('library.importPath', '.zip/.7z 压缩包或模组目录路径')}
          value={importPath}
          onChange={(e) => setImportPath(e.target.value)}
          style={{ flex: 1, minWidth: 260 }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              void runImport();
            }
          }}
        />
        <Button
          size="small"
          icon={<FolderIcon size={13} />}
          onClick={() => void pickImportFolder()}
        >
          {t('workspace.browseFolder', '选择目录')}
        </Button>
        <Button
          size="small"
          icon={<PlusIcon size={13} />}
          onClick={() => void pickImportArchive()}
        >
          {t('workspace.browseArchive', '选择压缩包')}
        </Button>
        <Button
          size="small"
          appearance="primary"
          disabled={busy || !importPath.trim()}
          onClick={() => void runImport()}
        >
          {t('library.importRun', '执行导入')}
        </Button>
      </div>
    </StudioCard>
  );
}
