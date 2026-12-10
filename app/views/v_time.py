"""시계 · 달력 · 이달 일정 화면."""
import calendar
import math
import time
from datetime import date, datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import QToolTip

from common import WEEKDAY_KO, fmt_time
from theme import T
import anim as ANIM
from vbase import BaseView, accent_grad, draw_centered, draw_chevron, draw_pill, draw_text, font, text_w, with_alpha

DOW_SUN_FIRST = ["일", "월", "화", "수", "목", "금", "토"]


def year_progress(d):
    start = date(d.year, 1, 1)
    total = (date(d.year + 1, 1, 1) - start).days
    return (d - start).days / total, d.isocalendar()[1]


def badge_for(d, today, time_text=None):
    diff = (d - today).days
    if diff == 0:
        return time_text or "오늘"
    return f"D-{diff}"


def draw_item_rows(p, rect, items, store_hol_color, row_h=22.0, show_date=True, dim_before=None):
    """일정 목록 줄들을 그려요. 그린 줄 수를 돌려줘요."""
    n = max(0, int(rect.height() // row_h))
    for i, it in enumerate(items[:n]):
        y = rect.y() + i * row_h
        col = QColor(it["color"]) if it["color"] else QColor(store_hol_color)
        past = dim_before is not None and it["date"] < dim_before
        if past:
            col.setAlpha(110)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(rect.x() + 4, y + row_h / 2), 3.2, 3.2)
        x = rect.x() + 14
        if show_date:
            d = it["date"]
            draw_text(p, QRectF(x, y, 40, row_h), f"{d.month}/{d.day}", 11, T.text3 if past else T.text2)
            x += 40
        tw = 0
        diff = (it["date"] - date.today()).days
        lab = "오늘" if diff == 0 else (f"D-{diff}" if diff > 0 else f"D+{-diff}")
        if it.get("time") and diff == 0:
            lab = it["time"]
        tw = text_w(lab, 11, True) + 6
        draw_text(p, QRectF(rect.right() - tw, y, tw, row_h), lab, 11, T.text3 if past else QColor(T.accent),
                  True, Qt.AlignRight | Qt.AlignVCenter, elide=False)
        draw_text(p, QRectF(x, y, rect.right() - x - tw, row_h), it["title"], 13, T.text3 if past else T.text)
    return n


# ───────────────────────── 시계 ─────────────────────────
class ClockView(BaseView):
    """시계. 날짜(위) + 칸 가로를 꽉 채우는 큰 시간(숫자가 굴러서 바뀜) + D-day 띠(아래). 4*2 이상은 오른쪽에 일정 목록도 보여요."""

    def __init__(self, holidays, store):
        super().__init__()
        self.holidays, self.store = holidays, store
        self.now = datetime.now()
        self._cur, self._prev, self._t0 = None, None, 0.0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(ANIM.interval_ms())
        self._timer.timeout.connect(self._anim_tick)
        store.changed.connect(self.update)

    def set_now(self, now):
        self.now = now
        self._track()
        self.update()

    # --- 다음 일정/휴일 ---
    def next_holiday(self):
        today, best = self.now.date(), None
        for key, name in self.holidays.items():
            try:
                d = date.fromisoformat(key)
            except ValueError:
                continue
            if d >= today and (best is None or d < best[0]):
                best = (d, name)
        return best

    def next_info(self):
        """(라벨, 이름, 배지) — 연결된 일정이 있으면 다음 일정, 없으면 다음 휴일. 없으면 None."""
        n, today = self.now, self.now.date()
        if self.store.has_calendars() and self.store.loaded:
            found = self.store.next_event(n)
            if found:
                ev, state = found
                if state == "ongoing":
                    return "다음 일정", ev["title"], "진행 중"
                d = ev["s"] if ev["all_day"] else ev["s"].date()
                return "다음 일정", ev["title"], badge_for(d, today, None if ev["all_day"] else fmt_time(ev["s"], self.opt("hour24", False)))
            return "다음 일정", "예정된 일정 없음", None
        nh = self.next_holiday()
        if nh:
            return "다음 휴일", nh[1], badge_for(nh[0], today)
        return None

    def agenda(self, count):
        today = self.now.date()
        out = []
        for it in self.store.items_from(today, self.holidays)[:count]:
            out.append((it["title"], badge_for(it["date"], today, it["time"]), it["color"]))
        return out

    # --- 글자 조각 ---
    def parts(self):
        n = self.now
        if self.opt("hour24", False):
            return "", f"{n.hour:02d}:{n.minute:02d}", f"{n.second:02d}"
        return ("오전" if n.hour < 12 else "오후"), f"{n.hour % 12 or 12}:{n.minute:02d}", f"{n.second:02d}"

    def date_short(self):
        n = self.now
        return f"{n.month}/{n.day} {WEEKDAY_KO[n.weekday()]}"

    def date_long(self):
        n = self.now
        return f"{n.month}월 {n.day}일 {WEEKDAY_KO[n.weekday()]}요일"

    # --- 그리기 ---
    def paintEvent(self, _):
        p = self.begin()
        try:
            w, h = self.lw, self.lh
            if self._cur is None:
                self._track()
            mode = self.opt("mode", "auto")
            if mode == "analog" or (mode == "auto" and w < 180 and h < 100):
                self._analog(p, w, h)
            elif h < 100:
                self._row(p, w, h)
            else:
                self._block_layout(p, w, h)
        finally:
            p.end()

    def _hands(self, p, cx, cy, r):
        n = self.now
        face = QColor(T.text)
        p.setPen(QPen(with_alpha(face, 45), 1))
        p.setBrush(with_alpha(face, 14))
        p.drawEllipse(QPointF(cx, cy), r, r)
        for i in range(12):
            a = i * math.pi / 6
            l0, l1 = (r - 5.5, r - 1.8) if i % 3 == 0 else (r - 3.6, r - 1.8)
            p.setPen(QPen(with_alpha(face, 170 if i % 3 == 0 else 90), 1.3 if i % 3 == 0 else 0.9, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(cx + math.sin(a) * l0, cy - math.cos(a) * l0), QPointF(cx + math.sin(a) * l1, cy - math.cos(a) * l1))
        ha = math.radians(((n.hour % 12) + n.minute / 60.0) * 30)
        ma = math.radians((n.minute + n.second / 60.0) * 6)
        for ang, ln, wd in ((ha, r * 0.5, 2.8), (ma, r * 0.75, 2.0)):
            p.setPen(QPen(QColor(T.text), wd, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(cx, cy), QPointF(cx + math.sin(ang) * ln, cy - math.cos(ang) * ln))
        if self.opt("seconds", True):
            sa = math.radians(n.second * 6)
            p.setPen(QPen(QColor(T.accent), 1.1, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(cx - math.sin(sa) * r * 0.16, cy + math.cos(sa) * r * 0.16),
                       QPointF(cx + math.sin(sa) * r * 0.84, cy - math.cos(sa) * r * 0.84))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.accent))
        p.drawEllipse(QPointF(cx, cy), 2.6, 2.6)

    def _analog(self, p, w, h):
        d = min(h, w * 0.55) - 2
        r = d / 2
        cx, cy = r + 1, h / 2
        self._hands(p, cx, cy, r)
        x = d + 12
        if w - x < 90:                                   # 1*1: 날짜만 간단히
            draw_text(p, QRectF(x, h / 2 - 22, w - x, 22), WEEKDAY_KO[self.now.weekday()] + "요일" if w - x > 52 else WEEKDAY_KO[self.now.weekday()],
                      15, T.text_hi, True, Qt.AlignLeft | Qt.AlignBottom)
            draw_text(p, QRectF(x, h / 2 + 1, w - x, 18), f"{self.now.month}/{self.now.day}", 12, T.text2)
        else:
            ampm, hm, sec = self.parts()
            draw_text(p, QRectF(x, h / 2 - 34, w - x, 34), hm, 30, T.text, False, Qt.AlignLeft | Qt.AlignBottom)
            draw_text(p, QRectF(x, h / 2 + 2, w - x, 22), self.date_long(), 14, T.text_hi, True)

    def _row(self, p, w, h):
        ampm, hm, sec = self.parts()
        big = 40 if h <= 64 else 46
        tw = text_w(hm, big)
        draw_text(p, QRectF(0, 0, tw + 4, h), hm, big, T.text, False, elide=False)
        x = tw + 4
        if self.opt("seconds", True):
            draw_text(p, QRectF(x + 1, h / 2 + 2, 24, 16), sec, 11, T.text3, elide=False)
            x += 28
        x += 8
        if w >= 400:                                     # 4*1: 세로 선 + 날짜 + 오른쪽에 다음 일정
            p.setPen(QPen(T.divider, 1))
            p.drawLine(QPointF(x, h * 0.2), QPointF(x, h * 0.8))
            x += 14
            draw_text(p, QRectF(x, h / 2 - 20, 160, 16), ampm or str(self.now.year), 11, T.text2)
            draw_text(p, QRectF(x, h / 2 - 3, 220, 24), self.date_long(), 18, T.text_hi, True)
            info = self.next_info() if self.opt("show_next", True) else None
            if info:
                label, name, badge = info
                right = w
                if badge:
                    right -= draw_pill(p, right, h / 2 + 11, badge, 12)
                draw_text(p, QRectF(max(x + 230, w - 180), h / 2 - 22, w - max(x + 230, w - 180), 16), f"{label}  {name}", 11, T.text2,
                          align=Qt.AlignRight | Qt.AlignVCenter)
        else:                                            # 2*1: 시간 오른쪽에 날짜
            draw_text(p, QRectF(x, h / 2 - 19, w - x, 15), ampm or str(self.now.year), 10, T.text2)
            draw_text(p, QRectF(x, h / 2 - 4, w - x, 20), self.date_short(), 13, T.text_hi, True)

    # --- 숫자가 바뀔 때 위로 굴러 올라가는 움직임 ---
    ROLL_SEC = 0.42

    def _track(self):
        ampm, hm, sec = self.parts()
        key = (hm, sec if self.opt("seconds", True) else "")
        if key != self._cur:
            self._prev, self._cur, self._t0 = self._cur, key, time.monotonic()
            if self._prev is not None and self.isVisible() and not self._timer.isActive():
                self._timer.start()                          # 보이지 않을 때는 움직임이 필요 없어서 켜지 않아요 (놀고 있는 타이머 방지)

    def _anim_tick(self):
        if time.monotonic() - self._t0 >= self.ROLL_SEC:
            self._timer.stop()
        self.update()

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    def _progress(self):
        t = (time.monotonic() - self._t0) / self.ROLL_SEC
        if t >= 1 and self._timer.isActive():
            self._timer.stop()
        return min(1.0, t)

    def _roll(self, p, x, y, cw, ch, old, new, t, px, color, bold=False):
        r = QRectF(x, y, cw, ch)
        if old == new or t >= 1:
            draw_text(p, r, new, px, color, bold, Qt.AlignCenter, elide=False)
            return
        e = 1 - (1 - t) ** 3
        p.save()
        p.setClipRect(r.adjusted(-1, 0, 1, 0))
        draw_text(p, r.translated(0, -e * ch * 0.7), old, px, with_alpha(color, 255 * (1 - e)), bold, Qt.AlignCenter, elide=False)
        draw_text(p, r.translated(0, (1 - e) * ch * 0.7), new, px, with_alpha(color, 255 * e), bold, Qt.AlignCenter, elide=False)
        p.restore()

    def _digits(self, p, x, y, h, text, old_text, px, color, t, bold=False):
        """글자마다 따로 그려요 (바뀐 글자만 굴러요). 그린 너비를 돌려줘요."""
        n = max(len(text), len(old_text or ""))
        new, old = text.rjust(n), (old_text or text).rjust(n)
        dw = text_w("0", px, bold)
        cx = x
        for nc, oc in zip(new, old):
            cw = dw if (nc.isdigit() or nc == " ") else text_w(nc, px, bold)
            if nc != " " or oc != " ":
                self._roll(p, cx, y, cw, h, oc, nc, t, px, color, bold)
            cx += cw
        return cx - x

    def _block(self, p, rect, show_badge):
        """시계 한 덩어리: 위에 날짜, 가운데 가로로 꽉 찬 큰 시간, 아래에 가장 빠른 일정의 D-day."""
        x0, y0, W, H = rect.x(), rect.y(), rect.width(), rect.height()
        ampm, hm, sec = self.parts()
        show_sec = self.opt("seconds", True)
        info = self.next_info() if show_badge else None
        has_badge = bool(info and info[2])
        t = self._progress()
        prev = self._prev or self._cur
        old_hm, old_sec = prev[0], prev[1]
        draw_text(p, QRectF(x0, y0, W - 40, 22), self.date_long(), 15, T.text_hi, True)
        if ampm:
            draw_text(p, QRectF(x0 + W - 40, y0, 40, 22), ampm, 12, T.text2, False, Qt.AlignRight | Qt.AlignVCenter)
        bar_h = 28.0 if has_badge else 0.0
        head = 22.0
        room = H - head - bar_h                                   # 제목·띠를 뺀 본문 높이: 위·아래 여백을 똑같이 나눠요
        px = max(22.0, min((room - 12.0) / 0.72, 96.0))
        while px > 22:                                           # 가로 폭에 맞게 줄이기
            tot = sum(text_w("0" if c.isdigit() else c, px) for c in hm)
            if show_sec:
                tot += 6 + 2 * text_w("0", px * 0.3)
            if tot <= W:
                break
            px -= 2
        tot = sum(text_w("0" if c.isdigit() else c, px) for c in hm) + (6 + 2 * text_w("0", px * 0.3) if show_sec else 0)
        ink = px * 0.72
        gap = max(4.0, (room - ink) / 2)
        th = px * 1.25
        ty = y0 + head + gap + ink / 2 - th / 2
        x = x0 + max(0.0, (W - tot) / 2)                          # 남는 폭은 양옆에 똑같이
        used = self._digits(p, x, ty, th, hm, old_hm, px, T.text, t)
        if show_sec:
            sp = px * 0.3
            self._digits(p, x + used + 6, ty + th * 0.5 + px * 0.02, sp * 1.5, sec, old_sec, sp, T.text3, t)
        if has_badge:
            r = QRectF(x0, y0 + H - bar_h, W, bar_h)
            p.setPen(Qt.NoPen)
            p.setBrush(with_alpha(T.accent, 64 if T.dark else 42))
            p.drawRoundedRect(r, bar_h / 2, bar_h / 2)
            bw = text_w(info[2], 12, True) + 4
            draw_text(p, QRectF(r.right() - bw - 12, r.y(), bw, bar_h), info[2], 12, T.accent_text, True, Qt.AlignRight | Qt.AlignVCenter, elide=False)
            draw_text(p, QRectF(r.x() + 14, r.y(), r.width() - bw - 34, bar_h), info[1], 12, T.accent_text, False)

    def _block_layout(self, p, w, h):
        nxt = self.opt("show_next", True)
        if w < 400:
            self._block(p, QRectF(0, 0, w, h), nxt)
            return
        if not nxt:
            self._block(p, QRectF(0, 0, w, h), False)
            return
        left_w = min(270.0, w * 0.5)                     # 4*2 이상: 왼쪽 시계 + 오른쪽 다음 일정
        self._block(p, QRectF(0, 0, left_w, h), False)
        x = left_w + 16
        p.setPen(QPen(T.divider, 1))
        p.drawLine(QPointF(x - 8, 8), QPointF(x - 8, h - 8))
        info = self.next_info()
        draw_text(p, QRectF(x, 0, w - x, 18), info[0] if info else "다음 일정", 12, T.text2, True)
        nfit = max(1, int((h - 24) // 28))
        pitch = min(36.0, (h - 24) / nfit)                 # 남는 높이는 줄 사이에 고르게 나눠요
        rows = self.agenda(nfit)
        if not rows:
            draw_text(p, QRectF(x, 28, w - x, 22), "표시할 일정이 없어요", 12, T.text3)
            return
        for i, (title, badge, color) in enumerate(rows):
            y = 24 + i * pitch
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color) if color else QColor(T.sun))
            p.drawEllipse(QPointF(x + 4, y + 11), 3.4, 3.4)
            right = w
            if badge:
                right -= draw_pill(p, right, y + 11, badge, 11) + 8
            draw_text(p, QRectF(x + 14, y, right - x - 14, 22), title, 13, T.text)


# ───────────────────────── 달력 ─────────────────────────
class CalendarView(BaseView):
    """한 달 달력. 크기에 따라: 1칸 너비 = 날짜 타일 / 한 줄 = 7일 띠 / 2열 = 달력(+아래 일정) / 4열 = 달력 + 오른쪽 일정."""

    def __init__(self, holidays, store):
        super().__init__()
        self.holidays, self.store = holidays, store
        today = date.today()
        self.year, self.month = today.year, today.month
        self.sel = None
        store.changed.connect(self.update)

    def first_weekday(self):
        return 6 if int(self.opt("week_start", 0)) == 0 else 0           # calendar 모듈: 월=0 … 일=6

    def hol_color(self):
        return self.opt("holiday_color") or T.sun

    def shift_month(self, delta):
        m = self.month - 1 + delta
        self.year += m // 12
        self.month = m % 12 + 1
        self.update()

    def go_today(self):
        today = date.today()
        self.year, self.month = today.year, today.month
        self.sel = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:                 # 왼쪽 클릭에서만 동작해요 (오른쪽 클릭은 메뉴로 넘겨요)
            e.ignore()
            return
        name = self.hit_at(self.lpos(e))
        if name == "prev":
            self.shift_month(-1)
        elif name == "next":
            self.shift_month(1)
        elif name == "title":
            self.go_today()
        else:
            e.ignore()                              # 날짜를 눌러도 선택하지 않고, 달력 전체를 누른 것처럼 카카오 캘린더를 열어요

    def mouseMoveEvent(self, e):
        name = self.hit_at(self.lpos(e))
        self.update_cursor(name)
        if isinstance(name, tuple) and name[0] == "day":
            d = name[1]
            lines = []
            hol = self.holidays.get(d.isoformat())
            if hol:
                lines.append(hol)
            for ev in self.store.events_on(d):
                if self.store.is_holiday_event(ev, self.holidays) and hol:
                    continue
                lines.append(("종일  " if ev["all_day"] else f"{ev['s']:%H:%M}  ") + ev["title"])
            if lines:
                QToolTip.showText(e.globalPosition().toPoint(), f"{d.month}월 {d.day}일\n" + "\n".join(lines), self)
                return
        QToolTip.hideText()

    # --- 공통 조각 ---
    def day_color(self, day):
        if day.isoformat() in self.holidays or day.weekday() == 6:
            return QColor(self.hol_color())
        if day.weekday() == 5:
            return QColor(T.sat)
        return QColor(T.text_mid)

    def dots(self, p, day, cx, y):
        if not self.opt("dots", True):
            return
        cols = []
        for ev in self.store.events_on(day):
            c = self.store.color_of(ev)
            if c not in cols:
                cols.append(c)
        if not cols:
            return
        cols = cols[:3]
        p.setPen(Qt.NoPen)
        x0 = cx - (len(cols) - 1) * 3.5
        for i, c in enumerate(cols):
            p.setBrush(QColor(c))
            p.drawEllipse(QPointF(x0 + i * 6.5, y), 1.7, 1.7)

    def _month(self, p, rect, row_h=None):
        """제목줄 + 요일줄 + 날짜 칸을 그려요. 날짜 칸이 끝나는 y 를 돌려줘요."""
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        head_h, dow_h = 20.0, 15.0
        weeks = calendar.Calendar(firstweekday=self.first_weekday()).monthdayscalendar(self.year, self.month)
        ROW_MAX = 34.0                                   # 날짜 줄 사이를 넉넉하게 (칸이 크면 더 벌어져요)
        rh = row_h if row_h else min((h - head_h - dow_h - 10.0) / len(weeks), ROW_MAX)
        extra = max(0.0, h - head_h - dow_h - 10.0 - rh * len(weeks)) if not row_h else 0.0
        gap = 10.0 + min(extra * 0.5, 16.0)               # 제목과 요일 줄 사이는 넉넉히
        cw = w / 7.0
        title = f"{self.year}년 {self.month}월" if w >= 200 else f"{self.month}월"
        trect = QRectF(x, y, w * 0.6, head_h)
        draw_text(p, trect, title, 14, T.text_hi, True)
        self.add_hit(trect, "title")
        draw_chevron(p, x + w - 30, y + head_h / 2, 9, "l", T.text2)
        draw_chevron(p, x + w - 8, y + head_h / 2, 9, "r", T.text2)
        self.add_hit(QRectF(x + w - 44, y, 24, head_h), "prev")
        self.add_hit(QRectF(x + w - 20, y, 22, head_h), "next")
        order = [DOW_SUN_FIRST[(i + (0 if self.first_weekday() == 6 else 1)) % 7] for i in range(7)]
        for i, name in enumerate(order):
            col = T.sun if name == "일" else T.sat if name == "토" else T.text2
            draw_text(p, QRectF(x + i * cw, y + head_h + gap, cw, dow_h), name, 11, col, True, Qt.AlignCenter)
        today = date.today()
        num = 11 if rh < 20 else 12 if rh < 25 else 13 if rh < 31 else 14
        top = y + head_h + gap + dow_h
        for r, week in enumerate(weeks):
            for c, d in enumerate(week):
                if not d:
                    continue
                day = date(self.year, self.month, d)
                cell = QRectF(x + c * cw, top + r * rh, cw, rh)
                self.add_hit(cell, ("day", day))
                has_dots = self.opt("dots", True) and rh >= 17 and self.store.events_on(day)
                avail = rh - (9.0 if has_dots else 0)          # 일정 점이 들어갈 아래 자리를 따로 비워 두어 원과 겹치지 않아요
                cy = cell.top() + avail / 2
                col = self.day_color(day)
                rad = min(avail / 2 - 0.6, 9.0)
                if day == today:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QBrush(accent_grad(cell.center().x() - rad, cy - rad, cell.center().x() + rad, cy + rad)))
                    p.drawEllipse(QPointF(cell.center().x(), cy), rad, rad)
                    col = QColor(T.accent_on)
                elif day == self.sel:
                    p.setPen(QPen(QColor(T.accent), 1.4))
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(QPointF(cell.center().x(), cy), rad, rad)
                draw_centered(p, cell.center().x(), cy, str(d), num, col, day == today)
                if has_dots:
                    self.dots(p, day, cell.center().x(), cell.bottom() - 2.6)
        return top + rh * len(weeks)

    def _items(self, limit=40):
        start = self.sel or date.today()
        return self.store.items_from(start, self.holidays, include_holidays=self.opt("show_holidays", True))[:limit]

    def _list(self, p, rect, title=None):
        start = self.sel or date.today()
        items = self._items()
        head = title or ("다가오는 일정" if self.sel is None else f"{start.month}월 {start.day}일 이후")
        draw_text(p, QRectF(rect.x(), rect.y(), rect.width(), 16), head, 12, T.text_hi, True)
        if not items:
            draw_text(p, QRectF(rect.x(), rect.y() + 20, rect.width(), 20), "예정된 일정이 없어요", 12, T.text3)
            return
        avail = rect.height() - 22
        n = max(1, int(avail // 22))
        draw_item_rows(p, QRectF(rect.x(), rect.y() + 22, rect.width(), avail), items, self.hol_color(), row_h=max(22.0, min(avail / n, 30.0)))

    def _tile(self, p, w, h):
        today = date.today()
        n = len(self.store.events_on(today))
        draw_text(p, QRectF(0, 0, 54, h), str(today.day), 38, T.text, True, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
        x = text_w(str(today.day), 38, True) + 6
        draw_text(p, QRectF(x, h / 2 - 22, w - x, 20), WEEKDAY_KO[today.weekday()] + "요일", 13, QColor(self.day_color(today)) if today.weekday() >= 5 else T.text_hi, True,
                  Qt.AlignLeft | Qt.AlignBottom)
        draw_text(p, QRectF(x, h / 2 + 1, w - x, 16), f"{today.month}월 · 일정 {n}", 10, T.text2)

    def _strip(self, p, w, h):
        today = date.today()
        cw = w / 7.0
        for i in range(7):
            day = today + timedelta(days=i)
            cx = cw * i + cw / 2
            self.add_hit(QRectF(cw * i, 0, cw, h), ("day", day))
            col = T.sun if (day.weekday() == 6 or day.isoformat() in self.holidays) else T.sat if day.weekday() == 5 else T.text2
            draw_text(p, QRectF(cw * i, 2, cw, 14), WEEKDAY_KO[day.weekday()], 11, col, True, Qt.AlignCenter)
            if i == 0:
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(accent_grad(cx - 14, h / 2 - 7, cx + 14, h / 2 + 21)))
                p.drawEllipse(QPointF(cx, h / 2 + 7), 14, 14)
                dc = QColor(T.accent_on)
            else:
                dc = QColor(T.text_hi)
            draw_text(p, QRectF(cw * i, h / 2 - 7, cw, 28), str(day.day), 17, dc, True, Qt.AlignCenter, elide=False)
            self.dots(p, day, cx, h - 4)

    def paintEvent(self, _):
        p = self.begin()
        try:
            w, h = self.lw, self.lh
            if w < 180:
                self._tile(p, w, h)
            elif h < 100:
                self._strip(p, w, h)
            elif w >= 400 and self.opt("show_list", True):
                gw = min(w * 0.5, 280.0)
                self._month(p, QRectF(0, 0, gw, h))
                x = gw + 16
                p.setPen(QPen(T.divider, 1))
                p.drawLine(QPointF(x - 8, 6), QPointF(x - 8, h - 6))
                self._list(p, QRectF(x, 0, w - x, h))
            elif h >= 200 and w < 400 and self.opt("show_list", True):
                end = self._month(p, QRectF(0, 0, w, h), 22.0)
                p.setPen(QPen(T.divider, 1))
                p.drawLine(QPointF(0, end + 5), QPointF(w, end + 5))
                self._list(p, QRectF(0, end + 10, w, h - end - 10))
            else:
                self._month(p, QRectF(0, 0, w, h))
        finally:
            p.end()


# ───────────────────────── 이달 일정 ─────────────────────────
class EventsView(BaseView):
    """다가오는 일정 목록 (설정에 따라 '이번 달'만도 가능). 칸이 모자라면 앞에서부터 보여줘요."""

    def __init__(self, store, holidays):
        super().__init__()
        self.store, self.holidays = store, holidays
        store.changed.connect(self.update)

    def paintEvent(self, _):
        p = self.begin()
        try:
            w, h, today = self.lw, self.lh, date.today()
            head_h = 16 if h < 100 else 20
            row_h = 21.0 if h < 100 else 23.0
            draw_text(p, QRectF(0, 0, w * 0.6, head_h), f"{today.month}월 일정", 13, T.text_hi, True)
            right = ""
            if self.store.error:
                last = f" · 마지막 {self.store.last_ok:%H:%M}" if self.store.last_ok else ""
                draw_text(p, QRectF(w * 0.4, 0, w * 0.6, head_h), "연결 실패" + last, 10, T.sun, align=Qt.AlignRight | Qt.AlignVCenter)
            month_only = self.opt("range", "upcoming") == "month"
            start = date(today.year, today.month, 1) if month_only else today
            until = None
            if month_only:
                until = date(today.year + (today.month // 12), today.month % 12 + 1, 1) - timedelta(days=1)
            has_hol = bool(self.holidays)
            if not self.store.has_calendars() and not has_hol:
                draw_text(p, QRectF(0, head_h + 4, w, 40), "연결된 캘린더가 없어요 (설정 > 캘린더)", 12, T.text2)
                return
            items = self.store.items_from(start, self.holidays, until, include_holidays=not self.opt("hide_holidays", False))
            if not self.store.error:
                draw_text(p, QRectF(w * 0.4, 0, w * 0.6, head_h), f"{len(items)}건" if items else "", 10, T.text3, align=Qt.AlignRight | Qt.AlignVCenter)
            if not items:
                draw_text(p, QRectF(0, head_h + 4, w, 22), "예정된 일정이 없어요" if self.store.loaded or not self.store.has_calendars() else "일정을 불러오는 중…", 12, T.text3)
                return
            rows = QRectF(0, head_h + 3, w, h - head_h - 3)
            cnt = int(self.opt("count", 0) or 0)
            if cnt > 0:
                items = items[:cnt]
            draw_item_rows(p, rows, items, self.opt("holiday_color") or T.sun, row_h, True, today if month_only else None)
        finally:
            p.end()
