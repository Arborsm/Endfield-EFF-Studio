#ifndef PLUGINS_EFF_MOD_SWITCHER_SRC_APPLEPIE_MGR_H_
#define PLUGINS_EFF_MOD_SWITCHER_SRC_APPLEPIE_MGR_H_

#include <cstdint>

#define APPLEPIE_PLUGIN_API_VERSION 1

#ifdef APPLEPIE_PLUGIN_IMPL
#define APPLEPIE_PLUGIN_EXPORT extern "C" __declspec(dllexport)
#else
#define APPLEPIE_PLUGIN_EXPORT extern "C" __declspec(dllimport)
#endif

struct AP_PluginInfo {
  int apiVersion;
  const char* id;
  const char* displayName;
  const char* description;
  const char* configFile;
  bool supportsHotDisable;
};

struct AP_HotkeyInfo {
  const char* name;
  const char* configKey;
  int currentVK;
};

#endif  // PLUGINS_EFF_MOD_SWITCHER_SRC_APPLEPIE_MGR_H_
