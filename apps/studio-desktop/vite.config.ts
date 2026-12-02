import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

// Tauri expects a fixed dev port and no stdout noise.
export default defineConfig({
    plugins: [react()],
    clearScreen: false,
    server: {
        port: 3100,
        strictPort: true,
        watch: {
            ignored: ['**/src-tauri/**'],
        },
    },
    envPrefix: ['VITE_', 'TAURI_ENV_'],
    build: {
        target: 'es2022',
        sourcemap: true,
        rollupOptions: {
            output: {
                manualChunks(id) {
                    if (id.includes('node_modules/three/')) return 'vendor-three';
                    if (id.includes('node_modules/@fluentui/react-icons')) return 'vendor-icons';
                    return undefined;
                },
            },
        },
    },
    test: {
        // e2e/ holds machine-local checks (hardcoded absolute fixture paths) and
        // Playwright helpers; only src/ contains hermetic unit tests.
        include: ['src/**/*.test.ts'],
    },
});
