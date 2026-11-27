#pragma once
#define NOMINMAX
#include <windows.h>
#include <windowsx.h>
#include <gdiplus.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <map>
#include <string>
#include <vector>

#include "switcher_core.h"

#pragma comment(lib, "gdiplus.lib")
#pragma comment(lib, "user32.lib")
#pragma comment(lib, "gdi32.lib")

namespace SwitcherUI {

using namespace Gdiplus;

struct HitRect {
    RectF       rect;
    int         kind = 0; // 1=close, 2=globalToggle, 3=refresh, 4=reload, 5=charItem, 6=origSkin, 7=modItem
    int         index = -1;
    std::string charKey;
    std::wstring folderName;
};

class OverlayWindow {
public:
    static constexpr int kW = 796;
    static constexpr int kH = 568;
    static constexpr int kHeaderH = 52;
    static constexpr int kStatusH = 34;
    static constexpr int kLeftW = 248;
    static constexpr int kCharRowH = 44;
    static constexpr int kModRowH = 52;

    SwitcherCore::Manager* mgr = nullptr;
    HWND        hwnd = nullptr;
    bool        visible = false;
    std::string selectedCharKey;
    int         leftScroll = 0;
    int         rightScroll = 0;
    int         hoverHitIdx = -1;
    std::vector<HitRect> hits;

    // Cursor restore state
    bool        dragging = false;
    POINT       dragStartScreen{};
    RECT        dragStartWin{};

    ULONG_PTR   gdipToken = 0;
    std::map<std::string, Bitmap*> avatarCache;

    Bitmap* GetAvatarBitmap(const std::string& charKey) {
        if (charKey.empty() || charKey == "other" || !mgr) return nullptr;
        auto it = avatarCache.find(charKey);
        if (it != avatarCache.end()) return it->second;
        fs::path iconPath = mgr->pluginDir / L"eff_mod_switcher_icons" / (SwitcherCore::Utf8ToWide(charKey) + L".png");
        Bitmap* bmp = nullptr;
        std::error_code ec;
        if (fs::is_regular_file(iconPath, ec)) {
            Bitmap* loaded = Bitmap::FromFile(iconPath.c_str(), FALSE);
            if (loaded && loaded->GetLastStatus() == Ok) {
                bmp = loaded;
            } else {
                delete loaded;
            }
        }
        avatarCache[charKey] = bmp;
        return bmp;
    }

    void ClearAvatarCache() {
        for (auto& kv : avatarCache) {
            delete kv.second;
        }
        avatarCache.clear();
    }

    static void DrawAvatar(Graphics& g, Bitmap* bmp, const wchar_t* fallbackChar,
                           float x, float y, float sz, float radius, Color ringColor, bool activeDot) {
        GraphicsState st = g.Save();
        GraphicsPath clip;
        AddRoundedPath(clip, x, y, sz, sz, radius);
        g.SetClip(&clip, CombineModeIntersect);

        // Dark slate backing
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
            L"EFF Mod 角色切换器",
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
        ClearAvatarCache();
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
            mgr->Refresh();
            EnsureValidSelection();
            ClipCursor(nullptr);
            while (ShowCursor(TRUE) < 0) {}
            Render();
            ShowWindow(hwnd, SW_SHOW);
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW);
            SetForegroundWindow(hwnd);
        } else {
            ShowWindow(hwnd, SW_HIDE);
        }
    }

    void Toggle() { SetVisible(!visible); }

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

        // Snapshot data under lock
        std::vector<SwitcherCore::CharacterGroup> groups;
        bool suspended = false;
        std::wstring status;
        {
            std::lock_guard<std::mutex> lk(mgr->mtx);
            groups = mgr->groups;
            suspended = mgr->globalSuspended;
            status = mgr->lastStatus;
        }

        // Prepare 32-bit premultiplied DIB for ULW_ALPHA
        BITMAPINFO bmi{};
        bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
        bmi.bmiHeader.biWidth = kW;
        bmi.bmiHeader.biHeight = -kH; // top-down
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
            g.SetTextRenderingHint(TextRenderingHintClearTypeGridFit);
            g.Clear(Color(0, 0, 0, 0));

            FontFamily fontFam(L"Microsoft YaHei UI");
            Font fTitle(&fontFam, 13.5f, FontStyleBold, UnitPixel);
            Font fSub(&fontFam, 11.0f, FontStyleRegular, UnitPixel);
            Font fBody(&fontFam, 12.5f, FontStyleRegular, UnitPixel);
            Font fBodyBold(&fontFam, 12.5f, FontStyleBold, UnitPixel);
            Font fBtn(&fontFam, 11.5f, FontStyleBold, UnitPixel);

            StringFormat fmtLeft;
            fmtLeft.SetAlignment(StringAlignmentNear);
            fmtLeft.SetLineAlignment(StringAlignmentCenter);
            fmtLeft.SetTrimming(StringTrimmingEllipsisCharacter);
            fmtLeft.SetFormatFlags(StringFormatFlagsNoWrap);

            StringFormat fmtCenter;
            fmtCenter.SetAlignment(StringAlignmentCenter);
            fmtCenter.SetLineAlignment(StringAlignmentCenter);
            fmtCenter.SetFormatFlags(StringFormatFlagsNoWrap);

            // Main rounded dark panel
            SolidBrush bgMain(Color(246, 19, 22, 29));
            FillRoundRect(g, bgMain, 1, 1, kW - 2.0f, kH - 2.0f, 12.0f);

            // Top Endfield gold accent stripe clipped to rounded window
            GraphicsPath clipWin;
            AddRoundedPath(clipWin, 1, 1, kW - 2.0f, kH - 2.0f, 12.0f);
            g.SetClip(&clipWin);

            SolidBrush goldBar(Color(255, 242, 194, 0));
            g.FillRectangle(&goldBar, 0, 0, kW, 3);

            // Header bar background
            SolidBrush bgHeader(Color(255, 24, 28, 37));
            g.FillRectangle(&bgHeader, 0, 3, kW, kHeaderH - 3);
            Pen sepPen(Color(255, 42, 49, 64), 1.0f);
            g.DrawLine(&sepPen, 0, kHeaderH, kW, kHeaderH);

            // Title text
            SolidBrush txtLight(Color(255, 241, 245, 249));
            SolidBrush txtMuted(Color(255, 148, 163, 184));
            g.DrawString(L"EFF Mod 角色切换器", -1, &fTitle, RectF(18, 6, 220, 24), &fmtLeft, &txtLight);
            g.DrawString(L"F9 呼出/隐藏 · 点击切换并热重载", -1, &fSub, RectF(18, 28, 250, 18), &fmtLeft, &txtMuted);

            // Header action buttons (right aligned)
            auto addBtn = [&](float x, float y, float w, float h, const wchar_t* label, int kind, Color bg, Color fg, Color bd) {
                int idx = static_cast<int>(hits.size());
                RectF r(x, y, w, h);
                hits.push_back({ r, kind, -1, "", L"" });
                bool hov = (hoverHitIdx == idx);
                Color useBg = hov ? Color(bg.GetA(),
                    static_cast<BYTE>(std::min(255, bg.GetR() + 18)),
                    static_cast<BYTE>(std::min(255, bg.GetG() + 18)),
                    static_cast<BYTE>(std::min(255, bg.GetB() + 18))) : bg;
                SolidBrush b(useBg);
                Pen p(bd, 1.0f);
                FillRoundRect(g, b, r.X, r.Y, r.Width, r.Height, 6.0f);
                DrawRoundRect(g, p, r.X, r.Y, r.Width, r.Height, 6.0f);
                SolidBrush fb(fg);
                g.DrawString(label, -1, &fBtn, r, &fmtCenter, &fb);
            };

            // Close button
            addBtn(kW - 40.0f, 12.0f, 28.0f, 28.0f, L"×", 1, Color(255, 40, 46, 60), Color(255, 226, 232, 240), Color(255, 58, 66, 86));
            // Reload F10 button
            addBtn(kW - 122.0f, 12.0f, 74.0f, 28.0f, L"热重载", 4, Color(255, 34, 42, 58), Color(255, 226, 232, 240), Color(255, 58, 70, 94));
            // Refresh button
            addBtn(kW - 188.0f, 12.0f, 58.0f, 28.0f, L"刷新", 3, Color(255, 34, 42, 58), Color(255, 226, 232, 240), Color(255, 58, 70, 94));
            // Global Suspend / Restore button
            if (suspended) {
                addBtn(kW - 336.0f, 12.0f, 140.0f, 28.0f, L"恢复全部 Mod", 2, Color(255, 22, 163, 74), Color(255, 255, 255, 255), Color(255, 34, 197, 94));
            } else {
                addBtn(kW - 336.0f, 12.0f, 140.0f, 28.0f, L"临时关闭全部 Mod", 2, Color(255, 185, 28, 28), Color(255, 255, 255, 255), Color(255, 239, 68, 68));
            }

            // Content body region
            float bodyTop = static_cast<float>(kHeaderH);
            float bodyH = static_cast<float>(kH - kHeaderH - kStatusH);

            // Left column background (Characters)
            SolidBrush bgLeft(Color(255, 16, 19, 25));
            g.FillRectangle(&bgLeft, 0.0f, bodyTop, static_cast<float>(kLeftW), bodyH);
            g.DrawLine(&sepPen, static_cast<float>(kLeftW), bodyTop, static_cast<float>(kLeftW), bodyTop + bodyH);

            // Left header
            g.DrawString(L"角色列表", -1, &fSub, RectF(14, bodyTop + 6, 120, 20), &fmtLeft, &txtMuted);
            std::wstring cntTxt = std::to_wstring(groups.size()) + L" 位";
            g.DrawString(cntTxt.c_str(), -1, &fSub, RectF(kLeftW - 60.0f, bodyTop + 6, 48, 20), &fmtCenter, &txtMuted);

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
                hits.push_back({ r, 5, static_cast<int>(i), grp.charKey, L"" });
                bool hov = (hoverHitIdx == hitIdx);

                Color rowBg = isSel ? Color(255, 34, 48, 76) : (hov ? Color(255, 28, 33, 44) : Color(255, 22, 26, 35));
                Color rowBd = isSel ? Color(255, 59, 130, 246) : Color(255, 36, 42, 56);
                SolidBrush rb(rowBg);
                Pen rp(rowBd, isSel ? 1.5f : 1.0f);
                FillRoundRect(g, rb, r.X, r.Y, r.Width, r.Height, 7.0f);
                DrawRoundRect(g, rp, r.X, r.Y, r.Width, r.Height, 7.0f);

                // Official character avatar (30x30 rounded square + active green badge dot)
                Bitmap* avBmp = GetAvatarBitmap(grp.charKey);
                Color avRing = isSel ? Color(255, 242, 194, 0)
                                     : (grp.activeCount > 0 ? Color(255, 74, 222, 128) : Color(255, 62, 72, 92));
                DrawAvatar(g, avBmp, grp.charDisplay.c_str(), r.X + 7.0f, r.Y + 7.0f, 30.0f, 7.0f, avRing, grp.activeCount > 0);

                g.DrawString(grp.charDisplay.c_str(), -1, isSel ? &fBodyBold : &fBody,
                             RectF(r.X + 44.0f, r.Y, r.Width - 88.0f, r.Height), &fmtLeft, &txtLight);

                // Count pill
                std::wstring badge = std::to_wstring(grp.mods.size());
                RectF brRect(r.X + r.Width - 38.0f, r.Y + 12.0f, 28.0f, 20.0f);
                SolidBrush badgeBg(isSel ? Color(255, 59, 130, 246) : Color(255, 36, 42, 56));
                FillRoundRect(g, badgeBg, brRect.X, brRect.Y, brRect.Width, brRect.Height, 9.0f);
                SolidBrush badgeFg(isSel ? Color(255, 255, 255, 255) : Color(255, 148, 163, 184));
                g.DrawString(badge.c_str(), -1, &fSub, brRect, &fmtCenter, &badgeFg);
            }

            // Reset clip to main window for right column
            g.SetClip(&clipWin);

            // Right column: Mods for selected character
            float rx0 = static_cast<float>(kLeftW) + 14.0f;
            float rw = static_cast<float>(kW - kLeftW) - 28.0f;

            if (selGroup) {
                Bitmap* hdrBmp = GetAvatarBitmap(selGroup->charKey);
                Color hdrRing = selGroup->activeCount > 0 ? Color(255, 74, 222, 128) : Color(255, 242, 194, 0);
                DrawAvatar(g, hdrBmp, selGroup->charDisplay.c_str(), rx0, bodyTop + 8.0f, 34.0f, 8.0f, hdrRing, selGroup->activeCount > 0);
                std::wstring rTitle = selGroup->charDisplay + L"  ·  共 " + std::to_wstring(selGroup->mods.size()) +
                                      L" 套 Mod" + (selGroup->activeCount > 0 ? L"（已启用）" : L"（当前原皮）");
                g.DrawString(rTitle.c_str(), -1, &fTitle, RectF(rx0 + 42.0f, bodyTop + 8.0f, rw - 42.0f, 20.0f), &fmtLeft, &txtLight);
                std::wstring rSub = L"同角色互斥 · 点击 Mod 切换并热重载 EFF，自动关闭同角色其他 Mod";
                g.DrawString(rSub.c_str(), -1, &fSub, RectF(rx0 + 42.0f, bodyTop + 26.0f, rw - 42.0f, 16.0f), &fmtLeft, &txtMuted);

                // Pinned button: Restore Official Original Skin for this character
                float origY = bodyTop + 48.0f;
                RectF origRect(rx0, origY, rw, 36.0f);
                int origHit = static_cast<int>(hits.size());
                hits.push_back({ origRect, 6, -1, selGroup->charKey, L"" });
                bool origHov = (hoverHitIdx == origHit);
                bool isOrigNow = (selGroup->activeCount == 0);
                SolidBrush ob(isOrigNow ? Color(255, 38, 46, 62) : (origHov ? Color(255, 56, 36, 40) : Color(255, 32, 36, 46)));
                Pen op(isOrigNow ? Color(255, 242, 194, 0) : Color(255, 78, 86, 106), isOrigNow ? 1.5f : 1.0f);
                FillRoundRect(g, ob, origRect.X, origRect.Y, origRect.Width, origRect.Height, 8.0f);
                DrawRoundRect(g, op, origRect.X, origRect.Y, origRect.Width, origRect.Height, 8.0f);
                SolidBrush origFg(isOrigNow ? Color(255, 250, 204, 21) : Color(255, 226, 232, 240));
                std::wstring origLbl = isOrigNow
                    ? L"● 当前为官方原皮（已关闭该角色所有 Mod）"
                    : L"○ 恢复官方原皮（临时关闭此角色 Mod 并热重载）";
                g.DrawString(origLbl.c_str(), -1, &fBodyBold,
                             RectF(origRect.X + 14.0f, origRect.Y, origRect.Width - 28.0f, origRect.Height), &fmtLeft, &origFg);

                // Scrollable mod list
                float modListY = origY + 44.0f;
                float modListH = bodyTop + bodyH - modListY - 8.0f;
                int maxRightScroll = std::max(0, static_cast<int>(selGroup->mods.size()) * (kModRowH + 6) - static_cast<int>(modListH));
                rightScroll = std::clamp(rightScroll, 0, maxRightScroll);

                Region rightClip(RectF(rx0 - 2.0f, modListY, rw + 4.0f, modListH));
                g.SetClip(&rightClip, CombineModeIntersect);

                for (size_t i = 0; i < selGroup->mods.size(); ++i) {
                    const auto& m = selGroup->mods[i];
                    float my = modListY + static_cast<float>(i) * (kModRowH + 6) - static_cast<float>(rightScroll);
                    if (my + kModRowH < modListY || my > modListY + modListH) continue;

                    RectF r(rx0, my, rw, static_cast<float>(kModRowH));
                    int hitIdx = static_cast<int>(hits.size());
                    hits.push_back({ r, 7, static_cast<int>(i), selGroup->charKey, m.folderName });
                    bool hov = (hoverHitIdx == hitIdx);

                    Color bg = m.active ? Color(255, 19, 44, 34) : (hov ? Color(255, 32, 38, 52) : Color(255, 25, 29, 39));
                    Color bd = m.active ? Color(255, 34, 197, 94) : (hov ? Color(255, 59, 130, 246) : Color(255, 42, 49, 64));
                    SolidBrush mb(bg);
                    Pen mp(bd, m.active ? 1.5f : 1.0f);
                    FillRoundRect(g, mb, r.X, r.Y, r.Width, r.Height, 8.0f);
                    DrawRoundRect(g, mp, r.X, r.Y, r.Width, r.Height, 8.0f);

                    g.DrawString(m.displayName.c_str(), -1, &fBodyBold,
                                 RectF(r.X + 14.0f, r.Y + 6.0f, r.Width - 110.0f, 22.0f), &fmtLeft, &txtLight);

                    wchar_t meta[128];
                    std::swprintf(meta, 128, L"%.1f MB  ·  %d 个按键切换", m.sizeMb, m.switchCount);
                    g.DrawString(meta, -1, &fSub,
                                 RectF(r.X + 14.0f, r.Y + 28.0f, r.Width - 110.0f, 18.0f), &fmtLeft, &txtMuted);

                    // Status pill on right
                    RectF pill(r.X + r.Width - 88.0f, r.Y + 14.0f, 76.0f, 24.0f);
                    SolidBrush pbg(m.active ? Color(255, 22, 163, 74) : Color(255, 37, 99, 235));
                    FillRoundRect(g, pbg, pill.X, pill.Y, pill.Width, pill.Height, 6.0f);
                    SolidBrush pfg(Color(255, 255, 255, 255));
                    g.DrawString(m.active ? L"生效中" : L"加载此套", -1, &fBtn, pill, &fmtCenter, &pfg);
                }
            } else {
                g.DrawString(L"未在 plugin\\mods 或 plugin\\mod_library 中找到 EFF Mod 包",
                             -1, &fBody, RectF(rx0, bodyTop + 60, rw, 40), &fmtCenter, &txtMuted);
            }

            // Bottom status bar
            g.SetClip(&clipWin);
            float stY = static_cast<float>(kH - kStatusH);
            SolidBrush bgStatus(Color(255, 15, 18, 24));
            g.FillRectangle(&bgStatus, 0.0f, stY, static_cast<float>(kW), static_cast<float>(kStatusH));
            g.DrawLine(&sepPen, 0.0f, stY, static_cast<float>(kW), stY);
            SolidBrush stFg(Color(255, 203, 213, 225));
            g.DrawString(status.c_str(), -1, &fSub, RectF(16.0f, stY, kW - 32.0f, static_cast<float>(kStatusH)), &fmtLeft, &stFg);

            // Outer border
            g.ResetClip();
            Pen outerBorder(Color(255, 58, 67, 88), 1.2f);
            DrawRoundRect(g, outerBorder, 1, 1, kW - 2.0f, kH - 2.0f, 12.0f);
        }

        // Premultiply alpha for UpdateLayeredWindow (GDI+ already premultiplies ARGB in most cases, ensure clean alpha)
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
                if (hr.kind == 1) {
                    SetVisible(false);
                } else if (hr.kind == 2) {
                    mgr->ToggleGlobalSuspend();
                    EnsureValidSelection();
                    Render();
                } else if (hr.kind == 3) {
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
            POINT pt{ GET_X_LPARAM(lp), GET_Y_LPARAM(lp) };
            ScreenToClient(h, &pt);
            int delta = GET_WHEEL_DELTA_WPARAM(wp);
            int step = (delta > 0) ? -48 : 48;
            if (pt.x < kLeftW) leftScroll += step;
            else rightScroll += step;
            Render();
            return 0;
        }
        case WM_KEYDOWN: {
            if (wp == VK_ESCAPE) {
                SetVisible(false);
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
