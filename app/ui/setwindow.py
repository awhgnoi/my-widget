"""위젯 창: 간편/전체 세트 하나당 창 하나. 붙어 있는 박스 묶음(그룹)마다 둥근 반투명 배경과 그림자가 깔리고,
그 범위가 마우스 인식 범위예요. 마우스 휠로 페이지를 넘기고, 아래쪽 알약 버튼으로 간편 ↔ 전체를 바꿔요."""
import time

from anim import Anim
from PySide6.QtCore import Property, QEasingCurve, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QWidget

import layout_store as LS
from geometry import cell_rect, rounded_region
from theme import T
from vbase import Card, draw_chevron, draw_text, text_w

SET_LABEL = {"simple": "간편", "full": "전체"}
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


class SetWindow(QWidget):
    def __init__(self, ctl, name):
        super().__init__()
        self.ctl, self.name = ctl, name
        self.pages = ctl.layouts[name]
        self.page = 0
        self.trail = set()              # 방금 거쳐 온 페이지들 (마우스가 새 페이지 그룹에 들어오기 전까지 그 범위도 유지)
        self._pp = 0.0
        self.last_wheel = 0.0
        self.pill_hot = False
        self._bg, self._bg_key = None, None      # 그림자·배경 판 그림을 한 번 그려 두고 다시 써요 (시계 숫자가 움직일 때마다 처음부터 다시 그리지 않게)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        geo, cfg = ctl.geo, ctl.cfg
        k = geo.scale
        bb = LS.bbox(self.pages) or (0, 0, 1, 1)
        self.bb = bb
        self.pad = round(14 * k)
        self.gutter = round(18 * k) if len(self.pages) > 1 else 0
        self.panel = bool(cfg.get("panel_background", True))
        self.sh = round(24 * k) if cfg.get("shadow", True) else 0
        r = cell_rect(geo, bb[0], bb[1], bb[2] - bb[0], bb[3] - bb[1])
        sg = geo.screen.geometry()
        m = max(self.sh, 3)                                       # 둥근 가장자리가 깨져 보이지 않게 최소 여유를 둬요
        self.left_side = getattr(geo, "side", "right") == "left"        # 왼쪽에 붙이면 페이지 점은 오른쪽에 둬요
        self.ml = max(0, min(m, r.x() - self.pad - (0 if self.left_side else self.gutter)))
        self.mb = m
        self.mt = max(0, min(m, r.y() - self.pad))                # 화면 위·오른쪽 밖으로는 그림자를 내지 않아요
        self.mr = max(0, min(m, sg.width() - (r.x() + r.width() + self.pad)))
        self.pill_h = round(24 * k)
        self.foot = 0                              # 전환 버튼은 없앴어요 (설정 > 위젯 수정에서 바꿔요)
        self.ox = self.ml + (0 if self.left_side else self.gutter) + self.pad
        self.oy = self.mt + self.pad
        self.origin = r.topLeft()
        extra_r = self.gutter if self.left_side else 0
        self.win_rect = QRect(sg.x() + r.x() - self.ox, sg.y() + r.y() - self.oy,
                              self.ox + r.width() + self.pad + extra_r + self.mr, self.oy + r.height() + self.pad + self.foot + self.mb)
        self.setGeometry(self.win_rect)
        self.page_h = self.height() + round(24 * k)
        self.cards = []
        for p, page in enumerate(self.pages):
            d = {}
            for wid in page:
                card = ctl.make_card(wid, self)
                card.clicked.connect(ctl.card_clicked)
                card.on_grow = self.layout_cards
                d[wid] = card
            self.cards.append(d)
        self.anim = Anim(self, b"pagePos")
        self.anim.setDuration(300)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.fade = Anim(self, b"windowOpacity")
        self.fade.finished.connect(self._fade_done)
        self.setWindowOpacity(0.0)
        self.layout_cards()

    def card_w(self):
        """박스 묶음 전체의 가로 폭 (그림자·여백 제외)."""
        return self.win_rect.width() - self.ox - self.pad - self.mr - (self.gutter if self.left_side else 0)

    # --- 위치 계산 (창 안쪽 좌표) ---
    def card_pos(self, b):
        r = cell_rect(self.ctl.geo, b["c"], b["r"], b["w"], b["h"])
        return QRect(self.ox + r.x() - self.origin.x(), self.oy + r.y() - self.origin.y(), r.width(), r.height())

    def group_rects(self, p):
        """페이지 p 의 그룹별 배경 범위 (페이지 오프셋 없음)."""
        out = []
        for members, _bb in LS.groups(self.pages[p]):
            rect = QRect()
            for k in members:
                rect = rect.united(self.card_pos(self.pages[p][k]))
            out.append(rect.adjusted(-self.pad, -self.pad, self.pad, self.pad))
        return out

    def hot_rects(self, p):
        """마우스 인식 범위 (화면 좌표). 펼쳐진 박스(볼륨 믹서 등)와 전환 버튼도 포함해요."""
        if not 0 <= p < len(self.pages):
            return []
        out = [r.translated(self.win_rect.topLeft()) for r in self.group_rects(p)]
        for card in self.cards[p].values():
            if card.grow_v > 1:
                out.append(card.geometry().translated(self.win_rect.topLeft()))
        pr = self.pill_rect()
        if not pr.isNull():
            out.append(pr.adjusted(-6, -6, 6, 6).translated(self.win_rect.topLeft()))
        return out

    # --- 전환 버튼 (간편 ↔ 전체) ---
    def other_name(self):
        return self.ctl.other_set(self.name)

    def pill_label(self):
        return f"{SET_LABEL[self.other_name()]} 보기" if self.other_name() else ""

    def pill_px(self):
        return max(10, round(11 * self.ctl.geo.scale))

    def pill_rect(self):
        """창 안쪽 좌표. 지금 페이지의 맨 아래 그룹 바로 밑, 오른쪽 끝."""
        if not self.foot:
            return QRect()
        rects = self.group_rects(self.page) if 0 <= self.page < len(self.pages) else []
        bottom = max((g.y() + g.height() for g in rects), default=self.oy + self.pad)
        k = self.ctl.geo.scale
        w = text_w(self.pill_label(), self.pill_px(), True) + round(34 * k)
        right = self.width() - self.mr - round(8 * k)
        return QRect(right - w, bottom + round(5 * k), w, self.pill_h)

    # --- 페이지 위치(애니메이션용 실수) ---
    def get_pp(self):
        return self._pp

    def set_pp(self, v):
        self._pp = v
        self.layout_cards()

    pagePos = Property(float, get_pp, set_pp)

    def shadow_units(self, p, off):
        """그림자와 배경을 깔 단위 [(QRect, 반지름)]. 배경이 켜져 있으면 그룹, 꺼져 있으면 박스 하나하나."""
        k = self.ctl.geo.scale
        if self.panel:
            return [(g.translated(0, off), 34 * k) for g in self.group_rects(p)]
        return [(card.geometry(), 24 * k) for card in self.cards[p].values()]

    def layout_cards(self):
        self._bg = None                                     # 박스 자리·페이지 위치가 바뀌면 배경도 다시 그려요
        geo = self.ctl.geo
        k = geo.scale
        ex = max(self.sh, 3)
        dy = self.sh * 0.22
        region = QRegion()
        for p, d in enumerate(self.cards):
            off = round((p - self._pp) * self.page_h)
            vis = abs(p - self._pp) < 1.0
            for wid, card in d.items():
                r = self.card_pos(self.pages[p][wid])
                g = round(card.grow_v)
                y, h = r.y(), r.height() + g
                if g > 0:                                   # 펼칠 때: 아래 여유가 있으면 아래로, 없으면 위로 늘어나요
                    room = self.height() - self.mb - self.foot - self.pad - (r.y() + r.height())
                    if g > room:
                        y -= g - max(room, 0)
                    card.raise_()
                card.setGeometry(r.x(), y + off, r.width(), h)
                card.setVisible(vis)
                if vis and g > 0:
                    region += QRegion(card.geometry())
        for p in range(len(self.cards)):
            off = round((p - self._pp) * self.page_h)
            if abs(p - self._pp) < 1.0:
                for rect, rad in self.shadow_units(p, off):
                    region += rounded_region(rect.adjusted(-ex, int(-ex + dy), ex, int(ex + dy)), rad + ex)
        if self.trail:                                      # 거쳐 온 페이지의 범위: 보이지 않지만 마우스 휠을 받아요
            for pg in self.trail:
                for g_ in self.group_rects(pg):
                    region += rounded_region(g_, 34 * k)
        if self.gutter:
            n, sp = len(self.pages), round(16 * k)
            h = n * sp
            gx = (self.ox + self.card_w()) if self.left_side else 0
            region += QRegion(gx, max(0, (self.height() - h) // 2), self.gutter + self.pad + (0 if self.left_side else self.ml), h)
        pr = self.pill_rect()
        if not pr.isNull():
            region += rounded_region(pr.adjusted(-2, -2, 2, 2), pr.height() / 2 + 2)
        self.setMask(region.intersected(QRegion(self.rect())))
        self.update()

    def paint_slab(self, p, rect, rad):
        """두께감이 있는 판 유리: 위쪽 빛 번짐, 모서리 하이라이트(위·왼쪽이 밝고 아래·오른쪽이 어두움), 안쪽 두께 선."""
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
        p.setPen(QPen(QBrush(edge), 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        ri = r.adjusted(2.2, 2.2, -2.2, -2.2)                                  # 안쪽 선: 유리 두께의 단면
        inner = QPainterPath()
        inner.addRoundedRect(ri, max(2.0, rad - 2.2), max(2.0, rad - 2.2))
        ig = QLinearGradient(ri.topLeft(), ri.bottomRight())
        ig.setColorAt(0.0, QColor(255, 255, 255, 30 if T.dark else 70))
        ig.setColorAt(1.0, QColor(0, 0, 0, 38 if T.dark else 22))
        p.setPen(QPen(QBrush(ig), 1.0))
        p.drawPath(inner)

    def paintEvent(self, _):
        key = (self.width(), self.height(), self.devicePixelRatioF(), T.dark, T.accent.rgba(), self.pill_hot)   # 테마 색은 (다크 여부, 강조색)으로 정해져요
        if self._bg is None or self._bg_key != key:
            dpr = self.devicePixelRatioF()
            pm = QPixmap(max(1, round(self.width() * dpr)), max(1, round(self.height() * dpr)))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.transparent)
            q = QPainter(pm)
            q.setRenderHint(QPainter.Antialiasing)
            self._paint_bg(q)
            q.end()
            self._bg, self._bg_key = pm, key
        p = QPainter(self)
        p.drawPixmap(0, 0, self._bg)

    def hideEvent(self, e):
        self._bg = None                                     # 숨겨 있는 동안은 그림을 들고 있지 않아요 (메모리)
        super().hideEvent(e)

    def _paint_bg(self, p):
        """그림자 · 우윳빛 판 · 유리 테두리 · 페이지 점 · 전환 버튼 (움직이지 않는 바탕 전체)."""
        geo = self.ctl.geo
        k = geo.scale
        strength = T.shadow / 255.0 * 0.75                      # 가장자리에서 가장 진한 정도 (어두운 배경 0.35 / 밝은 배경 0.21)
        full = QPainterPath()
        full.addRect(QRectF(self.rect()))
        for pg in range(len(self.pages)):
            off = round((pg - self._pp) * self.page_h)
            if abs(pg - self._pp) >= 1.0:
                continue
            units = self.shadow_units(pg, off)
            for rect, rad in units:
                if self.sh >= 2:
                    inner = QPainterPath()
                    inner.addRoundedRect(QRectF(rect), rad, rad)
                    p.setClipPath(full.subtracted(inner))           # 그림자는 박스 바깥에만 깔아요 (안쪽이 어두워지지 않게)
                    paint_shadow(p, rect, rad, self.sh, strength, self.sh * 0.22)
                    p.setClipping(False)
            if self.panel:
                for rect, rad in units:
                    path = QPainterPath()
                    path.addRoundedRect(QRectF(rect), rad, rad)
                    p.fillPath(path, T.panel_bg)                                          # 우윳빛 바탕
                    p.fillPath(path, QBrush(frost_grain()))                                # 곱게 간 유리 결
                    self.paint_slab(p, rect, rad)
        for pg in self.trail:                               # 거의 투명하지만 마우스 입력은 받는 영역
            for g in self.group_rects(pg):
                path = QPainterPath()
                path.addRoundedRect(QRectF(g), 34 * k, 34 * k)
                p.fillPath(path, QColor(0, 0, 0, 3))
        if self.gutter:
            n, sp = len(self.pages), round(16 * k)
            y0 = (self.height() - n * sp) / 2 + sp / 2
            cur = round(self._pp)
            cx = (self.ox + self.card_w() + self.pad + self.gutter / 2) if self.left_side else (self.ml + self.gutter / 2)
            for i in range(n):
                p.setPen(Qt.NoPen)
                col = QColor(T.accent if i == cur else T.text2)
                col.setAlpha(255 if i == cur else 120)
                p.setBrush(col)
                r = 4 if i == cur else 3
                p.drawEllipse(cx - r + 0.0, y0 + i * sp - r, 2 * r, 2 * r)
        pr = self.pill_rect()
        if not pr.isNull():
            rf = QRectF(pr)
            bg = QColor(T.card_bg)
            bg.setAlpha(205)
            p.setPen(QPen(T.panel_border, 1.0))
            p.setBrush(bg)
            p.drawRoundedRect(rf, rf.height() / 2, rf.height() / 2)
            if self.pill_hot:
                p.setPen(QPen(QColor(T.accent), 1.4))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(rf, rf.height() / 2, rf.height() / 2)
            px = self.pill_px()
            draw_text(p, QRectF(rf.x() + 12 * k, rf.y(), rf.width() - 30 * k, rf.height()), self.pill_label(), px, T.text_hi, True,
                      Qt.AlignLeft | Qt.AlignVCenter, elide=False)
            draw_chevron(p, rf.right() - 14 * k, rf.center().y() + 0.5, 6 * k, "d" if self.other_name() == "full" else "u",
                         T.text2, 1.5 * max(k, 1.0))

    def set_page(self, i, animate=True):
        i = max(0, min(len(self.pages) - 1, i))
        if i != self.page:
            self.trail.add(self.page)
        self.page = i
        self.trail.discard(i)
        self.anim.stop()
        if animate and self.isVisible() and abs(self._pp - i) > 0.001:
            self.anim.setStartValue(self._pp)
            self.anim.setEndValue(float(i))
            self.anim.start()
        else:
            self.set_pp(float(i))

    # --- 마우스 ---
    def wheelEvent(self, e):
        now = time.monotonic()
        if now - self.last_wheel < 0.45 or not e.angleDelta().y():
            e.accept()
            return
        self.last_wheel = now
        self.set_page(self.page + (-1 if e.angleDelta().y() > 0 else 1))   # 휠 아래 = 다음 페이지, 끝에서는 그대로
        e.accept()

    def mouseMoveEvent(self, e):
        pr = self.pill_rect()
        hot = (not pr.isNull()) and pr.contains(e.position().toPoint())
        if hot != self.pill_hot:
            self.pill_hot = hot
            self.setCursor(Qt.PointingHandCursor if hot else Qt.ArrowCursor)
            self.update()
        e.ignore()

    def leaveEvent(self, e):
        if self.pill_hot:
            self.pill_hot = False
            self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        pr = self.pill_rect()
        if e.button() == Qt.LeftButton and not pr.isNull() and pr.contains(e.position().toPoint()):
            self.ctl.switch_set(self.other_name())
            e.accept()
            return
        e.ignore()

    def card_at(self, pos):
        w = self.childAt(pos)
        while w is not None and not isinstance(w, Card):
            w = w.parentWidget()
        return w

    def contextMenuEvent(self, e):
        card = self.card_at(e.pos())
        self.ctl.window_menu(self, e.globalPos(), card.kind if card else None)

    # --- 나타남/사라짐 ---
    def fade_to(self, target, ms):
        self.fade.stop()
        if ms <= 0:
            self.setWindowOpacity(target)
            if target <= 0.0:
                self.hide()
            return
        self.fade.setDuration(ms)
        self.fade.setStartValue(self.windowOpacity())
        self.fade.setEndValue(target)
        self.fade.start()

    def _fade_done(self):
        if self.windowOpacity() <= 0.01:
            self.hide()

    def appear(self, policy):
        self.trail = set()
        for d in self.cards:
            for card in d.values():
                card.reset()
        if policy == "first":
            self.set_page(0, animate=False)
        if not self.isVisible():
            self.show()
        self.fade_to(1.0, self.ctl.cfg["fade_in_ms"])

    def disappear(self):
        if self.isVisible():
            self.fade_to(0.0, self.ctl.cfg["fade_out_ms"])
