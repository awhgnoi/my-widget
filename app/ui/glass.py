"""위젯·독·팝업·알림이 함께 쓰는 유리 판 그리기. 같은 재료(우윳빛 반투명 + 곱게 간 결 + 두께 있는 테두리 + 바깥으로만 깔리는 그림자)를
한 곳에서 그려서, 어느 창이든 같은 물건처럼 보이게 해요.

반지름 규칙 (단위 = 배율을 곱하기 전 값): 큰 판 → 안쪽 칸 → 작은 알약 순으로 줄어들고, 안쪽 칸의 반지름은 '판 반지름 − 안쪽 여백'에 가깝게 맞춰요.
    R_PILL 독 판(높이의 절반을 넘지 않게) · R_POP 팝업·서랍·상태 막대 · R_CARD 독 타일·미리보기 카드 · R_CHIP 이름표·작은 단추"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainterPath, QPen, QPixmap

from theme import T

R_PILL, R_POP, R_CARD, R_CHIP = 30.0, 24.0, 16.0, 9.0
SHADOW_SPREAD, SHADOW_DY = 24.0, 0.22                      # 그림자 번지는 폭(단위) · 아래로 내려앉는 비율(폭의 몇 배)
_GRAIN = {}


def frost_grain():
    """뿌연 유리 느낌을 내는 아주 옅은 잔무늬 (한 번 만들어 두고 다시 써요)."""
    key = T.dark
    if key not in _GRAIN:
        import random
        rnd = random.Random(7)
        img = QImage(96, 96, QImage.Format_ARGB32)
        for y in range(96):
            for x in range(96):
                a = rnd.randint(0, 20 if T.dark else 12)
                img.setPixelColor(x, y, QColor(255, 255, 255, a) if T.dark else QColor(110, 100, 90, a))
        _GRAIN[key] = QPixmap.fromImage(img)
    return _GRAIN[key]


def paint_shadow(p, rect, radius, spread, strength, dy=0.0):
    """겹겹이 번지는 부드러운 그림자. 바깥쪽으로 갈수록 빠르게 옅어져요."""
    if spread < 2 or strength <= 0:
        return
    n = 10
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0))
    for i in range(n, 0, -1):                                   # 바깥 층부터 안쪽으로
        w = (1 - (i - 1) / n) ** 2 - (1 - i / n) ** 2           # 바깥으로 갈수록 (1-u)^2 로 줄어드는 몫
        p.setOpacity(max(0.0, min(1.0, strength * w)))
        g = spread * i / n
        p.drawRoundedRect(QRectF(rect).adjusted(-g, -g + dy, g, g + dy), radius + g, radius + g)
    p.restore()


def shadow_strength(scale=1.0):
    """위젯과 같은 그림자 진하기 (어두운 배경 0.35 / 밝은 배경 0.21)."""
    return T.shadow / 255.0 * 0.75 * scale


def paint_outer_shadow(p, rect, rad, spread, bounds, strength=None, dy=None):
    """판 바깥에만 깔리는 그림자: 판 안쪽은 비워 둬서 반투명한 판 뒤가 어두워지지 않고, 가장자리만 부드럽게 가라앉아요.
    bounds = 그림자를 그릴 수 있는 전체 사각형(창 전체)."""
    if spread < 2:
        return
    full = QPainterPath()
    full.addRect(QRectF(bounds))
    inner = QPainterPath()
    inner.addRoundedRect(QRectF(rect), rad, rad)
    p.save()
    p.setClipPath(full.subtracted(inner))
    paint_shadow(p, rect, rad, spread, shadow_strength() if strength is None else strength, spread * SHADOW_DY if dy is None else dy)
    p.restore()


def paint_slab(p, rect, rad, thin=False):
    """두께감이 있는 판 유리: 위쪽 빛 번짐, 모서리 하이라이트(위·왼쪽이 밝고 아래·오른쪽이 어두움), 안쪽 두께 선.
    thin=True 는 작은 판(이름표·단추)용으로 테두리만 가늘게 그려요."""
    r = QRectF(rect).adjusted(0.6, 0.6, -0.6, -0.6)
    path = QPainterPath()
    path.addRoundedRect(r, rad, rad)
    sheen = QLinearGradient(r.topLeft(), QPointF(r.left() + r.width() * 0.35, r.bottom()))
    sheen.setColorAt(0.0, QColor(255, 255, 255, 46 if T.dark else 120))
    sheen.setColorAt(0.28, QColor(255, 255, 255, 12 if T.dark else 36))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillPath(path, sheen)
    edge = QLinearGradient(r.topLeft(), r.bottomRight())                  # 바깥 테두리: 빛 받는 쪽이 밝아요
    edge.setColorAt(0.0, QColor(255, 255, 255, 190 if T.dark else 255))
    edge.setColorAt(0.5, QColor(255, 255, 255, 60 if T.dark else 150))
    edge.setColorAt(1.0, QColor(255, 255, 255, 120 if T.dark else 200))
    p.setPen(QPen(QBrush(edge), 1.0 if thin else 1.6))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    if thin:
        return
    ri = r.adjusted(2.2, 2.2, -2.2, -2.2)                                  # 안쪽 선: 유리 두께의 단면
    inner = QPainterPath()
    inner.addRoundedRect(ri, max(2.0, rad - 2.2), max(2.0, rad - 2.2))
    ig = QLinearGradient(ri.topLeft(), ri.bottomRight())
    ig.setColorAt(0.0, QColor(255, 255, 255, 30 if T.dark else 70))
    ig.setColorAt(1.0, QColor(0, 0, 0, 38 if T.dark else 22))
    p.setPen(QPen(QBrush(ig), 1.0))
    p.drawPath(inner)


def panel_color(bump=0):
    """위젯 판과 같은 우윳빛 바탕색. bump 만큼 덜 비치게 해요 (글자가 많은 작은 창용)."""
    c = QColor(T.panel_bg)
    if bump:
        c.setAlpha(max(0, min(255, c.alpha() + int(bump))))
    return c


def paint_panel(p, rect, rad, color=None, thin=False, grain=True):
    """우윳빛 바탕 + 유리 결 + 두께 테두리. (그림자는 paint_outer_shadow 로 따로)"""
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), rad, rad)
    p.fillPath(path, color if color is not None else T.panel_bg)
    if grain:
        p.fillPath(path, QBrush(frost_grain()))
    paint_slab(p, rect, rad, thin)


def paint_glass(p, rect, rad, bounds, spread, color=None, thin=False, shadow=True):
    """그림자 + 판을 한 번에. bounds = 창 전체 사각형."""
    if shadow:
        paint_outer_shadow(p, rect, rad, spread, bounds)
    paint_panel(p, rect, rad, color, thin)
