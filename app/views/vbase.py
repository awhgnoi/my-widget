"""화면(뷰) 공통 도구: 논리 좌표로 그리는 바탕 클래스, 박스(Card), 자주 쓰는 그리기 함수.

모든 화면은 '칸 130x80 기준(배율 1.0)' 좌표로 그리고, 화면 배율(self.k)만큼 한꺼번에 키워요.
그래서 모니터가 달라도(FHD/QHD) 같은 모양이 같은 비율로 나와요.
"""
import math
from functools import lru_cache

from PySide6.QtCore import Property, QPointF, QRectF, Qt, Signal

from anim import Anim
from PySide6.QtGui import (QBrush, QColor, QFontMetrics, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPainterPathStroker,
                           QPen)
from PySide6.QtWidgets import QVBoxLayout, QWidget

from common import make_font
from theme import T


@lru_cache(maxsize=512)
def font(px, bold=False):
    return make_font(int(round(px)), bold)


@lru_cache(maxsize=512)
def metrics(px, bold=False):
    return QFontMetrics(font(px, bold))


@lru_cache(maxsize=4096)
def text_w(s, px, bold=False):
    """글자 너비. 같은 글자·크기는 다시 재지 않고 기억해 둬요 (시계 숫자가 움직이는 동안 매 프레임 쓰여요)."""
    return metrics(px, bold).horizontalAdvance(s)


def with_alpha(c, a):
    c = QColor(c)
    c.setAlpha(int(max(0, min(255, a))))
    return c


def css_color(text):
    """'rgba(255,255,255,0.10)' 같은 글자를 QColor 로 바꿔요."""
    if text.startswith("rgba"):
        r, g, b, a = [x.strip() for x in text[text.index("(") + 1:-1].split(",")]
        return QColor(int(r), int(g), int(b), int(float(a) * 255))
    return QColor(text)


def draw_text(p, rect, s, px, color, bold=False, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True):
    f = font(px, bold)
    p.setFont(f)
    p.setPen(QColor(color))
    if elide:
        s = metrics(px, bold).elidedText(s, Qt.ElideRight, max(1, int(rect.width())))
    p.drawText(QRectF(rect), align, s)


def draw_centered(p, cx, cy, s, px, color, bold=False):
    """글자 '모양'의 정중앙을 (cx, cy)에 맞춰 그려요. 글꼴마다 위아래 여백이 달라도 원 한가운데에 와요."""
    f = font(px, bold)
    p.setFont(f)
    p.setPen(QColor(color))
    br = QFontMetricsF(f).tightBoundingRect(s)
    p.drawText(QPointF(cx - br.center().x(), cy - br.center().y()), s)


# ───────────────────────── 바탕 클래스 ─────────────────────────
class BaseView(QWidget):
    """논리 좌표(배율 1.0 기준)로 그리는 화면의 바탕. self.k = 화면 배율, self.opts = 이 위젯의 설정."""

    def __init__(self):
        super().__init__()
        self.k = 1.0
        self.opts = {}
        self.hits = []                      # [(QRectF, 이름)] 그릴 때마다 새로 채워요 (논리 좌표)
        self.setMouseTracking(True)

    @property
    def lw(self):
        return self.width() / self.k

    @property
    def lh(self):
        return self.height() / self.k

    def opt(self, key, default=None):
        return self.opts.get(key, default)

    def apply_opts(self, opts):
        self.opts = dict(opts or {})
        self.update()

    def begin(self):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)      # 그림(아이콘)을 줄이거나 늘려도 깨지지 않게
        p.scale(self.k, self.k)
        self.hits = []
        return p

    def lpos(self, e):
        pt = e.position()
        return QPointF(pt.x() / self.k, pt.y() / self.k)

    def hit_at(self, pos):
        for rect, name in reversed(self.hits):
            if rect.contains(pos):
                return name
        return None

    def add_hit(self, rect, name):
        self.hits.append((QRectF(rect), name))

    def update_cursor(self, name):
        self.setCursor(Qt.PointingHandCursor if name else Qt.ArrowCursor)


# ───────────────────────── 박스 (카드) ─────────────────────────
class Card(QWidget):
    """기능 하나를 담는 박스. 각자 배경과 둥근 모서리를 따로 가져요."""
    clicked = Signal(str)

    def __init__(self, kind, view, opacity, scale=1.0):
        super().__init__()
        self.kind, self.view, self.bg_opacity, self.scale = kind, view, opacity, scale
        self.hot = False
        self.grow_v = 0.0
        self.on_grow = None
        self._margin = None
        self.ganim = Anim(self, b"grow", self)
        self.ganim.setDuration(240)
        self.box = QVBoxLayout(self)
        if hasattr(view, "k"):
            view.k = scale                     # 화면 배율을 화면(뷰)에도 알려 줘요
        self.box.addWidget(view)
        self._apply_margins()
        if hasattr(view, "grow_request"):
            view.grow_request.connect(self.set_grow_target)

    # 한 줄짜리(높이 100 미만) 박스는 여백을 줄여서 내용이 꽉 차 보이게 해요
    def _apply_margins(self):
        lh = (self.height() - round(self.grow_v)) / max(self.scale, 0.1)
        if self.height() < 2:
            lh = 999
        m = (11, 7, 11, 7) if lh < 100 else (14, 12, 14, 12)
        if getattr(self.view, "tight", False):
            m = (7, 6, 7, 6)
        if m != self._margin:
            self._margin = m
            self.box.setContentsMargins(*[int(round(x * self.scale)) for x in m])

    def resizeEvent(self, e):
        self._apply_margins()
        super().resizeEvent(e)

    def get_grow(self):
        return self.grow_v

    def set_grow(self, v):
        self.grow_v = v
        if self.on_grow:
            self.on_grow()

    grow = Property(float, get_grow, set_grow)

    def set_grow_target(self, px):
        self.ganim.stop()
        self.ganim.setStartValue(self.grow_v)
        self.ganim.setEndValue(float(px))
        self.ganim.start()

    def reset(self):
        """위젯이 숨겨질 때 펼친 것을 접어요."""
        self.ganim.stop()
        if hasattr(self.view, "reset"):
            self.view.reset()
        self.set_grow(0.0)

    def enterEvent(self, _):
        self.hot = True
        self.update()

    def leaveEvent(self, _):
        self.hot = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.kind)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rad = 24 * self.scale
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, rad, rad)
        bg = QColor(T.card_bg)
        bg.setAlphaF(self.bg_opacity)
        p.fillPath(path, bg)
        hi = QLinearGradient(0, rect.top(), 0, rect.bottom())          # 위쪽이 살짝 밝은 유리 느낌
        hi.setColorAt(0.0, T.card_hi)
        hi.setColorAt(0.5, with_alpha(T.card_hi, 0))
        p.fillPath(path, QBrush(hi))
        p.setPen(QPen(T.border, 1))
        p.drawPath(path)
        if self.hot:                                  # 마우스를 올리면 테두리가 은은하게 빛나요
            for width, alpha in ((8, 22), (5, 46), (2.5, 100)):
                c = QColor(T.accent)
                c.setAlpha(alpha)
                p.setPen(QPen(c, width))
                p.drawPath(path)
            p.setPen(QPen(QColor(T.accent_text), 1.1))
            p.drawPath(path)


# ───────────────────────── 그리기 조각 ─────────────────────────
def accent_grad(x0, y0, x1, y1):
    """강조색 그라데이션 (밝은 하늘빛 -> 강조색). 목업의 진행바·선택 표시에 써요."""
    base = QColor(T.accent)
    h, sat, v, _a = base.getHsvF()
    light = QColor.fromHsvF((h - 0.04) % 1.0 if h >= 0 else 0, max(0.0, sat * 0.78), min(1.0, v + 0.06))
    g = QLinearGradient(x0, y0, x1, y1)
    g.setColorAt(0, light)
    g.setColorAt(1, base)
    return g


def draw_slider(p, x0, x1, cy, frac, dim=False, knob=7.0, th=4.0):
    """곧은 슬라이더 (볼륨용). 물결 재생바와 모양이 달라서 구분돼요."""
    frac = max(0.0, min(1.0, frac))
    p.setPen(Qt.NoPen)
    p.setBrush(T.track2)
    p.drawRoundedRect(QRectF(x0, cy - th / 2, x1 - x0, th), th / 2, th / 2)
    fx = x0 + (x1 - x0) * frac
    p.setBrush(QColor(T.text3) if dim else QBrush(accent_grad(x0, 0, max(fx, x0 + 1), 0)))
    p.drawRoundedRect(QRectF(x0, cy - th / 2, max(fx - x0, th), th), th / 2, th / 2)
    p.setBrush(QColor("#ffffff"))
    p.setPen(QPen(QColor(0, 0, 0, 55), 0.8))
    p.drawEllipse(QPointF(fx, cy), knob, knob)


def draw_wave(p, x0, x1, cy, frac, phase, amp, color, width=2.0, wl=10.0):
    """물결 재생바: 재생된 부분은 물결, 남은 부분은 곧은 선. amp=0 이면 곧은 선이에요."""
    frac = max(0.0, min(1.0, frac))
    xk = x0 + (x1 - x0) * frac
    p.setPen(QPen(T.track2, width, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(xk, cy), QPointF(x1, cy))
    path = QPainterPath()
    x, first = x0, True
    while True:
        a = amp * min(1.0, max(0.0, (xk - x)) / 7.0)            # 끝(손잡이)에서는 물결이 잦아들어요
        pt = QPointF(x, cy + a * math.sin((x - x0) / wl * 2 * math.pi - phase))
        if first:
            path.moveTo(pt)
            first = False
        else:
            path.lineTo(pt)
        if x >= xk:
            break
        x = min(x + 1.5, xk)
    p.setPen(QPen(QBrush(accent_grad(x0, 0, max(xk, x0 + 1), 0)) if color == QColor(T.accent) else color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(xk, cy), width * 1.7, width * 1.7)


def draw_marquee(p, rect, s, px, color, t, bold=False, enabled=True, speed=28.0, pause=1.4, align=Qt.AlignLeft):
    """한 줄 글자가 칸보다 길면 옆으로 흐르고(양 끝은 흐려져요), 짧으면 그대로 그려요. 흐르는 중이면 True."""
    f = font(px, bold)
    fmx = QFontMetrics(f)
    rect = QRectF(rect)
    tw, w = fmx.horizontalAdvance(s), rect.width()
    p.setFont(f)
    if tw <= w or not enabled or w < 20:
        txt = s if tw <= w else fmx.elidedText(s, Qt.ElideRight, int(w))
        p.setPen(QColor(color))
        p.drawText(rect, align | Qt.AlignVCenter, txt)
        return False
    gap = 36.0
    cycle = tw + gap
    ph = t % (pause + cycle / speed)
    off = 0.0 if ph < pause else (ph - pause) * speed
    fade = min(14.0, w * 0.2)
    c, c0 = QColor(color), with_alpha(color, 0)
    g = QLinearGradient(rect.left(), 0, rect.right(), 0)
    g.setColorAt(0.0, c0 if off > 0 else c)
    g.setColorAt(min(fade / w, 0.45), c)
    g.setColorAt(max(1 - fade / w, 0.55), c)
    g.setColorAt(1.0, c0)
    p.save()
    p.setClipRect(rect)
    p.setPen(QPen(QBrush(g), 1))
    for k in (0, 1):
        p.drawText(QRectF(rect.left() - off + k * cycle, rect.top(), tw + 4, rect.height()), Qt.AlignLeft | Qt.AlignVCenter, s)
    p.restore()
    return True


def draw_ring(p, cx, cy, r, frac, color, width=5.0, dim=False):
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(T.track2, width, Qt.SolidLine, Qt.RoundCap))
    p.drawEllipse(QPointF(cx, cy), r, r)
    if frac > 0.001:
        p.setPen(QPen(QColor(T.text3) if dim else QColor(color), width, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), 90 * 16, -int(360 * 16 * min(frac, 1.0)))


def draw_speaker(p, cx, cy, size, level, muted=False, color=None):
    """스피커 아이콘. level 0~100 에 따라 소리 물결이 1~2개."""
    color = QColor(color or T.text_hi)
    s = size / 20.0
    p.save()
    p.translate(cx, cy)
    p.scale(s, s)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    body = QPainterPath()
    body.moveTo(-9, -3.5)
    body.lineTo(-5, -3.5)
    body.lineTo(0, -8)
    body.lineTo(0, 8)
    body.lineTo(-5, 3.5)
    body.lineTo(-9, 3.5)
    body.closeSubpath()
    p.drawPath(body)
    p.setBrush(Qt.NoBrush)
    if level is None:
        pass
    elif muted or level == 0:
        p.setPen(QPen(QColor(T.sun), 1.9, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(3, -4), QPointF(9, 4))
        p.drawLine(QPointF(9, -4), QPointF(3, 4))
    else:
        p.setPen(QPen(color, 1.9, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(QRectF(-3, -5, 10, 10), -50 * 16, 100 * 16)
        if level >= 50:
            p.drawArc(QRectF(-4, -9, 17, 18), -50 * 16, 100 * 16)
    p.restore()


def draw_chevron(p, cx, cy, size, direction, color, width=1.8):
    """direction: 'l' 'r' 'u' 'd'"""
    s = size / 2
    pts = {"l": ((s * .5, -s), (-s * .5, 0), (s * .5, s)), "r": ((-s * .5, -s), (s * .5, 0), (-s * .5, s)),
           "u": ((-s, s * .5), (0, -s * .5), (s, s * .5)), "d": ((-s, -s * .5), (0, s * .5), (s, -s * .5))}[direction]
    p.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(cx + pts[0][0], cy + pts[0][1])
    path.lineTo(cx + pts[1][0], cy + pts[1][1])
    path.lineTo(cx + pts[2][0], cy + pts[2][1])
    p.drawPath(path)


def draw_transport_icon(p, kind, cx, cy, size, color):
    """이전/다음/재생/일시정지 아이콘."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    h = size / 2
    if kind in ("prev", "next"):
        d = -1 if kind == "prev" else 1
        for off in (-h * 0.45, h * 0.45):
            tri = QPainterPath()
            tri.moveTo(cx + off + d * h * 0.55, cy)
            tri.lineTo(cx + off - d * h * 0.45, cy - h * 0.8)
            tri.lineTo(cx + off - d * h * 0.45, cy + h * 0.8)
            tri.closeSubpath()
            p.drawPath(tri)
    elif kind in ("shuffle", "repeat", "repeat1"):
        pen = QPen(QColor(color), max(1.4, size * 0.09))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        w, k = size * 0.62, size * 0.30
        a = size * 0.16
        if kind == "shuffle":                                    # 엇갈리는 두 화살표
            for y0, y1 in ((-k, k), (k, -k)):
                path = QPainterPath()
                path.moveTo(cx - w, cy + y0)
                path.cubicTo(cx - w * 0.1, cy + y0, cx + w * 0.1, cy + y1, cx + w, cy + y1)
                p.drawPath(path)
                p.drawLine(QPointF(cx + w - a, cy + y1 - a), QPointF(cx + w, cy + y1))
                p.drawLine(QPointF(cx + w - a, cy + y1 + a), QPointF(cx + w, cy + y1))
        else:                                                    # 반복: 돌아가는 화살표 (한 곡이면 가운데에 1)
            loop = QPainterPath()
            loop.addRoundedRect(QRectF(cx - w, cy - k, 2 * w, 2 * k), k * 0.9, k * 0.9)
            p.drawPath(loop)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color))
            tri = QPainterPath()
            tri.moveTo(cx + a * 1.5, cy - k - a * 1.1)
            tri.lineTo(cx + a * 1.5, cy - k + a * 1.1)
            tri.lineTo(cx + a * 3.2, cy - k)
            tri.closeSubpath()
            p.setBrush(QColor(color))
            p.drawPath(tri)
            if kind == "repeat1":
                p.setPen(QPen(QColor(color), max(1.4, size * 0.1)))
                p.drawLine(QPointF(cx - a * 0.2, cy - k * 0.45), QPointF(cx + a * 0.4, cy - k * 0.75))
                p.drawLine(QPointF(cx + a * 0.4, cy - k * 0.75), QPointF(cx + a * 0.4, cy + k * 0.55))
    elif kind == "play":
        tri = QPainterPath()
        tri.moveTo(cx - h * 0.45, cy - h * 0.8)
        tri.lineTo(cx + h * 0.8, cy)
        tri.lineTo(cx - h * 0.45, cy + h * 0.8)
        tri.closeSubpath()
        p.drawPath(tri)
    elif kind == "pause":
        p.drawRoundedRect(QRectF(cx - h * 0.6, cy - h * 0.8, h * 0.45, h * 1.6), 1.5, 1.5)
        p.drawRoundedRect(QRectF(cx + h * 0.15, cy - h * 0.8, h * 0.45, h * 1.6), 1.5, 1.5)
    p.restore()


COND_KO = {"clear": "맑음", "partly": "구름 많음", "cloudy": "흐림", "rain": "비", "snow": "눈", "thunder": "뇌우"}


def _cloud_path(cx, cy, s, sc=1.0):
    """구름 윤곽 하나로 합친 경로 (왼쪽 작은 둔덕, 가운데 큰 둔덕, 오른쪽 둔덕, 평평한 바닥)."""
    path = QPainterPath()
    path.setFillRule(Qt.WindingFill)                 # 겹친 도형을 하나의 바깥 윤곽으로 합쳐요
    k = s * sc
    path.addEllipse(QPointF(cx - 0.24 * k, cy + 0.05 * k + 0.045 * k), 0.17 * k, 0.17 * k)
    path.addEllipse(QPointF(cx + 0.02 * k, cy - 0.07 * k + 0.045 * k), 0.25 * k, 0.25 * k)
    path.addEllipse(QPointF(cx + 0.27 * k, cy + 0.07 * k + 0.045 * k), 0.16 * k, 0.16 * k)
    path.addRoundedRect(QRectF(cx - 0.40 * k, cy + 0.05 * k + 0.045 * k, 0.83 * k, 0.18 * k), 0.09 * k, 0.09 * k)
    return path.simplified()


def draw_weather_icon(p, cond, cx, cy, s):
    """날씨 아이콘을 선으로 그려요 (s = 아이콘 크기). 구름은 글자색 윤곽선, 해·번개는 주황, 비는 파랑, 눈은 하늘색."""
    s = s * 1.15
    lw = max(1.3, s * 0.058)
    line = QColor(T.text)
    orange, rain_c, snow_c = QColor("#f5a623"), QColor("#2f7fd8"), QColor("#6bbfe0")
    p.save()
    p.setRenderHint(QPainter.Antialiasing)

    def pen(col, w=None):
        p.setPen(QPen(col, w or lw, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)

    def sun(x, y, r, clip=None):
        p.save()
        if clip is not None:
            p.setClipPath(clip)
        pen(orange)
        p.drawEllipse(QPointF(x, y), r, r)
        for k in range(8):
            a = k * math.pi / 4
            p.drawLine(QPointF(x + math.cos(a) * r * 1.5, y + math.sin(a) * r * 1.5),
                       QPointF(x + math.cos(a) * r * 1.95, y + math.sin(a) * r * 1.95))
        p.restore()

    def cloud(dy=0.0, sc=1.0, ox=0.0):
        path = _cloud_path(cx + ox, cy + dy, s, sc)
        pen(line)
        p.drawPath(path)
        return path

    if cond == "clear":
        sun(cx, cy, 0.2 * s)
    elif cond == "partly":
        cl = _cloud_path(cx - 0.1 * s, cy + 0.14 * s, s, 0.78)
        big = QPainterPath()
        big.addRect(QRectF(cx - s, cy - s, 2 * s, 2 * s))
        gap = QPainterPathStroker()
        gap.setWidth(lw * 2.6)
        cut = big.subtracted(cl.united(gap.createStroke(cl)))                          # 구름 뒤로 해가 가려지게 구름 둘레를 비워요
        sun(cx + 0.18 * s, cy - 0.17 * s, 0.14 * s, cut)
        pen(line)
        p.drawPath(cl)
    elif cond == "cloudy":
        cloud(0.0)
    elif cond == "rain":
        cloud(-0.12 * s)
        pen(rain_c, lw * 1.15)
        for dx in (-0.14, 0.02, 0.18):
            p.drawLine(QPointF(cx + dx * s + 0.05 * s, cy + 0.2 * s), QPointF(cx + dx * s - 0.02 * s, cy + 0.4 * s))
    elif cond == "snow":
        cloud(-0.12 * s)
        pen(snow_c, lw * 0.9)
        fx, fy, r = cx, cy + 0.3 * s, 0.09 * s
        for k in range(3):
            a = k * math.pi / 3 + math.pi / 6
            p.drawLine(QPointF(fx + math.cos(a) * r, fy + math.sin(a) * r), QPointF(fx - math.cos(a) * r, fy - math.sin(a) * r))
        p.setPen(Qt.NoPen)
        p.setBrush(snow_c)
        for dx in (-0.2, 0.2):
            p.drawEllipse(QPointF(cx + dx * s, fy + 0.02 * s), 0.028 * s, 0.028 * s)
    elif cond == "thunder":
        cloud(-0.12 * s)
        pen(orange, lw * 1.1)
        bolt = QPainterPath()
        bolt.moveTo(cx + 0.07 * s, cy + 0.14 * s)
        bolt.lineTo(cx - 0.05 * s, cy + 0.3 * s)
        bolt.lineTo(cx + 0.04 * s, cy + 0.3 * s)
        bolt.lineTo(cx - 0.06 * s, cy + 0.46 * s)
        p.drawPath(bolt)
        pen(rain_c, lw * 1.0)
        for dx in (-0.2, 0.2):
            p.drawLine(QPointF(cx + dx * s + 0.03 * s, cy + 0.24 * s), QPointF(cx + dx * s - 0.02 * s, cy + 0.36 * s))
    p.restore()


# 블루투스 기기 종류 (이름의 일부로 추정 — 이름이 낯설면 일반 기기로 그려요)
def device_kind(name):
    n = name.lower()
    if any(k in n for k in ("airpods", "buds", "headphone", "headset", "earphone", "earbud", "wh-", "wf-", "bose", "jabra", "이어폰", "헤드")):
        return "headset"
    if any(k in n for k in ("keys", "keyboard", "k380", "k780", "키보드")):
        return "keyboard"
    if any(k in n for k in ("mouse", "master", "anywhere", "trackball", "ergo", "touchpad", "trackpad", "마우스", "터치패드")):
        return "mouse"
    if any(k in n for k in ("phone", "galaxy", "iphone", "pixel", "폰")):
        return "phone"
    return "generic"


def draw_device_icon(p, kind, cx, cy, size, color):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    s = size
    col = QColor(color)
    pen = QPen(col, max(1.3, s * 0.075), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if kind == "headset":
        p.drawArc(QRectF(cx - s * .36, cy - s * .42, s * .72, s * .76), 0, 180 * 16)
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(cx - s * .44, cy - s * .02, s * .2, s * .38), s * .08, s * .08)
        p.drawRoundedRect(QRectF(cx + s * .24, cy - s * .02, s * .2, s * .38), s * .08, s * .08)
    elif kind == "keyboard":
        p.drawRoundedRect(QRectF(cx - s * .46, cy - s * .26, s * .92, s * .52), s * .1, s * .1)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        for row, n in enumerate((4, 4)):
            for i in range(n):
                p.drawEllipse(QPointF(cx - s * .27 + i * s * .18, cy - s * .09 + row * s * .16), s * .035, s * .035)
        p.drawRoundedRect(QRectF(cx - s * .2, cy + s * .1, s * .4, s * .05), s * .02, s * .02)
    elif kind == "mouse":
        p.drawRoundedRect(QRectF(cx - s * .22, cy - s * .4, s * .44, s * .8), s * .22, s * .22)
        p.drawLine(QPointF(cx, cy - s * .4), QPointF(cx, cy - s * .08))
        p.drawLine(QPointF(cx - s * .22, cy - s * .08), QPointF(cx + s * .22, cy - s * .08))
    elif kind == "phone":
        p.drawRoundedRect(QRectF(cx - s * .25, cy - s * .42, s * .5, s * .84), s * .1, s * .1)
        p.drawLine(QPointF(cx - s * .07, cy + s * .32), QPointF(cx + s * .07, cy + s * .32))
    else:
        path = QPainterPath()
        path.moveTo(cx - s * .2, cy - s * .2)
        path.lineTo(cx + s * .2, cy + s * .2)
        path.lineTo(cx, cy + s * .4)
        path.lineTo(cx, cy - s * .4)
        path.lineTo(cx + s * .2, cy - s * .2)
        path.lineTo(cx - s * .2, cy + s * .2)
        p.drawPath(path)
    p.restore()


def draw_pill(p, right, cy, s, px=11, bold=True, max_w=None, h=20.0):
    """오른쪽 끝(right)에 맞춘 알약 모양 배지. 그린 너비를 돌려줘요."""
    from PySide6.QtGui import QFontMetrics as _FM
    f = font(px, bold)
    tw = _FM(f).horizontalAdvance(s)
    if max_w is not None and tw > max_w - 16:
        s = _FM(f).elidedText(s, Qt.ElideRight, int(max(10, max_w - 16)))
        tw = _FM(f).horizontalAdvance(s)
    w = tw + 16
    rect = QRectF(right - w, cy - h / 2, w, h)
    p.setPen(Qt.NoPen)
    p.setBrush(with_alpha(T.accent, 64 if T.dark else 42))
    p.drawRoundedRect(rect, h / 2, h / 2)
    draw_text(p, rect, s, px, T.accent_text, bold, Qt.AlignCenter, elide=False)
    return w
