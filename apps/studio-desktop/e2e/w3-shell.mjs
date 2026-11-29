// W3 shell verification over WebView2 CDP: backend readiness, home/deps/logs
// pages render, dependency probe results appear, install->cancel flow works.
// Requires: vite dev server on :3100 and studio-desktop.exe started with
// WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222
import { chromium } from '@playwright/test';

const endpoint = process.env.CDP_ENDPOINT || 'http://127.0.0.1:9222';
const browser = await chromium.connectOverCDP(endpoint);

function fail(message) {
    console.error('FAIL', message);
    process.exitCode = 1;
}

try {
    const contexts = browser.contexts();
    const pages = contexts.flatMap((c) => c.pages());
    const page = pages.find((p) => p.url().includes('localhost:3100')) || pages[0];
    if (!page) throw new Error('no page found');
    await page.reload();
    await page.waitForLoadState('domcontentloaded');

    const deadline = Date.now() + 20000;
    async function waitFor(predicate, label) {
        for (;;) {
            const result = await predicate();
            if (result) {
                console.log(`PASS ${label}`);
                return result;
            }
            if (Date.now() > deadline) throw new Error(`TIMEOUT ${label}`);
            await new Promise((r) => setTimeout(r, 400));
        }
    }

    // 1. backend badge reaches ready
    await waitFor(async () => {
        const text = await page.locator('header').textContent();
        return text && (text.includes('后端就绪') || text.includes('Backend ready'));
    }, 'backend ready badge');

    // 2. home page env cards render with terminal status (ready or missing)
    await waitFor(async () => {
        const body = await page.locator('main').textContent();
        const hasCards = body.includes('Blender') && body.includes('AnimeStudio');
        const hasTerminalBadge = body.includes('就绪') || body.includes('缺失') || body.includes('Ready') || body.includes('Missing');
        return hasCards && hasTerminalBadge;
    }, 'home env cards with terminal probe status');

    // 3. navigate to deps page: probe rows render
    await page.getByRole('tab', { name: /依赖|Dependencies/ }).click();
    await waitFor(async () => {
        const body = await page.locator('main').textContent();
        return body.includes('Blender') && (body.includes('重新探测') || body.includes('Probe again'));
    }, 'deps page probe rows');

    // 4. install->cancel flow on the first missing installable component.
    //    The job must start (progress/cancel visible), cancellation must be
    //    acknowledged by the button disappearing or job ending.
    // Note: on a machine where every dependency is already installed there is
    // no install entry by design; verify the install-all button is correctly
    // disabled instead (that is the correctness evidence available here).
    // The live install->cancel chain is covered by the backend contract
    // tests (job lifecycle) and re-verified in W6 against a clean data root.
    const installButton = page.getByRole('button', { name: '安装', exact: true }).or(page.getByRole('button', { name: 'Install', exact: true })).first();
    const hasInstallable = await installButton.count();
    if (!hasInstallable) {
        const installAll = page.locator('main button').filter({ hasText: /安装全部缺失|Install all missing/ });
        const disabled = await installAll.isDisabled().catch(() => false);
        if (!disabled) throw new Error('install-all should be disabled when nothing is missing');
        console.log('PASS install-all correctly disabled with zero missing deps');
    }
    if (hasInstallable) {
        await installButton.click();
        await waitFor(async () => {
            const cancelVisible = await page.getByRole('button', { name: '取消', exact: true }).or(page.getByRole('button', { name: 'Cancel', exact: true })).first().isVisible().catch(() => false);
            return cancelVisible;
        }, 'install job started (cancel button visible)');
        await page.getByRole('button', { name: '取消', exact: true }).or(page.getByRole('button', { name: 'Cancel', exact: true })).first().click();
        await waitFor(async () => {
            // After cancellation the row must leave the running state: either
            // an install button returns or the progress bar disappears.
            const progressCount = await page.locator('main [role="progressbar"]').count();
            return progressCount === 0;
        }, 'install job cancelled (progress cleared)');
    }

    // 5. logs page renders and shows the log stream container
    await page.getByRole('tab', { name: /日志|Logs/ }).click();
    await waitFor(async () => {
        const body = await page.locator('main').textContent();
        return body.includes('自动滚动') || body.includes('Auto-scroll');
    }, 'logs page renders');

    if (!process.exitCode) console.log('ALL W3 CHECKS PASSED');
} finally {
    await browser.close();
}
