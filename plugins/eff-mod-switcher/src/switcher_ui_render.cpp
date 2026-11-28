#include "switcher_ui.h"

namespace SwitcherUI {

std::wstring g_devScreenshotPath;

static int FindEncoderClsid(const WCHAR* format, CLSID* clsid) {
    UINT num = 0, size = 0;
    GetImageEncodersSize(&num, &size);
    if (size == 0) return -1;
    std::vector<BYTE> buf(size);
    auto* info = reinterpret_cast<ImageCodecInfo*>(buf.data());
    GetImageEncoders(num, size, info);
    for (UINT i = 0; i < num; ++i) {
        if (wcscmp(info[i].MimeType, format) == 0) { *clsid = info[i].Clsid; return 0; }
    }
    return -1;
}

void OverlayWindow::Render() {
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
        g.DrawString(SwitcherI18n::trf("overlay.subtitle", {{L"key", SwitcherCore::g_toggleKeyName.empty() ? std::wstring(L"END") : SwitcherCore::g_toggleKeyName}}).c_str(), -1, &fSub, RectF(18, 30, 240, 18), &fmtLeft, &txtMuted);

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

        // Header action buttons (right aligned, width measured per label so long translations never clip)
        auto measureBtn = [&](const wchar_t* label) -> float {
            RectF bb;
            g.MeasureString(label, -1, &fBtn, RectF(0.0f, 0.0f, 1024.0f, 40.0f), &bb);
            return bb.Width + 24.0f;
        };
        float bx = static_cast<float>(kW) - 12.0f;
        auto placeBtn = [&](const wchar_t* label, int kind, Color bg, Color fg, Color bd, float fixedW) {
            float w = fixedW > 0.0f ? fixedW : measureBtn(label);
            bx -= w;
            addBtn(bx, 13.0f, w, 28.0f, label, kind, bg, fg, bd);
            bx -= 8.0f;
        };
        placeBtn(L"×", 1, Color(255, 40, 46, 60), Color(255, 226, 232, 240), Color(255, 58, 66, 86), 28.0f);
        placeBtn(SwitcherI18n::tr("overlay.reload").c_str(), 4, Color(255, 34, 42, 58), Color(255, 226, 232, 240), Color(255, 58, 70, 94), 0.0f);
        placeBtn(SwitcherI18n::tr("overlay.refresh").c_str(), 3, Color(255, 34, 42, 58), Color(255, 226, 232, 240), Color(255, 58, 70, 94), 0.0f);
        if (suspended) {
            placeBtn(SwitcherI18n::tr("overlay.restore_all").c_str(), 2, Color(255, 22, 163, 74), Color(255, 255, 255, 255), Color(255, 34, 197, 94), 0.0f);
        } else {
            placeBtn(SwitcherI18n::tr("overlay.suspend_all").c_str(), 2, Color(255, 185, 28, 28), Color(255, 255, 255, 255), Color(255, 239, 68, 68), 0.0f);
        }
        if (blockHotkeys) {
            placeBtn(SwitcherI18n::tr("overlay.hotkeys.blocked").c_str(), 8,
                     Color(255, 18, 56, 46), Color(255, 110, 231, 183), Color(255, 16, 185, 129), 0.0f);
        } else {
            placeBtn(SwitcherI18n::tr("overlay.hotkeys.native").c_str(), 8,
                     Color(255, 66, 45, 18), Color(255, 253, 224, 71), Color(255, 234, 179, 8), 0.0f);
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
                    if (m.active && (!m.switches.empty() || !m.sliders.empty()) && rb.activeModIdx < 0) {
                        rb.activeModIdx = static_cast<int>(k);
                        float chipsH = LayoutSwitchChips(g, fChip, fBadge, m, !blockHotkeys, rw - 24.0f, rb.chips);
                        float base = chipsH > 0.0f ? chipsH : 42.0f; // caption 30 + bottom 12 when slider-only
                        float slidersH = m.sliders.empty() ? 0.0f : (22.0f + static_cast<float>(m.sliders.size()) * 30.0f);
                        rb.drawerH = base + slidersH;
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

                        // Continuous shape sliders (EFF ShapeControl declarations) below the chips
                        if (!am.sliders.empty()) {
                            float chipsBodyH = rb.chips.empty() ? 0.0f :
                                (rb.chips.back().relY + rb.chips.back().h + 7.0f);
                            float slTitleY = drawerRect.Y + 30.0f + chipsBodyH;
                            bool captured = EffControlHook::HasCapturedPackage(am.runtimeInstanceId);
                            std::wstring slCap = captured
                                ? SwitcherI18n::tr("overlay.sliders_title")
                                : SwitcherI18n::tr("overlay.sliders_waiting");
                            SolidBrush slCapFg(captured ? Color(255, 134, 239, 172) : Color(255, 253, 224, 71));
                            g.DrawString(slCap.c_str(), -1, &fSub,
                                         RectF(drawerRect.X + 12.0f, slTitleY, drawerRect.Width - 24.0f, 18.0f), &fmtLeft, &slCapFg);

                            float rowY = slTitleY + 22.0f;
                            float labelW = 150.0f;
                            float valueW = 52.0f;
                            float trackX = drawerRect.X + 12.0f + labelW + 8.0f;
                            float trackW = drawerRect.Width - 24.0f - labelW - 8.0f - valueW - 8.0f;
                            for (size_t si = 0; si < am.sliders.size(); ++si) {
                                const auto& sl = am.sliders[si];
                                float ry = rowY + static_cast<float>(si) * 30.0f;

                                g.DrawString(sl.label.c_str(), -1, &fChip,
                                             RectF(drawerRect.X + 12.0f, ry, labelW, 24.0f), &fmtLeft, &txtLight);

                                // Track hit rect (kind=12) spans the full row height for easy grabbing
                                RectF trackHit(trackX, ry, trackW, 24.0f);
                                RectF clippedT = ClipRectVert(trackHit, galleryY, galleryY + galleryH);
                                bool trHov = false;
                                if (clippedT.Height > 0.0f) {
                                    int tHit = static_cast<int>(hits.size());
                                    hits.push_back({ clippedT, 12, static_cast<int>(si), selGroup->charKey, am.folderName });
                                    trHov = (hoverHitIdx == tHit && lightboxPath.empty());
                                }

                                float range = static_cast<float>(sl.maximum - sl.minimum);
                                float frac = range > 0.0f
                                    ? static_cast<float>((sl.currentVal - sl.minimum) / range) : 0.0f;
                                frac = std::clamp(frac, 0.0f, 1.0f);

                                float barY = ry + 8.0f;
                                SolidBrush trackBr(Color(255, 30, 36, 48));
                                Pen trackPen(trHov ? Color(255, 96, 165, 250) : Color(255, 58, 68, 86), 1.0f);
                                FillRoundRect(g, trackBr, trackX, barY, trackW, 8.0f, 4.0f);
                                DrawRoundRect(g, trackPen, trackX, barY, trackW, 8.0f, 4.0f);
                                if (frac > 0.0f) {
                                    SolidBrush fillBr(Color(255, 52, 211, 153));
                                    FillRoundRect(g, fillBr, trackX, barY, trackW * frac, 8.0f, 4.0f);
                                }
                                float knobX = trackX + trackW * frac;
                                SolidBrush knobBr(trHov ? Color(255, 250, 204, 21) : Color(255, 241, 245, 249));
                                g.FillEllipse(&knobBr, knobX - 6.0f, barY - 3.0f, 12.0f, 14.0f);

                                wchar_t valText[32];
                                std::swprintf(valText, 32, L"%.2f", sl.currentVal);
                                SolidBrush valFg(Color(255, 203, 213, 225));
                                g.DrawString(valText, -1, &fSub,
                                             RectF(trackX + trackW + 8.0f, ry, valueW, 24.0f), &fmtLeft, &valFg);
                            }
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

    if (!g_devScreenshotPath.empty()) {
        CLSID pngClsid;
        if (FindEncoderClsid(L"image/png", &pngClsid) == 0) {
            Bitmap bmp(kW, kH, kW * 4, PixelFormat32bppPARGB, static_cast<BYTE*>(bits));
            bmp.Save(g_devScreenshotPath.c_str(), &pngClsid, nullptr);
        }
        g_devScreenshotPath.clear();
    }

    SelectObject(memDC, oldBmp);
    DeleteObject(dib);
    DeleteDC(memDC);
    ReleaseDC(nullptr, screenDC);
}

} // namespace SwitcherUI
