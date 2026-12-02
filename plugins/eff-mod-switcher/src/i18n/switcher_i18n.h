#ifndef PLUGINS_EFF_MOD_SWITCHER_SRC_I18N_SWITCHER_I18N_H_
#define PLUGINS_EFF_MOD_SWITCHER_SRC_I18N_SWITCHER_I18N_H_

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include <atomic>
#include <string>
#include <utility>
#include <vector>

namespace SwitcherI18n {

enum class Language {
  ZhCN = 1,
  EnUS = 2,
};

// 0 means auto/unset. INI explicit language has priority over the host-provided
// AP_SetLanguage value; both override system UI locale detection.
inline std::atomic<int> g_configLanguage{0};
inline std::atomic<int> g_hostLanguage{0};

inline std::string LowerAscii(std::string s) {
  for (char& c : s) {
    if (c >= 'A' && c <= 'Z') c = static_cast<char>(c - 'A' + 'a');
  }
  return s;
}

inline int NormalizeLanguageCode(const char* code) {
  if (!code || !*code) return 0;
  std::string s = LowerAscii(code);
  for (char& c : s) {
    if (c == '_') c = '-';
  }
  while (!s.empty() && (s.front() == ' ' || s.front() == '\t')) {
    s.erase(s.begin());
  }
  while (!s.empty() &&
         (s.back() == ' ' || s.back() == '\t' || s.back() == '\r' || s.back() == '\n')) {
    s.pop_back();
  }
  if (s == "auto" || s == "system") return 0;
  if (s.rfind("zh", 0) == 0) return static_cast<int>(Language::ZhCN);
  if (s.rfind("en", 0) == 0) return static_cast<int>(Language::EnUS);
  return 0;
}

inline Language SystemLanguage() {
  const LANGID id = GetUserDefaultUILanguage();
  if (PRIMARYLANGID(id) == LANG_ENGLISH) return Language::EnUS;
  if (PRIMARYLANGID(id) == LANG_CHINESE) return Language::ZhCN;
  return Language::ZhCN;
}

inline void SetConfiguredLanguage(const char* code) {
  g_configLanguage.store(NormalizeLanguageCode(code));
}

inline void SetHostLanguage(const char* code) { g_hostLanguage.store(NormalizeLanguageCode(code)); }

inline Language CurrentLanguage() {
  const int configured = g_configLanguage.load();
  if (configured != 0) return static_cast<Language>(configured);
  const int host = g_hostLanguage.load();
  if (host != 0) return static_cast<Language>(host);
  return SystemLanguage();
}

inline std::wstring Utf8ToWide(const char* text) {
  if (!text || !*text) return {};
  int len = MultiByteToWideChar(CP_UTF8, 0, text, -1, nullptr, 0);
  if (len <= 1) return {};
  std::wstring out(static_cast<size_t>(len - 1), L'\0');
  MultiByteToWideChar(CP_UTF8, 0, text, -1, out.data(), len);
  return out;
}

struct MessageEntry {
  const char* key;
  const char* zhCN;
  const char* enUS;
};

static constexpr MessageEntry kCatalog[] = {
#include "generated/switcher_catalog.inc"
};

inline const char* NarrowText(const char* key) {
  const Language lang = CurrentLanguage();
  for (const auto& entry : kCatalog) {
    if (std::string(entry.key) == key) {
      return lang == Language::EnUS ? entry.enUS : entry.zhCN;
    }
  }
  return key;
}

inline std::wstring tr(const char* key) { return Utf8ToWide(NarrowText(key)); }

inline std::wstring trf(const char* key,
                        const std::vector<std::pair<std::wstring, std::wstring>>& params) {
  std::wstring out = tr(key);
  for (const auto& [name, value] : params) {
    const std::wstring needle = L"{" + name + L"}";
    size_t pos = 0;
    while ((pos = out.find(needle, pos)) != std::wstring::npos) {
      out.replace(pos, needle.size(), value);
      pos += value.size();
    }
  }
  return out;
}

}  // namespace SwitcherI18n

#endif  // PLUGINS_EFF_MOD_SWITCHER_SRC_I18N_SWITCHER_I18N_H_
