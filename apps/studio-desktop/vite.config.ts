import { defineConfig } from 'vite';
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
    },
});
