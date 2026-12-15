"""달력 팝업: 한 달 달력 + 선택한 날의 휴일·할 일. 날짜를 누르면 선택, 두 번 누르거나 '+ 추가'를 누르면 그 날짜로 새 할 일을 넣어요.
휴일은 빨강(일요일 포함), 토요일은 파랑, 오늘은 강조색 원, 할 일이 있는 날은 아래에 점이 찍혀요. 마우스 휠·좌우 키로 달을 넘겨요."""
import time
from datetime import date, timedelta

from PySide6.QtCore import QEvent, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

import glass as GL
from common import make_font
from theme import T

DAYS_SUN = "일월화수목금토"
DAYS_MON = "월화수목금토일"
PAD = 28
BASE_W = 322
ROW_H = 36
HEAD_H = 44
WEEK_H = 22
DETAIL_H = 142
MARGIN = 14


def month_start(d):
    return date(d.year, d.month, 1)


def shift_month(d, delta):
    """d 가 속한 달에서 delta 달 뒤(앞)의 1일."""
    m = d.year * 12 + (d.month - 1) + int(delta)
    return date(m // 12, m % 12 + 1, 1)


def grid_start(first, week_start="sun"):
    """달력 6줄의 첫 칸 날짜 (일요일 시작 또는 월요일 시작)."""
    off = (first.weekday() + 1) % 7 if week_start == "sun" else first.weekday()
    return first - timedelta(days=off)


def items_by_date(items, today):
    """{날짜 글자: [항목, ...]} (날짜가 없는 옛 항목은 오늘로 쳐요)."""
    out = {}
    for it in items:
        out.setdefault(it.get("date") or today, []).append(it)
    return out


class CalendarPopup(QWidget):
    def __init__(self, items, holidays, anchor_rect, screen, scale=1.0, week_start="sun", place="above",
                 on_add=None, on_closed=None, h24=False, events=None):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.items, self.holidays, self.k = items, holidays or {}, max(0.5, float(scale))
        self.week_start = week_start if week_start in ("sun", "mon") else "sun"
        self.on_add, self.on_closed, self.h24 = on_add, on_closed, h24
        self.events = events                                   # 일정 저장소 (LiteEvents, 없어도 돼요)
        if events is not None:
            events.changed.connect(self.update)
        self.today = date.today()
        self.sel = self.today
        self.view = month_start(self.today)
        self.hits = []
        self.closing = False
        self._was_active = False
        self._born = time.monotonic()
        k = self.k
        self.bw = round(BASE_W * k)
        self.bh = round((MARGIN * 2 + HEAD_H + WEEK_H + ROW_H * 6 + DETAIL_H) * k)
        self.resize(self.bw + PAD * 2, self.bh + PAD * 2)
        scr = screen.availableGeometry()
        ar = QRect(anchor_rect)
        bx = min(max(ar.center().x() - self.bw // 2, scr.left() + 8), scr.right() - 8 - self.bw)
        if place == "below":
            by = ar.bottom() + round(14 * k)
        else:
            by = ar.top() - round(14 * k) - self.bh
        by = max(scr.top() + 8, min(by, scr.bottom() - 8 - self.bh))
        self.move(bx - PAD, by - PAD)
        self.setWindowOpacity(0.0)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.finished.connect(self._faded)
        self.show()
        self.raise_()
        self.activateWindow()
        self._fade_to(1.0, 160)
        QTimer.singleShot(1200, self._never_active)

    # ---------- 열고 닫기 ----------
    def _fade_to(self, v, ms):
        self.fade.stop()
        self.fade.setDuration(ms)
        self.fade.setStartValue(self.windowOpacity())
        self.fade.setEndValue(v)
        self.fade.start()

    def _faded(self):
        if self.closing:
            self.hide()
            self.deleteLater()
            if self.on_closed:
                self.on_closed()

    def close_now(self):
        if self.closing:
            return
        self.closing = True
        self._fade_to(0.0, 120)

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.closing:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active:                         # 활성이었다가 다른 곳으로 넘어가면 닫아요
                QTimer.singleShot(60, self._maybe_close)
        super().changeEvent(e)

    def _never_active(self):
        if not self._was_active and not self.closing:
            self.close_now()

    def _maybe_close(self):
        if self.closing or self.isActiveWindow():
            return
        if time.monotonic() - self._born < 0.5:             # 열리는 순간에 클릭한 창이 늦게 활성이 되는 경우는 다시 가져와요
            self.activateWindow()
            return
        self.close_now()

    # ---------- 동작 ----------
    def go_month(self, delta):
        self.view = shift_month(self.view, delta)
        self.update()

    def go_today(self):
        self.today = date.today()
        self.sel = self.today
        self.view = month_start(self.today)
        self.update()

    def select(self, d):
        self.sel = d
        if (d.year, d.month) != (self.view.year, self.view.month):
            self.view = month_start(d)
        self.update()

    def add_for_selected(self):
        if self.on_add:
            d = self.sel.isoformat()
            self.close_now()
            self.on_add(d)

    def refresh(self):
        self.update()

    # ---------- 입력 ----------
    def _hit(self, pos):
        for name, r in self.hits:
            if r.contains(pos):
                return name
        return None

    def mousePressEvent(self, e):
        h = self._hit(e.position())
        if h is None:
            return
        if h == "prev":
            self.go_month(-1)
        elif h == "next":
            self.go_month(1)
        elif h == "today":
            self.go_today()
        elif h == "add":
            self.add_for_selected()
        elif isinstance(h, date):
            self.select(h)

    def mouseDoubleClickEvent(self, e):
        h = self._hit(e.position())
        if isinstance(h, date):
            self.select(h)
            self.add_for_selected()

    def wheelEvent(self, e):
        self.go_month(-1 if e.angleDelta().y() > 0 else 1)
        e.accept()

    def keyPressEvent(self, e):
        key = e.key()
        if key == Qt.Key_Escape:
            self.close_now()
        elif key in (Qt.Key_Left, Qt.Key_PageUp):
            self.go_month(-1)
        elif key in (Qt.Key_Right, Qt.Key_PageDown):
            self.go_month(1)
        elif key in (Qt.Key_Home, Qt.Key_T):
            self.go_today()
        elif key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Plus):
            self.add_for_selected()

    # ---------- 그리기 ----------
    def day_color(self, d, dim=False):
        if self.holidays.get(d.isoformat()) or d.weekday() == 6:
            c = QColor(T.sun)
        elif d.weekday() == 5:
            c = QColor(T.sat)
        else:
            c = QColor(T.text_hi)
        if dim:
            c.setAlpha(95)
        return c

    def paintEvent(self, _):
        k = self.k
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.hits = []
        box = QRectF(PAD, PAD, self.bw, self.bh)
        spread = PAD / (1.0 + GL.SHADOW_DY) - 1.0
        GL.paint_glass(p, box, GL.R_POP * k, QRectF(self.rect()), spread, QColor(T.panel_bg))
        x0, y = box.left() + MARGIN * k, box.top() + MARGIN * k
        inner_w = box.width() - MARGIN * 2 * k
        self._header(p, x0, y, inner_w, k)
        y += HEAD_H * k
        self._weekdays(p, x0, y, inner_w, k)
        y += WEEK_H * k
        self._grid(p, x0, y, inner_w, k)
        y += ROW_H * 6 * k
        self._detail(p, x0, y, inner_w, k, box)
        p.end()

    def _text(self, p, rect, s, px, color, bold=False, align=Qt.AlignCenter):
        p.setFont(make_font(round(px * self.k), bold))
        p.setPen(QColor(color))
        p.drawText(rect, align, s)

    def _header(self, p, x0, y, w, k):
        h = HEAD_H * k
        self._text(p, QRectF(x0 + 4 * k, y, w * 0.6, h), f"{self.view.year}년 {self.view.month}월", 17, T.text, True,
                   Qt.AlignLeft | Qt.AlignVCenter)
        bw = 30 * k
        nxt = QRectF(x0 + w - bw, y + (h - bw) / 2, bw, bw)
        prv = QRectF(nxt.left() - bw - 2 * k, nxt.top(), bw, bw)
        tod = QRectF(prv.left() - 46 * k, nxt.top(), 44 * k, bw)
        for name, r, label in (("prev", prv, "‹"), ("next", nxt, "›"), ("today", tod, "오늘")):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 26) if T.dark else QColor(0, 0, 0, 18))
            p.drawRoundedRect(r, 8 * k, 8 * k)
            self._text(p, r, label, 12 if name == "today" else 18, T.text_mid, name == "today")
            self.hits.append((name, r))

    def _weekdays(self, p, x0, y, w, k):
        names = DAYS_SUN if self.week_start == "sun" else DAYS_MON
        cw = w / 7.0
        for i, ch in enumerate(names):
            if (self.week_start == "sun" and i == 0) or (self.week_start == "mon" and i == 6):
                col = T.sun
            elif (self.week_start == "sun" and i == 6) or (self.week_start == "mon" and i == 5):
                col = T.sat
            else:
                col = T.text2
            self._text(p, QRectF(x0 + cw * i, y, cw, WEEK_H * k), ch, 11, col, True)

    def _grid(self, p, x0, y, w, k):
        cw, rh = w / 7.0, ROW_H * k
        start = grid_start(self.view, self.week_start)
        today_s = self.today.isoformat()
        by = items_by_date(self.items, today_s)
        for i in range(42):
            d = start + timedelta(days=i)
            r = QRectF(x0 + cw * (i % 7), y + rh * (i // 7), cw, rh)
            dim = d.month != self.view.month
            cell = r.adjusted(2 * k, 1 * k, -2 * k, -1 * k)
            self.hits.append((d, r))
            if d == self.sel:
                p.setPen(QPen(QColor(T.accent), 1.5 * k))
                p.setBrush(QColor(T.accent.red(), T.accent.green(), T.accent.blue(), 36))
                p.drawRoundedRect(cell, 9 * k, 9 * k)
            if d == self.today:
                dia = min(cell.width(), cell.height(), 26 * k)
                c = QRectF(r.center().x() - dia / 2, r.top() + 3 * k, dia, dia)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.accent))
                p.drawEllipse(c)
                col = QColor(T.accent_on)
            else:
                col = self.day_color(d, dim)
            self._text(p, QRectF(r.left(), r.top() + 3 * k, r.width(), 26 * k), str(d.day), 13, col, d == self.today)
            cols = []
            todos = by.get(d.isoformat())
            if todos:
                cols.append(QColor(T.accent) if any(not t.get("done") for t in todos) else QColor(T.text3))
            if self.events is not None:
                for c in self.events.events_on(d)[:3]:
                    cols.append(QColor(c["color"]))
            cols = cols[:4]
            if cols:
                rr, gap = 2.3 * k, 3.0 * k
                tw = len(cols) * rr * 2 + (len(cols) - 1) * gap
                cx = r.center().x() - tw / 2 + rr
                p.setPen(Qt.NoPen)
                for c in cols:
                    if dim:
                        c.setAlpha(110)
                    p.setBrush(c)
                    p.drawEllipse(QPointF(cx, r.top() + 31 * k), rr, rr)
                    cx += rr * 2 + gap

    def _detail(self, p, x0, y, w, k, box):
        p.setPen(QPen(QColor(T.divider), 1.0))
        p.drawLine(QPointF(x0, y + 4 * k), QPointF(x0 + w, y + 4 * k))
        d = self.sel
        ds = d.isoformat()
        wd = DAYS_MON[d.weekday()]
        hol = self.holidays.get(ds)
        head = f"{d.month}월 {d.day}일 {wd}요일"
        self._text(p, QRectF(x0 + 4 * k, y + 8 * k, w * 0.62, 22 * k), head, 14, T.text, True, Qt.AlignLeft | Qt.AlignVCenter)
        addr = QRectF(x0 + w - 62 * k, y + 8 * k, 62 * k, 24 * k)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.accent))
        p.drawRoundedRect(addr, 8 * k, 8 * k)
        self._text(p, addr, "+ 추가", 12, T.accent_on, True)
        self.hits.append(("add", addr))
        ly = y + 34 * k
        if hol:
            self._text(p, QRectF(x0 + 4 * k, ly, w - 8 * k, 18 * k), hol, 12, T.sun, True, Qt.AlignLeft | Qt.AlignVCenter)
            ly += 19 * k
        rows = []                                               # (글, 색, 취소선, 점 색)
        if self.events is not None:
            for ev in self.events.events_on(d):
                tm = self._fmt_time(ev["time"])
                rows.append(((tm + "  " if tm else "") + ev["title"], QColor(T.text_hi), False, QColor(ev["color"])))
        todos = sorted([t for t in self.items if (t.get("date") or self.today.isoformat()) == ds], key=lambda t: t.get("time") or "")
        for t in todos:
            done = bool(t.get("done"))
            tm = self._fmt_time(t.get("time") or "")
            rows.append(((tm + "  " if tm else "") + t["text"].split("\n")[0], QColor(T.text3 if done else T.text_hi), done,
                         QColor(T.text3) if done else QColor(T.accent)))
        room = int((box.bottom() - MARGIN * k - ly) // (18 * k))
        if not rows:
            self._text(p, QRectF(x0 + 4 * k, ly, w - 8 * k, 18 * k), "일정·할 일 없음", 12, T.text3, False, Qt.AlignLeft | Qt.AlignVCenter)
            return
        shown = rows if len(rows) <= room else rows[:max(0, room - 1)]
        for text, col, strike, dot in shown:
            p.setPen(Qt.NoPen)
            p.setBrush(dot)
            p.drawEllipse(QPointF(x0 + 8 * k, ly + 9 * k), 3.0 * k, 3.0 * k)
            f = make_font(round(12 * k))
            f.setStrikeOut(strike)
            p.setFont(f)
            p.setPen(col)
            line = p.fontMetrics().elidedText(text, Qt.ElideRight, int(w - 24 * k))
            p.drawText(QRectF(x0 + 18 * k, ly, w - 22 * k, 18 * k), Qt.AlignLeft | Qt.AlignVCenter, line)
            ly += 18 * k
        if len(rows) > len(shown):
            self._text(p, QRectF(x0 + 18 * k, ly, w - 22 * k, 18 * k), f"외 {len(rows) - len(shown)}건", 12, T.text2, False,
                       Qt.AlignLeft | Qt.AlignVCenter)

    def _fmt_time(self, tm):
        if tm and not self.h24:
            hh = int(tm[:2])
            return f"{'오전' if hh < 12 else '오후'} {hh % 12 or 12}:{tm[3:]}"
        return tm
