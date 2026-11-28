#define NOMINMAX
#include <windows.h>
#include <cstdio>
#include <filesystem>
#include <string>

#include "switcher_core.h"
#include "switcher_ui.h"

namespace fs = std::filesystem;

int wmain(int argc, wchar_t** argv) {
    fs::path pluginDir = (argc >= 2) ? fs::path(argv[1]) : fs::current_path();
    bool autoTest = false;
    std::string language;
    fs::path shotPath, shotLightbox;
    for (int i = 2; i < argc; ++i) {
        const std::wstring arg = argv[i];
        if (arg == L"--self-test") {
            autoTest = true;
        } else if (arg == L"--lang" && i + 1 < argc) {
            language = SwitcherCore::WideToUtf8(argv[++i]);
        } else if (arg == L"--screenshot" && i + 1 < argc) {
            shotPath = argv[++i];
        } else if (arg == L"--shot-lightbox" && i + 1 < argc) {
            shotLightbox = argv[++i];
        }
    }
    if (!language.empty()) SwitcherI18n::SetConfiguredLanguage(language.c_str());

    SwitcherCore::Manager mgr;
    mgr.Init(pluginDir);

    if (autoTest) {
        std::printf("OVERLAY_TITLE=%s\n", SwitcherCore::WideToUtf8(SwitcherI18n::tr("overlay.title")).c_str());
        std::printf("GROUPS=%zu\n", mgr.groups.size());
        for (const auto& g : mgr.groups) {
            std::printf("  char=%s mods=%zu active=%d\n", g.charKey.c_str(), g.mods.size(), g.activeCount);
        }
        // Exercise OverlayWindow Render + OpenLightboxForMod (verifies zero mutex deadlock on zoom!)
        SwitcherUI::OverlayWindow ui;
        if (!ui.Create(&mgr, false)) {
            std::fprintf(stderr, "SELF_TEST: Create failed\n");
            return 3;
        }
        for (const auto& g : mgr.groups) {
            for (const auto& m : g.mods) {
                if (!m.previewPath.empty()) {
                    ui.selectedCharKey = g.charKey;
                    ui.Render();
                    ui.OpenLightboxForMod(g.charKey, m.folderName);
                    if (ui.lightboxPath.empty()) {
                        std::fprintf(stderr, "SELF_TEST: Lightbox did not open\n");
                        ui.Destroy();
                        return 4;
                    }
                    std::printf("LIGHTBOX_OK path=%s\n", SwitcherCore::WideToUtf8(ui.lightboxPath.filename().wstring()).c_str());
                    ui.Destroy();
                    return 0;
                }
            }
        }
        ui.Destroy();
        return mgr.groups.empty() ? 2 : 0;
    }

    if (!shotPath.empty()) {
        SwitcherUI::OverlayWindow ui;
        if (!ui.Create(&mgr, false)) {
            std::fprintf(stderr, "SHOT: Create failed\n");
            return 3;
        }
        // Prefer a character with an active mod that has a preview (richest card + switch drawer).
        std::string chosenChar;
        std::wstring chosenFolder;
        for (const auto& g : mgr.groups) {
            if (g.activeCount <= 0) continue;
            for (const auto& m : g.mods) {
                if (!m.previewPath.empty()) { chosenChar = g.charKey; chosenFolder = m.folderName; break; }
            }
            if (!chosenChar.empty()) break;
        }
        if (chosenChar.empty()) {
            for (const auto& g : mgr.groups) {
                for (const auto& m : g.mods) {
                    if (!m.previewPath.empty()) { chosenChar = g.charKey; chosenFolder = m.folderName; break; }
                }
                if (!chosenChar.empty()) break;
            }
        }
        if (!chosenChar.empty()) ui.selectedCharKey = chosenChar;
        SwitcherUI::g_devScreenshotPath = shotPath.wstring();
        ui.Render();
        bool ok = fs::exists(shotPath);
        std::printf("SHOT_MAIN=%d\n", ok ? 1 : 0);
        bool ok2 = true;
        if (!shotLightbox.empty() && !chosenFolder.empty()) {
            ui.OpenLightboxForMod(chosenChar, chosenFolder);
            SwitcherUI::g_devScreenshotPath = shotLightbox.wstring();
            ui.Render();
            ok2 = fs::exists(shotLightbox);
            std::printf("SHOT_LIGHTBOX=%d\n", ok2 ? 1 : 0);
        }
        ui.Destroy();
        return (ok && ok2) ? 0 : 5;
    }

    SwitcherUI::OverlayWindow ui;
    if (!ui.Create(&mgr, true)) {
        std::fprintf(stderr, "Failed to create overlay window\n");
        return 1;
    }

    MSG msg{};
    while (ui.visible && GetMessageW(&msg, nullptr, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    ui.Destroy();
    return 0;
}
