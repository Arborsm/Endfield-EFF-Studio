/**
 * State, probing, update checks, installer jobs, cache actions, and setting
 * mutations for the Dependencies & Preferences page.
 */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { EcosystemId, EcosystemStatusSnapshot } from '../../ecosystems/types';
import { applyLanguage, toBackendLanguage } from '../../i18n';
import { call } from '../../rpc/client';
import type {
  CacheSummary,
  DepProbeEntry,
  ModuleUpdateInfo,
  UpdateCheckReport,
  WineStatusInfo,
} from '../../rpc/schema';
import { useAppStore } from '../../stores/appStore';
import { useJobStore } from '../../stores/jobStore';
import {
  DEPS_TAB_KEY,
  ECO_DEP_CARDS,
  readStoredDepsTab,
  type DepCardSpec,
} from './depsSpecs';

export function useDepsController() {
  const { t } = useTranslation();
  const settings = useAppStore((s) => s.settings);
  const updateSettings = useAppStore((s) => s.updateSettings);
  const activeEcosystem = useAppStore((s) => s.activeEcosystem);
  const [tab, setTab] = useState<EcosystemId>(() => readStoredDepsTab(activeEcosystem));
  const [deps, setDeps] = useState<Record<string, DepProbeEntry> | null>(null);
  const [wine, setWine] = useState<WineStatusInfo | null>(null);
  const [runtimes, setRuntimes] = useState<EcosystemStatusSnapshot | null>(null);
  const [updateReport, setUpdateReport] = useState<UpdateCheckReport | null>(null);
  const [checkingUpdates, setCheckingUpdates] = useState(false);
  const [installJobs, setInstallJobs] = useState<Record<string, string>>({});
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [pathDraft, setPathDraft] = useState('');
  const [cacheSummary, setCacheSummary] = useState<CacheSummary | null>(null);
  const [cacheLoading, setCacheLoading] = useState(false);
  const [clearingBucket, setClearingBucket] = useState<string | null>(null);
  const jobs = useJobStore((s) => s.jobs);

  useEffect(() => {
    try {
      window.localStorage.setItem(DEPS_TAB_KEY, tab);
    } catch {
      // Ignore storage errors.
    }
  }, [tab]);

  const refreshCache = useCallback(() => {
    setCacheLoading(true);
    call('app.cacheSummary')
      .then((result) => setCacheSummary(result))
      .catch(() => setCacheSummary(null))
      .finally(() => setCacheLoading(false));
  }, []);

  const clearCache = useCallback(
    async (buckets?: string[], key = 'safe') => {
      setClearingBucket(key);
      try {
        const res = await call('app.clearCache', buckets ? { buckets } : {});
        if (res?.summary) {
          setCacheSummary(res.summary);
        } else {
          refreshCache();
        }
      } catch {
        // Ignore clear errors.
      } finally {
        setClearingBucket(null);
      }
    },
    [refreshCache],
  );

  const probe = useCallback(() => {
    call('deps.list')
      .then((result) => setDeps(result.deps))
      .catch(() => setDeps(null));
    call('ecosystem.status')
      .then((snap) => setRuntimes(snap))
      .catch(() => setRuntimes(null));
  }, []);

  const refreshWine = useCallback(() => {
    call('deps.wineStatus')
      .then((result) => setWine(result.wine))
      .catch(() => setWine(null));
  }, []);

  const checkUpdates = useCallback((force: boolean) => {
    setCheckingUpdates(true);
    call('app.checkUpdates', { force })
      .then((result) => setUpdateReport(result))
      .catch(() => undefined)
      .finally(() => setCheckingUpdates(false));
  }, []);

  useEffect(() => {
    probe();
    checkUpdates(false);
    refreshWine();
    refreshCache();
  }, [probe, checkUpdates, refreshWine, refreshCache]);

  const updatesByKey: Record<string, ModuleUpdateInfo> = {};
  for (const m of updateReport?.modules ?? []) {
    updatesByKey[m.key] = m;
  }
  const studioUpdate = updatesByKey.studio;
  const totalUpdateCount = (updateReport?.modules ?? []).filter((m) => m.has_update).length;

  const terminalSignature = Object.entries(installJobs)
    .map(([key, jobId]) => `${key}:${jobs[jobId]?.status ?? 'running'}`)
    .join('|');

  useEffect(() => {
    const anyTerminal = Object.values(installJobs).some((jobId) => {
      const status = jobs[jobId]?.status;
      return status === 'done' || status === 'error' || status === 'cancelled';
    });
    if (!anyTerminal) {
      return undefined;
    }
    const timer = setTimeout(() => {
      probe();
      checkUpdates(true);
      setInstallJobs((current) => {
        const next = { ...current };
        for (const [key, jobId] of Object.entries(next)) {
          const status = jobs[jobId]?.status;
          if (status === 'done' || status === 'error' || status === 'cancelled') {
            delete next[key];
          }
        }
        return next;
      });
    }, 600);
    return () => clearTimeout(timer);
  }, [terminalSignature, installJobs, jobs, probe, checkUpdates]);

  const runAction = async (cardKey: string, action: string) => {
    try {
      let indexFile: string | undefined;
      if (action === 'import-index') {
        const picked = await call('app.pickFile', {
          title: t('deps.pickIndexTitle', '选择离线 .effindex / .gz 索引包'),
          filter:
            'Index Archives (*.gz;*.effindex;*.eidx)|*.gz;*.effindex;*.eidx|All files (*.*)|*.*',
        });
        if (!picked.path) {
          return;
        }
        indexFile = picked.path;
      }
      const result = await call('deps.install', {
        component: action,
        indexFile,
      });
      const startedJobId = result.jobId;
      if (startedJobId) {
        setInstallJobs((current) => ({ ...current, [cardKey]: startedJobId }));
      }
    } catch (error) {
      console.error('dep action failed to start', error);
    }
  };

  const activeCards = ECO_DEP_CARDS[tab];
  const installAll = async () => {
    try {
      const missingCards = activeCards.filter(
        (c) => c.installAllAction && deps?.[c.key]?.ok !== true,
      );
      if (!missingCards.length) {
        return;
      }
      const actions = missingCards
        .map((c) => c.installAllAction)
        .filter((act): act is string => Boolean(act));
      const res = await call('deps.install', {
        component: 'all',
        components: actions,
      });
      const startedJobId = res.jobId;
      if (startedJobId) {
        setInstallJobs((current) => {
          const next = { ...current };
          for (const c of missingCards) {
            next[c.key] = startedJobId;
          }
          return next;
        });
      }
    } catch (error) {
      console.error('install-all failed to start', error);
    }
  };

  const cancel = async (componentKey: string) => {
    const jobId = installJobs[componentKey];
    if (jobId) {
      await call('deps.cancel', { jobId }).catch(() => undefined);
    }
  };

  const browseForCard = async (card: DepCardSpec, currentPath: string) => {
    const settingKey = card.settingKey;
    if (!settingKey) {
      return;
    }
    try {
      const res =
        card.canBrowse === 'file'
          ? await call('app.pickFile', {
              title: card.fallbackTitle,
              filter: card.browseFilter,
            })
          : await call('app.pickDirectory', {
              title: card.fallbackTitle,
              initialDir: currentPath,
            });
      if (res.path) {
        updateSettings({ [settingKey]: res.path });
        await call('settings.set', { patch: { [settingKey]: res.path } }).catch(
          () => undefined,
        );
        probe();
      }
    } catch {
      setEditingKey(card.key);
      setPathDraft(currentPath);
    }
  };

  const saveCustomPath = async (settingKey: string) => {
    const clean = pathDraft.trim().replace(/^"|"$/g, '');
    updateSettings({ [settingKey]: clean });
    await call('settings.set', { patch: { [settingKey]: clean } }).catch(() => undefined);
    setEditingKey(null);
    probe();
  };

  const patchSetting = async (patch: Record<string, unknown>) => {
    updateSettings(patch);
    if (typeof patch.language === 'string') {
      applyLanguage(patch.language);
    }
    await call('settings.set', { patch }).catch(() => undefined);
    if (typeof patch.language === 'string') {
      await call('app.setLanguage', {
        language: toBackendLanguage(patch.language),
      }).catch(() => undefined);
    }
    if ('wine_prefix' in patch || 'wine_binary' in patch) {
      refreshWine();
    }
    if (Object.keys(patch).some((k) => k.endsWith('_dir') || k.endsWith('_path'))) {
      probe();
    }
  };

  const saveWinePrefix = async (value: string) => {
    const clean = value.trim().replace(/^"|"$/g, '');
    updateSettings({ wine_prefix: clean });
    await call('settings.set', { patch: { wine_prefix: clean || null } }).catch(
      () => undefined,
    );
    setEditingKey(null);
    refreshWine();
    probe();
  };

  const browseWinePrefix = async () => {
    const current = String(settings.wine_prefix || wine?.prefix || '');
    try {
      const picked = await call('app.pickDirectory', {
        title: t('deps.wine.title', 'Wine 运行环境'),
        initialDir: current,
      });
      if (picked.path) {
        await saveWinePrefix(picked.path);
      }
    } catch {
      setEditingKey('wine_prefix');
      setPathDraft(current);
    }
  };

  const anyMissingInTab =
    deps != null &&
    activeCards.some((c) => c.installAllAction && deps[c.key]?.ok !== true);

  const ecoUpdateCount = (eco: EcosystemId): number =>
    ECO_DEP_CARDS[eco].filter(
      (c) => updatesByKey[c.key]?.has_update || deps?.[c.key]?.needs_update,
    ).length;

  return {
    settings,
    jobs,
    tab,
    setTab,
    deps,
    wine,
    runtimes,
    updateReport,
    checkingUpdates,
    installJobs,
    editingKey,
    setEditingKey,
    pathDraft,
    setPathDraft,
    cacheSummary,
    cacheLoading,
    clearingBucket,
    updatesByKey,
    studioUpdate,
    totalUpdateCount,
    activeCards,
    anyMissingInTab,
    ecoUpdateCount,
    probe,
    refreshWine,
    refreshCache,
    clearCache,
    checkUpdates,
    runAction,
    installAll,
    cancel,
    browseForCard,
    saveCustomPath,
    patchSetting,
    saveWinePrefix,
    browseWinePrefix,
  };
}
