#define APPLEPIE_PLUGIN_IMPL
#define NOMINMAX
#include <windows.h>

#include <atomic>
#include <filesystem>
#include <fstream>
#include <string>

#include "applepie_mgr.h"
#include "switcher_core.h"
#include "switcher_ui.h"

namespace fs = std::filesystem;

namespace {

HMODULE               g_module = nullptr;
std::atomic<bool>     g_enabled{ true };
std::atomic<bool>     g_stopping{ false };
std::atomic<int>      g_toggleVK{ VK_END };
SwitcherCore::Manager g_manager;
SwitcherUI::OverlayWindow g_ui;

int ParseVKName(std::string s) {
    s = SwitcherChars::ToLowerAscii(s);
    while (!s.empty() && (s.front() == ' ' || s.front() == '\t')) s.erase(s.begin());
    while (!s.empty() && (s.back() == ' ' || s.back() == '\t' || s.back() == '\r')) s.pop_back();
    if (s == "none" || s.empty()) return 0;
    if (s == "home") return VK_HOME;
    if (s == "end") return VK_END;
    if (s == "insert" || s == "ins") return VK_INSERT;
    if (s == "pageup" || s == "pgup") return VK_PRIOR;
    if (s == "pagedown" || s == "pgdn") return VK_NEXT;
    if (s.size() >= 2 && s[0] == 'f') {
        int n = std::atoi(s.c_str() + 1);
        if (n >= 1 && n <= 24) return VK_F1 + (n - 1);
    }
    if (s.size() == 1 && ((s[0] >= 'a' && s[0] <= 'z') || (s[0] >= '0' && s[0] <= '9'))) {
        return std::toupper(static_cast<unsigned char>(s[0]));
    }
    return VK_END;
}

fs::path GetPluginDir() {
    wchar_t buf[32768]{};
    DWORD n = GetModuleFileNameW(g_module, buf, 32768);
    if (n == 0) return fs::current_path();
    return fs::path(buf).parent_path();
}

void LoadConfig(const fs::path& pluginDir) {
    fs::path ini = pluginDir / L"eff_mod_switcher.ini";
    if (!fs::exists(ini)) {
        std::ofstream ofs(ini, std::ios::binary);
        if (ofs) {
            ofs << "; EFF Mod 角色切换器配置\r\n"
                << "; 同角色互斥：每个角色最多一个生效 Mod。生效 Mod 在 plugin\\mods\\ 且 mod.ini 存活，\r\n"
                << "; 备用 Mod 放在 plugin\\mod_library\\（停用通过重命名 mod.ini 为 mod.ini.off 实现，不受文件占用影响）\r\n"
                << "[gui]\r\n"
                << "; 游戏内呼出/收起面板热键（默认 END，支持 F1-F24 / HOME / END / PAGEUP / PAGEDOWN）\r\n"
                << "toggle_key=END\r\n"
                << "; 界面语言（auto / zh-CN / en-US；auto 依次跟随宿主 AP_SetLanguage 与系统 UI 语言）\r\n"
                << "language=auto\r\n";
        }
        g_toggleVK.store(VK_END);
        SwitcherI18n::SetConfiguredLanguage("auto");
        return;
    }
    std::ifstream ifs(ini, std::ios::binary);
    std::string line;
    std::string language = "auto";
    while (std::getline(ifs, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.rfind("toggle_key=", 0) == 0) {
            g_toggleVK.store(ParseVKName(line.substr(11)));
            { std::string kn = line.substr(11); while (!kn.empty() && (kn.back() == ' ' || kn.back() == '\t')) kn.pop_back(); for (auto& ch : kn) ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch))); SwitcherCore::g_toggleKeyName = std::wstring(kn.begin(), kn.end()); }
        } else if (line.rfind("language=", 0) == 0) {
            language = line.substr(9);
        }
    }
    SwitcherI18n::SetConfiguredLanguage(language.c_str());
}

bool IsCurrentProcessForeground() {
    HWND fg = GetForegroundWindow();
    if (!fg) return false;
    DWORD pid = 0;
    GetWindowThreadProcessId(fg, &pid);
    return pid == GetCurrentProcessId();
}

DWORD WINAPI UiThreadProc(LPVOID) {
    Sleep(800);
    fs::path dir = GetPluginDir();
    LoadConfig(dir);
    g_manager.Init(dir);
    bool hookOk = EffHotkeyBridge::Install(dir);
    g_manager.Log("Plugin started (toggleVK=" + std::to_string(g_toggleVK.load()) +
                  ", effKeyHook=" + std::string(hookOk ? "1" : "0") +
                  ", effControlHook=" + std::string(EffControlHook::IsInstalled() ? "1" : "0") +
                  ", scanHits=" + std::to_string(EffControlHook::ScanHitCount()) +
                  ", blockHotkeys=" + std::string(g_manager.blockModHotkeys ? "1" : "0") + ")");

    if (!g_ui.Create(&g_manager, false)) {
        g_manager.Log("OverlayWindow::Create failed");
        return 1;
    }

    bool prevDown = false;
    ULONGLONG lastHookRetry = GetTickCount64();
    MSG msg{};
    while (!g_stopping.load()) {
        while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) {
            if (msg.message == WM_QUIT) {
                g_stopping.store(true);
                break;
            }
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        if (g_stopping.load()) break;

        // If eff.dll loaded slightly after us, retry both hooks quietly every 1s.
        // The SubmitValues filter is mandatory for safe targeted clicks.
        if (!EffHotkeyBridge::IsInstalled() || !EffControlHook::IsInstalled()) {
            ULONGLONG now = GetTickCount64();
            if (now - lastHookRetry >= 1000) {
                lastHookRetry = now;
                bool keyBefore = EffHotkeyBridge::IsInstalled();
                bool ctrlBefore = EffControlHook::IsInstalled();
                EffHotkeyBridge::Install(dir);
                if (!keyBefore && EffHotkeyBridge::IsInstalled()) {
                    g_manager.Log("EffHotkeyBridge attached to eff.dll (delayed)");
                }
                if (!ctrlBefore && EffControlHook::IsInstalled()) {
                    g_manager.Log("EffControlHook attached to eff.dll SubmitValues (delayed)");
                }
            }
        }

        // Drive queued virtual switch pulses and sync EFF state.ini back into UI.
        EffHotkeyBridge::PollPulse();
        bool needRedraw = false;
        if (g_manager.PollReloadScheduler()) needRedraw = true;
        if (g_manager.PollSwitchStateSync()) needRedraw = true;
        if (needRedraw && g_ui.visible) {
            g_ui.Render();
        }

        int vk = g_toggleVK.load();
        if (g_enabled.load() && vk > 0 && IsCurrentProcessForeground()) {
            bool down = (GetAsyncKeyState(vk) & 0x8000) != 0;
            if (down && !prevDown) {
                g_ui.Toggle();
            }
            prevDown = down;
        } else {
            prevDown = false;
        }
        Sleep(16);
    }

    g_ui.Destroy();
    EffHotkeyBridge::Uninstall();
    return 0;
}

AP_PluginInfo g_info = {
    APPLEPIE_PLUGIN_API_VERSION,
    "eff_mod_switcher",
    "EFF Mod Switcher",
    "In-game character mod switcher and temporary toggle overlay for EFF",
    "eff_mod_switcher.ini",
    true
};

} // namespace

APPLEPIE_PLUGIN_EXPORT AP_PluginInfo* AP_GetPluginInfo() {
    return &g_info;
}

APPLEPIE_PLUGIN_EXPORT bool AP_PluginEnable() {
    g_enabled.store(true);
    return true;
}

APPLEPIE_PLUGIN_EXPORT bool AP_PluginDisable() {
    g_enabled.store(false);
    if (g_ui.hwnd && g_ui.visible) {
        PostMessageW(g_ui.hwnd, WM_KEYDOWN, VK_ESCAPE, 0);
    }
    return true;
}

APPLEPIE_PLUGIN_EXPORT bool AP_ReloadConfig() {
    LoadConfig(GetPluginDir());
    g_manager.Refresh();
    return true;
}

APPLEPIE_PLUGIN_EXPORT int AP_GetHotkeys(AP_HotkeyInfo* outArray, int maxCount) {
    if (outArray && maxCount > 0) {
        outArray[0] = { "Toggle EFF Mod Switcher", "toggle_key", g_toggleVK.load() };
        return 1;
    }
    return 0;
}

APPLEPIE_PLUGIN_EXPORT void AP_SetLanguage(const char* langCode) {
    SwitcherI18n::SetHostLanguage(langCode);
}

BOOL APIENTRY DllMain(HMODULE hMod, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_module = hMod;
        DisableThreadLibraryCalls(hMod);
        HANDLE th = CreateThread(nullptr, 0, UiThreadProc, nullptr, 0, nullptr);
        if (th) CloseHandle(th);
    } else if (reason == DLL_PROCESS_DETACH) {
        g_stopping.store(true);
    }
    return TRUE;
}
