#pragma once
#define NOMINMAX
#include <windows.h>
#include <windowsx.h>
#include <objidl.h>
#include <gdiplus.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <map>
#include <string>
#include <vector>

#include "switcher_core.h"

#pragma comment(lib, "gdiplus.lib")
#pragma comment(lib, "user32.lib")
#pragma comment(lib, "gdi32.lib")
#pragma comment(lib, "ole32.lib")

namespace SwitcherUI {

// Dev-only: when set, the next Render() also writes the frame to this PNG path.
extern std::wstring g_devScreenshotPath;


using namespace Gdiplus;

struct HitRect {
    RectF        rect;
    int          kind = 0; // 1=close, 2=globalToggle, 3=refresh, 4=reload, 5=charItem, 6=origSkin,
                           // 7=modCard, 8=blockHotkeysToggle, 9=previewZoom, 10=switchChip, 11=lightboxClose
    int          index = -1;
    std::string  charKey;
    std::wstring folderName;
};

struct ChipLayout {
    int          switchIdx = 0;
    float        relX = 0.0f;
    float        relY = 0.0f;
    float        w = 0.0f;
    float        h = 26.0f;
    std::wstring title;
    std::wstring badge;
    bool         isOn = false;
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
    HWND        hwnd = nullptr;
    bool        visible = false;
    std::string selectedCharKey;
    int         leftScroll = 0;
    int         rightScroll = 0;
    int         hoverHitIdx = -1;
    std::vector<HitRect> hits;

    // Preview lightbox state
    fs::path     lightboxPath;
    std::wstring lightboxTitle;

    // Window dragging state
    bool        dragging = false;
    POINT       dragStartScreen{};
    RECT        dragStartWin{};

    // Slider dragging state: track rect snapshot + target identity so hit list
    // rebuilds during re-render cannot break an in-progress drag.
    bool        sliderDragging = false;
    RectF       sliderTrackRect{};
    std::string sliderCharKey;
    std::wstring sliderFolderName;
    int         sliderIdx = -1;

    ULONG_PTR   gdipToken = 0;
    std::map<std::string, Bitmap*>  avatarCache;
    std::map<std::wstring, Bitmap*> previewCache;

    // Load an image into a standalone memory Bitmap (scaled down to <= maxDim)
    // so zero OS file handles remain open against mod folders during folder moves.
    static Bitmap* LoadBitmapUnlocked(const fs::path& filePath, UINT maxDim);

    Bitmap* GetAvatarBitmap(const std::string& charKey);

    Bitmap* GetPreviewBitmap(const fs::path& previewPath);

    void ClearImageCaches();

    static void AddTopRoundedPath(GraphicsPath& path, float x, float y, float w, float h, float r);

    static void DrawAvatar(Graphics& g, Bitmap* bmp, const wchar_t* fallbackChar,
                           float x, float y, float sz, float radius, Color ringColor, bool activeDot) {
        GraphicsState st = g.Save();
        GraphicsPath clip;
        AddRoundedPath(clip, x, y, sz, sz, radius);
        g.SetClip(&clip, CombineModeIntersect);

        SolidBrush bg(Color(255, 28, 34, 46));
        g.FillRectangle(&bg, x, y, sz, sz);

        if (bmp) {
            g.SetInterpolationMode(InterpolationModeHighQualityBicubic);
            g.DrawImage(bmp, RectF(x, y, sz, sz));
        } else {
            FontFamily ff(L"Microsoft YaHei UI");
            Font f(&ff, sz * 0.48f, FontStyleBold, UnitPixel);
            StringFormat sf;
            sf.SetAlignment(StringAlignmentCenter);
            sf.SetLineAlignment(StringAlignmentCenter);
            SolidBrush fg(Color(255, 203, 213, 225));
            wchar_t ch[2] = { (fallbackChar && fallbackChar[0]) ? fallbackChar[0] : L'?', L'\0' };
            g.DrawString(ch, 1, &f, RectF(x, y, sz, sz), &sf, &fg);
        }
        g.Restore(st);

        Pen ringPen(ringColor, 1.4f);
        DrawRoundRect(g, ringPen, x, y, sz, sz, radius);

        if (activeDot) {
            SolidBrush outer(Color(255, 19, 22, 29));
            SolidBrush dot(Color(255, 74, 222, 128));
            g.FillEllipse(&outer, x + sz - 9.0f, y + sz - 9.0f, 10.0f, 10.0f);
            g.FillEllipse(&dot, x + sz - 7.5f, y + sz - 7.5f, 7.0f, 7.0f);
        }
    }

    // Full-bleed card hero cover image (top-rounded corners, upper-center crop)
    static void DrawCardCover(Graphics& g, Bitmap* bmp, float x, float y, float w, float h, float topRadius);

    static std::pair<std::wstring, bool> FormatSwitchBadge(const SwitcherCore::SwitchEntry& sw);

    static float LayoutSwitchChips(Graphics& g, Font& fChip, Font& fBadge,
                                   const SwitcherCore::ModEntry& m, bool showKeyHints,
                                   float maxRowW, std::vector<ChipLayout>& outChips) {
        outChips.clear();
        if (!m.active || m.switches.empty()) return 0.0f;

        constexpr float kChipH = 27.0f;
        constexpr float kGapX = 7.0f;
        constexpr float kGapY = 7.0f;
        StringFormat sfMeasure(StringFormatFlagsMeasureTrailingSpaces | StringFormatFlagsNoWrap);

        float cx = 0.0f;
        float cy = 0.0f;
        for (size_t j = 0; j < m.switches.size(); ++j) {
            const auto& sw = m.switches[j];
            auto [badge, isOn] = FormatSwitchBadge(sw);
            std::wstring title = sw.label;
            if (showKeyHints && !sw.keyExpr.empty()) {
                title += L" [" + SwitcherCore::Utf8ToWide(sw.keyExpr) + L"]";
            }

            RectF tb{}, bb{};
            g.MeasureString(title.c_str(), -1, &fChip, PointF(0, 0), &sfMeasure, &tb);
            g.MeasureString(badge.c_str(), -1, &fBadge, PointF(0, 0), &sfMeasure, &bb);
            float chipW = 14.0f + tb.Width + 10.0f + std::max(26.0f, bb.Width + 10.0f) + 8.0f;
            chipW = std::clamp(chipW, 96.0f, std::min(300.0f, maxRowW));

            if (cx > 0.0f && cx + chipW > maxRowW) {
                cx = 0.0f;
                cy += kChipH + kGapY;
            }
            outChips.push_back({ static_cast<int>(j), cx, cy, chipW, kChipH, title, badge, isOn });
            cx += chipW + kGapX;
        }
        // Drawer header (30px) + rows + bottom padding (12px)
        return 30.0f + cy + kChipH + 12.0f;
    }

    static RectF ClipRectVert(const RectF& r, float minY, float maxY);

    bool Create(SwitcherCore::Manager* manager, bool showNow = false);

    void Destroy();

    void SetVisible(bool show);

    void Toggle() { SetVisible(!visible); }

    void OpenLightboxForMod(const std::string& charKey, const std::wstring& folderName);

    void EnsureValidSelection();

    static void AddRoundedPath(GraphicsPath& path, float x, float y, float w, float h, float r);

    static void FillRoundRect(Graphics& g, const Brush& br, float x, float y, float w, float h, float r);

    static void DrawRoundRect(Graphics& g, const Pen& pen, float x, float y, float w, float h, float r);

    void Render();

private:
    int HitTest(float x, float y) const;

    static LRESULT CALLBACK StaticWndProc(HWND h, UINT msg, WPARAM wp, LPARAM lp);

    LRESULT WndProc(HWND h, UINT msg, WPARAM wp, LPARAM lp);
};

} // namespace SwitcherUI
