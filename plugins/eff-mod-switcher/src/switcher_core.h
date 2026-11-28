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
#include "eff_hotkey_bridge.h"

namespace fs = std::filesystem;

namespace SwitcherCore {

// Display name of the configured overlay toggle hotkey (host sets it after INI parsing).
extern std::wstring g_toggleKeyName;


struct SwitchEntry {
    std::string      section;       // e.g. "KeySwitch1"
    std::string      keyExpr;       // e.g. "CTRL+5"
    std::string      type = "cycle";// "cycle" / "press" / "hold"
    std::string      variable;      // e.g. "$switch"
    std::wstring     label;         // clean display label
    std::vector<int> values;        // e.g. {0, 1} or {0, 1, 2}
    int              defaultVal = 0;
    int              currentVal = 0;
};

struct SliderEntry {
    std::string  variable;      // e.g. "$shape_xxx_yyy"
    std::wstring label;         // display label from [ShapeControl*]
    double       minimum = 0.0;
    double       maximum = 1.0;
    double       defaultVal = 0.0;
    double       currentVal = 0.0;  // state.ini / shadow / default fallback
};

struct ModEntry {
    std::wstring folderName;      // top-level folder name inside mods/ or mod_library/
    std::wstring displayName;     // clean UI label
    std::string  modId;           // [Mod] id=...
    std::string  runtimeInstanceId;
    std::string  charKey;         // e.g. "zhuangfangyi" or "other"
    std::wstring charDisplay;     // e.g. L"庄方宜" or L"其他 / 特效"
    bool         inMods = false;  // physically located in plugin/mods (vs mod_library)
    bool         live = false;    // has at least one live mod.ini in its tree
    bool         active = false;  // inMods && live  (visible to EFF right now)
    bool         keySwitchEnabled = true;
    int          switchCount = 0;
    double       sizeMb = 0.0;
    fs::path     iniPath;
    fs::path     previewPath;     // optional preview.jpg / preview.png / 1.png
    std::vector<SwitchEntry> switches;
    std::vector<SliderEntry> sliders;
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
    fs::path    previewPath; // best preview image in folder root
    double      sizeMb = 0.0;
};

inline int PreviewNamePriority(const std::wstring& lowerName) {
    if (lowerName == L"preview.jpg" || lowerName == L"preview.jpeg" || lowerName == L"preview.png") return 100;
    if (lowerName == L"1.jpg" || lowerName == L"1.jpeg" || lowerName == L"1.png") return 90;
    if (lowerName == L"cover.jpg" || lowerName == L"cover.png" || lowerName == L"thumb.jpg" || lowerName == L"thumb.png") return 80;
    return 0;
}

inline void ConsiderIniCandidate(fs::path& best, const fs::path& cand) {
    if (best.empty() || cand.wstring().size() < best.wstring().size() ||
        (cand.wstring().size() == best.wstring().size() && cand.wstring() < best.wstring())) {
        best = cand;
    }
}

inline FolderInfo ScanFolderInfo(const fs::path& folder) {
    FolderInfo info;
    uint64_t total = 0;
    int bestPreviewPrio = 0;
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
            } else if (p.parent_path() == folder) {
                std::wstring low = fn;
                for (wchar_t& c : low) if (c >= L'A' && c <= L'Z') c = static_cast<wchar_t>(c - L'A' + L'a');
                int prio = PreviewNamePriority(low);
                if (prio > bestPreviewPrio) {
                    bestPreviewPrio = prio;
                    info.previewPath = p;
                }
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
    bool                              blockModHotkeys = true; // Default ON: block physical mod keys, operate via GUI
    std::vector<std::wstring>         suspendedFolders;
    std::map<std::string, std::wstring> selectedByChar;  // last explicitly selected mod per character
    std::wstring                      lastStatus = SwitcherI18n::tr("core.ready");
    ULONGLONG                         pendingStateSyncTick = 0;
    mutable std::mutex                mtx;

    void Init(const fs::path& dir);

    void ToggleBlockModHotkeys();

    // Ensure key_switch_enabled=1 inside mod.ini so EFF honors our virtual chord pulse.
    bool EnsureModKeySwitchEnabledLocked(const fs::path& iniPath);

    bool InvokeModSwitch(const std::string& charKey, const std::wstring& folderName, int switchIdx);
    bool SetSliderValue(const std::string& charKey, const std::wstring& folderName, int sliderIdx, double value);

    // Re-read state.ini for active mods after EFF finishes its 250ms preference flush.
    bool PollSwitchStateSync();

    void Log(const std::string& msg) const;

    void Refresh();

    bool TriggerEffReload(std::wstring& noteOut);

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

    void ScheduleReloadRetriesLocked();

    // Parse the tail of eff_log.txt for the most recent DEMAND-F10-SETTLED outcome.
    // Returns empty string when there is no opinion (log missing/unparseable).
    std::wstring ReadReloadFeedback() const;

    // Called from the UI thread loop. Fires due retry triggers and refreshes feedback.
    // Returns true when a reload actually fired (caller may want to re-render).
    bool PollReloadScheduler();

    // Activate one mod for its character (mutex: disabling every other active mod of that character).
    bool SelectMod(const std::string& charKey, const std::wstring& folderName);

    // Restore official skin for one character (disable all its active mods).
    bool DisableCharacter(const std::string& charKey);

    // Toggle global temporary disable of ALL active mods.
    bool ToggleGlobalSuspend();

private:
    const CharacterGroup* FindGroupLocked(const std::string& key) const;

    // Rename a file within the same directory with short retry backoff.
    // Transient ERROR_ACCESS_DENIED / SHARING_VIOLATION locks (AV scan, indexer, EFF parse) clear quickly.
    bool RenameWithRetry(const fs::path& src, const fs::path& dst, int attempts = 6, DWORD delayMs = 120);

    // Rename every live mod.ini under folder (recursive, hidden dirs skipped) to mod.ini.off,
    // or the reverse. Returns how many inis were switched; failed counts renames that did not succeed.
    int SetInisLiveLocked(const fs::path& folder, bool makeLive, int& failed);

    bool MoveFolderLocked(const fs::path& src, const fs::path& dst, bool withRetry, fs::path* finalOut = nullptr);

    void SetManagedMarkerLocked(const fs::path& folder, bool mark);

    static bool LoadModStateIni(const fs::path& stateIniPath, ModEntry& out);

    static void ParseModIni(const fs::path& iniPath, const std::wstring& folderName, ModEntry& out);

    void ScanLocked();

    // Mutex invariant: at most one active mod per character (except the ungrouped "other" bucket).
    // When a conflict is found, keep the user's last explicit selection if it is among the actives,
    // otherwise keep the case-insensitively greatest folder name; rename everything else off.
    // Returns true if anything was disabled. Hot-reloads when something changed and reloadIfActed is set.
    bool EnforceMutexLocked(bool reloadIfActed);

    // Move fully-disabled (ini-off) folders still sitting in mods/ out to mod_library/.
    // Single quiet attempt per folder - purely organizational, never affects semantics.
    void ReconcileLibraryPlacementLocked();

    void SaveStateLocked();

    void LoadStateLocked();
};

} // namespace SwitcherCore
