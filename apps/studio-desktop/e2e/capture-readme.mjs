// README screenshot capture over WebView2 CDP.
// Requires: vite dev server on :3100 and studio-desktop.exe started with
// WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222
// Writes PNGs into docs/screenshots/ (repo root).
import { chromium } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const outDir = resolve(repo, 'docs', 'screenshots');
mkdirSync(outDir, { recursive: true });

const endpoint = process.env.CDP_ENDPOINT || 'http://127.0.0.1:9222';
const browser = await chromium.connectOverCDP(endpoint);
const contexts = browser.contexts();
const page = contexts.flatMap((c) => c.pages()).find((p) => p.url().includes('localhost:3100')) || contexts[0].pages()[0];
if (!page) {
    console.error('FAIL no page found');
    process.exit(1);
}
await page.setViewportSize({ width: 1360, height: 860 });

const NAV = {
    home: /主页|Home/,
    workspace: /转换|Convert|Workspace/,
    queue: /队列|Queue/,
    library: /模组库|Library/,
    viewer: /查看器|Viewer/,
    gamebanana: /模组站|GameBanana|Mods/,
    deps: /依赖|Dependencies/,
    logs: /日志|Logs/,
};

async function shot(name) {
    await page.screenshot({ path: resolve(outDir, name) });
    console.log('SHOT', name);
}

async function waitText(re, label, timeout = 15000) {
    const deadline = Date.now() + timeout;
    for (;;) {
        const text = await page.locator('main').textContent().catch(() => '');
        if (re.test(text || '')) return;
        if (Date.now() > deadline) {
            console.log(`WARN timeout waiting ${label}, capturing anyway`);
            return;
        }
        await page.waitForTimeout(400);
    }
}

async function nav(key) {
    // dismiss any modal/dropdown panel that would intercept the click —
    // Escape for dialogs, then a click on neutral page area for popovers
    // like the download center that don't handle Escape.
    await page.keyboard.press('Escape');
    await page.mouse.click(120, 720).catch(() => {}); // dead space in nav sidebar
    await page.waitForTimeout(300);
    await page.getByRole('tab', { name: NAV[key] }).first().click();
    await page.waitForTimeout(400);
}

try {
    await page.reload();
    await page.waitForLoadState('domcontentloaded');
    // wait for backend badge
    const deadline = Date.now() + 25000;
    for (;;) {
        const header = await page.locator('header').textContent().catch(() => '');
        if (/就绪|ready/i.test(header || '')) break;
        if (Date.now() > deadline) {
            console.log('WARN backend badge never reached ready');
            break;
        }
        await page.waitForTimeout(500);
    }
    await page.waitForTimeout(2500); // env probe cards settle
    await shot('01-home.png');

    await nav('workspace');
    await page.waitForTimeout(1200);
    await shot('02-workspace.png');

    await nav('queue');
    await page.waitForTimeout(800);
    await shot('03-batch-queue.png');

    await nav('library');
    await page.waitForTimeout(1200);
    await shot('04-mod-library.png');

    await nav('viewer');
    await page.waitForTimeout(1500);
    // viewer may auto-open the package picker dialog — capture it too
    const dialog = page.locator('[role="dialog"]').first();
    if (await dialog.isVisible().catch(() => false)) {
        await shot('05b-viewer-picker.png');
        await page.keyboard.press('Escape');
        await page.waitForTimeout(400);
    }
    await shot('05-viewer.png');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(400);

    await nav('gamebanana');
    await waitText(/:/, 'gb feed loaded', 20000); // feed cards render
    await page.waitForTimeout(1500);
    await shot('06-gamebanana.png');

    // open first feed card -> detail page (real GameBanana API)
    const card = page.locator('main').locator('div, article, a').filter({ hasText: /.+ / }).first();
    try {
        const clickable = page.locator('main img').first();
        await clickable.scrollIntoViewIfNeeded();
        // click the card that owns the first screenshot image
        await page.locator('main').locator('[class*="card"], [role="article"], a').first().click({ timeout: 4000 });
    } catch {
        await page.locator('main img').first().click({ timeout: 4000 });
    }
    await page.waitForTimeout(3000);
    await waitText(/概览|Overview|评论|Comments/, 'gb detail loaded', 20000);
    await shot('07-gb-detail.png');

    // comments tab
    try {
        await page.getByRole('button', { name: /评论|Comments/ }).first().click();
        await page.waitForTimeout(3500); // replies auto-load
        await shot('08-gb-comments.png');
    } catch {
        console.log('WARN comments tab not found');
    }

    // download center (titlebar entry)
    await page.keyboard.press('Escape');
    try {
        await page.locator('button[aria-label*="下载"], button[title*="下载"], button[aria-label*="Download"], button[title*="Download"]').first().click({ timeout: 3000 });
    } catch {
        // fallback: the titlebar icon button is typically the last icon button in the header row
        await page.locator('header button, [class*="titlebar"] button, [class*="TitleBar"] button').last().click({ timeout: 3000 });
    }
    await page.waitForTimeout(800);
    await shot('09-download-center.png');
    await page.keyboard.press('Escape');

    await nav('deps');
    await waitText(/Blender/, 'deps rows', 15000);
    await page.waitForTimeout(1200);
    await shot('10-dependencies.png');

    await nav('logs');
    await page.waitForTimeout(800);
    await shot('11-logs.png');

    console.log('DONE');
} finally {
    await browser.close();
}
