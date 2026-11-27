#include "switcher_core.h"

namespace SwitcherCore {

const CharacterGroup* Manager::FindGroupLocked(const std::string& key) const {
    for (const auto& g : groups) {
        if (g.charKey == key) return &g;
    }
    return nullptr;
}

void Manager::ScanLocked() {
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
            m.previewPath = info.previewPath;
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

bool Manager::EnforceMutexLocked(bool reloadIfActed) {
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
        lastStatus = SwitcherI18n::trf("core.mutex.summary", {{L"count", std::to_wstring(totalDisabled)}});
    }
    return acted;
}

void Manager::ReconcileLibraryPlacementLocked() {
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

void Manager::SaveStateLocked() {
    try {
        std::ofstream ofs(stateFile, std::ios::trunc | std::ios::binary);
        if (!ofs) return;
        ofs << "suspended=" << (globalSuspended ? "1" : "0") << "\r\n";
        ofs << "block_hotkeys=" << (blockModHotkeys ? "1" : "0") << "\r\n";
        for (const auto& fn : suspendedFolders) {
            ofs << "mod=" << WideToUtf8(fn) << "\r\n";
        }
        for (const auto& kv : selectedByChar) {
            ofs << "sel_" << kv.first << "=" << WideToUtf8(kv.second) << "\r\n";
        }
    } catch (...) {}
}

void Manager::LoadStateLocked() {
    globalSuspended = false;
    suspendedFolders.clear();
    // blockModHotkeys defaults to true unless explicitly saved as 0.
    std::ifstream ifs(stateFile, std::ios::binary);
    if (!ifs) return;
    std::string line;
    while (std::getline(ifs, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line == "suspended=1") {
            globalSuspended = true;
        } else if (line == "block_hotkeys=0") {
            blockModHotkeys = false;
        } else if (line == "block_hotkeys=1") {
            blockModHotkeys = true;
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

} // namespace SwitcherCore
