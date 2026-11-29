// W0 spike verification: drives the real Tauri window over WebView2 CDP.
// Requires: vite dev server on :1420 and studio-desktop.exe started with
// WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222
import { chromium } from '@playwright/test';

const endpoint = process.env.CDP_ENDPOINT || 'http://127.0.0.1:9222';
const browser = await chromium.connectOverCDP(endpoint);
try {
    const contexts = browser.contexts();
    if (!contexts.length) {
        throw new Error('no browser contexts over CDP');
    }
    const pages = contexts.flatMap((c) => c.pages());
    const page = pages.find((p) => p.url().includes('localhost:1420')) || pages[0];
    if (!page) {
        throw new Error('no page found');
    }
    await page.reload();
    await page.waitForSelector('[data-testid="ping-result"]', { timeout: 15000 });

    const deadline = Date.now() + 15000;
    async function textOf(testid) {
        return (await page.getByTestId(testid).textContent()) || '';
    }
    async function waitFor(testid, predicate, label) {
        for (;;) {
            const text = await textOf(testid);
            if (predicate(text)) {
                console.log(`PASS ${label}: ${text.slice(0, 160)}`);
                return text;
            }
            if (Date.now() > deadline) {
                throw new Error(`FAIL ${label}: last value: ${text.slice(0, 300)}`);
            }
            await new Promise((r) => setTimeout(r, 400));
        }
    }

    await waitFor('ping-result', (t) => t.includes('hello-w0'), 'echo roundtrip');
    await waitFor('roots-result', (t) => t.includes('"resource"') && t.includes('"data"'), 'fs.roots');
    await waitFor('image-state', (t) => t === 'loaded' || t === 'error', 'image terminal state');
    const img = await textOf('image-state');
    if (img !== 'loaded') {
        throw new Error('FAIL studiofs image did not load');
    }
    console.log('PASS studiofs image loaded');
    await waitFor('traversal-result', (t) => t.includes('403'), 'traversal 403');
    await waitFor('range-result', (t) => t.includes('status=206') && t.includes('bytes=16'), 'range 206');
    console.log('ALL W0 CHECKS PASSED');
} finally {
    await browser.close();
}
