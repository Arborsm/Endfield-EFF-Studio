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

    ULONG_PTR   gdipToken = 0;
    std::map<std::string, Bitmap*>  avatarCache;
    std::map<std::wstring, Bitmap*> previewCache;

    // Load an image into a standalone memory Bitmap (scaled down to <= maxDim)
    // so zero OS file handles remain open against mod folders during folder moves.
    static Bitmap* LoadBitmapUnlocked(const fs::path& filePath, UINT maxDim) {
        std::ifstream ifs(filePath, std::ios::binary | std::ios::ate);
        if (!ifs) return nullptr;
        std::streamoff sz = ifs.tellg();
        if (sz <= 0 || sz > 32 * 1024 * 1024) return nullptr;
        ifs.seekg(0, std::ios::beg);
        HGLOBAL hMem = GlobalAlloc(GMEM_MOVEABLE, static_cast<SIZE_T>(sz));
        if (!hMem) return nullptr;
        void* dst = GlobalLock(hMem);
        if (!dst) {
            GlobalFree(hMem);
            return nullptr;
        }
        bool okRead = static_cast<bool>(ifs.read(reinterpret_cast<char*>(dst), sz));
        GlobalUnlock(hMem);
        ifs.close();
        if (!okRead) {
            GlobalFree(hMem);
            return nullptr;
        }
        IStream* stream = nullptr;
        if (FAILED(CreateStreamOnHGlobal(hMem, TRUE, &stream)) || !stream) {
            GlobalFree(hMem);
            return nullptr;
        }
        Bitmap* decoded = Bitmap::FromStream(stream, FALSE);
        Bitmap* copy = nullptr;
        if (decoded && decoded->GetLastStatus() == Ok) {
            UINT srcW = decoded->GetWidth();
            UINT srcH = decoded->GetHeight();
            if (srcW > 0 && srcH > 0) {
                UINT dstW = srcW;
                UINT dstH = srcH;
                if (maxDim > 0 && (srcW > maxDim || srcH > maxDim)) {
                    double scale = static_cast<double>(maxDim) / static_cast<double>(std::max(srcW, srcH));
                    dstW = std::max<UINT>(1, static_cast<UINT>(std::lround(srcW * scale)));
                    dstH = std::max<UINT>(1, static_cast<UINT>(std::lround(srcH * scale)));
                }
                copy = new Bitmap(static_cast<INT>(dstW), static_cast<INT>(dstH), PixelFormat32bppPARGB);
                if (copy->GetLastStatus() == Ok) {
                    Graphics cg(copy);
                    cg.SetInterpolationMode(InterpolationModeHighQualityBicubic);
                    cg.SetPixelOffsetMode(PixelOffsetModeHalf);
                    cg.DrawImage(decoded, Rect(0, 0, static_cast<INT>(dstW), static_cast<INT>(dstH)));
                } else {
                    delete copy;
                    copy = nullptr;
                }
            }
        }
        delete decoded;
        stream->Release();
        return copy;
    }

    Bitmap* GetAvatarBitmap(const std::string& charKey) {
        if (charKey.empty() || charKey == "other" || !mgr) return nullptr;
        auto it = avatarCache.find(charKey);
        if (it != avatarCache.end()) return it->second;
        fs::path iconPath = mgr->pluginDir / L"eff_mod_switcher_icons" / (SwitcherCore::Utf8ToWide(charKey) + L".png");
        Bitmap* bmp = nullptr;
        std::error_code ec;
        if (fs::is_regular_file(iconPath, ec)) {
            bmp = LoadBitmapUnlocked(iconPath, 128);
        }
        avatarCache[charKey] = bmp;
        return bmp;
    }

    Bitmap* GetPreviewBitmap(const fs::path& previewPath) {
        if (previewPath.empty()) return nullptr;
        std::wstring key = previewPath.wstring();
        auto it = previewCache.find(key);
        if (it != previewCache.end()) return it->second;
        Bitmap* bmp = nullptr;
        std::error_code ec;
        if (fs::is_regular_file(previewPath, ec)) {
            bmp = LoadBitmapUnlocked(previewPath, 960);
        }
        previewCache[key] = bmp;
        return bmp;
    }

    void ClearImageCaches() {
        for (auto& kv : avatarCache) delete kv.second;
        avatarCache.clear();
        for (auto& kv : previewCache) delete kv.second;
        previewCache.clear();
    }

    static void AddTopRoundedPath(GraphicsPath& path, float x, float y, float w, float h, float r) {
        float d = r * 2.0f;
        path.AddArc(x, y, d, d, 180.0f, 90.0f);
        path.AddArc(x + w - d, y, d, d, 270.0f, 90.0f);
        path.AddLine(x + w, y + r, x + w, y + h);
        path.AddLine(x + w, y + h, x, y + h);
        path.AddLine(x, y + h, x, y + r);
        path.CloseFigure();
    }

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
    static void DrawCardCover(Graphics& g, Bitmap* bmp, float x, float y, float w, float h, float topRadius) {
        GraphicsState st = g.Save();
        GraphicsPath clip;
        AddTopRoundedPath(clip, x, y, w, h, topRadius);
        g.SetClip(&clip, CombineModeIntersect);

        SolidBrush bg(Color(255, 18, 22, 31));
        g.FillRectangle(&bg, x, y, w, h);

        if (bmp && bmp->GetWidth() > 0 && bmp->GetHeight() > 0) {
            float iw = static_cast<float>(bmp->GetWidth());
            float ih = static_cast<float>(bmp->GetHeight());
            float srcAspect = iw / ih;
            float dstAspect = w / h;
            float sx = 0.0f, sy = 0.0f, sw = iw, sh = ih;
            if (srcAspect > dstAspect) {
                sw = ih * dstAspect;
                sx = (iw - sw) * 0.5f;
            } else {
                sh = iw / dstAspect;
                sy = (ih - sh) * 0.22f; // favor upper portion so character face/torso stay centered
            }
            g.SetInterpolationMode(InterpolationModeHighQualityBicubic);
            g.DrawImage(bmp, RectF(x, y, w, h), sx, sy, sw, sh, UnitPixel);

            // Subtle bottom gradient vignette for crisp edge transition into card footer
            LinearGradientBrush grad(PointF(x, y + h - 42.0f), PointF(x, y + h),
                                     Color(0, 18, 22, 31), Color(195, 18, 22, 31));
            g.FillRectangle(&grad, x, y + h - 42.0f, w, 42.0f);
        } else {
            // Subtle decorative diagonal grid placeholder
            SolidBrush phBg(Color(255, 22, 27, 38));
            g.FillRectangle(&phBg, x, y, w, h);
            FontFamily ff(L"Microsoft YaHei UI");
            Font f(&ff, 12.0f, FontStyleRegular, UnitPixel);
            StringFormat sf;
            sf.SetAlignment(StringAlignmentCenter);
            sf.SetLineAlignment(StringAlignmentCenter);
            SolidBrush fg(Color(255, 100, 116, 139));
            g.DrawString(SwitcherI18n::tr("overlay.no_preview").c_str(), -1, &f, RectF(x, y, w, h), &sf, &fg);
        }
        g.Restore(st);
    }

    static std::pair<std::wstring, bool> FormatSwitchBadge(const SwitcherCore::SwitchEntry& sw) {
        if (sw.values.size() == 2) {
            int a = sw.values[0], b = sw.values[1];
            if ((a == 0 && b == 1) || (a == 1 && b == 0)) {
                bool on = (sw.currentVal != 0);
                return { on ? SwitcherI18n::tr("common.on") : SwitcherI18n::tr("common.off"), on };
            }
            if ((a == -1 && b == 0) || (a == 0 && b == -1)) {
                bool on = (sw.currentVal == 0);
                return { on ? SwitcherI18n::tr("common.on") : SwitcherI18n::tr("common.off"), on };
            }
        }
        if (sw.values.size() >= 2) {
            auto it = std::find(sw.values.begin(), sw.values.end(), sw.currentVal);
            if (it != sw.values.end()) {
                size_t idx = static_cast<size_t>(std::distance(sw.values.begin(), it)) + 1;
                std::wstring badge = std::to_wstring(idx) + L"/" + std::to_wstring(sw.values.size());
                return { badge, sw.currentVal != sw.defaultVal };
            }
        }
        return { std::to_wstring(sw.currentVal), sw.currentVal != sw.defaultVal };
    }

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

    static RectF ClipRectVert(const RectF& r, float minY, float maxY) {
        RectF out = r;
        if (out.Y < minY) {
            out.Height -= (minY - out.Y);
            out.Y = minY;
        }
        if (out.Y + out.Height > maxY) {
            out.Height = maxY - out.Y;
        }
        return out;
    }

    bool Create(SwitcherCore::Manager* manager, bool showNow = false) {
        mgr = manager;
        GdiplusStartupInput gsi;
        GdiplusStartup(&gdipToken, &gsi, nullptr);

        WNDCLASSEXW wc{};
        wc.cbSize = sizeof(wc);
        wc.lpfnWndProc = StaticWndProc;
        wc.hInstance = GetModuleHandleW(nullptr);
        wc.hCursor = LoadCursorW(nullptr, MAKEINTRESOURCEW(32512));
        wc.lpszClassName = L"EffModSwitcherOverlayClass";
        RegisterClassExW(&wc);

        int sx = GetSystemMetrics(SM_CXSCREEN);
        int sy = GetSystemMetrics(SM_CYSCREEN);
        int px = std::max(40, (sx - kW) / 2);
        int py = std::max(40, (sy - kH) / 2);

        hwnd = CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED,
            wc.lpszClassName,
            SwitcherI18n::tr("overlay.title").c_str(),
            WS_POPUP,
            px, py, kW, kH,
            nullptr, nullptr, wc.hInstance, this
        );
        if (!hwnd) return false;

        EnsureValidSelection();
        Render();
        if (showNow) SetVisible(true);
        return true;
    }

    void Destroy() {
        ClearImageCaches();
        if (hwnd) {
            DestroyWindow(hwnd);
            hwnd = nullptr;
        }
        if (gdipToken) {
            GdiplusShutdown(gdipToken);
            gdipToken = 0;
        }
    }

    void SetVisible(bool show) {
        if (!hwnd) return;
        visible = show;
        if (show) {
            lightboxPath.clear();
            lightboxTitle.clear();
            mgr->Refresh();
            EnsureValidSelection();
            ClipCursor(nullptr);
            while (ShowCursor(TRUE) < 0) {}
            Render();
            ShowWindow(hwnd, SW_SHOW);
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW);
            SetForegroundWindow(hwnd);
        } else {
            lightboxPath.clear();
            lightboxTitle.clear();
            ShowWindow(hwnd, SW_HIDE);
        }
    }

    void Toggle() { SetVisible(!visible); }

    void OpenLightboxForMod(const std::string& charKey, const std::wstring& folderName) {
        fs::path foundPath;
        std::wstring foundTitle;
        {
            std::lock_guard<std::mutex> lk(mgr->mtx);
            for (const auto& g : mgr->groups) {
                if (g.charKey != charKey) continue;
                for (const auto& m : g.mods) {
                    if (m.folderName == folderName && !m.previewPath.empty()) {
                        foundPath = m.previewPath;
                        foundTitle = m.displayName;
                        break;
                    }
                }
            }
        }
        if (!foundPath.empty()) {
            lightboxPath = std::move(foundPath);
            lightboxTitle = std::move(foundTitle);
            Render();
        }
    }

    void EnsureValidSelection() {
        std::lock_guard<std::mutex> lk(mgr->mtx);
        if (mgr->groups.empty()) {
            selectedCharKey.clear();
            return;
        }
        for (const auto& g : mgr->groups) {
            if (g.charKey == selectedCharKey) return;
        }
        selectedCharKey = mgr->groups[0].charKey;
        rightScroll = 0;
    }

    static void AddRoundedPath(GraphicsPath& path, float x, float y, float w, float h, float r) {
        float d = r * 2.0f;
        path.AddArc(x, y, d, d, 180.0f, 90.0f);
        path.AddArc(x + w - d, y, d, d, 270.0f, 90.0f);
        path.AddArc(x + w - d, y + h - d, d, d, 0.0f, 90.0f);
        path.AddArc(x, y + h - d, d, d, 90.0f, 90.0f);
        path.CloseFigure();
    }

    static void FillRoundRect(Graphics& g, const Brush& br, float x, float y, float w, float h, float r) {
        GraphicsPath p;
        AddRoundedPath(p, x, y, w, h, r);
        g.FillPath(&br, &p);
    }

    static void DrawRoundRect(Graphics& g, const Pen& pen, float x, float y, float w, float h, float r) {
        GraphicsPath p;
        AddRoundedPath(p, x, y, w, h, r);
        g.DrawPath(&pen, &p);
    }

    void Render() {
        if (!hwnd) return;

        std::vector<SwitcherCore::CharacterGroup> groups;
        bool suspended = false;
        bool blockHotkeys = true;
        std::wstring status;
        {
            std::lock_guard<std::mutex> lk(mgr->mtx);
            groups = mgr->groups;
            suspended = mgr->globalSuspended;
            blockHotkeys = mgr->blockModHotkeys;
            status = mgr->lastStatus;
        }

        BITMAPINFO bmi{};
        bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
        bmi.bmiHeader.biWidth = kW;
        bmi.bmiHeader.biHeight = -kH;
        bmi.bmiHeader.biPlanes = 1;
        bmi.bmiHeader.biBitCount = 32;
        bmi.bmiHeader.biCompression = BI_RGB;

        void* bits = nullptr;
        HDC screenDC = GetDC(nullptr);
        HDC memDC = CreateCompatibleDC(screenDC);
        HBITMAP dib = CreateDIBSection(screenDC, &bmi, DIB_RGB_COLORS, &bits, nullptr, 0);
        HGDIOBJ oldBmp = SelectObject(memDC, dib);

        hits.clear();

        {
            Graphics g(memDC);
            g.SetSmoothingMode(SmoothingModeAntiAlias);
            g.SetTextRenderingHint(TextRenderingHintAntiAliasGridFit);
            g.Clear(Color(0, 0, 0, 0));

            FontFamily fontFam(L"Microsoft YaHei UI");
            Font fTitle(&fontFam, 13.5f, FontStyleBold, UnitPixel);
            Font fSub(&fontFam, 11.0f, FontStyleRegular, UnitPixel);
            Font fBody(&fontFam, 12.5f, FontStyleRegular, UnitPixel);
            Font fBodyBold(&fontFam, 12.5f, FontStyleBold, UnitPixel);
            Font fCardTitle(&fontFam, 12.0f, FontStyleBold, UnitPixel);
            Font fBtn(&fontFam, 11.5f, FontStyleBold, UnitPixel);
            Font fChip(&fontFam, 11.5f, FontStyleRegular, UnitPixel);
            Font fBadge(&fontFam, 10.5f, FontStyleBold, UnitPixel);

            StringFormat fmtLeft;
            fmtLeft.SetAlignment(StringAlignmentNear);
            fmtLeft.SetLineAlignment(StringAlignmentCenter);
            fmtLeft.SetTrimming(StringTrimmingEllipsisCharacter);
            fmtLeft.SetFormatFlags(StringFormatFlagsNoWrap);

            StringFormat fmtRight;
            fmtRight.SetAlignment(StringAlignmentFar);
            fmtRight.SetLineAlignment(StringAlignmentCenter);
            fmtRight.SetFormatFlags(StringFormatFlagsNoWrap);

            StringFormat fmtCenter;
            fmtCenter.SetAlignment(StringAlignmentCenter);
            fmtCenter.SetLineAlignment(StringAlignmentCenter);
            fmtCenter.SetFormatFlags(StringFormatFlagsNoWrap);

            // Main rounded dark panel
            SolidBrush bgMain(Color(250, 17, 20, 27));
            FillRoundRect(g, bgMain, 1, 1, kW - 2.0f, kH - 2.0f, 12.0f);

            GraphicsPath clipWin;
            AddRoundedPath(clipWin, 1, 1, kW - 2.0f, kH - 2.0f, 12.0f);
            g.SetClip(&clipWin);

            // Top Endfield gold accent stripe
            SolidBrush goldBar(Color(255, 242, 194, 0));
            g.FillRectangle(&goldBar, 0, 0, kW, 3);

            // Header bar background
            SolidBrush bgHeader(Color(255, 23, 27, 36));
            g.FillRectangle(&bgHeader, 0, 3, kW, kHeaderH - 3);
            Pen sepPen(Color(255, 42, 49, 64), 1.0f);
            g.DrawLine(&sepPen, 0, kHeaderH, kW, kHeaderH);

            SolidBrush txtLight(Color(255, 241, 245, 249));
            SolidBrush txtMuted(Color(255, 148, 163, 184));
            g.DrawString(SwitcherI18n::tr("overlay.title").c_str(), -1, &fTitle, RectF(18, 7, 260, 22), &fmtLeft, &txtLight);
            g.DrawString(SwitcherI18n::tr("overlay.subtitle").c_str(), -1, &fSub, RectF(18, 30, 200, 18), &fmtLeft, &txtMuted);

            auto addBtn = [&](float x, float y, float w, float h, const wchar_t* label, int kind, Color bg, Color fg, Color bd) {
                int idx = static_cast<int>(hits.size());
                RectF r(x, y, w, h);
                hits.push_back({ r, kind, -1, "", L"" });
                bool hov = (hoverHitIdx == idx && lightboxPath.empty());
                Color useBg = hov ? Color(bg.GetA(),
                    static_cast<BYTE>(std::min(255, bg.GetR() + 18)),
                    static_cast<BYTE>(std::min(255, bg.GetG() + 18)),
                    static_cast<BYTE>(std::min(255, bg.GetB() + 18))) : bg;
                SolidBrush b(useBg);
                Pen p(bd, 1.1f);
                FillRoundRect(g, b, r.X, r.Y, r.Width, r.Height, 6.0f);
                DrawRoundRect(g, p, r.X, r.Y, r.Width, r.Height, 6.0f);
                SolidBrush fb(fg);
                g.DrawString(label, -1, &fBtn, r, &fmtCenter, &fb);
            };

            // Header action buttons (right aligned)
            addBtn(kW - 40.0f,  13.0f, 28.0f,  28.0f, L"×",     1, Color(255, 40, 46, 60), Color(255, 226, 232, 240), Color(255, 58, 66, 86));
            addBtn(kW - 114.0f, 13.0f, 66.0f,  28.0f, SwitcherI18n::tr("overlay.reload").c_str(), 4, Color(255, 34, 42, 58), Color(255, 226, 232, 240), Color(255, 58, 70, 94));
            addBtn(kW - 174.0f, 13.0f, 52.0f,  28.0f, SwitcherI18n::tr("overlay.refresh").c_str(),   3, Color(255, 34, 42, 58), Color(255, 226, 232, 240), Color(255, 58, 70, 94));
            if (suspended) {
                addBtn(kW - 300.0f, 13.0f, 118.0f, 28.0f, SwitcherI18n::tr("overlay.restore_all").c_str(), 2, Color(255, 22, 163, 74), Color(255, 255, 255, 255), Color(255, 34, 197, 94));
            } else {
                addBtn(kW - 300.0f, 13.0f, 118.0f, 28.0f, SwitcherI18n::tr("overlay.suspend_all").c_str(), 2, Color(255, 185, 28, 28), Color(255, 255, 255, 255), Color(255, 239, 68, 68));
            }
            if (blockHotkeys) {
                addBtn(kW - 456.0f, 13.0f, 148.0f, 28.0f, SwitcherI18n::tr("overlay.hotkeys.blocked").c_str(), 8,
                       Color(255, 18, 56, 46), Color(255, 110, 231, 183), Color(255, 16, 185, 129));
            } else {
                addBtn(kW - 456.0f, 13.0f, 148.0f, 28.0f, SwitcherI18n::tr("overlay.hotkeys.native").c_str(), 8,
                       Color(255, 66, 45, 18), Color(255, 253, 224, 71), Color(255, 234, 179, 8));
            }

            // Body region
            float bodyTop = static_cast<float>(kHeaderH);
            float bodyH = static_cast<float>(kH - kHeaderH - kStatusH);

            // Left sidebar (Characters)
            SolidBrush bgLeft(Color(255, 14, 17, 23));
            g.FillRectangle(&bgLeft, 0.0f, bodyTop, static_cast<float>(kLeftW), bodyH);
            g.DrawLine(&sepPen, static_cast<float>(kLeftW), bodyTop, static_cast<float>(kLeftW), bodyTop + bodyH);

            g.DrawString(SwitcherI18n::tr("overlay.character_list").c_str(), -1, &fSub, RectF(14, bodyTop + 6, 110, 20), &fmtLeft, &txtMuted);
            std::wstring cntTxt = SwitcherI18n::trf("overlay.character_count", {{L"count", std::to_wstring(groups.size())}});
            g.DrawString(cntTxt.c_str(), -1, &fSub, RectF(kLeftW - 58.0f, bodyTop + 6, 46, 20), &fmtRight, &txtMuted);

            float leftListY = bodyTop + 28.0f;
            float leftListH = bodyH - 34.0f;
            int maxLeftScroll = std::max(0, static_cast<int>(groups.size()) * (kCharRowH + 4) - static_cast<int>(leftListH));
            leftScroll = std::clamp(leftScroll, 0, maxLeftScroll);

            Region leftClip(RectF(0.0f, leftListY, static_cast<float>(kLeftW), leftListH));
            g.SetClip(&leftClip, CombineModeIntersect);

            const SwitcherCore::CharacterGroup* selGroup = nullptr;
            for (size_t i = 0; i < groups.size(); ++i) {
                const auto& grp = groups[i];
                bool isSel = (grp.charKey == selectedCharKey);
                if (isSel) selGroup = &grp;

                float ry = leftListY + static_cast<float>(i) * (kCharRowH + 4) - static_cast<float>(leftScroll);
                if (ry + kCharRowH < leftListY || ry > leftListY + leftListH) continue;

                RectF r(10.0f, ry, kLeftW - 20.0f, static_cast<float>(kCharRowH));
                int hitIdx = static_cast<int>(hits.size());
                RectF clippedR = ClipRectVert(r, leftListY, leftListY + leftListH);
                if (clippedR.Height > 0.0f) {
                    hits.push_back({ clippedR, 5, static_cast<int>(i), grp.charKey, L"" });
                }
                bool hov = (hoverHitIdx == hitIdx && lightboxPath.empty());

                Color rowBg = isSel ? Color(255, 34, 48, 76) : (hov ? Color(255, 28, 33, 44) : Color(255, 21, 25, 34));
                Color rowBd = isSel ? Color(255, 59, 130, 246) : Color(255, 36, 42, 56);
                SolidBrush rb(rowBg);
                Pen rp(rowBd, isSel ? 1.5f : 1.0f);
                FillRoundRect(g, rb, r.X, r.Y, r.Width, r.Height, 7.0f);
                DrawRoundRect(g, rp, r.X, r.Y, r.Width, r.Height, 7.0f);

                Bitmap* avBmp = GetAvatarBitmap(grp.charKey);
                Color avRing = isSel ? Color(255, 242, 194, 0)
                                     : (grp.activeCount > 0 ? Color(255, 74, 222, 128) : Color(255, 62, 72, 92));
                DrawAvatar(g, avBmp, grp.charDisplay.c_str(), r.X + 7.0f, r.Y + 7.0f, 30.0f, 7.0f, avRing, grp.activeCount > 0);

                g.DrawString(grp.charDisplay.c_str(), -1, isSel ? &fBodyBold : &fBody,
                             RectF(r.X + 43.0f, r.Y, r.Width - 80.0f, r.Height), &fmtLeft, &txtLight);

                std::wstring badge = std::to_wstring(grp.mods.size());
                RectF brRect(r.X + r.Width - 34.0f, r.Y + 12.0f, 25.0f, 20.0f);
                SolidBrush badgeBg(isSel ? Color(255, 59, 130, 246) : Color(255, 36, 42, 56));
                FillRoundRect(g, badgeBg, brRect.X, brRect.Y, brRect.Width, brRect.Height, 9.0f);
                SolidBrush badgeFg(isSel ? Color(255, 255, 255, 255) : Color(255, 148, 163, 184));
                g.DrawString(badge.c_str(), -1, &fSub, brRect, &fmtCenter, &badgeFg);
            }

            // Reset clip to main window for right panel
            g.SetClip(&clipWin);

            float rx0 = static_cast<float>(kLeftW) + 14.0f;
            float rw = static_cast<float>(kW - kLeftW) - 28.0f;

            if (selGroup) {
                // Fixed right header: Character avatar + title + compact restore-original button on right
                Bitmap* hdrBmp = GetAvatarBitmap(selGroup->charKey);
                Color hdrRing = selGroup->activeCount > 0 ? Color(255, 74, 222, 128) : Color(255, 242, 194, 0);
                DrawAvatar(g, hdrBmp, selGroup->charDisplay.c_str(), rx0, bodyTop + 10.0f, 36.0f, 8.0f, hdrRing, selGroup->activeCount > 0);
                std::wstring rTitle = SwitcherI18n::trf("overlay.character_header", {
                                      {L"name", selGroup->charDisplay},
                                      {L"count", std::to_wstring(selGroup->mods.size())},
                                      {L"state", selGroup->activeCount > 0 ? SwitcherI18n::tr("overlay.state.enabled") : SwitcherI18n::tr("overlay.state.original")}
                                  });
                g.DrawString(rTitle.c_str(), -1, &fTitle, RectF(rx0 + 44.0f, bodyTop + 14.0f, rw - 220.0f, 26.0f), &fmtLeft, &txtLight);

                // Compact restore-original pill button aligned right in character header
                bool isOrigNow = (selGroup->activeCount == 0);
                RectF origRect(rx0 + rw - 166.0f, bodyTop + 13.0f, 166.0f, 30.0f);
                int origHit = static_cast<int>(hits.size());
                hits.push_back({ origRect, 6, -1, selGroup->charKey, L"" });
                bool origHov = (hoverHitIdx == origHit && lightboxPath.empty());
                SolidBrush ob(isOrigNow ? Color(255, 38, 46, 62) : (origHov ? Color(255, 62, 38, 42) : Color(255, 34, 38, 50)));
                Pen op(isOrigNow ? Color(255, 242, 194, 0) : Color(255, 84, 94, 116), isOrigNow ? 1.4f : 1.0f);
                FillRoundRect(g, ob, origRect.X, origRect.Y, origRect.Width, origRect.Height, 7.0f);
                DrawRoundRect(g, op, origRect.X, origRect.Y, origRect.Width, origRect.Height, 7.0f);
                SolidBrush origFg(isOrigNow ? Color(255, 250, 204, 21) : Color(255, 226, 232, 240));
                g.DrawString((isOrigNow ? SwitcherI18n::tr("overlay.original.current") : SwitcherI18n::tr("overlay.original.restore")).c_str(), -1, &fBtn, origRect, &fmtCenter, &origFg);

                // Scrollable 3-column visual card gallery
                float galleryY = bodyTop + 56.0f;
                float galleryH = bodyTop + bodyH - galleryY - 8.0f;
                float cardW = (rw - kCardGap * static_cast<float>(kCardCols - 1)) / static_cast<float>(kCardCols);

                // Pre-compute row layout: every row of <=3 cards, and if any card in that row is active with switches,
                // attach a full-width inline switch drawer directly beneath that row!
                struct RowBlock {
                    size_t startIdx = 0;
                    size_t endIdx = 0;
                    int    activeModIdx = -1; // index in selGroup->mods if active & has switches
                    float  drawerH = 0.0f;
                    std::vector<ChipLayout> chips;
                };
                std::vector<RowBlock> rows;
                float totalContentH = 0.0f;
                const size_t nMods = selGroup->mods.size();
                for (size_t i = 0; i < nMods; i += static_cast<size_t>(kCardCols)) {
                    RowBlock rb;
                    rb.startIdx = i;
                    rb.endIdx = std::min(nMods, i + static_cast<size_t>(kCardCols));
                    for (size_t k = rb.startIdx; k < rb.endIdx; ++k) {
                        const auto& m = selGroup->mods[k];
                        if (m.active && !m.switches.empty() && rb.activeModIdx < 0) {
                            rb.activeModIdx = static_cast<int>(k);
                            rb.drawerH = LayoutSwitchChips(g, fChip, fBadge, m, !blockHotkeys, rw - 24.0f, rb.chips);
                        }
                    }
                    totalContentH += kCardH + 12.0f;
                    if (rb.drawerH > 0.0f) totalContentH += rb.drawerH + 12.0f;
                    rows.push_back(std::move(rb));
                }

                int maxRightScroll = std::max(0, static_cast<int>(std::ceil(totalContentH)) - static_cast<int>(galleryH));
                rightScroll = std::clamp(rightScroll, 0, maxRightScroll);

                Region rightClip(RectF(rx0 - 2.0f, galleryY, rw + 4.0f, galleryH));
                g.SetClip(&rightClip, CombineModeIntersect);

                float curY = galleryY - static_cast<float>(rightScroll);
                for (const auto& rb : rows) {
                    float rowY = curY;
                    curY += kCardH + 12.0f;

                    // Render up to 3 visual cards in this row
                    if (rowY + kCardH >= galleryY && rowY <= galleryY + galleryH) {
                        for (size_t k = rb.startIdx; k < rb.endIdx; ++k) {
                            const auto& m = selGroup->mods[k];
                            size_t col = k - rb.startIdx;
                            float cx = rx0 + static_cast<float>(col) * (cardW + kCardGap);
                            RectF cardRect(cx, rowY, cardW, kCardH);

                            int cardHitIdx = static_cast<int>(hits.size());
                            RectF clippedCard = ClipRectVert(cardRect, galleryY, galleryY + galleryH);
                            if (clippedCard.Height > 0.0f) {
                                hits.push_back({ clippedCard, 7, static_cast<int>(k), selGroup->charKey, m.folderName });
                            }
                            bool cardHov = (hoverHitIdx == cardHitIdx && lightboxPath.empty());

                            // Card shell
                            Color cBg = m.active ? Color(255, 20, 40, 34) : (cardHov ? Color(255, 31, 38, 52) : Color(255, 24, 29, 40));
                            Color cBd = m.active ? Color(255, 34, 197, 94) : (cardHov ? Color(255, 59, 130, 246) : Color(255, 44, 52, 68));
                            SolidBrush cBr(cBg);
                            FillRoundRect(g, cBr, cardRect.X, cardRect.Y, cardRect.Width, cardRect.Height, 10.0f);

                            // Top hero cover image
                            Bitmap* prevBmp = GetPreviewBitmap(m.previewPath);
                            DrawCardCover(g, prevBmp, cardRect.X + 1.0f, cardRect.Y + 1.0f, cardRect.Width - 2.0f, kCardImgH, 9.0f);

                            // Floating top-left badge over cover (Active or Switch count)
                            if (m.active) {
                                RectF stPill(cardRect.X + 8.0f, cardRect.Y + 8.0f, 64.0f, 22.0f);
                                SolidBrush spBg(Color(232, 22, 163, 74));
                                FillRoundRect(g, spBg, stPill.X, stPill.Y, stPill.Width, stPill.Height, 11.0f);
                                SolidBrush spFg(Color(255, 255, 255, 255));
                                g.DrawString(SwitcherI18n::tr("overlay.active").c_str(), -1, &fBadge, stPill, &fmtCenter, &spFg);
                            } else if (m.switchCount > 0) {
                                std::wstring swTxt = SwitcherI18n::trf("overlay.switch_count", {{L"count", std::to_wstring(m.switchCount)}});
                                RectF stPill(cardRect.X + 8.0f, cardRect.Y + 8.0f, 54.0f, 22.0f);
                                SolidBrush spBg(Color(205, 15, 23, 42));
                                Pen spBd(Color(180, 71, 85, 105), 1.0f);
                                FillRoundRect(g, spBg, stPill.X, stPill.Y, stPill.Width, stPill.Height, 11.0f);
                                DrawRoundRect(g, spBd, stPill.X, stPill.Y, stPill.Width, stPill.Height, 11.0f);
                                SolidBrush spFg(Color(255, 226, 232, 240));
                                g.DrawString(swTxt.c_str(), -1, &fBadge, stPill, &fmtCenter, &spFg);
                            }

                            // Floating top-right zoom pill button when preview image exists (kind=9, pushed on top of card hit!)
                            if (prevBmp) {
                                RectF zRect(cardRect.X + cardRect.Width - 52.0f, cardRect.Y + 8.0f, 44.0f, 22.0f);
                                RectF clippedZ = ClipRectVert(zRect, galleryY, galleryY + galleryH);
                                bool zHov = false;
                                if (clippedZ.Height > 0.0f) {
                                    int zHit = static_cast<int>(hits.size());
                                    hits.push_back({ clippedZ, 9, static_cast<int>(k), selGroup->charKey, m.folderName });
                                    zHov = (hoverHitIdx == zHit && lightboxPath.empty());
                                }
                                SolidBrush zBg(zHov ? Color(240, 242, 194, 0) : Color(205, 15, 23, 42));
                                Pen zBd(zHov ? Color(255, 250, 204, 21) : Color(180, 100, 116, 139), 1.0f);
                                FillRoundRect(g, zBg, zRect.X, zRect.Y, zRect.Width, zRect.Height, 11.0f);
                                DrawRoundRect(g, zBd, zRect.X, zRect.Y, zRect.Width, zRect.Height, 11.0f);
                                SolidBrush zFg(zHov ? Color(255, 15, 23, 42) : Color(255, 241, 245, 249));
                                g.DrawString(SwitcherI18n::tr("overlay.zoom").c_str(), -1, &fBadge, zRect, &fmtCenter, &zFg);
                            }

                            // Card footer: Name, metadata, full-width primary action button
                            float footY = cardRect.Y + kCardImgH;
                            g.DrawString(m.displayName.c_str(), -1, &fCardTitle,
                                         RectF(cardRect.X + 10.0f, footY + 7.0f, cardRect.Width - 20.0f, 20.0f), &fmtLeft, &txtLight);

                            wchar_t sizeText[32];
                            std::swprintf(sizeText, 32, L"%.1f", m.sizeMb);
                            std::wstring meta = SwitcherI18n::trf(m.switchCount > 0 ? "overlay.switch_meta" : "overlay.switch_meta_none", {
                                {L"size", sizeText},
                                {L"count", std::to_wstring(m.switchCount)}
                            });
                            g.DrawString(meta.c_str(), -1, &fSub,
                                         RectF(cardRect.X + 10.0f, footY + 28.0f, cardRect.Width - 20.0f, 16.0f), &fmtLeft, &txtMuted);

                            RectF actBtn(cardRect.X + 10.0f, footY + 52.0f, cardRect.Width - 20.0f, 28.0f);
                            SolidBrush actBg(m.active
                                ? Color(255, 22, 163, 74)
                                : (cardHov ? Color(255, 59, 130, 246) : Color(255, 37, 99, 235)));
                            FillRoundRect(g, actBg, actBtn.X, actBtn.Y, actBtn.Width, actBtn.Height, 6.0f);
                            SolidBrush actFg(Color(255, 255, 255, 255));
                            g.DrawString((m.active ? SwitcherI18n::tr("overlay.active") : SwitcherI18n::tr("overlay.load_mod")).c_str(), -1, &fBtn, actBtn, &fmtCenter, &actFg);

                            // Outer card border drawn last so it cleanly wraps cover + footer
                            Pen cPen(cBd, m.active ? 1.8f : (cardHov ? 1.4f : 1.0f));
                            DrawRoundRect(g, cPen, cardRect.X, cardRect.Y, cardRect.Width, cardRect.Height, 10.0f);
                        }
                    }

                    // Render attached full-width inline switch drawer directly below this active card's row
                    if (rb.activeModIdx >= 0 && rb.drawerH > 0.0f) {
                        const auto& am = selGroup->mods[static_cast<size_t>(rb.activeModIdx)];
                        float dy = curY - 4.0f;
                        curY += rb.drawerH + 12.0f;
                        if (dy + rb.drawerH >= galleryY && dy <= galleryY + galleryH) {
                            RectF drawerRect(rx0, dy, rw, rb.drawerH);
                            SolidBrush dBg(Color(255, 18, 34, 30));
                            Pen dBd(Color(255, 34, 197, 94), 1.3f);
                            FillRoundRect(g, dBg, drawerRect.X, drawerRect.Y, drawerRect.Width, drawerRect.Height, 9.0f);
                            DrawRoundRect(g, dBd, drawerRect.X, drawerRect.Y, drawerRect.Width, drawerRect.Height, 9.0f);

                            // Small indicator notch aligned under the active card's column
                            size_t actCol = static_cast<size_t>(rb.activeModIdx) - rb.startIdx;
                            float notchX = rx0 + static_cast<float>(actCol) * (cardW + kCardGap) + cardW * 0.5f;
                            SolidBrush notchBr(Color(255, 34, 197, 94));
                            g.FillRectangle(&notchBr, notchX - 18.0f, dy - 2.0f, 36.0f, 3.0f);

                            std::wstring cap = SwitcherI18n::trf("overlay.part_switches", {{L"name", am.displayName}});
                            SolidBrush capFg(Color(255, 134, 239, 172));
                            g.DrawString(cap.c_str(), -1, &fBtn,
                                         RectF(drawerRect.X + 12.0f, drawerRect.Y + 6.0f, drawerRect.Width - 170.0f, 20.0f), &fmtLeft, &capFg);

                            SolidBrush modeFg(blockHotkeys ? Color(255, 110, 231, 183) : Color(255, 253, 224, 71));
                            g.DrawString((blockHotkeys ? SwitcherI18n::tr("overlay.keyboard.blocked") : SwitcherI18n::tr("overlay.keyboard.enabled")).c_str(), -1, &fSub,
                                         RectF(drawerRect.X + drawerRect.Width - 156.0f, drawerRect.Y + 6.0f, 144.0f, 20.0f), &fmtRight, &modeFg);

                            float chipsOriginX = drawerRect.X + 12.0f;
                            float chipsOriginY = drawerRect.Y + 30.0f;
                            for (const auto& cl : rb.chips) {
                                RectF cr(chipsOriginX + cl.relX, chipsOriginY + cl.relY, cl.w, cl.h);
                                RectF clippedCr = ClipRectVert(cr, galleryY, galleryY + galleryH);
                                bool chipHov = false;
                                if (clippedCr.Height > 0.0f) {
                                    int cHit = static_cast<int>(hits.size());
                                    hits.push_back({ clippedCr, 10, cl.switchIdx, selGroup->charKey, am.folderName });
                                    chipHov = (hoverHitIdx == cHit && lightboxPath.empty());
                                }

                                Color chipBg = cl.isOn
                                    ? (chipHov ? Color(255, 26, 82, 65) : Color(255, 20, 66, 52))
                                    : (chipHov ? Color(255, 44, 52, 68) : Color(255, 30, 36, 48));
                                Color chipBd = cl.isOn
                                    ? Color(255, 52, 211, 153)
                                    : (chipHov ? Color(255, 96, 165, 250) : Color(255, 58, 68, 86));
                                SolidBrush chipBr(chipBg);
                                Pen chipPen(chipBd, 1.0f);
                                FillRoundRect(g, chipBr, cr.X, cr.Y, cr.Width, cr.Height, 6.0f);
                                DrawRoundRect(g, chipPen, cr.X, cr.Y, cr.Width, cr.Height, 6.0f);

                                SolidBrush dotBr(cl.isOn ? Color(255, 74, 222, 128) : Color(255, 100, 116, 139));
                                g.FillEllipse(&dotBr, cr.X + 7.0f, cr.Y + (cr.Height - 6.0f) * 0.5f, 6.0f, 6.0f);

                                float badgeW = std::max(26.0f, static_cast<float>(cl.badge.size()) * 8.5f + 10.0f);
                                RectF bRect(cr.X + cr.Width - badgeW - 4.0f, cr.Y + 4.0f, badgeW, cr.Height - 8.0f);
                                SolidBrush bBg(cl.isOn ? Color(255, 16, 185, 129) : Color(255, 48, 56, 72));
                                FillRoundRect(g, bBg, bRect.X, bRect.Y, bRect.Width, bRect.Height, 4.0f);
                                SolidBrush bFg(cl.isOn ? Color(255, 10, 20, 16) : Color(255, 203, 213, 225));
                                g.DrawString(cl.badge.c_str(), -1, &fBadge, bRect, &fmtCenter, &bFg);

                                SolidBrush tFg(cl.isOn ? Color(255, 236, 253, 245) : Color(255, 203, 213, 225));
                                g.DrawString(cl.title.c_str(), -1, &fChip,
                                             RectF(cr.X + 17.0f, cr.Y, cr.Width - badgeW - 24.0f, cr.Height), &fmtLeft, &tFg);
                            }
                        }
                    }
                }
            } else {
                g.DrawString(SwitcherI18n::tr("overlay.empty").c_str(),
                             -1, &fBody, RectF(rx0, bodyTop + 60, rw, 40), &fmtCenter, &txtMuted);
            }

            // Bottom status bar
            g.SetClip(&clipWin);
            float stY = static_cast<float>(kH - kStatusH);
            SolidBrush bgStatus(Color(255, 14, 17, 23));
            g.FillRectangle(&bgStatus, 0.0f, stY, static_cast<float>(kW), static_cast<float>(kStatusH));
            g.DrawLine(&sepPen, 0.0f, stY, static_cast<float>(kW), stY);
            SolidBrush stFg(Color(255, 203, 213, 225));
            g.DrawString(status.c_str(), -1, &fSub, RectF(16.0f, stY, kW - 32.0f, static_cast<float>(kStatusH)), &fmtLeft, &stFg);

            // Preview lightbox overlay
            if (!lightboxPath.empty()) {
                SolidBrush scrim(Color(218, 8, 10, 15));
                g.FillRectangle(&scrim, 0, 0, kW, kH);
                hits.push_back({ RectF(0, 0, static_cast<float>(kW), static_cast<float>(kH)), 11, -1, "", L"" });

                Bitmap* lbBmp = GetPreviewBitmap(lightboxPath);
                float maxImgW = static_cast<float>(kW) - 120.0f;
                float maxImgH = static_cast<float>(kH) - 130.0f;
                float drawW = 480.0f, drawH = 360.0f;
                if (lbBmp && lbBmp->GetWidth() > 0 && lbBmp->GetHeight() > 0) {
                    float iw = static_cast<float>(lbBmp->GetWidth());
                    float ih = static_cast<float>(lbBmp->GetHeight());
                    float scale = std::min(maxImgW / iw, maxImgH / ih);
                    drawW = std::max(120.0f, iw * scale);
                    drawH = std::max(120.0f, ih * scale);
                }
                float frameW = std::max(320.0f, drawW + 24.0f);
                float frameH = drawH + 56.0f;
                float fx = (static_cast<float>(kW) - frameW) * 0.5f;
                float fy = (static_cast<float>(kH) - frameH) * 0.5f;

                SolidBrush frameBg(Color(255, 22, 26, 36));
                Pen frameBd(Color(255, 242, 194, 0), 1.5f);
                FillRoundRect(g, frameBg, fx, fy, frameW, frameH, 10.0f);
                DrawRoundRect(g, frameBd, fx, fy, frameW, frameH, 10.0f);

                if (lbBmp) {
                    float ix = fx + (frameW - drawW) * 0.5f;
                    float iy = fy + 12.0f;
                    GraphicsState st = g.Save();
                    GraphicsPath imgClip;
                    AddRoundedPath(imgClip, ix, iy, drawW, drawH, 6.0f);
                    g.SetClip(&imgClip, CombineModeIntersect);
                    g.SetInterpolationMode(InterpolationModeHighQualityBicubic);
                    g.DrawImage(lbBmp, RectF(ix, iy, drawW, drawH));
                    g.Restore(st);
                }
                g.DrawString(lightboxTitle.c_str(), -1, &fBodyBold,
                             RectF(fx + 14.0f, fy + drawH + 18.0f, frameW - 130.0f, 28.0f), &fmtLeft, &txtLight);
                g.DrawString(SwitcherI18n::tr("overlay.click_close").c_str(), -1, &fSub,
                             RectF(fx + frameW - 120.0f, fy + drawH + 18.0f, 106.0f, 28.0f), &fmtRight, &txtMuted);
            }

            // Outer border
            g.ResetClip();
            Pen outerBorder(Color(255, 58, 67, 88), 1.2f);
            DrawRoundRect(g, outerBorder, 1, 1, kW - 2.0f, kH - 2.0f, 12.0f);
        }

        POINT ptSrc{ 0, 0 };
        SIZE sz{ kW, kH };
        BLENDFUNCTION bf{};
        bf.BlendOp = AC_SRC_OVER;
        bf.SourceConstantAlpha = 255;
        bf.AlphaFormat = AC_SRC_ALPHA;
        UpdateLayeredWindow(hwnd, screenDC, nullptr, &sz, memDC, &ptSrc, 0, &bf, ULW_ALPHA);

        SelectObject(memDC, oldBmp);
        DeleteObject(dib);
        DeleteDC(memDC);
        ReleaseDC(nullptr, screenDC);
    }

private:
    int HitTest(float x, float y) const {
        for (int i = static_cast<int>(hits.size()) - 1; i >= 0; --i) {
            if (hits[i].rect.Contains(x, y)) return i;
        }
        return -1;
    }

    static LRESULT CALLBACK StaticWndProc(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
        OverlayWindow* self = nullptr;
        if (msg == WM_NCCREATE) {
            auto* cs = reinterpret_cast<CREATESTRUCTW*>(lp);
            self = reinterpret_cast<OverlayWindow*>(cs->lpCreateParams);
            SetWindowLongPtrW(h, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(self));
        } else {
            self = reinterpret_cast<OverlayWindow*>(GetWindowLongPtrW(h, GWLP_USERDATA));
        }
        if (self) return self->WndProc(h, msg, wp, lp);
        return DefWindowProcW(h, msg, wp, lp);
    }

    LRESULT WndProc(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
        switch (msg) {
        case WM_MOUSEMOVE: {
            float x = static_cast<float>(GET_X_LPARAM(lp));
            float y = static_cast<float>(GET_Y_LPARAM(lp));
            if (dragging) {
                POINT cur{};
                GetCursorPos(&cur);
                SetWindowPos(h, nullptr,
                             dragStartWin.left + (cur.x - dragStartScreen.x),
                             dragStartWin.top + (cur.y - dragStartScreen.y),
                             0, 0, SWP_NOSIZE | SWP_NOZORDER);
                return 0;
            }
            int idx = HitTest(x, y);
            if (idx != hoverHitIdx) {
                hoverHitIdx = idx;
                Render();
            }
            return 0;
        }
        case WM_LBUTTONDOWN: {
            float x = static_cast<float>(GET_X_LPARAM(lp));
            float y = static_cast<float>(GET_Y_LPARAM(lp));
            int idx = HitTest(x, y);
            if (idx >= 0) {
                const HitRect hr = hits[idx];
                if (hr.kind == 11) {
                    lightboxPath.clear();
                    lightboxTitle.clear();
                    Render();
                } else if (hr.kind == 1) {
                    SetVisible(false);
                } else if (hr.kind == 2) {
                    mgr->ToggleGlobalSuspend();
                    EnsureValidSelection();
                    Render();
                } else if (hr.kind == 3) {
                    ClearImageCaches();
                    mgr->Refresh();
                    EnsureValidSelection();
                    Render();
                } else if (hr.kind == 4) {
                    std::wstring note;
                    mgr->TriggerEffReload(note);
                    {
                        std::lock_guard<std::mutex> lk(mgr->mtx);
                        mgr->lastStatus = note;
                    }
                    Render();
                } else if (hr.kind == 5) {
                    selectedCharKey = hr.charKey;
                    rightScroll = 0;
                    Render();
                } else if (hr.kind == 6) {
                    mgr->DisableCharacter(hr.charKey);
                    Render();
                } else if (hr.kind == 7) {
                    mgr->SelectMod(hr.charKey, hr.folderName);
                    Render();
                } else if (hr.kind == 8) {
                    mgr->ToggleBlockModHotkeys();
                    Render();
                } else if (hr.kind == 9) {
                    OpenLightboxForMod(hr.charKey, hr.folderName);
                } else if (hr.kind == 10) {
                    mgr->InvokeModSwitch(hr.charKey, hr.folderName, hr.index);
                    Render();
                }
                return 0;
            }
            if (y <= static_cast<float>(kHeaderH)) {
                dragging = true;
                GetCursorPos(&dragStartScreen);
                GetWindowRect(h, &dragStartWin);
                SetCapture(h);
                return 0;
            }
            return 0;
        }
        case WM_LBUTTONUP: {
            if (dragging) {
                dragging = false;
                ReleaseCapture();
            }
            return 0;
        }
        case WM_MOUSEWHEEL: {
            if (!lightboxPath.empty()) return 0;
            POINT pt{ GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
            ScreenToClient(h, &pt);
            int delta = GET_WHEEL_DELTA_WPARAM(wp);
            int step = (delta > 0) ? -54 : 54;
            if (pt.x < kLeftW) leftScroll += step;
            else rightScroll += step;
            Render();
            return 0;
        }
        case WM_KEYDOWN: {
            if (wp == VK_ESCAPE) {
                if (!lightboxPath.empty()) {
                    lightboxPath.clear();
                    lightboxTitle.clear();
                    Render();
                } else {
                    SetVisible(false);
                }
                return 0;
            }
            break;
        }
        default:
            break;
        }
        return DefWindowProcW(h, msg, wp, lp);
    }
};

} // namespace SwitcherUI
