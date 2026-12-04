#include "eff_control_api.h"

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <bcrypt.h>

#include <algorithm>
#include <system_error>

namespace fs = std::filesystem;

namespace EffControlApi {

FnSetModControlValue SetValueFn() {
  HMODULE hEff = GetModuleHandleW(L"eff.dll");
  if (!hEff) return nullptr;
  return reinterpret_cast<FnSetModControlValue>(GetProcAddress(hEff, "EFF_SetModControlValue"));
}

FnInvokeModBinding InvokeBindingFn() {
  HMODULE hEff = GetModuleHandleW(L"eff.dll");
  if (!hEff) return nullptr;
  return reinterpret_cast<FnInvokeModBinding>(GetProcAddress(hEff, "EFF_InvokeModBinding"));
}

bool Available() { return SetValueFn() != nullptr && InvokeBindingFn() != nullptr; }

std::string Sha256Hex(const unsigned char* data, size_t size) {
  BCRYPT_ALG_HANDLE alg = nullptr;
  BCRYPT_HASH_HANDLE hash = nullptr;
  unsigned char digest[32]{};
  if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) {
    return {};
  }
  NTSTATUS status = BCryptCreateHash(alg, &hash, nullptr, 0, nullptr, 0, 0);
  if (status >= 0 && size) {
    status = BCryptHashData(hash, const_cast<unsigned char*>(data), static_cast<ULONG>(size), 0);
  }
  if (status >= 0) {
    status = BCryptFinishHash(hash, digest, sizeof(digest), 0);
  }
  if (hash) BCryptDestroyHash(hash);
  BCryptCloseAlgorithmProvider(alg, 0);
  if (status < 0) return {};
  static constexpr char kDigits[] = "0123456789ABCDEF";
  std::string out;
  out.reserve(64);
  for (unsigned char b : digest) {
    out.push_back(kDigits[b >> 4]);
    out.push_back(kDigits[b & 15]);
  }
  return out;
}

std::string InstanceIdFromNormalizedPath(const std::string& authorId,
                                         const std::string& normalizedPath) {
  return authorId + "_INSTANCE_" +
         Sha256Hex(reinterpret_cast<const unsigned char*>(normalizedPath.data()),
                   normalizedPath.size());
}

std::string NormalizeCanonicalPath(const fs::path& root) {
  std::error_code ec;
  fs::path p = fs::weakly_canonical(root, ec);
  if (ec) p = fs::absolute(root, ec);
  std::string s = p.u8string();
  std::replace(s.begin(), s.end(), '\\', '/');
  for (char& c : s) {
    if (c >= 'A' && c <= 'Z') c = static_cast<char>(c - 'A' + 'a');
  }
  return s;
}

std::string InstalledInstanceId(const std::string& authorId, const fs::path& root) {
  if (authorId.empty()) return {};
  return InstanceIdFromNormalizedPath(authorId, NormalizeCanonicalPath(root));
}

}  // namespace EffControlApi
