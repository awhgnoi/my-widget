"""독의 시계 칸을 누르면 뜨는 작은 달력. 위젯 판은 열지 않아요.
오늘이 강조되고, 일요일·휴일은 빨강, 토요일은 파랑, 일정이 있는 날은 색 점이 붙어요. 화살표·휠로 달을 넘기고 '오늘'을 누르면 돌아와요.
다른 곳을 누르거나 Esc 를 누르면 계산기처럼 서서히 사라져요."""
import time
from datetime import date

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPen

import dock_model as M
import glass as GL
from dock_popups import GlassPopup
from theme import T
from vbase import draw_text


class ClockPopup(GlassPopup):
    focusable = True
    W, PAD, HEAD, WEEK, ROW, FOOT = 292.0, 16.0, 40.0, 22.0, 34.0, 40.0
    WD_SUN, WD_MON = "일월화수목금토", "월화수목금토일"

    def __init__(self, ctl, anchor, on_closed=None):
        super().__init__(ctl)
        self.anchor, self.on_closed = anchor, on_closed
        today = date.today()
        self.year, self.month = today.year, today.month
        self.hot = None                                      # 마우스가 올라간 곳: ("prev"|"next"|"today"|("day", r, c))
        self.closing = False
        self._was_active = False
        self._born = time.monotonic()
        self.radius = GL.R_POP * self.ue
        self.resize_content(self.W * self.ue, self.total_h() * self.ue)
        self.place_above(anchor, 14)
        self.setFocusPolicy(Qt.StrongFocus)
        self.appear(110)
        self.activateWindow()
        QTimer.singleShot(1200, self._never_active)

    # --- 자료 ---
    def week_start(self):
        try:
            return int(self.ctl.main.opts("calendar").get("week_start", 0))
        except Exception:                                    # noqa: BLE001
            return 0

    def grid(self):
        return M.month_grid(self.year, self.month, self.week_start())

    def holidays(self):
        return getattr(self.ctl.main, "holidays", None) or {}

    def events_on(self, d):
        try:
            return list(self.ctl.main.store.events_on(d))
        except Exception:                                    # noqa: BLE001
            return []

    def total_h(self):
        return self.PAD + self.HEAD + self.WEEK + 6 * self.ROW + self.FOOT + 6

    def shift(self, delta):
        self.year, self.month = M.shift_month(self.year, self.month, delta)
        self.update()

    def go_today(self):
        t = date.today()
        self.year, self.month = t.year, t.month
        self.update()

    # --- 칸 자리 ---
    def _inner(self):
        ue, c = self.ue, self.content_rect()
        return c.left() + self.PAD * ue, c.top() + self.PAD * ue, c.width() - 2 * self.PAD * ue

    def btn_rects(self):
        ue = self.ue
        x, y, w = self._inner()
        h = 28 * ue
        top = y + (self.HEAD * ue - h) / 2
        nxt = QRectF(x + w - 28 * ue, top, 28 * ue, h)
        today = QRectF(nxt.left() - 4 * ue - 46 * ue, top, 46 * ue, h)
        prev = QRectF(today.left() - 4 * ue - 28 * ue, top, 28 * ue, h)
        return {"prev": prev, "today": today, "next": nxt}

    def cell_rect(self, r, c):
        ue = self.ue
        x, y, w = self._inner()
        cw = w / 7.0
        top = y + (self.HEAD + self.WEEK) * ue
        return QRectF(x + c * cw, top + r * self.ROW * ue, cw, self.ROW * ue)

    def _hit(self, pos):
        for k, rc in self.btn_rects().items():
            if rc.adjusted(-2 * self.ue, -2 * self.ue, 2 * self.ue, 2 * self.ue).contains(pos):
                return k
        for r in range(6):
            for c in range(7):
                if self.cell_rect(r, c).contains(pos):
                    return ("day", r, c)
        return None

    # --- 그리기 ---
    def draw(self, p, r, P):
        ue = self.ue
        x, y, w = self._inner()
        txt = QColor(P["text"])
        soft = QColor(txt.red(), txt.green(), txt.blue(), 140)
        draw_text(p, QRectF(x, y, w * 0.55, self.HEAD * ue), f"{self.year}년 {self.month}월", 17 * ue, txt, True, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
        for name, rc in self.btn_rects().items():
            if self.hot == name:
                p.setPen(Qt.NoPen)
                p.setBrush(P["card_hot"])
                p.drawRoundedRect(rc, rc.height() / 2, rc.height() / 2)
            if name == "today":
                draw_text(p, rc, "오늘", 12 * ue, txt, True, Qt.AlignCenter, elide=False)
                continue
            c = rc.center()
            sgn = -1 if name == "prev" else 1
            p.setPen(QPen(txt, 1.8 * ue, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPolyline([QPointF(c.x() + sgn * -2.4 * ue, c.y() - 5 * ue), QPointF(c.x() + sgn * 2.6 * ue, c.y()), QPointF(c.x() + sgn * -2.4 * ue, c.y() + 5 * ue)])
        # 요일 줄
        names = self.WD_MON if self.week_start() == 1 else self.WD_SUN
        cw = w / 7.0
        top = y + self.HEAD * ue
        for c, ch in enumerate(names):
            col = QColor(T.sun) if ch == "일" else (QColor(T.sat) if ch == "토" else soft)
            draw_text(p, QRectF(x + c * cw, top, cw, self.WEEK * ue), ch, 11 * ue, col, False, Qt.AlignCenter, elide=False)
        # 날짜
        today, hol = date.today(), self.holidays()
        sel_col = QColor(T.accent)
        for r_, row in enumerate(self.grid()):
            for c_, d in enumerate(row):
                rc = self.cell_rect(r_, c_)
                inside = d.month == self.month
                red = d.isoformat() in hol or d.weekday() == 6
                col = QColor(T.sun) if red else (QColor(T.sat) if d.weekday() == 5 else txt)
                if not inside:
                    col.setAlpha(80)
                if self.hot == ("day", r_, c_) and d != today:
                    p.setPen(Qt.NoPen)
                    p.setBrush(P["card_hot"])
                    p.drawRoundedRect(rc.adjusted(2 * ue, 2 * ue, -2 * ue, -2 * ue), 9 * ue, 9 * ue)
                if d == today:
                    cx, cy, rad = rc.center().x(), rc.top() + 14 * ue, 13 * ue
                    p.setPen(Qt.NoPen)
                    p.setBrush(sel_col)
                    p.drawEllipse(QPointF(cx, cy), rad, rad)
                    col = QColor("#ffffff")
                draw_text(p, QRectF(rc.left(), rc.top(), rc.width(), 28 * ue), str(d.day), 13 * ue, col, d == today, Qt.AlignCenter, elide=False)
                if inside:
                    dots = []
                    for ev in self.events_on(d):
                        try:
                            cc = self.ctl.main.store.color_of(ev)
                        except Exception:                    # noqa: BLE001
                            cc = T.accent
                        if cc not in dots:
                            dots.append(cc)
                    for i, cc in enumerate(dots[:3]):
                        p.setPen(Qt.NoPen)
                        p.setBrush(QColor(cc))
                        p.drawEllipse(QPointF(rc.center().x() + (i - (min(len(dots), 3) - 1) / 2.0) * 6 * ue, rc.top() + 29.5 * ue), 1.9 * ue, 1.9 * ue)
        # 아래 줄: 마우스가 올라간 날의 휴일·일정, 없으면 오늘 날짜
        fy = y + (self.HEAD + self.WEEK + 6 * self.ROW + 6) * ue
        p.setPen(QPen(QColor(txt.red(), txt.green(), txt.blue(), 28), 1.0 * ue))
        p.drawLine(QPointF(x, fy), QPointF(x + w, fy))
        label = self._foot_text(today, hol)
        draw_text(p, QRectF(x, fy + 2 * ue, w, (self.FOOT - 8) * ue), label, 12 * ue, txt if isinstance(self.hot, tuple) else soft,
                  False, Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _foot_text(self, today, hol):
        d = today
        if isinstance(self.hot, tuple) and self.hot[0] == "day":
            d = self.grid()[self.hot[1]][self.hot[2]]
        parts = [f"{d.month}월 {d.day}일 {'월화수목금토일'[d.weekday()]}요일"]
        name = hol.get(d.isoformat())
        if name:
            parts.append(name)
        else:
            evs = self.events_on(d)
            if evs:
                parts.append(str(evs[0].get("title", "")) + (f" 외 {len(evs) - 1}건" if len(evs) > 1 else ""))
        return "  ·  ".join(x for x in parts if x)

    # --- 입력 ---
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        k = self._hit(e.position())
        if k == "prev":
            self.shift(-1)
        elif k == "next":
            self.shift(1)
        elif k == "today":
            self.go_today()

    def mouseMoveEvent(self, e):
        k = self._hit(e.position())
        if k != self.hot:
            self.hot = k
            self.setCursor(Qt.PointingHandCursor if isinstance(k, str) else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        if self.hot is not None:
            self.hot = None
            self.update()
        super().leaveEvent(e)

    def wheelEvent(self, e):
        self.shift(-1 if e.angleDelta().y() > 0 else 1)
        e.accept()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            self.close_now()
        elif k in (Qt.Key_Left, Qt.Key_PageUp):
            self.shift(-1)
        elif k in (Qt.Key_Right, Qt.Key_PageDown):
            self.shift(1)
        elif k in (Qt.Key_Home, Qt.Key_T):
            self.go_today()

    # --- 닫기 (계산기와 같은 방식: 다른 창을 누르면 닫혀요) ---
    def close_now(self):
        if self.closing:
            return
        self.closing = True
        self.disappear(110)
        QTimer.singleShot(160, self._finish)

    def _finish(self):
        self.hide()
        self.deleteLater()
        if self.on_closed:
            self.on_closed()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.closing:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active:
                QTimer.singleShot(60, self._maybe_close)
        super().changeEvent(e)

    def _never_active(self):
        if not self._was_active and not self.closing:
            self.close_now()

    def _maybe_close(self):
        if self.closing or self.isActiveWindow():
            return
        if time.monotonic() - self._born < 0.5:
            self.activateWindow()
            return
        self.close_now()
