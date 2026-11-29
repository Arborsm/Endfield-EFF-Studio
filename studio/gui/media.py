"""Character avatar loading and generated fallback pixmaps."""
from studio.gui.common import *  # noqa: F401,F403
from studio.gui.constants import AVATAR_PALETTES

_AVATAR_CACHE: dict[tuple[str, int], QPixmap] = {}


def make_monogram_pixmap(text: str, size: int, idx: int) -> QPixmap:
    c1, c2 = AVATAR_PALETTES[idx % len(AVATAR_PALETTES)]
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), 8, 8)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(c1))
    grad.setColorAt(1.0, QColor(c2))
    painter.fillPath(path, grad)
    painter.setPen(QColor('#FFFFFF'))
    font = QFont('Microsoft YaHei UI', max(10, int(size * 0.38)), QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, (text or '?')[:1])
    painter.end()
    return pm


def load_avatar(char_id: str, display_name: str, size: int, idx: int) -> QPixmap:
    key = (char_id, size)
    cached = _AVATAR_CACHE.get(key)
    if cached is not None:
        return cached
    avatar_path = None
    for candidate in (
        app_root() / 'assets' / 'character_icons' / f'{char_id}.png',
        app_root() / 'config' / 'avatars' / f'{char_id}.png',
    ):
        if candidate.is_file():
            avatar_path = candidate
            break
    if avatar_path is not None:
        src = QPixmap(str(avatar_path))
        if not src.isNull():
            scaled = src.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            x = max(0, (scaled.width() - size) // 2)
            y = max(0, (scaled.height() - size) // 2)
            cropped = scaled.copy(x, y, size, size)
            out = QPixmap(size, size)
            out.fill(Qt.GlobalColor.transparent)
            painter = QPainter(out)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            radius = max(7.0, size * 0.22)
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(0.5, 0.5, size - 1.0, size - 1.0), radius, radius)
            painter.setClipPath(clip)
            # Subtle Endfield dark-slate backdrop so transparent portrait borders pop crisply
            grad = QLinearGradient(0, 0, 0, size)
            grad.setColorAt(0.0, QColor('#1F2633'))
            grad.setColorAt(1.0, QColor('#121720'))
            painter.fillRect(0, 0, size, size, grad)
            painter.drawPixmap(0, 0, cropped)
            painter.setClipping(False)
            pen = QPen(QColor(255, 255, 255, 42), 1.0)
            painter.setPen(pen)
            painter.drawPath(clip)
            painter.end()
            _AVATAR_CACHE[key] = out
            return out
    pm = make_monogram_pixmap(display_name, size, idx)
    _AVATAR_CACHE[key] = pm
    return pm
