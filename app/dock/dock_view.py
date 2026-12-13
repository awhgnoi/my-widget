"""독 창: 화면 아래 가운데에 떠 있는 둥근 판. 아이콘·타일(다운로드·메모·계산기·시계)을 그리고, 마우스(올리기·누르기·끌기)를 받아요.
무엇을 할지는 모두 컨트롤러(DockController)가 정해요 — 이 파일은 그리기와 마우스 판정만 해요.
길이는 '단위(ue = 배율 x 화면에 맞춘 축소)'를 곱한 화소예요 (프로토타입의 아이콘 54, 간격 10 기준)."""
import math
from datetime import datetime

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QWidget

import dock_model as M
from setwindow import paint_shadow
from theme import T
from vbase import draw_text, font, with_alpha

SH, HEAD, TAB_H, BOT = 24.0, 40.0, 0.0, 12.0           # 그림자 여백, 확대된 아이콘이 튀어나올 위쪽 여백, (예전 아래쪽 손잡이 칸: 손잡이를 판 위쪽으로 옮겨서 0), 아래 여백 (단위)
TILE_KEYS = ("dl", "memo", "calc", "clock")


def palette():
    if T.dark:
        return {"pill": QColor(40, 40, 52, 222), "border": QColor(255, 255, 255, 46), "hi": QColor(255, 255, 255, 22),
                "tile": QColor(255, 255, 255, 26), "tile_hot": QColor(255, 255, 255, 54), "tile_edge": QColor(255, 255, 255, 30),
                "text": QColor("#ffffff"), "sub": QColor("#c9cbd6"), "sep": QColor(255, 255, 255, 56), "dot": QColor(255, 255, 255, 225),
                "tab": QColor(40, 40, 52, 170), "tab_hot": QColor(70, 70, 90, 215), "chev": QColor(255, 255, 255, 215),
                "popup": QColor(36, 37, 48, 236), "popup_edge": QColor(255, 255, 255, 38), "card": QColor(255, 255, 255, 22),
                "card_hot": QColor(255, 255, 255, 40), "accent": QColor("#0a84ff"), "danger": QColor("#c42b1c"), "warn": QColor("#fca5a5")}
    return {"pill": QColor(250, 248, 245, 232), "border": QColor(255, 255, 255, 210), "hi": QColor(255, 255, 255, 120),
            "tile": QColor(0, 0, 0, 16), "tile_hot": QColor(0, 0, 0, 36), "tile_edge": QColor(0, 0, 0, 20),
            "text": QColor("#111827"), "sub": QColor("#6b7280"), "sep": QColor(0, 0, 0, 50), "dot": QColor(0, 0, 0, 170),
            "tab": QColor(250, 248, 245, 190), "tab_hot": QColor(255, 255, 255, 235), "chev": QColor(0, 0, 0, 170),
            "popup": QColor(252, 250, 247, 240), "popup_edge": QColor(0, 0, 0, 34), "card": QColor(0, 0, 0, 14),
            "card_hot": QColor(0, 0, 0, 30), "accent": QColor("#0a84ff"), "danger": QColor("#c42b1c"), "warn": QColor("#dc2626")}


class DockView(QWidget):
    def __init__(self, ctl):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.ctl = ctl
        self.ue = 1.0
        self.items, self.n_pinned = [], 0
        self.st = {}                                    # 아이콘 키 → {'s': 현재 크기, 'x': 판 안 위치, 'a': 나타남 정도}
        self.hover = None                               # ('icon', 키) / ('tile', 이름) / ('tab', None)
        self.press = None
        self.dragging = False
        self.now = datetime.now()
        self.stack_max = 2
        self.flip = False                               # True 면 위아래를 뒤집어 그려요 (독이 화면 위쪽에 있을 때: 아이콘은 아래로 커지고 손잡이·서랍은 아래쪽)
        self.clock_pct, self.shadow_pct = 130, 45          # 시계 글자 크기(%), 아이콘 그림자 세기(0~100)
        self.moving = False
        self.clock = QElapsedTimer()
        self._mask_key = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    # ───────────── 크기·배치 ─────────────
    @property
    def n_run(self):
        return len(self.items) - self.n_pinned

    def set_unit(self, ue):
        self.ue = max(0.3, float(ue))

    def window_size(self):
        ue = self.ue
        w = math.ceil(M.max_width(self.n_pinned, self.n_run, ue)) + 2 * round(SH * ue)
        h = round((SH + HEAD + (M.IC + 2 * M.PAD) + TAB_H + BOT) * ue)
        return w, h

    def _pill_y_n(self):
        return (SH + HEAD) * self.ue

    def pill_y(self):
        if self.flip:
            return self.window_size()[1] - self._pill_y_n() - (M.IC + 2 * M.PAD) * self.ue
        return self._pill_y_n()

    def _m(self, r):
        """뒤집어 그리는 중이면 (정상 배치 기준) 사각형을 창 안에서 위아래로 뒤집어 줘요."""
        if not self.flip:
            return r
        r = QRectF(r)
        return QRectF(r.left(), self.window_size()[1] - r.bottom(), r.width(), r.height())

    def hover_index(self):
        if self.dragging or not self.hover or self.hover[0] != "icon":
            return None
        return next((i for i, it in enumerate(self.items) if it["key"] == self.hover[1]), None)

    def sizes_now(self):
        base = M.IC * self.ue
        return [self.st.get(it["key"], {}).get("s", base) for it in self.items]

    def layout_now(self):
        return M.layout(self.n_pinned, self.n_run, None, self.ue, sizes=self.sizes_now())

    def layout_base(self):
        return M.layout(self.n_pinned, self.n_run, None, self.ue)

    def set_items(self, items, n_pinned):
        """items = [{'key','name','path','dim','n'(열린 창 수)}…] (고정한 것들 → 열려 있는 비고정 것들), n_pinned = 앞쪽 고정 개수."""
        self.items, self.n_pinned = list(items), n_pinned
        keys = [it["key"] for it in self.items]
        base = M.IC * self.ue
        for k in keys:
            if k not in self.st:
                self.st[k] = {"s": base * 0.4, "x": None, "a": 0.0}
        for k in list(self.st):
            if k not in keys:
                del self.st[k]
        self.kick()

    def kick(self):
        if not self.timer.isActive():
            self.clock.restart()
            self.timer.setInterval(max(4, round(1000 / max(30, min(144, getattr(self.ctl, "fps", 120))))))
            self.timer.start()
        self.update()

    def set_now(self, now):
        self.now = now
        self.update()

    def _tick(self):
        dt = min(0.05, self.clock.restart() / 1000.0)
        a_s, a_x, a_a = (1 - math.exp(-dt / t) for t in (0.055, 0.05, 0.09))
        ue = self.ue
        n = len(self.items)
        tgt = M.magnified(n, self.hover_index(), ue)
        busy = False
        for i, it in enumerate(self.items):
            s = self.st[it["key"]]
            s["s"] += (tgt[i] - s["s"]) * a_s
            s["a"] += (1.0 - s["a"]) * a_a
            if abs(tgt[i] - s["s"]) > 0.25 or s["a"] < 0.995:
                busy = True
        L = self.layout_now()
        for i, it in enumerate(self.items):
            s = self.st[it["key"]]
            tx = L["icons"][i][0]
            if s["x"] is None:
                s["x"] = tx
            else:
                s["x"] += (tx - s["x"]) * a_x
                if abs(tx - s["x"]) > 0.25:
                    busy = True
        if not busy:
            for i, it in enumerate(self.items):
                s = self.st[it["key"]]
                s["s"], s["a"], s["x"] = tgt[i], 1.0, L["icons"][i][0]
            self.timer.stop()
            self.update_mask()
        self.update()

    # ───────────── 좌표 ─────────────
    def origin_x(self, L):
        return (self.width() - L["width"]) / 2.0

    def icon_rect(self, key):
        """아이콘이 지금 그려진 모습(창 안 좌표)."""
        L = self.layout_now()
        x0, ue = self.origin_x(L), self.ue
        base = M.IC * ue
        for i, it in enumerate(self.items):
            if it["key"] == key:
                s = self.st[key]["s"]
                rx = self.st[key]["x"] if self.st[key]["x"] is not None else L["icons"][i][0]
                bottom = self._pill_y_n() + M.PAD * ue + base
                lift = (s / base - 1.0) * M.LIFT * ue
                return self._m(QRectF(x0 + rx, bottom - s - lift, s, s))
        return QRectF()

    def tile_rect(self, name):
        L = self.layout_now()
        ue = self.ue
        return QRectF(self.origin_x(L) + L[name], self.pill_y() + M.PAD * ue, M.TILE_W[name] * ue, M.IC * ue)

    def pill_rect(self):
        L = self.layout_now()
        return QRectF(self.origin_x(L), self.pill_y(), L["width"], L["pill_h"])

    def tab_rect(self):
        ue = self.ue
        L = self.layout_now()
        pr = QRectF(self.origin_x(L), self._pill_y_n(), L["width"], L["pill_h"])
        return self._m(QRectF(self.width() / 2.0 - 48 * ue, pr.top() - 16 * ue, 96 * ue, 17 * ue))        # 판 가장자리에 붙은 '더보기' 손잡이 (독이 위쪽에 있으면 판 아래쪽)

    def global_rect(self, rect):
        r = QRectF(rect)
        tl = self.mapToGlobal(r.topLeft().toPoint())
        return QRectF(tl.x(), tl.y(), r.width(), r.height())

    def base_cells(self):
        """마우스 판정용 칸: 확대하지 않은 배치 기준이라 아이콘이 커졌다 줄어도 판정이 흔들리지 않아요. [(왼, 오른, 키)…]"""
        Lb = self.layout_base()
        xb, gap = self.origin_x(Lb), M.GAP * self.ue
        return [(xb + x - gap / 2, xb + x + s + gap / 2, self.items[i]["key"]) for i, (x, s) in enumerate(Lb["icons"])]

    def hit_at(self, pos):
        ue = self.ue
        if self.hover and self.hover[0] == "icon" and self.icon_rect(self.hover[1]).contains(pos):
            return self.hover                                           # 판 위로 튀어나온 확대 아이콘 (손잡이와 겹치면 아이콘이 먼저)
        if getattr(self, "tab_mode", "show") != "off" and self.tab_rect().adjusted(-4 * ue, -3 * ue, 4 * ue, 3 * ue).contains(pos):
            return ("tab", None)
        pr = self.pill_rect()
        lo, hi = (pr.top(), pr.bottom() + 4 * ue) if self.flip else (pr.top() - 4 * ue, pr.bottom())
        if not (lo <= pos.y() <= hi):
            return None
        for name in TILE_KEYS:
            if self.tile_rect(name).adjusted(-3 * ue, -(M.PAD * ue), 3 * ue, M.PAD * ue).contains(pos):
                return ("tile", name)
        for lo, hi, key in self.base_cells():
            if lo <= pos.x() < hi:
                return ("icon", key)
        return ("pill", None) if pr.contains(pos) else None

    # ───────────── 그리기 ─────────────
    def paintEvent(self, _):
        P = palette()
        ue = self.ue
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        L = self.layout_now()
        x0 = self.origin_x(L)
        py = self.pill_y()
        pill = QRectF(x0, py, L["width"], L["pill_h"])
        rad = min(28 * ue, pill.height() / 2)
        paint_shadow(p, pill, rad, SH * ue * 0.9, T.shadow / 255.0 * 0.8, SH * ue * 0.25)
        path = QPainterPath()
        path.addRoundedRect(pill.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
        p.fillPath(path, P["pill"])
        g = QLinearGradient(0, pill.top(), 0, pill.bottom())
        g.setColorAt(0.0, P["hi"])
        g.setColorAt(0.55, with_alpha(P["hi"], 0))
        p.fillPath(path, g)
        p.setPen(QPen(P["border"], 1))
        p.drawPath(path)
        top = py + M.PAD * ue
        icon_bottom = top + M.IC * ue
        for sx in L["seps"]:                                           # 구분선
            p.fillRect(QRectF(x0 + sx, icon_bottom - 4 * ue - 46 * ue, max(1.0, ue), 46 * ue), P["sep"])
        for name in TILE_KEYS:                                         # 타일
            self._tile(p, P, name, self.tile_rect(name))
        self._tab(p, P)                                                # 손잡이는 아이콘 뒤에 (확대된 아이콘이 손잡이를 덮고, 겹치면 손잡이는 흐려져요)
        hov_key = self.hover[1] if self.hover and self.hover[0] == "icon" else None
        for it in self.items:
            if it["key"] != hov_key:
                self._icon(p, P, it, L, x0, icon_bottom)
        for it in self.items:                                          # 확대된 아이콘은 맨 위에
            if it["key"] == hov_key:
                self._icon(p, P, it, L, x0, icon_bottom)
        p.end()

    def _icon(self, p, P, it, L, x0, icon_bottom):
        ue = self.ue
        key = it["key"]
        st = self.st.get(key)
        if not st:
            return
        i = self.items.index(it)
        s = st["s"]
        rx = st["x"] if st["x"] is not None else L["icons"][i][0]
        base = M.IC * ue
        k = s / base
        lift = (k - 1.0) * M.LIFT * ue
        cx = x0 + rx + s / 2.0
        by = icon_bottom - lift                                        # 아이콘 아래 끝
        a = max(0.0, min(1.0, st["a"])) * (0.35 if it.get("dim") else 1.0)
        px = max(16, math.ceil(M.IC * ue * M.MAG[0] * self.ctl.dpr))
        n_win = int(it.get("n") or 0)
        layers = M.stack_layers(n_win, self.stack_max) if n_win >= 2 else [(0.0, 0.0, 1.0, False)]
        inset = s * 0.05
        by = self._pill_y_n() + (M.PAD + M.IC) * ue - lift             # 정상 배치 기준 아이콘 아래 끝 (뒤집을 때는 아래에서 _m 으로 뒤집어요)
        sh_k = max(0.0, min(1.0, self.shadow_pct / 100.0))
        for dx, dy, op, dimmed in layers:
            pm = (self.ctl.bank.dim if dimmed else self.ctl.bank.big)(key, it["name"], it["path"], px)
            rect = self._m(QRectF(cx - s / 2 + inset + dx * ue * k, by - s + inset + dy * ue * k, s - 2 * inset, s - 2 * inset))
            if sh_k > 0.0 and not dimmed:                                  # 아이콘 뒤 그림자 (살짝 아래로 번진 부드러운 그림자)
                spx = self.ctl.bank.shadow(key, pm)
                if spx is not None:
                    grow = rect.width() * 0.22
                    p.setOpacity(a * op * sh_k * 0.62)
                    p.drawPixmap(QRectF(rect.left() - grow / 2, rect.top() - grow / 2 + rect.height() * 0.07, rect.width() + grow, rect.height() + grow), spx, QRectF(spx.rect()))
            p.setOpacity(a * op)
            p.drawPixmap(rect, pm, QRectF(pm.rect()))
        p.setOpacity(1.0)
        if n_win > 0:                                                  # 열려 있음 표시 (아래 점)
            p.setPen(Qt.NoPen)
            p.setBrush(with_alpha(P["dot"], 255 * max(0.0, min(1.0, st["a"]))))
            p.drawEllipse(QPointF(cx, icon_bottom + 6 * ue), 2.0 * ue, 2.0 * ue)

    def _tile(self, p, P, name, r):
        ue = self.ue
        hot = self.hover == ("tile", name)
        pressed = hot and self.press is not None
        if name != "dl":
            p.setPen(QPen(P["tile_edge"], 1))
            p.setBrush(P["tile_hot"] if hot else P["tile"])
            if pressed:
                p.setBrush(with_alpha(P["tile_hot"], 110))
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 15 * ue, 15 * ue)
        elif hot:
            p.setPen(Qt.NoPen)
            p.setBrush(P["tile"])
            p.drawRoundedRect(r, 15 * ue, 15 * ue)
        if name == "dl":
            self._folder(p, r.center(), 46 * ue)
        elif name == "memo":
            self._memo_icon(p, QRectF(r.left() + 12 * ue, r.center().y() - 14 * ue, 28 * ue, 28 * ue))
            draw_text(p, QRectF(r.left() + 48 * ue, r.top(), r.width() - 52 * ue, r.height()), "메모", 13 * ue, P["text"], True, elide=False)
        elif name == "calc":
            self._calc_icon(p, QRectF(r.left() + 12 * ue, r.center().y() - 14 * ue, 28 * ue, 28 * ue))
            draw_text(p, QRectF(r.left() + 48 * ue, r.top(), r.width() - 52 * ue, r.height()), "계산기", 13 * ue, P["text"], True, elide=False)
        else:
            ap, tm, dt = M.clock_parts(self.now)
            k = max(0.6, min(2.5, self.clock_pct / 100.0))                 # 시간 글자 배율 (설정 '시계 글자 크기')
            fs = 19 * k * ue
            fm_t, fm_ap = font(fs, True), font(10.5 * ue, False)
            wt, wa = QFontMetrics(fm_t).horizontalAdvance(tm), QFontMetrics(fm_ap).horizontalAdvance(ap)
            total = wa + 4 * ue + wt
            x = r.center().x() - total / 2
            th = fs * 1.3                                                  # 시간 글자 줄 높이
            ty = r.top() + max(1.0 * ue, (31 * ue - th) / 2 + 1.0 * ue) if k <= 1.05 else r.top() + 2.0 * ue
            draw_text(p, QRectF(x, ty + th - 24 * ue, wa + 2, 24 * ue), ap, 10.5 * ue, P["sub"], False, Qt.AlignLeft | Qt.AlignBottom, elide=False)
            draw_text(p, QRectF(x + wa + 4 * ue, ty, wt + 4, th), tm, fs, P["text"], True, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
            dy = max(31 * ue, ty - r.top() + th - 2.0 * ue)
            draw_text(p, QRectF(r.left(), r.top() + dy, r.width(), 16 * ue), dt, 11 * ue, P["sub"], False, Qt.AlignHCenter | Qt.AlignVCenter, elide=False)

    def _folder(self, p, c, w):
        s = w / 62.0
        p.save()
        p.translate(c.x() - 31 * s, c.y() - 25 * s)
        p.scale(s, s)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#5aa8ff"))
        p.drawRoundedRect(QRectF(2, 2, 26, 14), 4, 4)
        p.setBrush(QColor("#7cbcff"))
        p.drawRoundedRect(QRectF(2, 9, 58, 39), 6, 6)
        p.setPen(QPen(QColor("white"), 3.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(QPointF(31, 18), QPointF(31, 36))
        p.drawPolyline([QPointF(24, 29), QPointF(31, 36), QPointF(38, 29)])
        p.restore()

    def _memo_icon(self, p, r):
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        g.setColorAt(0, QColor("#ffd95c"))
        g.setColorAt(1, QColor("#ffb92e"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(r, 8 * self.ue, 8 * self.ue)
        p.setPen(QPen(QColor(120, 80, 0, 150), 1.6 * self.ue, Qt.SolidLine, Qt.RoundCap))
        for f in (0.34, 0.5, 0.66):
            y = r.top() + r.height() * f
            p.drawLine(QPointF(r.left() + r.width() * 0.24, y), QPointF(r.right() - r.width() * 0.24, y))

    def _calc_icon(self, p, r):
        ue = self.ue
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(58, 62, 80))
        p.drawRoundedRect(r, 8 * ue, 8 * ue)
        c = r.center()
        p.setPen(QPen(QColor("white"), 2.2 * ue, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(c.x() - 6 * ue, c.y()), QPointF(c.x() + 6 * ue, c.y()))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("white"))
        for dy in (-6.2, 6.2):
            p.drawEllipse(QPointF(c.x(), c.y() + dy * ue), 1.8 * ue, 1.8 * ue)

    def tab_opacity(self):
        """손잡이가 얼마나 보이는가 (0~1): off=안 보임 · hover=손잡이 자리에 마우스가 있거나 서랍을 쓰는 중일 때만 · show=늘 보이되 확대된 아이콘이 겹치면 흐리게."""
        mode = getattr(self, "tab_mode", "show")
        if mode == "off":
            return 0.0
        ctl = self.ctl
        using = self.hover == ("tab", None) or getattr(ctl, "drawer_open", False) or bool(getattr(ctl, "drag", None))
        if mode == "hover" and not using:
            return 0.0
        if not using and self.hover and self.hover[0] == "icon":
            try:
                if self.icon_rect(self.hover[1]).intersects(self.tab_rect()):
                    return 0.25
            except Exception:                                       # noqa: BLE001
                pass
        return 1.0

    def _tab(self, p, P):
        a = self.tab_opacity()
        if a <= 0.0:
            return
        p.save()
        p.setOpacity(a)
        self._tab_shape(p, P)
        p.restore()

    def _tab_shape(self, p, P):
        ue = self.ue
        r = self.tab_rect()
        hot = self.hover == ("tab", None)
        if self.flip:                                               # 뒤집힌 독: 손잡이도 위아래로 뒤집어 (판에 닿는 쪽이 위, 화살표는 아래)
            p.translate(0, 2 * r.center().y())
            p.scale(1, -1)
        path = QPainterPath()
        rb, rt = 9 * ue, 3 * ue                                     # 위쪽 모서리는 크게 둥글고, 판에 닿는 아래쪽은 살짝만
        path.moveTo(r.left(), r.bottom() - rt)
        path.quadTo(r.left(), r.bottom(), r.left() + rt, r.bottom())
        path.lineTo(r.right() - rt, r.bottom())
        path.quadTo(r.right(), r.bottom(), r.right(), r.bottom() - rt)
        path.lineTo(r.right(), r.top() + rb)
        path.quadTo(r.right(), r.top(), r.right() - rb, r.top())
        path.lineTo(r.left() + rb, r.top())
        path.quadTo(r.left(), r.top(), r.left(), r.top() + rb)
        path.closeSubpath()
        p.fillPath(path, P["tab_hot"] if hot else P["tab"])
        c = r.center()
        p.setPen(QPen(P["chev"], 1.8 * ue, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(c.x() - 5 * ue, c.y() + 1.8 * ue), QPointF(c.x(), c.y() - 2.6 * ue), QPointF(c.x() + 5 * ue, c.y() + 1.8 * ue)])

    # ───────────── 마우스 ─────────────
    def update_mask(self):
        """가만히 있을 때는 판 위쪽의 투명한 칸(확대된 아이콘이 올라올 자리)이 마우스를 막지 않게 창 모양을 잘라 둬요."""
        ue = self.ue
        active = self.hover is not None or self.dragging or self.press is not None or self.timer.isActive() or self.moving
        if self.flip:                                                      # 뒤집힌 독: 판 아래쪽의 빈 칸을 잘라요
            bot = self.height() if active else min(self.height(), int(self.pill_y() + (M.IC + 2 * M.PAD) * ue + 16 * ue))
            key = (0, self.width(), bot)
            if key != self._mask_key:
                self._mask_key = key
                self.setMask(QRegion(0, 0, self.width(), max(1, bot)))
            return
        top = 0 if active else max(0, int(self.pill_y() - 16 * ue))
        key = (top, self.width(), self.height())
        if key != self._mask_key:
            self._mask_key = key
            self.setMask(QRegion(0, top, self.width(), max(1, self.height() - top)))

    def resizeEvent(self, e):
        self._mask_key = None
        self.update_mask()
        super().resizeEvent(e)

    def _set_hover(self, h):
        if h == self.hover:
            return
        old = self.hover
        self.hover = h
        self.update_mask()
        self.setCursor(Qt.PointingHandCursor if h and h[0] in ("icon", "tile", "tab") else Qt.ArrowCursor)
        self.kick()
        self.ctl.hover_changed(old, h)

    def enterEvent(self, e):
        self.ctl.dock_enter()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self.dragging and self.press is None:
            self._set_hover(None)
        self.ctl.dock_leave()
        super().leaveEvent(e)

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.press is not None and e.buttons() & Qt.LeftButton:
            gp = e.globalPosition()
            if self.moving:
                self.ctl.move_to(gp)
                return
            if self.press["hit"][0] == "pill":                              # 판의 빈 곳(또는 Ctrl+아무 곳)을 끌면 독 전체가 옮겨져요
                d = gp - self.press["g"]
                if math.hypot(d.x(), d.y()) > 8 * self.ue + 1 and self.ctl.move_begin(self.press["g"]):
                    self.moving = True
                    self._set_hover(None)
                    self.update_mask()
                    self.ctl.move_to(gp)
                return
            if not self.dragging:
                d = gp - self.press["g"]
                if self.press["hit"][0] == "icon" and math.hypot(d.x(), d.y()) > 6 * self.ue + 1:
                    if self.ctl.drag_begin(self.press["hit"][1], gp):
                        self.dragging = True
                        self.kick()
                    else:
                        self.press["hit"] = ("none", None)                 # 끌 수 없는 항목은 끌기도 클릭도 하지 않아요
            if self.dragging:
                self.ctl.drag_move(gp)
            return
        h = self.hit_at(pos)
        self._set_hover(h if h and h[0] != "pill" else None)

    def mousePressEvent(self, e):
        self.ctl.view_pressed()
        hit = self.hit_at(e.position())
        gp = e.globalPosition()
        if e.button() == Qt.RightButton:
            self.ctl.context(hit, gp)
            return
        movable = bool(self.ctl.conf().get("drag_move", True))
        if e.button() == Qt.LeftButton and movable and (hit is None or hit[0] == "pill" or bool(e.modifiers() & Qt.ControlModifier)) and self.pill_rect().contains(e.position()):
            self.press = {"hit": ("pill", None), "g": gp, "button": e.button()}
        elif e.button() in (Qt.LeftButton, Qt.MiddleButton) and hit and hit[0] != "pill":
            self.press = {"hit": hit, "g": gp, "button": e.button()}
            self.update_mask()
            self.update()

    def mouseReleaseEvent(self, e):
        pr, self.press = self.press, None
        inside = self.rect().contains(e.position().toPoint())
        if self.moving:
            self.moving = False
            self.ctl.move_end()
            self.update_mask()
            self.kick()
            return
        if pr is not None and pr["hit"][0] == "pill":
            self.update_mask()
            return
        if self.dragging:
            self.dragging = False
            self.ctl.drag_end(e.globalPosition())
        elif pr is not None and e.button() == pr["button"] and self.hit_at(e.position()) == pr["hit"]:
            self.ctl.clicked(pr["hit"], "left" if e.button() == Qt.LeftButton else "middle")
        h = self.hit_at(e.position()) if inside else None
        self._set_hover(h if h and h[0] != "pill" else None)
        self.update_mask()
        self.kick()

    def wheelEvent(self, e):
        e.ignore()

    # ───────────── 바깥에서 끌어 온 파일(바탕화면 아이콘 등) ─────────────
    def _paths(self, mime):
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()] if mime.hasUrls() else []

    def dragEnterEvent(self, e):
        if self.ctl.accepts_paths(self._paths(e.mimeData())):
            e.acceptProposedAction()
            self.ctl.ext_drag(self._paths(e.mimeData()), self.mapToGlobal(e.position().toPoint()))
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()
        self.ctl.ext_drag(self._paths(e.mimeData()), self.mapToGlobal(e.position().toPoint()))

    def dragLeaveEvent(self, e):
        self.ctl.ext_drag_leave()

    def dropEvent(self, e):
        paths = self._paths(e.mimeData())
        e.acceptProposedAction()
        self.ctl.ext_drop(paths, self.mapToGlobal(e.position().toPoint()))


class DragGhost(QWidget):
    """끌고 있는 아이콘을 마우스 옆에 따라다니게 보여 주는 작은 창 (마우스 입력은 아래 창으로 지나가요)."""

    def __init__(self, pixmap, px):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.pm, self.n = pixmap, int(px)
        self.removing = False
        self.resize(self.n + 16, self.n + 40)

    def place(self, gp):
        self.move(int(gp.x() - self.width() / 2), int(gp.y() - self.n / 2 - 8))
        if not self.isVisible():
            self.show()
        self.raise_()

    def set_removing(self, on):
        if on != self.removing:
            self.removing = on
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setOpacity(0.78 if self.removing else 0.95)
        p.drawPixmap(QRectF(8, 8, self.n, self.n), self.pm, QRectF(self.pm.rect()))
        p.setOpacity(1.0)
        if self.removing:
            r = QRectF(self.width() / 2 - 34, self.n + 12, 68, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(196, 43, 28, 235))
            p.drawRoundedRect(r, 10, 10)
            draw_text(p, r, "제거", 11, "#ffffff", True, Qt.AlignCenter, elide=False)
