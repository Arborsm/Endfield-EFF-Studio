#include "switcher_ui.h"

namespace SwitcherUI {

bool OverlayWindow::Create(SwitcherCore::Manager* manager, bool showNow) {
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

void OverlayWindow::Destroy() {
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

void OverlayWindow::SetVisible(bool show) {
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

void OverlayWindow::OpenLightboxForMod(const std::string& charKey, const std::wstring& folderName) {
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

void OverlayWindow::EnsureValidSelection() {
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

int OverlayWindow::HitTest(float x, float y) const {
    for (int i = static_cast<int>(hits.size()) - 1; i >= 0; --i) {
        if (hits[i].rect.Contains(x, y)) return i;
    }
    return -1;
}

static double SliderValueFromX(const RectF& track, float x, double minimum, double maximum) {
    if (track.Width <= 0.0f) return minimum;
    float frac = (x - track.X) / track.Width;
    frac = std::clamp(frac, 0.0f, 1.0f);
    return minimum + static_cast<double>(frac) * (maximum - minimum);
}

LRESULT CALLBACK OverlayWindow::StaticWndProc(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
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

LRESULT OverlayWindow::WndProc(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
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
        if (sliderDragging) {
            double minimum = 0.0, maximum = 1.0;
            bool found = false;
            {
                std::lock_guard<std::mutex> lk(mgr->mtx);
                for (const auto& grp : mgr->groups) {
                    if (grp.charKey != sliderCharKey) continue;
                    for (const auto& m : grp.mods) {
                        if (m.folderName != sliderFolderName) continue;
                        if (sliderIdx >= 0 && sliderIdx < static_cast<int>(m.sliders.size())) {
                            const auto& sl = m.sliders[static_cast<size_t>(sliderIdx)];
                            minimum = sl.minimum;
                            maximum = sl.maximum;
                            found = true;
                        }
                    }
                }
            }
            if (found) {
                double v = SliderValueFromX(sliderTrackRect, x, minimum, maximum);
                mgr->SetSliderValue(sliderCharKey, sliderFolderName, sliderIdx, v);
                Render();
            }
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
            } else if (hr.kind == 12) {
                // Begin slider drag: snapshot the track rect, apply the value at once
                sliderDragging = true;
                sliderTrackRect = hr.rect;
                sliderCharKey = hr.charKey;
                sliderFolderName = hr.folderName;
                sliderIdx = hr.index;
                SetCapture(h);
                double v = 0.0;
                bool found = false;
                {
                    std::lock_guard<std::mutex> lk(mgr->mtx);
                    for (const auto& grp : mgr->groups) {
                        if (grp.charKey != hr.charKey) continue;
                        for (const auto& m : grp.mods) {
                            if (m.folderName != hr.folderName) continue;
                            if (hr.index >= 0 && hr.index < static_cast<int>(m.sliders.size())) {
                                const auto& sl = m.sliders[static_cast<size_t>(hr.index)];
                                v = SliderValueFromX(hr.rect, x, sl.minimum, sl.maximum);
                                found = true;
                            }
                        }
                    }
                }
                if (found) {
                    mgr->SetSliderValue(hr.charKey, hr.folderName, hr.index, v);
                }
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
        if (sliderDragging) {
            sliderDragging = false;
            sliderIdx = -1;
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

} // namespace SwitcherUI
