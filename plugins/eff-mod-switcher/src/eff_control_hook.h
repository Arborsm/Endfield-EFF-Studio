#pragma once
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>

#include <algorithm>
#include <atomic>
#include <cstring>
#include <deque>
#include <filesystem>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>

#include "MinHook.h"

namespace fs = std::filesystem;

namespace EffControlHook {

inline std::string Sha256Hex(const unsigned char* data, size_t size) {
    BCRYPT_ALG_HANDLE alg = nullptr;
    BCRYPT_HASH_HANDLE hash = nullptr;
    unsigned char digest[32]{};
    if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) return {};
    NTSTATUS status = BCryptCreateHash(alg, &hash, nullptr, 0, nullptr, 0, 0);
    if (status >= 0 && size) status = BCryptHashData(hash, const_cast<unsigned char*>(data), static_cast<ULONG>(size), 0);
    if (status >= 0) status = BCryptFinishHash(hash, digest, sizeof(digest), 0);
    if (hash) BCryptDestroyHash(hash);
    BCryptCloseAlgorithmProvider(alg, 0);
    if (status < 0) return {};
    static const char digits[] = "0123456789ABCDEF";
    std::string out;
    out.reserve(64);
    for (unsigned char b : digest) {
        out.push_back(digits[b >> 4]);
        out.push_back(digits[b & 15]);
    }
    return out;
}

inline std::string InstanceIdFromNormalizedPath(const std::string& authorId, const std::string& normalizedPath) {
    return authorId + "_INSTANCE_" + Sha256Hex(reinterpret_cast<const unsigned char*>(normalizedPath.data()), normalizedPath.size());
}

inline std::string NormalizeCanonicalPath(const fs::path& root) {
    std::error_code ec;
    fs::path p = fs::weakly_canonical(root, ec);
    if (ec) p = fs::absolute(root, ec);
    std::string s = p.u8string();
    std::replace(s.begin(), s.end(), '\\', '/');
    for (char& c : s) if (c >= 'A' && c <= 'Z') c = static_cast<char>(c - 'A' + 'a');
    return s;
}

inline std::string InstalledInstanceId(const std::string& authorId, const fs::path& root) {
    if (authorId.empty()) return {};
    return InstanceIdFromNormalizedPath(authorId, NormalizeCanonicalPath(root));
}

namespace Detail {

using FnSubmitValues = bool (*)(const void* package, const void* updates, const void* commands, void* changed, const void* input);

inline std::atomic<bool>       g_installed{ false };
inline FnSubmitValues          g_original = nullptr;
inline void*                   g_hookTarget = nullptr;
inline bool                    g_minHookInitialized = false;
inline std::mutex              g_installMtx;

inline std::mutex              g_targetMtx;
inline char                    g_targetPackage[384]{};
inline char                    g_targetBinding[160]{};
inline std::atomic<bool>       g_filterActive{ false };
inline std::atomic<ULONGLONG>  g_filterEndTick{ 0 };
inline std::atomic<ULONGLONG>  g_suppressedCount{ 0 };
inline std::atomic<unsigned>   g_scanHits{ 0 };

// ---- Slider injection state ----
// Captured runtime package objects, keyed by the instance id string read from
// package+0x20. Written on the game thread inside HookedSubmitValues, read by
// the UI thread to decide whether injection is possible for a given mod.
using EffVariables = std::unordered_map<std::string, double>;
struct CapturedPackage {
    const void* ptr = nullptr;
    ULONGLONG   tick = 0;
};
inline std::mutex                                    g_captureMtx;
inline std::map<std::string, CapturedPackage>        g_captured;
inline std::map<std::string, std::map<std::string, double>> g_shadowValues;
inline std::atomic<unsigned>                         g_captureCount{ 0 };

struct InjectRequest {
    std::string packageId;
    std::string variable;
    double      value = 0.0;
};
inline std::mutex                  g_injectMtx;
inline std::deque<InjectRequest>   g_injectQueue;
inline std::atomic<ULONGLONG>      g_injectDoneCount{ 0 };
inline std::atomic<ULONGLONG>      g_injectDropCount{ 0 };

inline void CopyCapped(char* dst, size_t cap, const std::string& src) {
    if (!dst || !cap) return;
    size_t n = src.size() < cap - 1 ? src.size() : cap - 1;
    memcpy(dst, src.data(), n);
    dst[n] = '\0';
}

struct MsvcStringLayout {
    union {
        char buf[16];
        char* ptr;
    } bx;
    size_t size;
    size_t capacity;
};

inline bool TryReadMsvcString(const void* obj, char* out, size_t outCap) {
    if (!obj || !out || outCap == 0) return false;
    out[0] = '\0';
    __try {
        const auto* s = reinterpret_cast<const MsvcStringLayout*>(obj);
        if (s->size >= outCap || s->size > 1024) return false;
        const char* data = (s->capacity > 15) ? s->bx.ptr : s->bx.buf;
        if (!data) return false;
        memcpy(out, data, s->size);
        out[s->size] = '\0';
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        if (outCap) out[0] = '\0';
        return false;
    }
}

// SEH-protected primitives with no RAII locals (C2712: __try cannot coexist
// with objects requiring unwinding, so every use lives in its own leaf helper).
inline bool MirrorValuesSeh(const void* updates, std::map<std::string, double>* shadow) {
    __try {
        const auto& vars = *reinterpret_cast<const std::unordered_map<std::string, double>*>(updates);
        for (const auto& kv : vars) (*shadow)[kv.first] = kv.second;
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

inline bool ProbePackageIdSeh(const void* package, char* out, size_t outCap) {
    __try {
        return TryReadMsvcString(static_cast<const char*>(package) + 0x20, out, outCap);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        if (outCap) out[0] = '\0';
        return false;
    }
}

inline bool InvokeOriginalSeh(const void* package, const void* updates, const void* commands, void* changed, const void* input) {
    __try {
        return g_original ? g_original(package, updates, commands, changed, input) : false;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

inline bool StartsWithKeyBinding(const char* s) {
    return s && s[0] == 'K' && s[1] == 'e' && s[2] == 'y';
}

inline void CaptureSubmission(const void* package, const void* updates) {
    if (!package) return;
    char packageText[448];
    if (!TryReadMsvcString(static_cast<const char*>(package) + 0x20, packageText, sizeof(packageText))) return;
    if (!packageText[0]) return;
    {
        std::lock_guard<std::mutex> lk(g_captureMtx);
        auto& slot = g_captured[packageText];
        if (slot.ptr != package) ++g_captureCount;
        slot.ptr = package;
        slot.tick = GetTickCount64();
        // Mirror submitted values so the UI can display a best-effort current
        // position for each variable. The map is read-only here and its nodes
        // are owned by eff.dll; iteration never allocates or frees.
        if (updates) {
            MirrorValuesSeh(updates, &g_shadowValues[packageText]);
        }
    }
}

inline bool HookedSubmitValues(const void* package, const void* updates, const void* commands, void* changed, const void* input) {
    CaptureSubmission(package, updates);
    if (g_filterActive.load(std::memory_order_acquire)) {
        ULONGLONG now = GetTickCount64();
        if (now >= g_filterEndTick.load(std::memory_order_relaxed)) {
            g_filterActive.store(false, std::memory_order_release);
        } else {
            char inputText[192];
            char packageText[448];
            if (TryReadMsvcString(input, inputText, sizeof(inputText)) && StartsWithKeyBinding(inputText)) {
                bool packageOk = TryReadMsvcString(static_cast<const char*>(package) + 0x20, packageText, sizeof(packageText));
                char targetPackage[sizeof(g_targetPackage)];
                char targetBinding[sizeof(g_targetBinding)];
                {
                    std::lock_guard<std::mutex> lk(g_targetMtx);
                    CopyCapped(targetPackage, sizeof(targetPackage), g_targetPackage);
                    CopyCapped(targetBinding, sizeof(targetBinding), g_targetBinding);
                }
                bool match = packageOk && std::strcmp(packageText, targetPackage) == 0 && std::strcmp(inputText, targetBinding) == 0;
                if (!match) {
                    ++g_suppressedCount;
                    return false;
                }
            }
        }
    }
    return g_original ? g_original(package, updates, commands, changed, input) : false;
}

inline bool ByteMatches(const BYTE* p, const int* pattern, size_t count) {
    for (size_t i = 0; i < count; ++i) {
        if (pattern[i] >= 0 && p[i] != static_cast<BYTE>(pattern[i])) return false;
    }
    return true;
}

inline uintptr_t FindSubmitValuesRva(HMODULE hMod) {
    static const int pattern[] = {
        0x48,0x89,0x5c,0x24,0x10, 0x48,0x89,0x4c,0x24,0x08,
        0x57,0x48,0x83,0xec,-1, 0x48,0x8b,0xd9,0xe8,-1,-1,-1,-1,
        0x0f,0xb6,0xf8
    };
    if (!hMod) return 0;
    auto* base = reinterpret_cast<BYTE*>(hMod);
    __try {
        auto* dos = reinterpret_cast<IMAGE_DOS_HEADER*>(base);
        if (dos->e_magic != IMAGE_DOS_SIGNATURE) return 0;
        auto* nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + dos->e_lfanew);
        if (nt->Signature != IMAGE_NT_SIGNATURE) return 0;
        auto* sec = IMAGE_FIRST_SECTION(nt);
        uintptr_t hit = 0;
        unsigned hits = 0;
        for (unsigned si = 0; si < nt->FileHeader.NumberOfSections; ++si, ++sec) {
            if (!(sec->Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
            const BYTE* begin = base + sec->VirtualAddress;
            size_t size = sec->Misc.VirtualSize;
            constexpr size_t patLen = sizeof(pattern) / sizeof(pattern[0]);
            if (size < patLen) continue;
            for (size_t i = 0; i + patLen <= size; ++i) {
                if (ByteMatches(begin + i, pattern, patLen)) {
                    hit = sec->VirtualAddress + static_cast<uintptr_t>(i);
                    ++hits;
                }
            }
        }
        g_scanHits.store(hits, std::memory_order_relaxed);
        return hits == 1 ? hit : 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
}

}

inline void ArmTarget(const std::string& packageInstanceId, const std::string& bindingId, DWORD durationMs = 360) {
    {
        std::lock_guard<std::mutex> lk(Detail::g_targetMtx);
        Detail::CopyCapped(Detail::g_targetPackage, sizeof(Detail::g_targetPackage), packageInstanceId);
        Detail::CopyCapped(Detail::g_targetBinding, sizeof(Detail::g_targetBinding), bindingId);
    }
    Detail::g_filterEndTick.store(GetTickCount64() + durationMs, std::memory_order_relaxed);
    Detail::g_filterActive.store(true, std::memory_order_release);
}

inline void DisarmTarget() {
    Detail::g_filterActive.store(false, std::memory_order_release);
}

// ---- Slider injection public API ----

// Queue one slider value write. Executed on the game thread from inside the
// GetAsyncKeyState hook (same call stack context EFF itself submits values in),
// so no runtime state is touched concurrently.
inline void EnqueueSliderValue(const std::string& packageInstanceId, const std::string& variable, double value) {
    if (packageInstanceId.empty() || variable.empty()) return;
    std::lock_guard<std::mutex> lk(Detail::g_injectMtx);
    if (Detail::g_injectQueue.size() > 512) Detail::g_injectQueue.pop_front();
    Detail::g_injectQueue.push_back({packageInstanceId, variable, value});
}

// True when the runtime package object for this instance id has been observed
// at least once (i.e. injection is possible).
inline bool HasCapturedPackage(const std::string& packageInstanceId) {
    std::lock_guard<std::mutex> lk(Detail::g_captureMtx);
    return Detail::g_captured.find(packageInstanceId) != Detail::g_captured.end();
}

// Best-effort current value mirror; falls back to false when never observed.
inline bool ShadowValue(const std::string& packageInstanceId, const std::string& variable, double& out) {
    std::lock_guard<std::mutex> lk(Detail::g_captureMtx);
    auto pkg = Detail::g_shadowValues.find(packageInstanceId);
    if (pkg == Detail::g_shadowValues.end()) return false;
    auto it = pkg->second.find(variable);
    if (it == pkg->second.end()) return false;
    out = it->second;
    return true;
}

inline unsigned CaptureCount() {
    return Detail::g_captureCount.load(std::memory_order_relaxed);
}

inline ULONGLONG InjectDoneCount() {
    return Detail::g_injectDoneCount.load(std::memory_order_relaxed);
}

inline ULONGLONG InjectDropCount() {
    return Detail::g_injectDropCount.load(std::memory_order_relaxed);
}

// Must run on the EFF game thread (called from the GetAsyncKeyState hook).
// Drains queued slider writes by invoking the original SubmitValues with the
// same argument shapes the control panel uses.
//
// CRT safety invariants (both DLLs are /MT static CRT — separate heaps):
//  - `updates`/`input` are built and destroyed entirely inside this CRT and are
//    only read by eff.dll for the duration of the call — never stored.
//  - `commands` stays empty, so its element type is never materialised.
//  - `changed` is a leaked static set: eff.dll allocates nodes with its own CRT
//    when inserting, and they are never freed, so no cross-heap free can occur.
//    Insertions are idempotent per package id, so growth is bounded.
inline void DrainSliderInjections() {
    if (!Detail::g_original) return;
    for (;;) {
        Detail::InjectRequest req;
        {
            std::lock_guard<std::mutex> lk(Detail::g_injectMtx);
            if (Detail::g_injectQueue.empty()) return;
            req = Detail::g_injectQueue.front();
            Detail::g_injectQueue.pop_front();
        }
        const void* pkg = nullptr;
        {
            std::lock_guard<std::mutex> lk(Detail::g_captureMtx);
            auto it = Detail::g_captured.find(req.packageId);
            if (it != Detail::g_captured.end()) pkg = it->second.ptr;
        }
        if (!pkg) {
            ++Detail::g_injectDropCount;
            continue;
        }
        // Reject stale pointers: after an EFF reload the graph is rebuilt
        // and old Package objects die. The id string at +0x20 must still
        // match; a dangling or reused object almost surely fails this.
        char probe[448];
        if (!Detail::ProbePackageIdSeh(pkg, probe, sizeof(probe)) ||
            req.packageId != probe) {
            ++Detail::g_injectDropCount;
            continue;
        }
        Detail::EffVariables updates;
        updates[req.variable] = req.value;
        std::vector<std::pair<int, std::string>> commands; // always empty
        static std::set<std::string>* leakedChanged = new std::set<std::string>();
        std::string input = "EffModSwitcher.Slider";
        if (Detail::InvokeOriginalSeh(pkg, &updates, &commands, leakedChanged, &input)) {
            ++Detail::g_injectDoneCount;
        } else {
            ++Detail::g_injectDropCount;
        }
    }
}

inline bool Install() {
    std::lock_guard<std::mutex> lk(Detail::g_installMtx);
    if (Detail::g_installed.load(std::memory_order_acquire)) return true;
    HMODULE hEff = GetModuleHandleW(L"eff.dll");
    if (!hEff) return false;
    uintptr_t rva = Detail::FindSubmitValuesRva(hEff);
    if (!rva) return false;
    void* target = reinterpret_cast<BYTE*>(hEff) + rva;
    if (!Detail::g_minHookInitialized) {
        MH_STATUS st = MH_Initialize();
        if (st != MH_OK && st != MH_ERROR_ALREADY_INITIALIZED) return false;
        Detail::g_minHookInitialized = true;
    }
    void* original = nullptr;
    if (MH_CreateHook(target, reinterpret_cast<void*>(&Detail::HookedSubmitValues), &original) != MH_OK) return false;
    if (MH_EnableHook(target) != MH_OK) {
        MH_RemoveHook(target);
        return false;
    }
    Detail::g_original = reinterpret_cast<Detail::FnSubmitValues>(original);
    Detail::g_hookTarget = target;
    Detail::g_installed.store(true, std::memory_order_release);
    return true;
}

inline void Uninstall() {
    Detail::g_filterActive.store(false, std::memory_order_release);
    std::lock_guard<std::mutex> lk(Detail::g_installMtx);
    if (!Detail::g_installed.exchange(false)) return;
    if (Detail::g_hookTarget) {
        MH_DisableHook(Detail::g_hookTarget);
        Sleep(50);
        MH_RemoveHook(Detail::g_hookTarget);
    }
    Detail::g_hookTarget = nullptr;
    Detail::g_original = nullptr;
}

inline bool IsInstalled() {
    return Detail::g_installed.load(std::memory_order_acquire);
}

inline ULONGLONG SuppressedCount() {
    return Detail::g_suppressedCount.load(std::memory_order_relaxed);
}

inline unsigned ScanHitCount() {
    return Detail::g_scanHits.load(std::memory_order_relaxed);
}

inline bool TestReadMsvcString(const void* obj, char* out, size_t cap) {
    return Detail::TryReadMsvcString(obj, out, cap);
}

}
