/**
 * Conversion workspace: EFMI mod selection, inspect results, full conversion
 * options, single convert/cancel with live progress, profile editing drawer.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
    makeStyles,
    tokens,
    Text,
    Button,
    Input,
    Badge,
    Spinner,
    ProgressBar,
    Checkbox,
    Select,
    Drawer,
    DrawerBody,
    DrawerHeader,
    DrawerHeaderTitle,
    Field,
    Divider,
} from '@fluentui/react-components';
import { call } from '../../rpc/client';
import { useJobStore } from '../../stores/jobStore';
import { useAppStore } from '../../stores/appStore';
import type { ConvertOptions, EfmiModEntry, InspectResult, ModProfile } from './types';
import { InspectPanel } from './InspectPanel';
import { ProfileEditor } from './ProfileEditor';

const useStyles = makeStyles({
    layout: { display: 'grid', gridTemplateColumns: '300px 1fr', gap: '16px', marginTop: '12px' },
    modList: {
        display: 'flex',
        flexDirection: 'column',
        gap: '2px',
        maxHeight: 'calc(100vh - 180px)',
        overflow: 'auto',
    },
    modItem: {
        padding: '8px 10px',
        borderRadius: tokens.borderRadiusMedium,
        cursor: 'pointer',
        ':hover': { backgroundColor: tokens.colorNeutralBackground2Hover },
    },
    modItemActive: {
        backgroundColor: tokens.colorNeutralBackground2Selected,
    },
    panel: { display: 'flex', flexDirection: 'column', gap: '12px', maxWidth: '860px' },
    formGrid: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px 16px' },
    checks: { display: 'flex', flexWrap: 'wrap', gap: '8px 18px' },
    actions: { display: 'flex', gap: '10px', alignItems: 'center' },
    logBox: {
        backgroundColor: tokens.colorNeutralBackground2,
        borderRadius: tokens.borderRadiusMedium,
        padding: '8px 10px',
        fontFamily: 'Consolas, monospace',
        fontSize: '12px',
        maxHeight: '180px',
        overflow: 'auto',
        whiteSpace: 'pre-wrap',
        wordBreak: 'break-all',
    },
});

export function WorkspacePage() {
    const styles = useStyles();
    const { t } = useTranslation();
    const settings = useAppStore((s) => s.settings);
    const jobs = useJobStore((s) => s.jobs);
    const logs = useJobStore((s) => s.logs);

    const [mods, setMods] = useState<EfmiModEntry[]>([]);
    const [scanning, setScanning] = useState(true);
    const [selectedMod, setSelectedMod] = useState<string>('');
    const [inspect, setInspect] = useState<InspectResult | null>(null);
    const [inspecting, setInspecting] = useState(false);
    const [convertJobId, setConvertJobId] = useState<string | null>(null);
    const [profileOpen, setProfileOpen] = useState(false);
    const [options, setOptions] = useState<ConvertOptions>({
        modDir: '',
        lods: '0,1,2,3',
        switches: true,
        colors: true,
        ttl: true,
        physics: 'off',
        audit: false,
        maxTextureSize: 0,
        allowDownload: true,
    });

    const scan = useCallback(() => {
        setScanning(true);
        call<{ mods: EfmiModEntry[] }>('efmi.scan', {})
            .then((result) => setMods(result.mods ?? []))
            .catch(() => setMods([]))
            .finally(() => setScanning(false));
    }, []);

    useEffect(scan, [scan]);

    const selectMod = useCallback(
        (path: string) => {
            setSelectedMod(path);
            setInspect(null);
            setInspecting(true);
            setOptions((current) => ({ ...current, modDir: path }));
            call<InspectResult>('efmi.inspect', { modDir: path })
                .then((result) => {
                    setInspect(result);
                    // Adopt detected character and persisted profile defaults.
                    setOptions((current) => ({
                        ...current,
                        modDir: path,
                        character: current.character || result.detected_character || undefined,
                        physics: (result.profile?.physics as string) || current.physics,
                    }));
                })
                .catch((error) => setInspect({ ok: false, error: String(error), modDir: path }))
                .finally(() => setInspecting(false));
        },
        [],
    );

    const convertJob = convertJobId ? jobs[convertJobId] : undefined;
    const convertRunning = convertJob?.status === 'running';
    const progress = convertJob?.progress as { percent?: number; name?: string } | undefined;

    const jobLogs = useMemo(
        () => (convertJobId ? logs.filter((entry) => entry.jobId === convertJobId).slice(-200) : []),
        [logs, convertJobId],
    );

    const startConvert = async () => {
        if (!selectedMod) return;
        try {
            const result = await call<{ jobId: string }>('efmi.convert', {
                ...options,
                modDir: selectedMod,
                installDir: options.installDir || undefined,
                out: options.out || undefined,
            });
            setConvertJobId(result.jobId);
        } catch (error) {
            console.error('convert failed to start', error);
        }
    };

    const cancelConvert = async () => {
        if (convertJobId) {
            await call('job.cancel', { jobId: convertJobId }).catch(() => undefined);
        }
    };

    const saveProfile = async (profile: ModProfile) => {
        await call('profile.save', { modDir: selectedMod, profile });
        setProfileOpen(false);
        // Re-inspect so switch hints reflect the saved profile.
        selectMod(selectedMod);
    };

    return (
        <div>
            <Text as="h1" size={600} weight="semibold">
                {t('nav.workspace')}
            </Text>
            <div className={styles.layout}>
                <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                        <Text weight="semibold" size={300}>EFMI mods</Text>
                        <Button size="small" onClick={scan} disabled={scanning}>
                            {scanning ? '…' : '↻'}
                        </Button>
                    </div>
                    <div className={styles.modList}>
                        {mods.map((mod) => (
                            <div
                                key={mod.path}
                                className={`${styles.modItem} ${mod.path === selectedMod ? styles.modItemActive : ''}`}
                                onClick={() => selectMod(mod.path)}
                            >
                                <Text size={200}>{mod.name}</Text>
                            </div>
                        ))}
                        {!scanning && mods.length === 0 ? (
                            <Text size={200} style={{ opacity: 0.6 }}>—</Text>
                        ) : null}
                    </div>
                </div>

                <div className={styles.panel}>
                    {!selectedMod ? (
                        <Text size={300} style={{ opacity: 0.6 }}>
                            {t('workspace.selectMod', 'Select a mod on the left')}
                        </Text>
                    ) : (
                        <>
                            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                                <Text weight="semibold" size={400} style={{ wordBreak: 'break-all' }}>
                                    {selectedMod.split(/[\\/]/).pop()}
                                </Text>
                                {inspecting ? (
                                    <Spinner size="extra-small" />
                                ) : inspect?.ok ? (
                                    <>
                                        <Badge color="informative">{inspect.format}</Badge>
                                        {inspect.detected_character ? (
                                            <Badge color="success">{inspect.detected_character}</Badge>
                                        ) : null}
                                    </>
                                ) : (
                                    <Badge color="danger">inspect failed</Badge>
                                )}
                                <Button size="small" onClick={() => setProfileOpen(true)} disabled={!inspect?.ok}>
                                    {t('workspace.profile', 'Profile')}
                                </Button>
                            </div>

                            {inspect?.ok ? <InspectPanel inspect={inspect} /> : null}

                            <Divider />
                            <div className={styles.formGrid}>
                                <Field label={t('workspace.character', 'Character')}>
                                    <Input
                                        value={options.character ?? ''}
                                        placeholder={inspect?.detected_character ?? ''}
                                        onChange={(e) => setOptions((o) => ({ ...o, character: e.target.value || undefined }))}
                                    />
                                </Field>
                                <Field label="LODs">
                                    <Input
                                        value={options.lods ?? ''}
                                        onChange={(e) => setOptions((o) => ({ ...o, lods: e.target.value }))}
                                    />
                                </Field>
                                <Field label={t('workspace.installDir', 'Install dir (optional)')}>
                                    <Input
                                        value={options.installDir ?? ''}
                                        placeholder={(settings.install_dir as string) || ''}
                                        onChange={(e) => setOptions((o) => ({ ...o, installDir: e.target.value || undefined }))}
                                    />
                                </Field>
                                <Field label={t('workspace.textureSize', 'Max texture size')}>
                                    <Select
                                        value={String(options.maxTextureSize ?? 0)}
                                        onChange={(e) => setOptions((o) => ({ ...o, maxTextureSize: Number(e.target.value) }))}
                                    >
                                        <option value="0">original</option>
                                        <option value="4096">4096</option>
                                        <option value="2048">2048</option>
                                        <option value="1024">1024</option>
                                    </Select>
                                </Field>
                            </div>
                            <div className={styles.checks}>
                                <Checkbox
                                    label="switches"
                                    checked={options.switches !== false}
                                    onChange={(_, d) => setOptions((o) => ({ ...o, switches: d.checked === true }))}
                                />
                                <Checkbox
                                    label="colors"
                                    checked={options.colors !== false}
                                    onChange={(_, d) => setOptions((o) => ({ ...o, colors: d.checked === true }))}
                                />
                                <Checkbox
                                    label="ttl"
                                    checked={options.ttl !== false}
                                    onChange={(_, d) => setOptions((o) => ({ ...o, ttl: d.checked === true }))}
                                />
                                <Checkbox
                                    label="physics inherit"
                                    checked={options.physics === 'inherit'}
                                    onChange={(_, d) => setOptions((o) => ({ ...o, physics: d.checked === true ? 'inherit' : 'off' }))}
                                />
                                <Checkbox
                                    label="audit"
                                    checked={options.audit === true}
                                    onChange={(_, d) => setOptions((o) => ({ ...o, audit: d.checked === true }))}
                                />
                                <Checkbox
                                    label="no download"
                                    checked={options.allowDownload === false}
                                    onChange={(_, d) => setOptions((o) => ({ ...o, allowDownload: d.checked === true ? false : true }))}
                                />
                            </div>

                            <div className={styles.actions}>
                                {convertRunning ? (
                                    <Button appearance="primary" onClick={() => void cancelConvert()}>
                                        {t('deps.cancel')}
                                    </Button>
                                ) : (
                                    <Button appearance="primary" disabled={!inspect?.ok} onClick={() => void startConvert()}>
                                        {t('workspace.convert', 'Convert')}
                                    </Button>
                                )}
                                {convertJob && !convertRunning ? (
                                    <Badge color={convertJob.status === 'done' ? 'success' : convertJob.status === 'cancelled' ? 'warning' : 'danger'}>
                                        {t(`jobs.${convertJob.status}`)}
                                    </Badge>
                                ) : null}
                                {convertJob?.artifacts?.out ? (
                                    <Text size={200} style={{ wordBreak: 'break-all' }}>{convertJob.artifacts.out}</Text>
                                ) : null}
                            </div>

                            {convertRunning || jobLogs.length > 0 ? (
                                <>
                                    {convertRunning ? (
                                        <div>
                                            <ProgressBar value={typeof progress?.percent === 'number' ? progress.percent / 100 : undefined} />
                                            <Text size={200}>{progress?.name ?? ''}</Text>
                                        </div>
                                    ) : null}
                                    <div className={styles.logBox}>
                                        {jobLogs.map((entry, i) => (
                                            <div key={i}>{entry.line}</div>
                                        ))}
                                    </div>
                                </>
                            ) : null}
                        </>
                    )}
                </div>
            </div>

            <Drawer type="overlay" size="medium" open={profileOpen} onOpenChange={(_, d) => setProfileOpen(d.open)}>
                <DrawerHeader>
                    <DrawerHeaderTitle>{t('workspace.profile', 'Profile')}</DrawerHeaderTitle>
                </DrawerHeader>
                <DrawerBody>
                    {inspect?.ok ? (
                        <ProfileEditor inspect={inspect} onSave={(p) => void saveProfile(p)} onCancel={() => setProfileOpen(false)} />
                    ) : null}
                </DrawerBody>
            </Drawer>
        </div>
    );
}
