// README screenshot capture over WebView2 CDP + native switcher preview CLI.
// Requires: vite dev server on :3100 and studio-desktop.exe started with
// WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222
// Writes 01-home.png .. 13-switcher-lightbox.png into docs/screenshots/.
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const outDir = resolve(repo, 'docs', 'screenshots');
mkdirSync(outDir, { recursive: true });

const endpoint = process.env.CDP_ENDPOINT || 'http://127.0.0.1:9222';
const browser = await chromium.connectOverCDP(endpoint);
const contexts = browser.contexts();
const page =
  contexts.flatMap((c) => c.pages()).find((p) => p.url().includes('localhost:3100')) ||
  contexts[0]?.pages()[0];

if (!page) {
  console.error('FAIL no WebView2 page found on CDP endpoint', endpoint);
  process.exit(1);
}

await page.setViewportSize({ width: 1360, height: 860 });

const NAV = {
  home: /Overview & Runtime|概览与运行时|Home|主页/,
  workspace: /^Convert$|^转换工作台$/,
  queue: /^Queue$|^批量队列$/,
  library: /^EFF Library$|^EFF 模组库$/,
  bemConvert: /^BEM Convert$|^BEM 转换$/,
  viewer: /^3D Viewer$|^3D 查看器$/,
  gamebanana: /^GameBanana$/,
  deps: /^Dependencies$|^依赖与设置$/,
  logs: /^Jobs & Logs$|^任务与日志$/,
};

async function shot(name) {
  await page.screenshot({ path: resolve(outDir, name) });
  console.log('SHOT', name);
}

async function waitCondition(predicate, label, timeout = 25000, interval = 350) {
  const deadline = Date.now() + timeout;
  for (;;) {
    const ok = await predicate().catch(() => false);
    if (ok) {
      return true;
    }
    if (Date.now() > deadline) {
      console.log(`WARN timeout waiting for ${label}, continuing`);
      return false;
    }
    await page.waitForTimeout(interval);
  }
}

async function waitVisibleImages(selector, minCount = 1, timeout = 25000) {
  return waitCondition(
    async () => {
      return page.evaluate(
        ({ sel, min }) => {
          const imgs = Array.from(document.querySelectorAll(sel)).filter((el) => {
            const rect = el.getBoundingClientRect();
            return rect.width > 8 && rect.height > 8 && rect.bottom > 0 && rect.top < 860;
          });
          if (imgs.length < min) {
            return false;
          }
          return imgs.every((img) => img.complete && img.naturalWidth > 0);
        },
        { sel: selector, min: minCount },
      );
    },
    `images(${selector})`,
    timeout,
  );
}

async function dismissOverlays() {
  const dlPanel = page.locator('[data-testid="download-center"]');
  if (await dlPanel.isVisible().catch(() => false)) {
    await page.mouse.click(240, 420).catch(() => {});
    await waitCondition(
      async () => !(await dlPanel.isVisible().catch(() => false)),
      'download center closed',
      5000,
      150,
    );
  }
  await page.keyboard.press('Escape').catch(() => {});
}

async function ensureSidebarExpanded() {
  const navEl = page.locator('nav').first();
  const box = await navEl.boundingBox().catch(() => null);
  if (box && box.width < 120) {
    const toggleBtn = page
      .locator('[data-testid="studio-titlebar"] button')
      .first();
    await toggleBtn.click().catch(() => {});
    await page.waitForTimeout(250);
  }
}

async function nav(key) {
  await dismissOverlays();
  await page.waitForTimeout(150);
  await ensureSidebarExpanded();
  const btn = page.locator('nav').getByRole('button', { name: NAV[key] }).first();
  await btn.scrollIntoViewIfNeeded().catch(() => {});
  await btn.click({ timeout: 8000 });
  await page.waitForTimeout(350);
}

let detectedPluginDir = process.env.SWITCHER_PLUGIN_DIR || '';

try {
  // Normalize initial UI preferences to English + light theme + expanded v1.1.0 sidebar.
  await page.evaluate(() => {
    window.localStorage.setItem('studio.sidebarCollapsed', '0');
    window.localStorage.setItem('studio.activeEcosystem', 'eff');
    window.localStorage.setItem('studio.theme', 'light');
    window.localStorage.setItem('studio.language', 'en');
    window.localStorage.setItem('gb.nsfwMode', 'hide');
    window.localStorage.setItem('studio.deps.tab', 'bem');
    window.localStorage.setItem('viewer.preferences.showPerf', 'false');
    window.localStorage.setItem('viewer.preferences.showProps', 'true');
    window.localStorage.setItem('viewer.preferences.useCameraTracks', 'true');
    window.localStorage.setItem('viewer.preferences.motionOpen', 'true');
    window.localStorage.setItem('viewer.preferences.muted', 'true');
    window.localStorage.setItem('viewer.preferences.backdropId', '"studio-light"');
    if (window.location.pathname !== '/') {
      window.history.replaceState(null, '', '/');
    }
  });

  await page.reload();
  await page.waitForLoadState('domcontentloaded');

  // Wait for backend ready badge in TitleBar.
  await waitCondition(
    async () => {
      const text = await page
        .locator('[data-testid="studio-titlebar"]')
        .textContent()
        .catch(() => '');
      return /Backend ready|后端就绪/i.test(text || '');
    },
    'backend ready',
    25000,
  );

  // If backend gui-settings re-hydrated Chinese ('中'), toggle to English ('EN')
  // and wait for settings.save RPC to flush before reloading backend locale state.
  await page.waitForTimeout(800);
  const clickZhToggleIfPresent = async () => {
    return page.evaluate(() => {
      const zhBtn = Array.from(
        document.querySelectorAll('[data-testid="studio-titlebar"] button'),
      ).find((b) => b.textContent?.trim() === '中');
      if (zhBtn instanceof HTMLElement) {
        zhBtn.click();
        return true;
      }
      return false;
    });
  };
  if (await clickZhToggleIfPresent()) {
    await waitCondition(
      async () => {
        const text = await page
          .locator('[data-testid="studio-titlebar"]')
          .textContent()
          .catch(() => '');
        return /Backend ready/i.test(text || '') && !text?.includes('中');
      },
      'english UI applied',
      10000,
    );
    await page.waitForTimeout(900);
    await page.reload();
    await page.waitForLoadState('domcontentloaded');
    await waitCondition(
      async () => {
        const text = await page
          .locator('[data-testid="studio-titlebar"]')
          .textContent()
          .catch(() => '');
        return /Backend ready|后端就绪/i.test(text || '');
      },
      'backend ready after english reload',
      25000,
    );
    await page.waitForTimeout(500);
    await clickZhToggleIfPresent();
    await waitCondition(
      async () => {
        const text = await page
          .locator('[data-testid="studio-titlebar"]')
          .textContent()
          .catch(() => '');
        return /Backend ready/i.test(text || '') && !text?.includes('中');
      },
      'english titlebar verified',
      10000,
    );
  }
  await ensureSidebarExpanded();

  // 01-home.png: Unified 3-Ecosystem Overview Home (/).
  await nav('home');
  await waitCondition(
    async () => {
      const mainText = (await page.locator('main').textContent().catch(() => '')) || '';
      const spinners = await page.locator('main [role="progressbar"]').count();
      const hasCounts = !mainText.includes('—') && !/Checking|检查中/i.test(mainText);
      const hasUpdates = /Endfield Studio/.test(mainText) && /1\.1\.0/.test(mainText);
      return spinners === 0 && hasCounts && hasUpdates;
    },
    'home dashboard metrics & updates',
    60000,
    500,
  );
  if (!detectedPluginDir) {
    detectedPluginDir = await page.evaluate(() => {
      const text = document.querySelector('main')?.textContent || '';
      const match = text.match(/([A-Za-z]:\\[^\n\r]+?Arknights Endfield)/i);
      return match ? `${match[1]}\\plugin` : '';
    });
  }
  await page.waitForTimeout(500);
  await shot('01-home.png');

  // 02-workspace.png: EFF Convert Workspace (/workspace) with real EFMI mod inspected.
  await nav('workspace');
  await waitCondition(
    async () => {
      const count = await page.locator('main [title*="efmi-mods"], main [title*="Mods"]').count();
      return count > 0;
    },
    'workspace efmi mod list',
    15000,
  );

  const selectAndInspectWorkspaceMod = async (pattern) => {
    const item = page.locator('main').getByText(pattern).first();
    if (!(await item.isVisible().catch(() => false))) {
      return false;
    }
    await item.click();
    await waitCondition(
      async () => {
        const text = (await page.locator('main').textContent().catch(() => '')) || '';
        const spinners = await page.locator('main [role="progressbar"]').count();
        return spinners === 0 && /Components|组件/i.test(text);
      },
      `inspect(${pattern})`,
      15000,
    );
    return true;
  };

  if (!(await selectAndInspectWorkspaceMod(/zhuangfangyi-summer/i))) {
    await selectAndInspectWorkspaceMod(/Liino Moonlit/i);
  }
  await page.waitForTimeout(400);
  await shot('02-workspace.png');

  // Stage 3 real EFMI mods into the Batch Queue so 03-batch-queue.png shows per-mod auto-detection.
  let stagedQueueItems = false;
  const enqueueBtn = () =>
    page
      .locator('main')
      .getByRole('button', { name: /Enqueue|Add to queue|加入队列/i })
      .first();
  for (const modRe of [/zhuangfangyi-summer/i, /Liino Moonlit/i, /Xaihi Snowflower/i]) {
    if (await selectAndInspectWorkspaceMod(modRe)) {
      const btn = enqueueBtn();
      if (await btn.isEnabled().catch(() => false)) {
        await btn.click();
        stagedQueueItems = true;
        await page.waitForTimeout(250);
      }
    }
  }

  // 03-batch-queue.png: Batch Queue (/queue).
  await nav('queue');
  await waitCondition(
    async () => (await page.locator('main tbody tr').count()) > 0,
    'queue rows visible',
    10000,
  );
  await page.waitForTimeout(500);
  await shot('03-batch-queue.png');
  if (stagedQueueItems) {
    const clearBtn = page
      .locator('main')
      .getByRole('button', { name: /^Clear$|^清空$/i })
      .first();
    if (await clearBtn.isEnabled().catch(() => false)) {
      await clearBtn.click();
      await page.waitForTimeout(300);
    }
  }

  // 04-mod-library.png: Unified Mod Library (/library).
  await nav('library');
  await waitCondition(
    async () => (await page.locator('main .lib-grid-row').count()) > 0,
    'library grid cards',
    25000,
  );
  await waitVisibleImages('main .lib-grid-row img', 6, 20000);
  await page.waitForTimeout(500);
  await shot('04-mod-library.png');

  // 05-dependencies.png: Dependencies & Cache/Storage Management (/deps).
  await nav('deps');
  const bemTab = page.locator('main [role="tab"]').filter({ hasText: /^BEM$/ }).first();
  if (await bemTab.isVisible().catch(() => false)) {
    await bemTab.click();
  }
  await waitCondition(
    async () => {
      const text = (await page.locator('main').textContent().catch(() => '')) || '';
      const spinners = await page.locator('main [role="progressbar"]').count();
      return (
        spinners === 0 &&
        /Cache & Storage|Storage|缓存与存储管理/i.test(text) &&
        /Total|总计/i.test(text)
      );
    },
    'deps & storage summary ready',
    25000,
  );
  await page.waitForTimeout(400);
  await shot('05-dependencies.png');

  // Populate real session logs via fast pure-Python BEM conversion (non-deploy) if empty.
  await nav('logs');
  const initialLogText = (await page.locator('main').textContent().catch(() => '')) || '';
  if (/No log|empty|暂无日志/i.test(initialLogText)) {
    await nav('bemConvert');
    await waitCondition(
      async () => {
        const text = (await page.locator('main').textContent().catch(() => '')) || '';
        return /xiaoyang-campus|zhuangfangyi-summer/i.test(text);
      },
      'bem convert efmi list',
      12000,
    );
    const bemModRow = page
      .locator('main')
      .getByText(/xiaoyang-campus-jk|zhuangfangyi-summer-1\.1/i)
      .first();
    await bemModRow.click();
    await page.waitForTimeout(300);
    const deployCheckbox = page.locator('main input[type="checkbox"]').first();
    if (await deployCheckbox.isChecked().catch(() => false)) {
      await deployCheckbox.uncheck().catch(() => {});
    }
    const startBemBtn = page
      .locator('main')
      .getByRole('button', { name: /Convert to \.bem|转换为 \.bem/i })
      .first();
    if (await startBemBtn.isEnabled().catch(() => false)) {
      await startBemBtn.click();
      await waitCondition(
        async () => {
          const text = (await page.locator('main pre').textContent().catch(() => '')) || '';
          return /BEM_OUTPUT|DONE/i.test(text);
        },
        'bem fast convert job finished',
        25000,
      );
    }
    await nav('logs');
  }

  // 06-logs.png: Diagnostics & Logs (/logs) — scroll to top of stream to show job header lines.
  await page.evaluate(() => {
    const stream = Array.from(document.querySelectorAll('main div')).find((el) => {
      const st = window.getComputedStyle(el);
      return st.whiteSpace === 'pre-wrap' && el.scrollHeight > el.clientHeight;
    });
    if (stream) {
      stream.scrollTop = 0;
    }
  });
  await page.waitForTimeout(500);
  await shot('06-logs.png');

  // Switch active ecosystem back to EFF before GameBanana so detail split-button defaults to EFF.
  await nav('workspace');

  // Clear any interrupted download history from prior interrupted runs.
  const dlToggleInit = page
    .locator(
      '[data-testid="studio-titlebar"] button[aria-label*="Download"], [data-testid="studio-titlebar"] button[aria-label*="下载"]',
    )
    .first();
  await dlToggleInit.click();
  await page.waitForTimeout(250);
  const clearHistBtn = page
    .locator('[data-testid="download-center"]')
    .getByRole('button', { name: /Clear history|清空记录/i })
    .first();
  if (await clearHistBtn.isVisible().catch(() => false)) {
    await clearHistBtn.click().catch(() => {});
    await page.waitForTimeout(200);
  }
  await dismissOverlays();

  // 07-gamebanana.png: GameBanana Feed (/gamebanana) filtered to clean SFW operator skins.
  // Click "Most liked" sort BEFORE selecting the "Gilberta" operator filter so only a single
  // Gilberta feed request runs and no stale Default-sort cards race the screenshot.
  await nav('gamebanana');
  await waitCondition(
    async () => (await page.locator('main aside .studio-rail-btn').count()) >= 10,
    'gamebanana operator filter rail',
    25000,
  );
  const mostLikedSortBtn = page.locator('main [aria-label="Sort"] button').nth(2);
  if (await mostLikedSortBtn.isVisible().catch(() => false)) {
    await mostLikedSortBtn.click();
    await page.waitForTimeout(400);
  }
  const gilbertaFilter = page
    .locator('main aside .studio-rail-btn')
    .filter({ hasText: /^Gilberta/i })
    .first();
  if (await gilbertaFilter.isVisible().catch(() => false)) {
    await gilbertaFilter.scrollIntoViewIfNeeded().catch(() => {});
    await gilbertaFilter.click();
  }
  await waitCondition(
    async () => {
      return page.evaluate(() => {
        const main = document.querySelector('main');
        if (!main) {
          return false;
        }
        const spinners = main.querySelectorAll('[role="progressbar"]').length;
        const hasPill = /Gilberta\s*×/.test(main.textContent || '');
        const cards = Array.from(main.querySelectorAll('.studio-mod-card'));
        const allGilberta =
          cards.length >= 9 &&
          cards.every((c) => /Gilberta/i.test(c.textContent || ''));
        return spinners === 0 && hasPill && allGilberta;
      });
    },
    'gamebanana gilberta most-liked sfw feed loaded',
    25000,
  );
  await page.evaluate(() => {
    for (const img of document.querySelectorAll('main .studio-cover-img')) {
      if (img instanceof HTMLImageElement) {
        img.loading = 'eager';
      }
    }
  });
  await waitCondition(
    async () => {
      return page.evaluate(async () => {
        const imgs = Array.from(document.querySelectorAll('main .studio-cover-img')).filter(
          (el) => {
            const rect = el.getBoundingClientRect();
            return rect.width > 8 && rect.height > 8 && rect.bottom > 0 && rect.top < 860;
          },
        );
        if (imgs.length < 9) {
          return false;
        }
        await Promise.all(
          imgs.map((img) =>
            img instanceof HTMLImageElement && img.decode ? img.decode().catch(() => {}) : null,
          ),
        );
        return imgs.every(
          (img) => img instanceof HTMLImageElement && img.complete && img.naturalWidth > 0,
        );
      });
    },
    'all 9 gamebanana sfw cover images decoded',
    45000,
    400,
  );
  await page.waitForTimeout(600);
  await shot('07-gamebanana.png');

  // Helper for client-side route transitions to specific GameBanana mod IDs.
  const navigateSpa = async (urlPath) => {
    await page.evaluate((target) => {
      window.history.pushState(null, '', target);
      window.dispatchEvent(new PopStateEvent('popstate'));
    }, urlPath);
    await page.waitForTimeout(300);
  };

  // 08-gb-detail.png: GameBanana Mod Detail (kay Graffiti Girl, id=745876 — gallery + description).
  await navigateSpa('/gamebanana/745876?model=Mod');
  const detailLoaded = await waitCondition(
    async () => {
      const text = (await page.locator('main').textContent().catch(() => '')) || '';
      const spinners = await page.locator('main [role="progressbar"]').count();
      return spinners === 0 && /Overview|介绍/i.test(text) && /Deploy to EFF|部署到 EFF/i.test(text);
    },
    'gb detail 745876 loaded',
    25000,
  );
  if (!detailLoaded) {
    await nav('gamebanana');
    await waitCondition(
      async () => (await page.locator('main .studio-mod-card').count()) >= 1,
      'fallback gb card',
      15000,
    );
    await page.locator('main .studio-mod-card button').last().click();
    await waitCondition(
      async () => {
        const text = (await page.locator('main').textContent().catch(() => '')) || '';
        return /Overview|Comments|介绍|评论/i.test(text);
      },
      'fallback gb detail loaded',
      20000,
    );
  }
  await waitVisibleImages('main img', 2, 20000);
  await page.waitForTimeout(500);
  await shot('08-gb-detail.png');

  // 09-gb-comments.png: GameBanana Comments thread with nested replies (captured BEFORE any download).
  const commentsTab = page
    .locator('main button')
    .filter({ hasText: /^Comments|^评论/i })
    .first();
  await commentsTab.click();
  await waitCondition(
    async () => {
      const comments = await page.locator('main .gb-rich-comment').count();
      const spinners = await page.locator('main [role="progressbar"]').count();
      return comments > 0 && spinners === 0;
    },
    'gb comments & nested replies loaded',
    20000,
  );
  await page.waitForTimeout(500);
  await shot('09-gb-comments.png');

  // 10-download-center.png: Trigger a tiny (<400 KB) real EFMI mod "Download only" transfer so it completes cleanly.
  let startedDemoDownload = false;
  for (const tinyModId of [747751, 651557]) {
    await navigateSpa(`/gamebanana/${tinyModId}?model=Mod`);
    const readyTiny = await waitCondition(
      async () => {
        const spinners = await page.locator('main [role="progressbar"]').count();
        const menuBtns = await page.locator('aside button[aria-haspopup="menu"]').count();
        return spinners === 0 && menuBtns > 0;
      },
      `tiny gb mod ${tinyModId} files ready`,
      15000,
    );
    if (!readyTiny) {
      continue;
    }
    try {
      const dlMenuTrigger = page.locator('aside button[aria-haspopup="menu"]').first();
      await dlMenuTrigger.click({ timeout: 4000 });
      const saveOnlyItem = page
        .getByRole('menuitem', { name: /Download only|Save only|仅下载保存/i })
        .first();
      if (await saveOnlyItem.isVisible().catch(() => false)) {
        await saveOnlyItem.click({ timeout: 4000 });
        startedDemoDownload = true;
        break;
      }
      await page.keyboard.press('Escape');
    } catch {
      await page.keyboard.press('Escape').catch(() => {});
    }
  }

  const dlCenterBtn = page
    .locator(
      '[data-testid="studio-titlebar"] button[aria-label*="Download"], [data-testid="studio-titlebar"] button[aria-label*="下载"]',
    )
    .first();
  await dlCenterBtn.click();
  await waitCondition(
    async () => page.locator('[data-testid="download-center"]').isVisible(),
    'download center panel open',
    8000,
  );
  if (startedDemoDownload) {
    await waitCondition(
      async () => {
        const text =
          (await page
            .locator('[data-testid="download-center"]')
            .textContent()
            .catch(() => '')) || '';
        return /Done|Saved|已完成|已保存|[1-9]\d*%/i.test(text) && !/0%\s*·\s*0\s*B/i.test(text);
      },
      'download center completed or non-zero transfer',
      25000,
      250,
    );
  }
  await page.waitForTimeout(500);
  await shot('10-download-center.png');

  // Cancel any leftover active transfer and clear finished history so TitleBar has zero badge on 11-viewer.png.
  const cancelDlBtns = page.locator(
    '[data-testid="download-center"] button[title="Cancel"], [data-testid="download-center"] button[title="取消"]',
  );
  const cancelCount = await cancelDlBtns.count();
  for (let i = 0; i < cancelCount; i++) {
    await cancelDlBtns.first().click().catch(() => {});
    await page.waitForTimeout(150);
  }
  const clearAfterShotBtn = page
    .locator('[data-testid="download-center"]')
    .getByRole('button', { name: /Clear history|清空记录/i })
    .first();
  if (await clearAfterShotBtn.isVisible().catch(() => false)) {
    await clearAfterShotBtn.click().catch(() => {});
    await page.waitForTimeout(200);
  }
  await dismissOverlays();
  await page.waitForTimeout(250);

  // 11-viewer.png: 3D Studio Viewer (/viewer) showing Ardelia (chr_0025_ardelia)
  // playing Overview WITH her pink sheep companion visible in frame.
  await nav('viewer');
  await waitCondition(
    async () => page.evaluate(() => Boolean(window.__studioViewer)),
    'viewer debug bridge',
    15000,
  );

  // Load official Ardelia package (includes companion sheep rig).
  const clickedPortrait = await page.evaluate(() => {
    const buttons = Array.from(document.querySelectorAll('.wf-portrait'));
    const ardeliaBtn = buttons.find((b) =>
      /Ardelia|艾尔黛拉/i.test(b.getAttribute('aria-label') || b.textContent || ''),
    );
    if (ardeliaBtn instanceof HTMLElement) {
      ardeliaBtn.click();
      return true;
    }
    return false;
  });

  if (!clickedPortrait) {
    await page.evaluate(async () => {
      const bridge = window.__studioViewer;
      if (bridge?.loadPackage) {
        await bridge.loadPackage({
          path: 'E:\\Arbor\\efmi-to-eff-analysis\\inputs\\eff-character-sources\\chr_0025_ardelia_postmodel.eff',
        });
      }
    });
  }

  await waitCondition(
    async () => {
      return page.evaluate(() => {
        const st = window.__studioViewer?.getState?.();
        if (!st || st.loading || st.partsCount < 5) {
          return false;
        }
        const hasCompanion = (st.partNames || []).some((n) => n.startsWith('companion'));
        return (
          hasCompanion &&
          !st.loadingClipFile &&
          Boolean(st.selectedClip) &&
          Boolean(st.playback?.active)
        );
      });
    },
    'ardelia + companion + overview clip ready',
    45000,
    500,
  );

  await page.evaluate(async () => {
    const bridge = window.__studioViewer;
    const st = bridge?.getState?.();
    if (bridge && st && st.selectedClip !== '@overview') {
      await bridge.selectClip('@overview');
    }
  });
  await waitCondition(
    async () => {
      return page.evaluate(() => {
        const st = window.__studioViewer?.getState?.();
        return Boolean(st && !st.loadingClipFile && st.playback?.active);
      });
    },
    'overview clip active',
    25000,
  );
  await page.evaluate(() => {
    const bridge = window.__studioViewer;
    const st = bridge?.getState?.();
    const dur = st?.playback?.duration ?? 0;
    const targetSec = dur > 11.2 ? 11.2 : dur > 1.0 ? Math.min(9.9, dur * 0.8) : 0.6;
    bridge?.seekClip?.(targetSec, false);
  });
  await page.waitForTimeout(1000);
  await shot('11-viewer.png');

  // 12-switcher-overlay.png & 13-switcher-lightbox.png via native preview tool.
  const switcherExe = resolve(
    repo,
    'plugins',
    'eff-mod-switcher',
    'bin',
    'eff_mod_switcher_preview.exe',
  );
  if (existsSync(switcherExe) && detectedPluginDir && existsSync(detectedPluginDir)) {
    const shotOverlay = resolve(outDir, '12-switcher-overlay.png');
    const shotLightbox = resolve(outDir, '13-switcher-lightbox.png');
    execFileSync(
      switcherExe,
      [
        detectedPluginDir,
        '--lang',
        'en-US',
        '--screenshot',
        shotOverlay,
        '--shot-lightbox',
        shotLightbox,
      ],
      { stdio: 'inherit' },
    );
    console.log('SHOT 12-switcher-overlay.png');
    console.log('SHOT 13-switcher-lightbox.png');
  } else {
    console.log(
      'WARN skipped switcher shots (missing exe or plugin dir):',
      switcherExe,
      detectedPluginDir,
    );
  }

  console.log('DONE');
} finally {
  await browser.close();
}
