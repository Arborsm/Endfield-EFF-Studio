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
    for (int i = 2; i < argc; ++i) {
        const std::wstring arg = argv[i];
        if (arg == L"--self-test") {
            autoTest = true;
        } else if (arg == L"--lang" && i + 1 < argc) {
            language = SwitcherCore::WideToUtf8(argv[++i]);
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
