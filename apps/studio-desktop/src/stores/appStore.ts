/** Backend session state: info, settings, fs roots, connection health. */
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

interface AppState {
    backendState: 'connecting' | 'ready' | 'degraded';
    info: AppInfo | null;
    settings: Record<string, unknown>;
    roots: FsRoot[];
    setBackendState: (s: AppState['backendState']) => void;
    setInfo: (info: AppInfo) => void;
    setSettings: (settings: Record<string, unknown>) => void;
    setRoots: (roots: FsRoot[]) => void;
}

export const useAppStore = create<AppState>((set) => ({
    backendState: 'connecting',
    info: null,
    settings: {},
    roots: [],
    setBackendState: (backendState) => set({ backendState }),
    setInfo: (info) => set({ info }),
    setSettings: (settings) => set({ settings }),
    setRoots: (roots) => set({ roots }),
}));
