/** Backend session state: info, settings, fs roots, active ecosystem, connection health, viewer handoff. */
import { create } from 'zustand';
import type { EcosystemId, EcosystemStatusSnapshot } from '../ecosystems/types';
import { isEcosystemId } from '../ecosystems/registry';

export interface FsRoot {
    id: string;
    path: string;
}

export interface AppInfo {
    name: string;
    version: string;
    protocolVersion: number;
    resourceRoot: string;
    dataRoot: string;
    python: string;
    frozen: boolean;
}

export interface ViewerTarget {
    path?: string;
    folder?: string;
    inMods?: boolean;
    name?: string;
    ecosystem?: EcosystemId | 'official';
}

export interface DropToast {
    tone: 'success' | 'info' | 'warning' | 'error';
    message: string;
    ts: number;
}

export interface DropProgress {
    phase: string;
    name: string;
    index: number;
    total: number;
    bytesDone: number;
    bytesTotal: number;
}

interface AppState {
    backendState: 'connecting' | 'ready' | 'degraded';
    activeEcosystem: EcosystemId;
    ecosystemStatus: EcosystemStatusSnapshot | null;
    info: AppInfo | null;
    settings: Record<string, unknown>;
    roots: FsRoot[];
    viewerTarget: ViewerTarget | null;
    viewerFullscreen: boolean;
    pendingWorkspaceMod: string | null;
    pendingBemMod: string | null;
    dropToast: DropToast | null;
    dropProgress: DropProgress | null;
    setBackendState: (s: AppState['backendState']) => void;
    setActiveEcosystem: (eco: EcosystemId) => void;
    setEcosystemStatus: (status: EcosystemStatusSnapshot | null) => void;
    setInfo: (info: AppInfo) => void;
    setSettings: (settings: Record<string, unknown>) => void;
    updateSettings: (patch: Record<string, unknown>) => void;
    setRoots: (roots: FsRoot[]) => void;
    setViewerTarget: (target: ViewerTarget | null) => void;
    setViewerFullscreen: (full: boolean) => void;
    setPendingWorkspaceMod: (path: string | null) => void;
    setPendingBemMod: (path: string | null) => void;
    setDropToast: (toast: DropToast | null) => void;
    setDropProgress: (progress: DropProgress | null) => void;
}

function readBootEcosystem(): EcosystemId {
    try {
        const saved = window.localStorage.getItem('studio.activeEcosystem');
        if (isEcosystemId(saved)) return saved;
    } catch {
        // ignore
    }
    return 'eff';
}

function readBootSettings(): Record<string, unknown> {
    const out: Record<string, unknown> = {};
    try {
        const theme = window.localStorage.getItem('studio.theme');
        if (theme) out.theme = theme;
        const lang = window.localStorage.getItem('studio.language');
        if (lang) out.language = lang;
    } catch {
        // ignore storage errors
    }
    return out;
}

function persistBootPrefs(settings: Record<string, unknown>): void {
    try {
        if (typeof settings.theme === 'string' && settings.theme) {
            window.localStorage.setItem('studio.theme', settings.theme);
        }
        if (typeof settings.language === 'string' && settings.language) {
            window.localStorage.setItem('studio.language', settings.language);
        }
        if (isEcosystemId(settings.active_ecosystem)) {
            window.localStorage.setItem('studio.activeEcosystem', settings.active_ecosystem);
        }
    } catch {
        // ignore storage errors
    }
}

export const useAppStore = create<AppState>((set) => ({
    backendState: 'connecting',
    activeEcosystem: readBootEcosystem(),
    ecosystemStatus: null,
    info: null,
    settings: readBootSettings(),
    roots: [],
    viewerTarget: null,
    viewerFullscreen: false,
    pendingWorkspaceMod: null,
    pendingBemMod: null,
    dropToast: null,
    dropProgress: null,
    setBackendState: (backendState) => set({ backendState }),
    setActiveEcosystem: (activeEcosystem) => {
        try {
            window.localStorage.setItem('studio.activeEcosystem', activeEcosystem);
        } catch {
            // ignore
        }
        set({ activeEcosystem });
    },
    setEcosystemStatus: (ecosystemStatus) => set({ ecosystemStatus }),
    setInfo: (info) => set({ info }),
    setSettings: (settings) => {
        persistBootPrefs(settings);
        set((state) => ({
            settings,
            activeEcosystem: isEcosystemId(settings.active_ecosystem) ? settings.active_ecosystem : state.activeEcosystem,
        }));
    },
    updateSettings: (patch) =>
        set((state) => {
            const next = { ...state.settings, ...patch };
            persistBootPrefs(next);
            return {
                settings: next,
                activeEcosystem: isEcosystemId(next.active_ecosystem) ? next.active_ecosystem : state.activeEcosystem,
            };
        }),
    setRoots: (roots) => set({ roots }),
    setViewerTarget: (viewerTarget) => set({ viewerTarget }),
    setViewerFullscreen: (viewerFullscreen) => set({ viewerFullscreen }),
    setPendingWorkspaceMod: (pendingWorkspaceMod) => set({ pendingWorkspaceMod }),
    setPendingBemMod: (pendingBemMod) => set({ pendingBemMod }),
    setDropToast: (dropToast) => set({ dropToast }),
    setDropProgress: (dropProgress) => set({ dropProgress }),
}));
