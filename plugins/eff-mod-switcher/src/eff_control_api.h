#pragma once
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>

#include <algorithm>
#include <filesystem>
#include <string>

namespace fs = std::filesystem;

// Official EFF control API client (v2.0.19+).
//
// v2.0.19 absorbed the targeted-control PR into the unified animation runtime:
// eff.dll exports EFF_InvokeModBinding / EFF_SetModControlValue, both draining
// through the upstream thread-safe panel queue with declaration and range
// validation. They are callable from any thread — no hooks, no capture, no
// ABI layout assumptions. Older eff.dll builds without these exports are not
// supported by this plugin revision.
namespace EffControlApi {

using FnSetModControlValue = bool (*)(const char*, const char*, double, const char*);
using FnInvokeModBinding   = bool (*)(const char*, const char*, const char*);

// Probed per call (cheap): eff.dll may finish loading after this plugin.
inline FnSetModControlValue SetValueFn() {
    HMODULE hEff = GetModuleHandleW(L"eff.dll");
    if (!hEff) return nullptr;
    return reinterpret_cast<FnSetModControlValue>(GetProcAddress(hEff, "EFF_SetModControlValue"));
}

inline FnInvokeModBinding InvokeBindingFn() {
    HMODULE hEff = GetModuleHandleW(L"eff.dll");
    if (!hEff) return nullptr;
    return reinterpret_cast<FnInvokeModBinding>(GetProcAddress(hEff, "EFF_InvokeModBinding"));
}

inline bool Available() {
    return SetValueFn() != nullptr && InvokeBindingFn() != nullptr;
}

// ---- Instance id algorithm (must match upstream InstalledInstanceId) ----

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

} // namespace EffControlApi
