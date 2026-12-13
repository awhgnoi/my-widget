"""독 아이콘 그림 보관소: 프로그램 아이콘을 한 번만 읽어 크게 만들어 두고, 크기를 바꿔 그릴 때 그걸 줄여서 써요.
아이콘을 못 찾으면 이름의 첫 글자를 넣은 둥근 칸을 대신 그려요."""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPixmap

from common import _locate, make_font, read_lnk_icon, resolve_icon
import dock_win as W

_PALETTE = ["#5b8def", "#f59e0b", "#8b5cf6", "#10b981", "#ef4444", "#0ea5e9", "#d946ef", "#64748b"]


def _hash_color(text):
    n = sum(ord(c) * (i + 1) for i, c in enumerate(text or "?"))
    return QColor(_PALETTE[n % len(_PALETTE)])


def letter_pixmap(name, px):
    """아이콘이 없을 때: 이름 첫 글자가 들어간 둥근 칸."""
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = _hash_color(name)
    g = QLinearGradient(0, 0, 0, px)
    g.setColorAt(0, c.lighter(125))
    g.setColorAt(1, c.darker(115))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    inset = px * 0.08
    p.drawRoundedRect(QRectF(inset, inset, px - 2 * inset, px - 2 * inset), px * 0.22, px * 0.22)
    p.setPen(QColor("white"))
    f = QFont(make_font(max(8, round(px * 0.46)), True))
    p.setFont(f)
    p.drawText(QRectF(0, 0, px, px), Qt.AlignCenter, (name or "?")[:1].upper())
    p.end()
    return pm


def smooth_up(pm, px):
    """작은 아이콘을 px 크기까지 곱게 키워요: 한 번에 확 늘리지 않고 2배씩 단계로 키우면 모서리가 덜 깨져요. 이미 충분히 크면 그대로 돌려줘요."""
    try:
        w = pm.width()
        if pm.isNull() or w >= px or w < 4:
            return pm
        img = pm.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
        while w < px:
            w = min(px, int(w * 2))
            img = img.scaled(w, w, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        return QPixmap.fromImage(img)
    except Exception as exc:          # noqa: BLE001
        print("아이콘 키우기 실패:", exc)
        return pm


SHADOW_PAD = 0.32                       # 그림자 그림이 아이콘 둘레로 번지는 여백 (아이콘 크기 대비)


def _blur(img, radius):
    """진짜 가우시안 번짐 (Qt 그래픽 효과). 같은 크기의 그림을 돌려줘요."""
    from PySide6.QtCore import QRectF
    from PySide6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(QPixmap.fromImage(img))
    eff = QGraphicsBlurEffect()
    eff.setBlurHints(QGraphicsBlurEffect.QualityHint)
    eff.setBlurRadius(radius)
    item.setGraphicsEffect(eff)
    scene.addItem(item)
    out = QImage(img.size(), QImage.Format_ARGB32_Premultiplied)
    out.fill(0)
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    scene.render(p, QRectF(0, 0, img.width(), img.height()), QRectF(0, 0, img.width(), img.height()))
    p.end()
    return out


def make_shadow(pm):
    """아이콘 모양대로 만든 2겹 그림자: 넓고 옅은 주변 그림자 + 아이콘 바로 밑의 짙고 좁은 접촉 그림자.
    아이콘 둘레로 SHADOW_PAD 만큼 여백이 있는 정사각 그림이에요 (그릴 때 아이콘 자리를 그만큼 키워서 그려요)."""
    n = 96
    pad = int(n * SHADOW_PAD)
    size = n + 2 * pad
    sil = pm.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied).scaled(n, n, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    p = QPainter(sil)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(sil.rect(), QColor(0, 0, 0))
    p.end()
    out = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    out.fill(0)
    q = QPainter(out)
    for radius, dy, alpha in ((n * 0.095, n * 0.075, 0.34), (n * 0.032, n * 0.028, 0.52)):         # (번지는 정도, 아래로 내린 정도, 짙기)
        layer = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
        layer.fill(0)
        lp = QPainter(layer)
        lp.drawImage(pad, pad + int(round(dy)), sil)
        lp.end()
        q.setOpacity(alpha)
        q.drawImage(0, 0, _blur(layer, radius))
    q.end()
    return QPixmap.fromImage(out)


def _hires(path, px):
    """프로그램·바로가기 파일 안의 큰 아이콘(최대 256)을 직접 읽어 px 크기로 곱게 줄여요. 못 읽으면 None (윈도우가 아닐 때도 None)."""
    try:
        low = (path or "").lower()
        if not path or not W.IS_WIN:
            return None
        cands = []
        if low.endswith(".lnk"):
            loc, idx = read_lnk_icon(path)
            loc = _locate(loc)
            if loc:
                cands.append((loc, idx))
            from PySide6.QtCore import QFileInfo
            tgt = QFileInfo(path).symLinkTarget()
            if tgt:
                cands.append((tgt, 0))
        elif low.endswith((".exe", ".dll", ".ico", ".icl", ".cpl")):
            cands.append((path, 0))
        for f, idx in cands:
            if not f.lower().endswith((".exe", ".dll", ".ico", ".icl", ".cpl", ".scr")):
                continue
            img = W.extract_icon(f, idx, 256)
            if img is not None:
                from PySide6.QtCore import Qt as _Qt
                if img.width() != px:
                    img = img.scaled(px, px, _Qt.KeepAspectRatio, _Qt.SmoothTransformation)
                return smooth_up(QPixmap.fromImage(img), px)
    except Exception as exc:          # noqa: BLE001
        print("큰 아이콘 읽기 실패:", exc)
    return None


class IconBank:
    def __init__(self):
        self._big = {}                    # 키 → (큰 그림, 만든 크기)
        self._dim = {}
        self._sh = {}

    def clear(self):
        self._big.clear()
        self._dim.clear()
        self._sh.clear()

    def forget(self, key):
        self._big.pop(key, None)
        self._dim.pop(key, None)
        self._sh.pop(key, None)

    def big(self, key, name, path, px):
        """px(실제 화소) 크기의 그림. 한 번 만든 것은 같은 크기면 다시 만들지 않아요."""
        px = max(16, int(px))
        hit = self._big.get(key)
        if hit and hit[1] >= px:
            return hit[0]
        pm = _hires(path, px)
        try:
            ic = resolve_icon({"name": name, "path": path}) if (path and pm is None) else None
            if pm is None and ic is not None:
                pm = ic.pixmap(QSize(px, px))
                if pm.isNull():
                    pm = None
        except Exception as exc:          # noqa: BLE001
            print("독 아이콘 읽기 실패:", name, exc)
            pm = None
        if pm is None:
            pm = letter_pixmap(name, px)
        else:
            pm = smooth_up(pm, px)
        self._big[key] = (pm, px)
        self._dim.pop(key, None)
        return pm

    def dim(self, key, name, path, px):
        """뒤에 겹쳐 놓을 어두운 그림 (밝기 약 78%)."""
        pm = self.big(key, name, path, px)
        hit = self._dim.get(key)
        if hit is not None and hit[1] is pm:
            return hit[0]
        out = QPixmap(pm)
        p = QPainter(out)
        p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
        p.fillRect(out.rect(), QColor(0, 0, 0, 56))
        p.end()
        self._dim[key] = (out, pm)
        return out

    def shadow(self, key, pm):
        """그 아이콘의 그림자 그림 (아이콘 그림이 바뀌면 다시 만들어요)."""
        hit = self._sh.get(key)
        if hit is not None and hit[1] is pm:
            return hit[0]
        try:
            sp = make_shadow(pm)
        except Exception as exc:          # noqa: BLE001
            print("아이콘 그림자 만들기 실패:", exc)
            return None
        self._sh[key] = (sp, pm)
        return sp
