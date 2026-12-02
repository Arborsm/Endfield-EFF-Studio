#ifndef PLUGINS_EFF_MOD_SWITCHER_SRC_SWITCHER_UI_H_
#define PLUGINS_EFF_MOD_SWITCHER_SRC_SWITCHER_UI_H_

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <windowsx.h>
#include <objidl.h>
#include <gdiplus.h>

#include <filesystem>
#include <map>
#include <string>
#include <utility>
#include <vector>

#include "switcher_core.h"

#pragma comment(lib, "gdiplus.lib")
#pragma comment(lib, "user32.lib")
#pragma comment(lib, "gdi32.lib")
#pragma comment(lib, "ole32.lib")

namespace SwitcherUI {

// Dev-only: when non-empty, the next Render() also writes the frame to this PNG path.
std::wstring& DevScreenshotPath();

struct HitRect {
  Gdiplus::RectF rect;
  // 1=close, 2=globalToggle, 3=refresh, 4=reload, 5=charItem, 6=origSkin,
  // 7=modCard, 8=blockHotkeysToggle, 9=previewZoom, 10=switchChip,
  // 11=lightboxClose, 12=sliderTrack
  int kind = 0;
  int index = -1;
  std::string charKey;
  std::wstring folderName;
};

struct ChipLayout {
  int switchIdx = 0;
  float relX = 0.0f;
  float relY = 0.0f;
  float w = 0.0f;
  float h = 26.0f;
  std::wstring title;
  std::wstring badge;
  bool isOn = false;
};

class OverlayWindow {
 public:
  static constexpr int kW = 980;
  static constexpr int kH = 650;
  static constexpr int kHeaderH = 54;
  static constexpr int kStatusH = 34;
  static constexpr int kLeftW = 216;
  static constexpr int kCharRowH = 44;
  static constexpr int kCardCols = 3;
  static constexpr float kCardGap = 12.0f;
  static constexpr float kCardImgH = 166.0f;
  static constexpr float kCardFootH = 92.0f;
  static constexpr float kCardH = kCardImgH + kCardFootH;

  SwitcherCore::Manager* mgr = nullptr;
  HWND hwnd = nullptr;
  bool visible = false;
  std::string selectedCharKey;
  int leftScroll = 0;
  int rightScroll = 0;
  int hoverHitIdx = -1;
  std::vector<HitRect> hits;

  // Preview lightbox state
  fs::path lightboxPath;
  std::wstring lightboxTitle;

  // Window dragging state
  bool dragging = false;
  POINT dragStartScreen{};
  RECT dragStartWin{};

  // Slider dragging state: track rect snapshot + target identity so hit list
  // rebuilds during re-render cannot break an in-progress drag.
  bool sliderDragging = false;
  Gdiplus::RectF sliderTrackRect{};
  std::string sliderCharKey;
  std::wstring sliderFolderName;
  int sliderIdx = -1;

  ULONG_PTR gdipToken = 0;
  std::map<std::string, Gdiplus::Bitmap*> avatarCache;
  std::map<std::wstring, Gdiplus::Bitmap*> previewCache;

  // Load an image into a standalone memory Bitmap (scaled down to <= maxDim)
  // so zero OS file handles remain open against mod folders during folder moves.
  static Gdiplus::Bitmap* LoadBitmapUnlocked(const fs::path& filePath, UINT maxDim);

  Gdiplus::Bitmap* GetAvatarBitmap(const std::string& charKey);

  Gdiplus::Bitmap* GetPreviewBitmap(const fs::path& previewPath);

  void ClearImageCaches();

  static void AddTopRoundedPath(Gdiplus::GraphicsPath& path, float x, float y, float w, float h,
                                float r);

  static void DrawAvatar(Gdiplus::Graphics& g, Gdiplus::Bitmap* bmp, const wchar_t* fallbackChar,
                         float x, float y, float sz, float radius, Gdiplus::Color ringColor,
                         bool activeDot);

  // Full-bleed card hero cover image (top-rounded corners, upper-center crop)
  static void DrawCardCover(Gdiplus::Graphics& g, Gdiplus::Bitmap* bmp, float x, float y, float w,
                            float h, float topRadius);

  static std::pair<std::wstring, bool> FormatSwitchBadge(const SwitcherCore::SwitchEntry& sw);

  static float LayoutSwitchChips(Gdiplus::Graphics& g, Gdiplus::Font& fChip, Gdiplus::Font& fBadge,
                                 const SwitcherCore::ModEntry& m, bool showKeyHints, float maxRowW,
                                 std::vector<ChipLayout>& outChips);

  static Gdiplus::RectF ClipRectVert(const Gdiplus::RectF& r, float minY, float maxY);

  bool Create(SwitcherCore::Manager* manager, bool showNow = false);

  void Destroy();

  void SetVisible(bool show);

  void Toggle();

  void OpenLightboxForMod(const std::string& charKey, const std::wstring& folderName);

  void EnsureValidSelection();

  static void AddRoundedPath(Gdiplus::GraphicsPath& path, float x, float y, float w, float h,
                             float r);

  static void FillRoundRect(Gdiplus::Graphics& g, const Gdiplus::Brush& br, float x, float y,
                            float w, float h, float r);

  static void DrawRoundRect(Gdiplus::Graphics& g, const Gdiplus::Pen& pen, float x, float y,
                            float w, float h, float r);

  void Render();

 private:
  int HitTest(float x, float y) const;

  static LRESULT CALLBACK StaticWndProc(HWND h, UINT msg, WPARAM wp, LPARAM lp);

  LRESULT WndProc(HWND h, UINT msg, WPARAM wp, LPARAM lp);
};

}  // namespace SwitcherUI

#endif  // PLUGINS_EFF_MOD_SWITCHER_SRC_SWITCHER_UI_H_
