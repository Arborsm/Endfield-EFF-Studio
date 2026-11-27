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
    bool autoTest = (argc >= 3 && std::wstring(argv[2]) == L"--self-test");

    SwitcherCore::Manager mgr;
    mgr.Init(pluginDir);

    if (autoTest) {
        std::printf("GROUPS=%zu\n", mgr.groups.size());
        for (const auto& g : mgr.groups) {
            std::printf("  char=%s mods=%zu active=%d\n", g.charKey.c_str(), g.mods.size(), g.activeCount);
        }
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
