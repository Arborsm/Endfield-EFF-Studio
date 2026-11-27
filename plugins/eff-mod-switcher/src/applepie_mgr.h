#pragma once
#include <cstdint>

#define APPLEPIE_PLUGIN_API_VERSION 1

#ifdef APPLEPIE_PLUGIN_IMPL
  #define APPLEPIE_PLUGIN_EXPORT extern "C" __declspec(dllexport)
#else
  #define APPLEPIE_PLUGIN_EXPORT extern "C" __declspec(dllimport)
#endif

struct AP_PluginInfo {
    int         apiVersion;
    const char* id;
    const char* displayName;
    const char* description;
    const char* configFile;
    bool        supportsHotDisable;
};

struct AP_HotkeyInfo {
    const char* name;
    const char* configKey;
    int         currentVK;
};
