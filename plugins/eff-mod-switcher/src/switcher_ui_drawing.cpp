#include "switcher_ui.h"

namespace SwitcherUI {

Bitmap* OverlayWindow::LoadBitmapUnlocked(const fs::path& filePath, UINT maxDim) {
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

Bitmap* OverlayWindow::GetAvatarBitmap(const std::string& charKey) {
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

Bitmap* OverlayWindow::GetPreviewBitmap(const fs::path& previewPath) {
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

void OverlayWindow::ClearImageCaches() {
    for (auto& kv : avatarCache) delete kv.second;
    avatarCache.clear();
    for (auto& kv : previewCache) delete kv.second;
    previewCache.clear();
}

void OverlayWindow::AddTopRoundedPath(GraphicsPath& path, float x, float y, float w, float h, float r) {
    float d = r * 2.0f;
    path.AddArc(x, y, d, d, 180.0f, 90.0f);
    path.AddArc(x + w - d, y, d, d, 270.0f, 90.0f);
    path.AddLine(x + w, y + r, x + w, y + h);
    path.AddLine(x + w, y + h, x, y + h);
    path.AddLine(x, y + h, x, y + r);
    path.CloseFigure();
}

void OverlayWindow::DrawCardCover(Graphics& g, Bitmap* bmp, float x, float y, float w, float h, float topRadius) {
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

std::pair<std::wstring, bool> OverlayWindow::FormatSwitchBadge(const SwitcherCore::SwitchEntry& sw) {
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

RectF OverlayWindow::ClipRectVert(const RectF& r, float minY, float maxY) {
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

void OverlayWindow::AddRoundedPath(GraphicsPath& path, float x, float y, float w, float h, float r) {
    float d = r * 2.0f;
    path.AddArc(x, y, d, d, 180.0f, 90.0f);
    path.AddArc(x + w - d, y, d, d, 270.0f, 90.0f);
    path.AddArc(x + w - d, y + h - d, d, d, 0.0f, 90.0f);
    path.AddArc(x, y + h - d, d, d, 90.0f, 90.0f);
    path.CloseFigure();
}

void OverlayWindow::FillRoundRect(Graphics& g, const Brush& br, float x, float y, float w, float h, float r) {
    GraphicsPath p;
    AddRoundedPath(p, x, y, w, h, r);
    g.FillPath(&br, &p);
}

void OverlayWindow::DrawRoundRect(Graphics& g, const Pen& pen, float x, float y, float w, float h, float r) {
    GraphicsPath p;
    AddRoundedPath(p, x, y, w, h, r);
    g.DrawPath(&pen, &p);
}

} // namespace SwitcherUI
