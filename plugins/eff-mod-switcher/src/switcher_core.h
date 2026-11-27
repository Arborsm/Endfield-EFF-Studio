#pragma once
#define NOMINMAX
#include <windows.h>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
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
    bool         inMods = false;  // physically located in plugin/mods (vs mod_library)
    bool         live = false;    // has at least one live mod.ini in its tree
    bool         active = false;  // inMods && live  (visible to EFF right now)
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

inline bool IsModIniName(const std::wstring& name) {
    return _wcsicmp(name.c_str(), L"mod.ini") == 0;
}

inline bool IsModIniOffName(const std::wstring& name) {
    return _wcsicmp(name.c_str(), L"mod.ini.off") == 0;
}

// One recursive walk collecting everything scan/parse needs about a mod folder.
struct FolderInfo {
    bool        hasLive = false;
    bool        hasOff = false;
    fs::path    firstLive;   // shallowest/lexically-first live mod.ini
    fs::path    firstOff;    // same for mod.ini.off
    double      sizeMb = 0.0;
};

inline void ConsiderIniCandidate(fs::path& best, const fs::path& cand) {
    if (best.empty() || cand.wstring().size() < best.wstring().size() ||
        (cand.wstring().size() == best.wstring().size() && cand.wstring() < best.wstring())) {
        best = cand;
    }
}

inline FolderInfo ScanFolderInfo(const fs::path& folder) {
    FolderInfo info;
    uint64_t total = 0;
    std::error_code ec;
    fs::recursive_directory_iterator it(folder, fs::directory_options::skip_permission_denied, ec);
    fs::recursive_directory_iterator end;
    while (!ec && it != end) {
        const fs::path p = it->path();
        if (it->is_directory(ec)) {
            const std::wstring fn = p.filename().wstring();
            if (!fn.empty() && fn[0] == L'.') it.disable_recursion_pending();
        } else if (it->is_regular_file(ec)) {
            total += it->file_size(ec);
            const std::wstring fn = p.filename().wstring();
            if (IsModIniName(fn)) {
                info.hasLive = true;
                ConsiderIniCandidate(info.firstLive, p);
            } else if (IsModIniOffName(fn)) {
                info.hasOff = true;
                ConsiderIniCandidate(info.firstOff, p);
            }
        }
        it.increment(ec);
    }
    info.sizeMb = static_cast<double>(total) / (1024.0 * 1024.0);
    return info;
}

class Manager {
public:
    fs::path pluginDir;
    fs::path modsDir;
    fs::path libraryDir;
    fs::path stateFile;
    fs::path logFile;

    std::vector<CharacterGroup>       groups;
    bool                              globalSuspended = false;
    std::vector<std::wstring>         suspendedFolders;
    std::map<std::string, std::wstring> selectedByChar;  // last explicitly selected mod per character
    std::wstring                      lastStatus = L"就绪";
    mutable std::mutex                mtx;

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
        // Enforce one-active-per-character at startup. No hot reload here:
        // EFF's initial scan may not have happened yet and picks the rename up naturally.
        if (EnforceMutexLocked(false)) {
            ScanLocked();
        }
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
        // Enforce mutex and hot-reload if anything had to be disabled.
        bool enforced = EnforceMutexLocked(true);
        if (enforced) ScanLocked();
        // Organizational reconcile: fully disabled folders still sitting in mods/
        // (because an earlier post-reload move hit transient locks) get one quiet retry.
        ReconcileLibraryPlacementLocked();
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

    // ---- Hot-reload retry scheduler -------------------------------------------------
    // EFF reloads are generation-based and asynchronous. When the game still owns a
    // character prefab (e.g. it is open in the inspection screen), the path either
    // defers with automatic retry OR fails permanently after a 30s owner-release
    // timeout with NO automatic retry. AP_ReloadConfig is a cheap idempotent flag
    // set (verified in upstream eiem_resource_entry.cpp), so re-triggering is safe
    // and is the only cure for the permanent-failure case.
    // Call ScheduleReloadRetries() after every user-facing switch operation;
    // PollReloadScheduler() from the UI thread message loop.

    std::vector<ULONGLONG> pendingReloadTicks;

    void ScheduleReloadRetriesLocked() {
        ULONGLONG now = GetTickCount64();
        pendingReloadTicks = { now + 6000, now + 16000, now + 32000 };
    }

    // Parse the tail of eff_log.txt for the most recent DEMAND-F10-SETTLED outcome.
    // Returns empty string when there is no opinion (log missing/unparseable).
    std::wstring ReadReloadFeedback() const {
        fs::path logPath = pluginDir / L"eff_log.txt";
        std::error_code ec;
        if (!fs::is_regular_file(logPath, ec)) return {};
        HANDLE h = CreateFileW(logPath.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                               nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (h == INVALID_HANDLE_VALUE) return {};
        LARGE_INTEGER size{};
        GetFileSizeEx(h, &size);
        const LONGLONG kTail = 96 * 1024;
        LONGLONG toRead = (size.QuadPart > kTail) ? kTail : size.QuadPart;
        LARGE_INTEGER off{};
        off.QuadPart = size.QuadPart - toRead;
        SetFilePointerEx(h, off, nullptr, FILE_BEGIN);
        std::string buf(static_cast<size_t>(toRead), '\0');
        DWORD got = 0;
        BOOL okRead = ReadFile(h, buf.data(), static_cast<DWORD>(toRead), &got, nullptr);
        CloseHandle(h);
        if (!okRead || got == 0) return {};
        buf.resize(got);

        size_t pos = buf.rfind("[DEMAND-F10-SETTLED]");
        if (pos == std::string::npos) return {};
        std::string line = buf.substr(pos, 400);
        auto parseField = [&](const char* key, long& out) -> bool {
            size_t k = line.find(key);
            if (k == std::string::npos) return false;
            out = std::atol(line.c_str() + k + strlen(key));
            return true;
        };
        long failed = -1, failedPaths = -1, paths = -1, refreshed = -1;
        parseField("failed=", failed);
        parseField("failedPaths=", failedPaths);
        parseField("paths=", paths);
        parseField("refreshed=", refreshed);
        if (failed < 0) return {};
        // Careful: "failed=" also matches the prefix position of nothing else here -
        // but "failedPaths=" does not contain "failed=" since 'P' follows 'failed'.
        if (failed == 0 && failedPaths == 0) {
            return L"热重载已全部生效";
        }
        return L"部分角色重载未完成（通常因该角色界面正打开），稍后自动重试或离开界面后点热重载";
    }

    // Called from the UI thread loop. Fires due retry triggers and refreshes feedback.
    // Returns true when a reload actually fired (caller may want to re-render).
    bool PollReloadScheduler() {
        std::lock_guard<std::mutex> lk(mtx);
        if (pendingReloadTicks.empty()) return false;
        ULONGLONG now = GetTickCount64();
        if (now < pendingReloadTicks.front()) return false;
        pendingReloadTicks.erase(pendingReloadTicks.begin());

        std::wstring note;
        TriggerEffReload(note);
        std::wstring feedback = ReadReloadFeedback();
        if (!feedback.empty()) {
            lastStatus = feedback + (pendingReloadTicks.empty() ? L"" : L"（自动重试中）");
        }
        Log("PollReloadScheduler: retry fired, remaining=" + std::to_string(pendingReloadTicks.size()) +
            " feedback=" + WideToUtf8(feedback));
        return true;
    }

    // Activate one mod for its character (mutex: disabling every other active mod of that character).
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

        const ModEntry* target = nullptr;
        for (const auto& m : grp->mods) {
            if (m.folderName == folderName) { target = &m; break; }
        }
        if (!target) return false;
        std::wstring targetDisplay = target->displayName;

        // 1. Make sure the target folder physically sits in mods/.
        //    Track the effective folder name in case a collision forced a numeric suffix.
        std::wstring effectiveFolder = folderName;
        if (!target->inMods) {
            fs::path finalDst;
            if (!MoveFolderLocked(libraryDir / folderName, modsDir / folderName, true, &finalDst)) {
                lastStatus = L"切换失败：无法把 " + folderName + L" 移入 mods（可能被占用），详情见日志";
                ScanLocked();
                return false;
            }
            effectiveFolder = finalDst.filename().wstring();
        }

        // 2. Enable the target: rename any mod.ini.off back to mod.ini.
        if (!target->live) {
            int failed = 0;
            int turned = SetInisLiveLocked(modsDir / effectiveFolder, true, failed);
            if (turned == 0 || failed > 0) {
                lastStatus = L"切换失败：无法启用 " + targetDisplay + L" 的 mod.ini（被占用或缺失），详情见日志";
                ScanLocked();
                return false;
            }
        }

        // 3. Mutex: disable every OTHER active mod of this character by renaming its ini off.
        //    ini rename semantics do not depend on moving asset files, so rendering locks cannot block it.
        int disabled = 0, disableFailed = 0;
        std::vector<std::wstring> disabledFolders;
        for (const auto& m : grp->mods) {
            if (m.folderName == effectiveFolder || !m.active) continue;
            int failed = 0;
            int n = SetInisLiveLocked(modsDir / m.folderName, false, failed);
            if (n > 0 && failed == 0) {
                ++disabled;
                disabledFolders.push_back(m.folderName);
            } else if (failed > 0 || n == 0) {
                ++disableFailed;
            }
        }

        // 4. Remember the explicit selection for conflict resolution across restarts.
        selectedByChar[charKey] = effectiveFolder;
        SaveStateLocked();

        // 5. Hot reload once; afterwards the game releases the old assets so the
        //    library-organization moves below can actually succeed.
        ScanLocked();
        std::wstring reloadNote;
        TriggerEffReload(reloadNote);
        ScheduleReloadRetriesLocked();

        // 6. Best-effort organization: move disabled folders out to mod_library/.
        //    Failure is cosmetic only - an ini-off folder is invisible to EFF wherever it sits.
        for (const auto& fn : disabledFolders) {
            MoveFolderLocked(modsDir / fn, libraryDir / fn, false);
        }
        ScanLocked();

        std::wstring charDisp = grp->charDisplay;
        lastStatus = L"已切换 " + charDisp + L" → " + targetDisplay + L" · " + reloadNote;
        if (disableFailed > 0) {
            lastStatus += L"（警告：" + std::to_wstring(disableFailed) + L" 个旧 Mod 未能关闭，详见日志）";
        }
        Log("SelectMod: char=" + charKey + " folder=" + WideToUtf8(folderName) +
            " disabled=" + std::to_string(disabled) + " disableFailed=" + std::to_string(disableFailed));
        return true;
    }

    // Restore official skin for one character (disable all its active mods).
    bool DisableCharacter(const std::string& charKey) {
        std::lock_guard<std::mutex> lk(mtx);
        const CharacterGroup* grp = FindGroupLocked(charKey);
        if (!grp) return false;

        int disabled = 0, failedCount = 0;
        std::vector<std::wstring> disabledFolders;
        for (const auto& m : grp->mods) {
            if (!m.active) continue;
            int failed = 0;
            int n = SetInisLiveLocked(modsDir / m.folderName, false, failed);
            if (n > 0 && failed == 0) {
                ++disabled;
                disabledFolders.push_back(m.folderName);
            } else {
                ++failedCount;
                Log("DisableCharacter: failed to disable ini in " + WideToUtf8(m.folderName));
            }
        }

        selectedByChar.erase(charKey);
        SaveStateLocked();
        ScanLocked();

        std::wstring charDisp = grp->charDisplay;
        std::wstring reloadNote;
        if (disabled > 0) {
            TriggerEffReload(reloadNote);
            ScheduleReloadRetriesLocked();
            for (const auto& fn : disabledFolders) {
                MoveFolderLocked(modsDir / fn, libraryDir / fn, false);
            }
            ScanLocked();
        }

        if (disabled > 0 && failedCount == 0) {
            lastStatus = L"已恢复 " + charDisp + L" 原皮（停用 " + std::to_wstring(disabled) + L" 个）· " + reloadNote;
        } else if (disabled > 0) {
            lastStatus = L"已停用 " + charDisp + L" " + std::to_wstring(disabled) + L" 个 Mod，但 " +
                         std::to_wstring(failedCount) + L" 个关闭失败（文件被占用），请重试 · " + reloadNote;
        } else if (failedCount > 0) {
            lastStatus = L"关闭失败：" + charDisp + L" 的 mod.ini 暂时无法重命名（被占用），请稍后重试，详情见日志";
        } else {
            lastStatus = charDisp + L" 当前已是官方原皮";
        }
        Log("DisableCharacter: char=" + charKey + " disabled=" + std::to_string(disabled) +
            " failed=" + std::to_string(failedCount));
        return failedCount == 0;
    }

    // Toggle global temporary disable of ALL active mods.
    bool ToggleGlobalSuspend() {
        std::lock_guard<std::mutex> lk(mtx);
        if (!globalSuspended) {
            std::vector<std::wstring> turnedOff;
            int lockedCount = 0;
            std::error_code ec;
            for (const auto& ent : fs::directory_iterator(modsDir, ec)) {
                if (!ent.is_directory(ec)) continue;
                std::wstring fn = ent.path().filename().wstring();
                if (!fn.empty() && fn[0] == L'.') continue;
                FolderInfo info = ScanFolderInfo(ent.path());
                if (!info.hasLive) continue;
                int failed = 0;
                int n = SetInisLiveLocked(ent.path(), false, failed);
                if (n > 0 && failed == 0) {
                    turnedOff.push_back(fn);
                } else {
                    ++lockedCount;
                }
            }
            if (turnedOff.empty()) {
                lastStatus = lockedCount > 0
                    ? L"mod.ini 暂时无法重命名（共 " + std::to_wstring(lockedCount) + L" 个被占用），请稍后重试"
                    : L"当前没有正在生效的 Mod";
                return false;
            }
            globalSuspended = true;
            suspendedFolders = std::move(turnedOff);
            SaveStateLocked();
            ScanLocked();
            std::wstring reloadNote;
            TriggerEffReload(reloadNote);
            ScheduleReloadRetriesLocked();
            // Post-reload organizational move (best effort).
            for (const auto& fn : suspendedFolders) {
                MoveFolderLocked(modsDir / fn, libraryDir / fn, false);
            }
            ScanLocked();
            lastStatus = L"已全局临时关闭 " + std::to_wstring(suspendedFolders.size()) + L" 个 Mod" +
                         (lockedCount > 0 ? (L"（" + std::to_wstring(lockedCount) + L" 个被占用跳过）") : L"") +
                         L" · " + reloadNote;
            Log("GlobalSuspend ON count=" + std::to_string(suspendedFolders.size()) + " locked=" + std::to_string(lockedCount));
            return true;
        } else {
            int restored = 0, failedRestore = 0;
            for (const auto& fn : suspendedFolders) {
                // Locate the folder: ideally already organized into mod_library/, but a
                // failed organizational move may have left it inside mods/.
                bool inLibrary = fs::exists(libraryDir / fn);
                bool inMods = fs::exists(modsDir / fn);
                if (!inLibrary && !inMods) {
                    ++failedRestore;
                    Log("GlobalSuspend restore: folder missing entirely: " + WideToUtf8(fn));
                    continue;
                }
                if (inLibrary && !inMods) {
                    MoveFolderLocked(libraryDir / fn, modsDir / fn, true);
                    inMods = fs::exists(modsDir / fn);
                }
                if (!inMods) {
                    ++failedRestore;
                    Log("GlobalSuspend restore: cannot move back into mods: " + WideToUtf8(fn));
                    continue;
                }
                // Legacy suspend state (pre ini-rename versions) moved folders out with their
                // mod.ini still live - nothing to rename back in that case.
                FolderInfo info = ScanFolderInfo(modsDir / fn);
                if (info.hasLive) {
                    ++restored;
                    continue;
                }
                int failed = 0;
                int n = SetInisLiveLocked(modsDir / fn, true, failed);
                if (n > 0 && failed == 0) ++restored;
                else ++failedRestore;
            }
            globalSuspended = false;
            suspendedFolders.clear();
            SaveStateLocked();
            ScanLocked();
            std::wstring reloadNote;
            TriggerEffReload(reloadNote);
            ScheduleReloadRetriesLocked();
            lastStatus = L"已恢复 " + std::to_wstring(restored) + L" 个 Mod" +
                         (failedRestore > 0 ? (L"（" + std::to_wstring(failedRestore) + L" 个恢复失败，详情见日志）") : L"") +
                         L" · " + reloadNote;
            Log("GlobalSuspend OFF restored=" + std::to_string(restored) + " failed=" + std::to_string(failedRestore));
            return failedRestore == 0;
        }
    }

private:
    const CharacterGroup* FindGroupLocked(const std::string& key) const {
        for (const auto& g : groups) {
            if (g.charKey == key) return &g;
        }
        return nullptr;
    }

    // Rename a file within the same directory with short retry backoff.
    // Transient ERROR_ACCESS_DENIED / SHARING_VIOLATION locks (AV scan, indexer, EFF parse) clear quickly.
    bool RenameWithRetry(const fs::path& src, const fs::path& dst, int attempts = 6, DWORD delayMs = 120) {
        DWORD err = 0;
        for (int i = 0; i < attempts; ++i) {
            if (MoveFileExW(src.c_str(), dst.c_str(), MOVEFILE_REPLACE_EXISTING)) return true;
            err = GetLastError();
            if (err != ERROR_ACCESS_DENIED && err != ERROR_SHARING_VIOLATION && err != ERROR_LOCK_VIOLATION) break;
            Sleep(delayMs);
        }
        Log("RenameWithRetry failed: " + WideToUtf8(src.wstring()) + " -> " + WideToUtf8(dst.wstring()) +
            " err=" + std::to_string(err));
        return false;
    }

    // Rename every live mod.ini under folder (recursive, hidden dirs skipped) to mod.ini.off,
    // or the reverse. Returns how many inis were switched; failed counts renames that did not succeed.
    int SetInisLiveLocked(const fs::path& folder, bool makeLive, int& failed) {
        failed = 0;
        int switched = 0;
        // Collect candidates first - mutating during enumeration invalidates iterators.
        std::vector<fs::path> targets;
        std::error_code ec;
        fs::recursive_directory_iterator it(folder, fs::directory_options::skip_permission_denied, ec);
        fs::recursive_directory_iterator end;
        while (!ec && it != end) {
            const fs::path p = it->path();
            if (it->is_directory(ec)) {
                const std::wstring fn = p.filename().wstring();
                if (!fn.empty() && fn[0] == L'.') it.disable_recursion_pending();
            } else if (it->is_regular_file(ec)) {
                const std::wstring fn = p.filename().wstring();
                if (makeLive ? IsModIniOffName(fn) : IsModIniName(fn)) targets.push_back(p);
            }
            it.increment(ec);
        }
        for (const auto& src : targets) {
            fs::path dst = src.parent_path() / (makeLive ? L"mod.ini" : L"mod.ini.off");
            if (RenameWithRetry(src, dst)) ++switched;
            else ++failed;
        }
        if (switched > 0 || failed > 0) {
            Log(std::string("SetInisLive ") + (makeLive ? "ON " : "OFF ") + WideToUtf8(folder.wstring()) +
                " switched=" + std::to_string(switched) + " failed=" + std::to_string(failed));
        }
        return switched;
    }

    bool MoveFolderLocked(const fs::path& src, const fs::path& dst, bool withRetry, fs::path* finalOut = nullptr) {
        std::error_code ec;
        if (!fs::exists(src, ec)) return false;
        fs::create_directories(dst.parent_path(), ec);

        fs::path finalDst = dst;
        if (fs::exists(dst, ec)) {
            // Avoid clobbering a duplicate folder name: append short numeric suffix
            for (int n = 2; n < 100; ++n) {
                finalDst = dst.parent_path() / (dst.filename().wstring() + L"_" + std::to_wstring(n));
                if (!fs::exists(finalDst, ec)) break;
            }
        }

        const int attempts = withRetry ? 6 : 2;
        DWORD err = 0;
        for (int i = 0; i < attempts; ++i) {
            if (MoveFileExW(src.c_str(), finalDst.c_str(), MOVEFILE_COPY_ALLOWED)) {
                if (finalOut) *finalOut = finalDst;
                return true;
            }
            err = GetLastError();
            if (err != ERROR_ACCESS_DENIED && err != ERROR_SHARING_VIOLATION && err != ERROR_LOCK_VIOLATION) break;
            Sleep(150);
        }
        Log("MoveFileExW failed: " + WideToUtf8(src.wstring()) + " -> " + WideToUtf8(finalDst.wstring()) +
            " err=" + std::to_string(err));
        return false;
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

    void ScanLocked() {
        std::map<std::string, CharacterGroup> byChar;
        auto scanOneRoot = [&](const fs::path& root, bool inMods) {
            std::error_code ec;
            if (!fs::is_directory(root, ec)) return;
            for (const auto& ent : fs::directory_iterator(root, ec)) {
                if (!ent.is_directory(ec)) continue;
                std::wstring fn = ent.path().filename().wstring();
                if (!fn.empty() && fn[0] == L'.') continue;
                FolderInfo info = ScanFolderInfo(ent.path());
                if (!info.hasLive && !info.hasOff) continue;
                ModEntry m;
                m.folderName = fn;
                m.inMods = inMods;
                m.live = info.hasLive;
                m.active = inMods && info.hasLive;
                m.sizeMb = info.sizeMb;
                const fs::path parseFrom = info.hasLive ? info.firstLive : info.firstOff;
                ParseModIni(parseFrom, fn, m);
                auto& grp = byChar[m.charKey];
                if (grp.charKey.empty()) {
                    grp.charKey = m.charKey;
                    grp.charDisplay = m.charDisplay;
                }
                if (m.active) grp.activeCount++;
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

    // Mutex invariant: at most one active mod per character (except the ungrouped "other" bucket).
    // When a conflict is found, keep the user's last explicit selection if it is among the actives,
    // otherwise keep the case-insensitively greatest folder name; rename everything else off.
    // Returns true if anything was disabled. Hot-reloads when something changed and reloadIfActed is set.
    bool EnforceMutexLocked(bool reloadIfActed) {
        bool acted = false;
        int totalDisabled = 0;

        for (const auto& grp : groups) {
            if (grp.charKey == "other") continue;
            std::vector<const ModEntry*> actives;
            for (const auto& m : grp.mods) {
                if (m.active) actives.push_back(&m);
            }
            if (actives.size() <= 1) continue;

            // Pick winner: recorded explicit selection first.
            const ModEntry* winner = nullptr;
            auto selIt = selectedByChar.find(grp.charKey);
            if (selIt != selectedByChar.end()) {
                for (const auto* m : actives) {
                    if (m->folderName == selIt->second) { winner = m; break; }
                }
            }
            if (!winner) {
                for (const auto* m : actives) {
                    if (!winner || _wcsicmp(m->folderName.c_str(), winner->folderName.c_str()) > 0) winner = m;
                }
            }

            for (const auto* m : actives) {
                if (m == winner) continue;
                int failed = 0;
                int n = SetInisLiveLocked(modsDir / m->folderName, false, failed);
                if (n > 0) {
                    acted = true;
                    ++totalDisabled;
                    Log("EnforceMutex: char=" + grp.charKey + " disabled conflicting " + WideToUtf8(m->folderName) +
                        " (kept " + WideToUtf8(winner->folderName) + ")");
                }
            }
        }

        if (acted) {
            ScanLocked();
            // Best-effort organizational move of everything that is now ini-off.
            ReconcileLibraryPlacementLocked();
            if (reloadIfActed) {
                std::wstring reloadNote;
                TriggerEffReload(reloadNote);
                ScheduleReloadRetriesLocked();
            }
            lastStatus = L"互斥整理：同角色仅保留一个生效 Mod，已停用 " + std::to_wstring(totalDisabled) + L" 个冲突项";
        }
        return acted;
    }

    // Move fully-disabled (ini-off) folders still sitting in mods/ out to mod_library/.
    // Single quiet attempt per folder - purely organizational, never affects semantics.
    void ReconcileLibraryPlacementLocked() {
        std::error_code ec;
        if (!fs::is_directory(modsDir, ec)) return;
        std::vector<std::wstring> strays;
        for (const auto& ent : fs::directory_iterator(modsDir, ec)) {
            if (!ent.is_directory(ec)) continue;
            std::wstring fn = ent.path().filename().wstring();
            if (!fn.empty() && fn[0] == L'.') continue;
            FolderInfo info = ScanFolderInfo(ent.path());
            if (!info.hasLive && info.hasOff) strays.push_back(fn);
        }
        bool anyMoved = false;
        for (const auto& fn : strays) {
            if (MoveFolderLocked(modsDir / fn, libraryDir / fn, false)) {
                anyMoved = true;
                Log("Reconcile: organized disabled folder into mod_library: " + WideToUtf8(fn));
            }
        }
        if (anyMoved) ScanLocked();
    }

    void SaveStateLocked() {
        try {
            std::ofstream ofs(stateFile, std::ios::trunc | std::ios::binary);
            if (!ofs) return;
            ofs << "suspended=" << (globalSuspended ? "1" : "0") << "\r\n";
            for (const auto& fn : suspendedFolders) {
                ofs << "mod=" << WideToUtf8(fn) << "\r\n";
            }
            for (const auto& kv : selectedByChar) {
                ofs << "sel_" << kv.first << "=" << WideToUtf8(kv.second) << "\r\n";
            }
        } catch (...) {}
    }

    void LoadStateLocked() {
        globalSuspended = false;
        suspendedFolders.clear();
        // Note: selectedByChar is intentionally NOT cleared here - selections persist
        // across refresh cycles and only get overwritten by explicit user actions.
        std::ifstream ifs(stateFile, std::ios::binary);
        if (!ifs) return;
        std::string line;
        while (std::getline(ifs, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            if (line == "suspended=1") {
                globalSuspended = true;
            } else if (line.rfind("mod=", 0) == 0) {
                std::wstring fn = Utf8ToWide(line.substr(4));
                if (!fn.empty()) suspendedFolders.push_back(fn);
            } else if (line.rfind("sel_", 0) == 0) {
                size_t eq = line.find('=');
                if (eq != std::string::npos && eq > 4) {
                    std::string key = line.substr(4, eq - 4);
                    std::wstring fn = Utf8ToWide(line.substr(eq + 1));
                    if (!key.empty() && !fn.empty()) selectedByChar[key] = fn;
                }
            }
        }
    }
};

} // namespace SwitcherCore
