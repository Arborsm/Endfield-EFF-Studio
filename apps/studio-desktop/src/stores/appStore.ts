/** Backend session state: info, settings, fs roots, connection health, viewer handoff. */
import { create } from 'zustand';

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
    info: AppInfo | null;
    settings: Record<string, unknown>;
    roots: FsRoot[];
    viewerTarget: ViewerTarget | null;
    viewerFullscreen: boolean;
    pendingWorkspaceMod: string | null;
    dropToast: DropToast | null;
    dropProgress: DropProgress | null;
    setBackendState: (s: AppState['backendState']) => void;
    setInfo: (info: AppInfo) => void;
    setSettings: (settings: Record<string, unknown>) => void;
    updateSettings: (patch: Record<string, unknown>) => void;
    setRoots: (roots: FsRoot[]) => void;
    setViewerTarget: (target: ViewerTarget | null) => void;
    setViewerFullscreen: (full: boolean) => void;
    setPendingWorkspaceMod: (path: string | null) => void;
    setDropToast: (toast: DropToast | null) => void;
    setDropProgress: (progress: DropProgress | null) => void;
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
    } catch {
        // ignore storage errors
    }
}

export const useAppStore = create<AppState>((set) => ({
    backendState: 'connecting',
    info: null,
    settings: readBootSettings(),
    roots: [],
    viewerTarget: null,
    viewerFullscreen: false,
    pendingWorkspaceMod: null,
    dropToast: null,
    dropProgress: null,
    setBackendState: (backendState) => set({ backendState }),
    setInfo: (info) => set({ info }),
    setSettings: (settings) => {
        persistBootPrefs(settings);
        set({ settings });
    },
    updateSettings: (patch) =>
        set((state) => {
            const next = { ...state.settings, ...patch };
            persistBootPrefs(next);
            return { settings: next };
        }),
    setRoots: (roots) => set({ roots }),
    setViewerTarget: (viewerTarget) => set({ viewerTarget }),
    setViewerFullscreen: (viewerFullscreen) => set({ viewerFullscreen }),
    setPendingWorkspaceMod: (pendingWorkspaceMod) => set({ pendingWorkspaceMod }),
    setDropToast: (dropToast) => set({ dropToast }),
    setDropProgress: (dropProgress) => set({ dropProgress }),
}));
