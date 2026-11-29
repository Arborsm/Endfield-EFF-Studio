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

interface AppState {
    backendState: 'connecting' | 'ready' | 'degraded';
    info: AppInfo | null;
    settings: Record<string, unknown>;
    roots: FsRoot[];
    viewerTarget: ViewerTarget | null;
    viewerFullscreen: boolean;
    setBackendState: (s: AppState['backendState']) => void;
    setInfo: (info: AppInfo) => void;
    setSettings: (settings: Record<string, unknown>) => void;
    updateSettings: (patch: Record<string, unknown>) => void;
    setRoots: (roots: FsRoot[]) => void;
    setViewerTarget: (target: ViewerTarget | null) => void;
    setViewerFullscreen: (full: boolean) => void;
}

export const useAppStore = create<AppState>((set) => ({
    backendState: 'connecting',
    info: null,
    settings: {},
    roots: [],
    viewerTarget: null,
    viewerFullscreen: false,
    setBackendState: (backendState) => set({ backendState }),
    setInfo: (info) => set({ info }),
    setSettings: (settings) => set({ settings }),
    updateSettings: (patch) => set((state) => ({ settings: { ...state.settings, ...patch } })),
    setRoots: (roots) => set({ roots }),
    setViewerTarget: (viewerTarget) => set({ viewerTarget }),
    setViewerFullscreen: (viewerFullscreen) => set({ viewerFullscreen }),
}));
