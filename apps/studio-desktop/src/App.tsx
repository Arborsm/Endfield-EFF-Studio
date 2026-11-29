import { useEffect, useState } from 'react';
import { invoke } from '@tauri-apps/api/core';
import { call, initRpc, onNotification } from './rpc/client';
import { studioFileUrl } from './files/studioFileUrl';

interface PingResult {
    echo: { echo: string };
    server: string;
    version: string;
    resourceRoot: string;
    dataRoot: string;
}

interface FsRoot {
    id: string;
    path: string;
}

/**
 * W0 spike page: proves the JSON-RPC echo roundtrip, the fs.roots
 * registration flow, studiofs image serving, traversal rejection and
 * single-range reads. Replaced by the real shell in W3.
 */
export default function App() {
    const [ping, setPing] = useState<string>('pending');
    const [roots, setRoots] = useState<FsRoot[]>([]);
    const [imageState, setImageState] = useState<string>('loading');
    const [traversalResult, setTraversalResult] = useState<string>('pending');
    const [rangeResult, setRangeResult] = useState<string>('pending');

    const imageUrl = studioFileUrl('resource', 'assets/character_icons/akekuri.png');

    useEffect(() => {
        void initRpc();
        const applyRoots = (params: unknown) => {
            const p = params as { roots?: FsRoot[] };
            if (p?.roots) {
                setRoots(p.roots);
            }
        };
        const offRoots = onNotification('fs.roots', applyRoots);
        // The startup notification may have fired before this page attached
        // its listener, so always query the authoritative snapshot as well.
        call<{ roots: FsRoot[] }>('fs.roots')
            .then(applyRoots)
            .catch(() => undefined);
        call<PingResult>('app.ping', { echo: 'hello-w0' })
            .then((result) => setPing(JSON.stringify(result)))
            .catch((error) => setPing(`error: ${String(error)}`));
        return offRoots;
    }, []);

    const rootsReady = roots.some((root) => root.id === 'resource');

    useEffect(() => {
        if (!rootsReady) {
            return;
        }
        // Traversal test: `..` segments must be rejected with 403.
        invoke<string>('studiofs_check', {
            rootId: 'resource',
            relativePath: '../studio/paths.py',
        })
            .then((ok) => setTraversalResult(`UNEXPECTED OK: ${ok}`))
            .catch((err) => setTraversalResult(String(err)));

        // Range test through the real protocol: first 16 bytes of the png.
        fetch(imageUrl, { headers: { Range: 'bytes=0-15' } })
            .then(async (response) => {
                const buffer = await response.arrayBuffer();
                setRangeResult(
                    `status=${response.status} bytes=${buffer.byteLength} ` +
                        `content-range=${response.headers.get('content-range')}`,
                );
            })
            .catch((error) => setRangeResult(`fetch error: ${String(error)}`));
    }, [imageUrl, rootsReady]);

    return (
        <div style={{ fontFamily: 'sans-serif', padding: 24 }}>
            <h1>W0 spike — studio desktop shell</h1>
            <section>
                <h2>JSON-RPC echo</h2>
                <pre data-testid="ping-result">{ping}</pre>
            </section>
            <section>
                <h2>fs.roots</h2>
                <pre data-testid="roots-result">{JSON.stringify(roots, null, 2)}</pre>
            </section>
            <section>
                <h2>studiofs image</h2>
                <p data-testid="image-state">{imageState}</p>
                {rootsReady ? (
                    <img
                        src={imageUrl}
                        alt="akekuri"
                        width={96}
                        onLoad={() => setImageState('loaded')}
                        onError={() => setImageState('error')}
                    />
                ) : (
                    <p>waiting for fs.roots…</p>
                )}
            </section>
            <section>
                <h2>traversal rejection</h2>
                <pre data-testid="traversal-result">{traversalResult}</pre>
            </section>
            <section>
                <h2>range read</h2>
                <pre data-testid="range-result">{rangeResult}</pre>
            </section>
        </div>
    );
}
