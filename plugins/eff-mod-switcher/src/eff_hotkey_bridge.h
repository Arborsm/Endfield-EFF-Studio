#pragma once
#define NOMINMAX
#include <windows.h>

#include <atomic>
#include <cctype>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <string>

#include "eff_control_hook.h"

namespace fs = std::filesystem;

namespace EffHotkeyBridge {

struct KeyChord {
    int vk = 0;
    int mods = 0; // MOD_ALT=1, MOD_CONTROL=2, MOD_SHIFT=4
};

inline std::string TrimUpperAscii(std::string s) {
    while (!s.empty() && (s.front() == ' ' || s.front() == '\t' || s.front() == '\r' || s.front() == '\n')) s.erase(s.begin());
    while (!s.empty() && (s.back() == ' ' || s.back() == '\t' || s.back() == '\r' || s.back() == '\n')) s.pop_back();
    for (char& c : s) {
        if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
    }
    return s;
}

inline int ParseSingleKeyToken(const std::string& tok) {
    if (tok.empty() || tok == "NONE") return 0;
    if (tok.size() == 1) {
        char c = tok[0];
        if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) return static_cast<unsigned char>(c);
    }
    if (tok.size() >= 2 && tok[0] == 'F') {
        int n = std::atoi(tok.c_str() + 1);
        if (n >= 1 && n <= 24) return VK_F1 + (n - 1);
    }
    if (tok.rfind("NUMPAD", 0) == 0 && tok.size() == 7 && tok[6] >= '0' && tok[6] <= '9') {
        return VK_NUMPAD0 + (tok[6] - '0');
    }
    if (tok == "INSERT" || tok == "INS") return VK_INSERT;
    if (tok == "DELETE" || tok == "DEL") return VK_DELETE;
    if (tok == "HOME") return VK_HOME;
    if (tok == "END") return VK_END;
    if (tok == "PAGEUP" || tok == "PGUP") return VK_PRIOR;
    if (tok == "PAGEDOWN" || tok == "PGDN") return VK_NEXT;
    if (tok == "SPACE") return VK_SPACE;
    if (tok == "TAB") return VK_TAB;
    if (tok == "ENTER" || tok == "RETURN") return VK_RETURN;
    if (tok == "ESCAPE" || tok == "ESC") return VK_ESCAPE;
    if (tok == "UP") return VK_UP;
    if (tok == "DOWN") return VK_DOWN;
    if (tok == "LEFT") return VK_LEFT;
    if (tok == "RIGHT") return VK_RIGHT;
    if (tok == "OEM_MINUS" || tok == "-" || tok == "MINUS") return VK_OEM_MINUS;
    if (tok == "OEM_PLUS" || tok == "=" || tok == "PLUS") return VK_OEM_PLUS;
    if (tok == "OEM_4" || tok == "[") return VK_OEM_4;
    if (tok == "OEM_6" || tok == "]") return VK_OEM_6;
    if (tok == "OEM_1" || tok == ";") return VK_OEM_1;
    if (tok == "OEM_2" || tok == "/") return VK_OEM_2;
    if (tok == "OEM_3" || tok == "`") return VK_OEM_3;
    if (tok == "OEM_COMMA" || tok == ",") return VK_OEM_COMMA;
    if (tok == "OEM_PERIOD" || tok == ".") return VK_OEM_PERIOD;
    return 0;
}

inline KeyChord ParseKeyChord(const std::string& expr) {
    KeyChord out{};
    std::string up = TrimUpperAscii(expr);
    if (up.empty()) return out;
    size_t start = 0;
    while (start < up.size()) {
        size_t pos = up.find_first_of("+ ", start);
        std::string part = (pos == std::string::npos) ? up.substr(start) : up.substr(start, pos - start);
        if (!part.empty()) {
            if (part == "CTRL" || part == "CONTROL") out.mods |= MOD_CONTROL;
            else if (part == "SHIFT") out.mods |= MOD_SHIFT;
            else if (part == "ALT") out.mods |= MOD_ALT;
            else {
                int vk = ParseSingleKeyToken(part);
                if (vk != 0) out.vk = vk;
            }
        }
        if (pos == std::string::npos) break;
        start = pos + 1;
    }
    return out;
}

namespace Detail {

using FnGetAsyncKeyState = SHORT(WINAPI*)(int);

inline std::atomic<bool>     g_hookInstalled{ false };
inline std::atomic<bool>     g_blockModHotkeys{ true }; // Default ON per user request
inline FnGetAsyncKeyState    g_origGetAsyncKeyState = nullptr;
inline void**                g_iatSlot = nullptr;

// EFF global hotkeys read from eff.ini (always allowed to pass through)
inline std::atomic<int>      g_effReloadVk{ VK_F10 };
inline std::atomic<int>      g_effReloadMods{ 0 };
inline std::atomic<int>      g_effGuiVk{ VK_INSERT };
inline std::atomic<int>      g_effGuiMods{ 0 };

// Lock-free active virtual key pulse read by HookedGetAsyncKeyState on game thread
inline std::atomic<bool>     g_pulseActive{ false };
inline std::atomic<int>      g_pulseVk{ 0 };
inline std::atomic<int>      g_pulseMods{ 0 };

struct PulseRequest {
    KeyChord    chord;
    std::string packageInstanceId;
    std::string bindingId;
};

inline std::mutex            g_queueMtx;
inline std::deque<PulseRequest> g_pulseQueue;
inline ULONGLONG             g_pulseEndTick = 0;
inline ULONGLONG             g_cooldownEndTick = 0;

inline bool IsGlobalKeyOrActiveMod(int vKey) {
    int rVk = g_effReloadVk.load(std::memory_order_relaxed);
    int gVk = g_effGuiVk.load(std::memory_order_relaxed);
    if ((rVk && vKey == rVk) || (gVk && vKey == gVk)) return true;
    int rMods = g_effReloadMods.load(std::memory_order_relaxed);
    int gMods = g_effGuiMods.load(std::memory_order_relaxed);
    if (rMods || gMods) {
        if (vKey == VK_CONTROL || vKey == VK_LCONTROL || vKey == VK_RCONTROL) return ((rMods | gMods) & MOD_CONTROL) != 0;
        if (vKey == VK_SHIFT || vKey == VK_LSHIFT || vKey == VK_RSHIFT) return ((rMods | gMods) & MOD_SHIFT) != 0;
        if (vKey == VK_MENU || vKey == VK_LMENU || vKey == VK_RMENU) return ((rMods | gMods) & MOD_ALT) != 0;
    }
    return false;
}

inline SHORT WINAPI HookedGetAsyncKeyState(int vKey) {
    // We run on the EFF polling thread here — drain queued slider writes with
    // the exact calling context the runtime itself uses for value submission.
    EffControlHook::DrainSliderInjections();
    if (g_pulseActive.load(std::memory_order_acquire)) {
        int pvk = g_pulseVk.load(std::memory_order_relaxed);
        int pmods = g_pulseMods.load(std::memory_order_relaxed);
        if (vKey == pvk) return static_cast<SHORT>(0x8001);
        if ((pmods & MOD_CONTROL) && (vKey == VK_CONTROL || vKey == VK_LCONTROL)) return static_cast<SHORT>(0x8001);
        if ((pmods & MOD_SHIFT) && (vKey == VK_SHIFT || vKey == VK_LSHIFT)) return static_cast<SHORT>(0x8001);
        if ((pmods & MOD_ALT) && (vKey == VK_MENU || vKey == VK_LMENU)) return static_cast<SHORT>(0x8001);
        // Suppress physical keys during synthetic pulse so held physical modifiers never corrupt chord
        return 0;
    }
    if (g_blockModHotkeys.load(std::memory_order_relaxed)) {
        if (IsGlobalKeyOrActiveMod(vKey) && g_origGetAsyncKeyState) {
            return g_origGetAsyncKeyState(vKey);
        }
        return 0;
    }
    return g_origGetAsyncKeyState ? g_origGetAsyncKeyState(vKey) : 0;
}

inline bool PatchIatEntry(HMODULE hMod, const char* dllTarget, const char* funcTarget, void* replacement, void**& outSlot, void*& outOrig) {
    if (!hMod) return false;
    auto* base = reinterpret_cast<BYTE*>(hMod);
    auto* dos = reinterpret_cast<IMAGE_DOS_HEADER*>(base);
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return false;
    auto* nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return false;
    auto& dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!dir.VirtualAddress || !dir.Size) return false;

    auto* desc = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(base + dir.VirtualAddress);
    for (; desc->Name; ++desc) {
        const char* dllName = reinterpret_cast<const char*>(base + desc->Name);
        if (_stricmp(dllName, dllTarget) != 0) continue;
        auto* origThunk = reinterpret_cast<IMAGE_THUNK_DATA*>(base + (desc->OriginalFirstThunk ? desc->OriginalFirstThunk : desc->FirstThunk));
        auto* firstThunk = reinterpret_cast<IMAGE_THUNK_DATA*>(base + desc->FirstThunk);
        for (; origThunk->u1.AddressOfData; ++origThunk, ++firstThunk) {
            if (IMAGE_SNAP_BY_ORDINAL(origThunk->u1.Ordinal)) continue;
            auto* byName = reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(base + origThunk->u1.AddressOfData);
            if (std::strcmp(reinterpret_cast<const char*>(byName->Name), funcTarget) == 0) {
                DWORD oldProt = 0;
                void** slot = reinterpret_cast<void**>(&firstThunk->u1.Function);
                if (!VirtualProtect(slot, sizeof(void*), PAGE_READWRITE, &oldProt)) return false;
                outOrig = *slot;
                *slot = replacement;
                outSlot = slot;
                VirtualProtect(slot, sizeof(void*), oldProt, &oldProt);
                return true;
            }
        }
    }
    return false;
}

} // namespace Detail

inline void LoadEffGlobalKeys(const fs::path& pluginDir) {
    KeyChord reload{ VK_F10, 0 };
    KeyChord gui{ VK_INSERT, 0 };
    std::ifstream ifs(pluginDir / L"eff.ini", std::ios::binary);
    if (ifs) {
        std::string line;
        bool inHotkeys = false;
        while (std::getline(ifs, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            std::string trimmed = line;
            while (!trimmed.empty() && (trimmed.front() == ' ' || trimmed.front() == '\t')) trimmed.erase(trimmed.begin());
            if (trimmed.empty() || trimmed[0] == ';') continue;
            if (trimmed.front() == '[') {
                inHotkeys = (_stricmp(trimmed.c_str(), "[Hotkeys]") == 0);
                continue;
            }
            if (!inHotkeys) continue;
            size_t eq = trimmed.find('=');
            if (eq == std::string::npos) continue;
            std::string k = TrimUpperAscii(trimmed.substr(0, eq));
            std::string v = trimmed.substr(eq + 1);
            if (k == "RELOAD") {
                KeyChord c = ParseKeyChord(v);
                if (c.vk) reload = c;
            } else if (k == "GUI") {
                KeyChord c = ParseKeyChord(v);
                if (c.vk) gui = c;
            }
        }
    }
    Detail::g_effReloadVk.store(reload.vk, std::memory_order_relaxed);
    Detail::g_effReloadMods.store(reload.mods, std::memory_order_relaxed);
    Detail::g_effGuiVk.store(gui.vk, std::memory_order_relaxed);
    Detail::g_effGuiMods.store(gui.mods, std::memory_order_relaxed);
}

inline bool Install(const fs::path& pluginDir) {
    LoadEffGlobalKeys(pluginDir);
    HMODULE hEff = GetModuleHandleW(L"eff.dll");
    if (!hEff) return false;

    EffControlHook::Install();

    if (Detail::g_hookInstalled.load()) return true;
    void** slot = nullptr;
    void* orig = nullptr;
    bool ok = false;
    __try {
        ok = Detail::PatchIatEntry(hEff, "user32.dll", "GetAsyncKeyState",
                                   reinterpret_cast<void*>(&Detail::HookedGetAsyncKeyState), slot, orig);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        ok = false;
    }
    if (ok && slot && orig) {
        Detail::g_origGetAsyncKeyState = reinterpret_cast<Detail::FnGetAsyncKeyState>(orig);
        Detail::g_iatSlot = slot;
        Detail::g_hookInstalled.store(true);
        return true;
    }
    return false;
}

inline void Uninstall() {
    Detail::g_pulseActive.store(false, std::memory_order_release);
    if (Detail::g_hookInstalled.exchange(false)) {
        if (Detail::g_iatSlot && Detail::g_origGetAsyncKeyState) {
            DWORD oldProt = 0;
            __try {
                if (VirtualProtect(Detail::g_iatSlot, sizeof(void*), PAGE_READWRITE, &oldProt)) {
                    *Detail::g_iatSlot = reinterpret_cast<void*>(Detail::g_origGetAsyncKeyState);
                    VirtualProtect(Detail::g_iatSlot, sizeof(void*), oldProt, &oldProt);
                }
            } __except (EXCEPTION_EXECUTE_HANDLER) {}
        }
    }
    Detail::g_iatSlot = nullptr;
    Detail::g_origGetAsyncKeyState = nullptr;
    EffControlHook::DisarmTarget();
    EffControlHook::Uninstall();
}

inline bool IsInstalled() {
    return Detail::g_hookInstalled.load(std::memory_order_relaxed);
}

inline void SetBlockModHotkeys(bool block) {
    Detail::g_blockModHotkeys.store(block, std::memory_order_relaxed);
}

inline bool GetBlockModHotkeys() {
    return Detail::g_blockModHotkeys.load(std::memory_order_relaxed);
}

inline bool EnqueuePulse(const KeyChord& chord,
                         const std::string& packageInstanceId = {},
                         const std::string& bindingId = {}) {
    if (chord.vk == 0) return false;
    std::lock_guard<std::mutex> lk(Detail::g_queueMtx);
    Detail::g_pulseQueue.push_back({chord, packageInstanceId, bindingId});
    return true;
}

// Call periodically (~16ms) from UI thread. Returns true when a pulse finishes.
inline bool PollPulse() {
    ULONGLONG now = GetTickCount64();
    if (Detail::g_pulseActive.load(std::memory_order_relaxed)) {
        if (now >= Detail::g_pulseEndTick) {
            Detail::g_pulseActive.store(false, std::memory_order_release);
            Detail::g_cooldownEndTick = now + 65;
            EffControlHook::DisarmTarget();
            return true;
        }
        return false;
    }
    if (now < Detail::g_cooldownEndTick) return false;
    Detail::PulseRequest next{};
    {
        std::lock_guard<std::mutex> lk(Detail::g_queueMtx);
        if (Detail::g_pulseQueue.empty()) return false;
        next = Detail::g_pulseQueue.front();
        Detail::g_pulseQueue.pop_front();
    }
    if (!next.packageInstanceId.empty() && !next.bindingId.empty()) {
        EffControlHook::ArmTarget(next.packageInstanceId, next.bindingId, 260);
    } else {
        EffControlHook::DisarmTarget();
    }
    Detail::g_pulseVk.store(next.chord.vk, std::memory_order_relaxed);
    Detail::g_pulseMods.store(next.chord.mods, std::memory_order_relaxed);
    Detail::g_pulseEndTick = now + 95;
    Detail::g_pulseActive.store(true, std::memory_order_release);
    return false;
}

} // namespace EffHotkeyBridge
