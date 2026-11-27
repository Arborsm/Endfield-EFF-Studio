#pragma once
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include "character_table.h"

namespace fs = std::filesystem;

namespace SwitcherCore {

struct ModEntry {
    std::wstring folderName;      // top-level folder name inside mods/ or mod_library/
    std::wstring displayName;     // clean UI label
    std::string  charKey;         // e.g. "zhuangfangyi" or "other"
    std::wstring charDisplay;     // e.g. L"庄方宜" or L"其他 / 特效"
    bool         active = false;  // true = in plugin/mods, false = in plugin/mod_library
    int          switchCount = 0;
    double       sizeMb = 0.0;
};

struct CharacterGroup {
    std::string           charKey;
    std::wstring          charDisplay;
    std::vector<ModEntry> mods;
    int                   activeCount = 0;
};

inline std::wstring Utf8ToWide(const std::string& s) {
    if (s.empty()) return {};
    int len = MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), nullptr, 0);
    if (len <= 0) return {};
    std::wstring out(static_cast<size_t>(len), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), out.data(), len);
    return out;
}

inline std::string WideToUtf8(const std::wstring& w) {
    if (w.empty()) return {};
    int len = WideCharToMultiByte(CP_UTF8, 0, w.data(), static_cast<int>(w.size()), nullptr, 0, nullptr, nullptr);
    if (len <= 0) return {};
    std::string out(static_cast<size_t>(len), '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.data(), static_cast<int>(w.size()), out.data(), len, nullptr, nullptr);
    return out;
}

inline bool SafeInvokeReload(bool (*fn)()) {
    __try {
        return fn();
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

class Manager {
public:
    fs::path pluginDir;
    fs::path modsDir;
    fs::path libraryDir;
    fs::path stateFile;
    fs::path logFile;

    std::vector<CharacterGroup> groups;
    bool                        globalSuspended = false;
    std::vector<std::wstring>   suspendedFolders;
    std::wstring                lastStatus = L"就绪";
    mutable std::mutex          mtx;

    void Init(const fs::path& dir) {
        std::lock_guard<std::mutex> lk(mtx);
        pluginDir  = dir;
        modsDir    = pluginDir / L"mods";
        libraryDir = pluginDir / L"mod_library";
        stateFile  = pluginDir / L"eff_mod_switcher_state.ini";
        logFile    = pluginDir / L"eff_mod_switcher_log.txt";
        std::error_code ec;
        fs::create_directories(modsDir, ec);
        fs::create_directories(libraryDir, ec);
        LoadStateLocked();
        ScanLocked();
    }

    void Log(const std::string& msg) const {
        try {
            std::ofstream ofs(logFile, std::ios::app | std::ios::binary);
            if (!ofs) return;
            SYSTEMTIME st{};
            GetLocalTime(&st);
            char ts[32];
            std::snprintf(ts, sizeof(ts), "[%02u:%02u:%02u] ", st.wHour, st.wMinute, st.wSecond);
            ofs << ts << msg << "\r\n";
        } catch (...) {}
    }

    void Refresh() {
        std::lock_guard<std::mutex> lk(mtx);
        LoadStateLocked();
        ScanLocked();
        int totalMods = 0, activeMods = 0;
        for (const auto& g : groups) {
            totalMods += static_cast<int>(g.mods.size());
            activeMods += g.activeCount;
        }
        lastStatus = L"已刷新：" + std::to_wstring(groups.size()) + L" 位角色 · " +
                     std::to_wstring(totalMods) + L" 个 Mod（生效中 " + std::to_wstring(activeMods) + L"）";
    }

    bool TriggerEffReload(std::wstring& noteOut) {
        HMODULE hEff = GetModuleHandleW(L"eff.dll");
        if (!hEff) {
            noteOut = L"（未检测到 eff.dll，目录已切换）";
            Log("TriggerEffReload: eff.dll not loaded in process (standalone preview mode)");
            return false;
        }
        using FnReload = bool (*)();
        auto fn = reinterpret_cast<FnReload>(GetProcAddress(hEff, "AP_ReloadConfig"));
        if (!fn) {
            noteOut = L"（未找到 AP_ReloadConfig 导出，请手动按 F10）";
            Log("TriggerEffReload: AP_ReloadConfig export missing");
            return false;
        }
        bool ok = SafeInvokeReload(fn);
        noteOut = ok ? L"已触发 EFF 热重载" : L"触发 EFF 热重载失败，请按 F10";
        Log(std::string("TriggerEffReload: AP_ReloadConfig -> ") + (ok ? "true" : "false"));
        return ok;
    }

    // Activate one mod for its character (deactivating any other active mod of that same character).
    bool SelectMod(const std::string& charKey, const std::wstring& folderName) {
        std::lock_guard<std::mutex> lk(mtx);
        // If user explicitly activates a mod while globally suspended, exit global suspend cleanly.
        if (globalSuspended) {
            globalSuspended = false;
            suspendedFolders.clear();
            SaveStateLocked();
        }

        const CharacterGroup* grp = FindGroupLocked(charKey);
        if (!grp) return false;

        int movedOut = 0, movedIn = 0;
        std::wstring movedName = folderName;

        // 1. Move other active mods of the SAME character out to mod_library/
        for (const auto& m : grp->mods) {
            if (m.active && m.folderName != folderName) {
                if (MoveFolderLocked(modsDir / m.folderName, libraryDir / m.folderName)) {
                    ++movedOut;
                }
            }
        }
        // 2. Move selected mod into mods/ if it's currently in mod_library/
        for (const auto& m : grp->mods) {
            if (m.folderName == folderName) {
                movedName = m.displayName;
                if (!m.active) {
                    if (MoveFolderLocked(libraryDir / m.folderName, modsDir / m.folderName)) {
                        ++movedIn;
                    } else {
                        lastStatus = L"切换失败：目录可能被占用 (" + m.folderName + L")";
                        ScanLocked();
                        return false;
                    }
                }
                break;
            }
        }

        std::wstring charDisp = grp->charDisplay;
        ScanLocked();
        std::wstring reloadNote;
        TriggerEffReload(reloadNote);
        lastStatus = L"已切换 " + charDisp + L" → " + movedName + L" · " + reloadNote;
        Log("SelectMod: char=" + charKey + " folder=" + WideToUtf8(folderName) +
            " movedOut=" + std::to_string(movedOut) + " movedIn=" + std::to_string(movedIn));
        return true;
    }

    // Restore official skin for one character (temporarily move all its active mods to mod_library/).
    bool DisableCharacter(const std::string& charKey) {
        std::lock_guard<std::mutex> lk(mtx);
        const CharacterGroup* grp = FindGroupLocked(charKey);
        if (!grp) return false;

        int movedOut = 0;
        for (const auto& m : grp->mods) {
            if (m.active) {
                if (MoveFolderLocked(modsDir / m.folderName, libraryDir / m.folderName)) {
                    ++movedOut;
                }
            }
        }
        std::wstring charDisp = grp->charDisplay;
        ScanLocked();
        std::wstring reloadNote;
        if (movedOut > 0) {
            TriggerEffReload(reloadNote);
            lastStatus = L"已恢复 " + charDisp + L" 原皮（停用 " + std::to_wstring(movedOut) + L" 个）· " + reloadNote;
        } else {
            lastStatus = charDisp + L" 当前已是官方原皮";
        }
        Log("DisableCharacter: char=" + charKey + " movedOut=" + std::to_string(movedOut));
        return true;
    }

    // Toggle global temporary disable of ALL active mods.
    bool ToggleGlobalSuspend() {
        std::lock_guard<std::mutex> lk(mtx);
        if (!globalSuspended) {
            // Collect every currently active mod folder in mods/
            std::vector<std::wstring> activeNow;
            int lockedCount = 0;
            std::error_code ec;
            for (const auto& ent : fs::directory_iterator(modsDir, ec)) {
                if (!ent.is_directory(ec)) continue;
                std::wstring fn = ent.path().filename().wstring();
                if (FindModIni(ent.path()).empty()) continue;
                if (MoveFolderLocked(modsDir / fn, libraryDir / fn)) {
                    activeNow.push_back(fn);
                } else {
                    ++lockedCount;
                }
            }
            if (activeNow.empty()) {
                lastStatus = lockedCount > 0
                    ? L"目录被 EFF 占用无法移出（共 " + std::to_wstring(lockedCount) + L" 个），请稍后重试"
                    : L"当前没有正在生效的 Mod";
                return false;
            }
            globalSuspended = true;
            suspendedFolders = std::move(activeNow);
            SaveStateLocked();
            ScanLocked();
            std::wstring reloadNote;
            TriggerEffReload(reloadNote);
            lastStatus = L"已全局临时关闭 " + std::to_wstring(suspendedFolders.size()) + L" 个 Mod" +
                         (lockedCount > 0 ? (L"（" + std::to_wstring(lockedCount) + L" 个被占用跳过）") : L"") +
                         L" · " + reloadNote;
            Log("GlobalSuspend ON count=" + std::to_string(suspendedFolders.size()) + " locked=" + std::to_string(lockedCount));
            return true;
        } else {
            int restored = 0;
            for (const auto& fn : suspendedFolders) {
                if (fs::exists(libraryDir / fn)) {
                    if (MoveFolderLocked(libraryDir / fn, modsDir / fn)) {
                        ++restored;
                    }
                }
            }
            globalSuspended = false;
            suspendedFolders.clear();
            SaveStateLocked();
            ScanLocked();
            std::wstring reloadNote;
            TriggerEffReload(reloadNote);
            lastStatus = L"已恢复 " + std::to_wstring(restored) + L" 个 Mod · " + reloadNote;
            Log("GlobalSuspend OFF restored=" + std::to_string(restored));
            return true;
        }
    }

private:
    const CharacterGroup* FindGroupLocked(const std::string& key) const {
        for (const auto& g : groups) {
            if (g.charKey == key) return &g;
        }
        return nullptr;
    }

    static fs::path FindModIni(const fs::path& folder) {
        std::error_code ec;
        if (fs::is_regular_file(folder / L"mod.ini", ec)) return folder / L"mod.ini";
        // Support 1-level nested native EFF packages such as mods/chen/chen/mod.ini
        for (const auto& sub : fs::directory_iterator(folder, ec)) {
            if (sub.is_directory(ec) && fs::is_regular_file(sub.path() / L"mod.ini", ec)) {
                return sub.path() / L"mod.ini";
            }
        }
        return {};
    }

    static double ComputeFolderMb(const fs::path& folder) {
        uint64_t total = 0;
        std::error_code ec;
        for (const auto& ent : fs::recursive_directory_iterator(folder, fs::directory_options::skip_permission_denied, ec)) {
            if (ent.is_regular_file(ec)) {
                total += ent.file_size(ec);
            }
        }
        return static_cast<double>(total) / (1024.0 * 1024.0);
    }

    static void ParseModIni(const fs::path& iniPath, const std::wstring& folderName, ModEntry& out) {
        out.charKey = "other";
        out.charDisplay = L"其他 / 未分组";
        out.displayName = folderName;
        out.switchCount = 0;

        std::ifstream ifs(iniPath, std::ios::binary);
        if (!ifs) return;

        std::map<std::string, int> targetVotes;
        std::map<std::string, std::wstring> voteDisplay;
        std::map<std::string, int> sourceVotes;
        std::map<std::string, std::wstring> srcDisplay;

        std::string line;
        while (std::getline(ifs, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            if (line.rfind("[KeySwitch", 0) == 0) {
                ++out.switchCount;
                continue;
            }
            if (line.rfind("target.path=", 0) == 0 || line.rfind("target.asset=", 0) == 0) {
                std::string low = SwitcherChars::ToLowerAscii(line);
                std::string k;
                std::wstring disp;
                if (SwitcherChars::MatchTokenInPath(low, k, disp)) {
                    targetVotes[k]++;
                    voteDisplay[k] = disp;
                }
            } else if (line.rfind("source.path=", 0) == 0 || line.rfind("source.asset=", 0) == 0) {
                std::string low = SwitcherChars::ToLowerAscii(line);
                std::string k;
                std::wstring disp;
                if (SwitcherChars::MatchTokenInPath(low, k, disp)) {
                    sourceVotes[k]++;
                    srcDisplay[k] = disp;
                }
            }
        }

        const auto& chosenVotes = !targetVotes.empty() ? targetVotes : sourceVotes;
        const auto& chosenDisp  = !targetVotes.empty() ? voteDisplay : srcDisplay;
        int bestCnt = 0;
        for (const auto& kv : chosenVotes) {
            if (kv.second > bestCnt) {
                bestCnt = kv.second;
                out.charKey = kv.first;
                out.charDisplay = chosenDisp.at(kv.first);
            }
        }
    }

    bool MoveFolderLocked(const fs::path& src, const fs::path& dst) {
        std::error_code ec;
        if (!fs::exists(src, ec)) return false;
        fs::create_directories(dst.parent_path(), ec);
        if (fs::exists(dst, ec)) {
            // Avoid clobbering a duplicate folder name: append short numeric suffix
            fs::path uniqueDst = dst;
            for (int n = 2; n < 100; ++n) {
                uniqueDst = dst.parent_path() / (dst.filename().wstring() + L"_" + std::to_wstring(n));
                if (!fs::exists(uniqueDst, ec)) break;
            }
            if (MoveFileExW(src.c_str(), uniqueDst.c_str(), MOVEFILE_COPY_ALLOWED)) return true;
            Log("MoveFileExW failed (collision): " + WideToUtf8(src.wstring()) + " err=" + std::to_string(GetLastError()));
            return false;
        }
        if (MoveFileExW(src.c_str(), dst.c_str(), MOVEFILE_COPY_ALLOWED)) return true;
        Log("MoveFileExW failed: " + WideToUtf8(src.wstring()) + " -> " + WideToUtf8(dst.wstring()) +
            " err=" + std::to_string(GetLastError()));
        return false;
    }

    void ScanLocked() {
        std::map<std::string, CharacterGroup> byChar;
        auto scanOneRoot = [&](const fs::path& root, bool isActive) {
            std::error_code ec;
            if (!fs::is_directory(root, ec)) return;
            for (const auto& ent : fs::directory_iterator(root, ec)) {
                if (!ent.is_directory(ec)) continue;
                std::wstring fn = ent.path().filename().wstring();
                if (!fn.empty() && fn[0] == L'.') continue;
                fs::path ini = FindModIni(ent.path());
                if (ini.empty()) continue;
                ModEntry m;
                m.folderName = fn;
                m.active = isActive;
                ParseModIni(ini, fn, m);
                m.sizeMb = ComputeFolderMb(ent.path());
                auto& grp = byChar[m.charKey];
                if (grp.charKey.empty()) {
                    grp.charKey = m.charKey;
                    grp.charDisplay = m.charDisplay;
                }
                if (isActive) grp.activeCount++;
                grp.mods.push_back(std::move(m));
            }
        };

        scanOneRoot(modsDir, true);
        scanOneRoot(libraryDir, false);

        groups.clear();
        for (auto& kv : byChar) {
            auto& g = kv.second;
            std::sort(g.mods.begin(), g.mods.end(), [](const ModEntry& a, const ModEntry& b) {
                if (a.active != b.active) return a.active > b.active;
                return _wcsicmp(a.folderName.c_str(), b.folderName.c_str()) < 0;
            });
            groups.push_back(std::move(g));
        }
        std::sort(groups.begin(), groups.end(), [](const CharacterGroup& a, const CharacterGroup& b) {
            bool aOther = (a.charKey == "other");
            bool bOther = (b.charKey == "other");
            if (aOther != bOther) return !aOther;
            if ((a.activeCount > 0) != (b.activeCount > 0)) return a.activeCount > b.activeCount;
            if (a.mods.size() != b.mods.size()) return a.mods.size() > b.mods.size();
            return a.charDisplay < b.charDisplay;
        });
    }

    void SaveStateLocked() {
        try {
            std::ofstream ofs(stateFile, std::ios::trunc | std::ios::binary);
            if (!ofs) return;
            ofs << "suspended=" << (globalSuspended ? "1" : "0") << "\r\n";
            for (const auto& fn : suspendedFolders) {
                ofs << "mod=" << WideToUtf8(fn) << "\r\n";
            }
        } catch (...) {}
    }

    void LoadStateLocked() {
        globalSuspended = false;
        suspendedFolders.clear();
        std::ifstream ifs(stateFile, std::ios::binary);
        if (!ifs) return;
        std::string line;
        while (std::getline(ifs, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            if (line == "suspended=1") globalSuspended = true;
            else if (line.rfind("mod=", 0) == 0) {
                std::wstring fn = Utf8ToWide(line.substr(4));
                if (!fn.empty()) suspendedFolders.push_back(fn);
            }
        }
    }
};

} // namespace SwitcherCore
