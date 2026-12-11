"""날씨 화면: 칸 크기에 따라 1*1(요약) → 2*1 → 2*2(다음 3일) → 2*3(시간대별 곡선 포함) → 4*x(왼쪽 현재+곡선, 오른쪽 주간 예보)."""
from datetime import date

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainterPath, QPen

from common import WEEKDAY_KO
from theme import T
from vbase import (COND_KO, BaseView, accent_grad, draw_chevron, draw_text, draw_weather_icon, text_w, with_alpha)


def day_label(idx, ds):
    """idx 0 = 오늘, 1 = 내일, 2 = 모레, 그 뒤는 해당 요일."""
    if idx == 0:
        return "오늘"
    if idx == 1:
        return "내일"
    if idx == 2:
        return "모레"
    return WEEKDAY_KO[date.fromisoformat(ds).weekday()] + "요일"


def smooth_path(pts):
    """점들을 부드럽게 잇는 곡선 (Catmull-Rom → 3차 베지어)."""
    path = QPainterPath()
    path.moveTo(pts[0])
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        c1 = QPointF(p1.x() + (p2.x() - p0.x()) / 6.0, p1.y() + (p2.y() - p0.y()) / 6.0)
        c2 = QPointF(p2.x() - (p3.x() - p1.x()) / 6.0, p2.y() - (p3.y() - p1.y()) / 6.0)
        path.cubicTo(c1, c2, p2)
    return path


class WeatherView(BaseView):
    def __init__(self, names, subs=None):
        super().__init__()
        self.names, self.subs = names, subs or [""] * len(names)
        self.idx, self.data, self.note = 0, None, ""
        self.on_tab = None

    def set_place(self, idx, data, note=""):
        self.idx, self.data, self.note = idx, data, note
        self.update()

    def set_names(self, names, subs=None):
        self.names, self.subs = names, subs or [""] * len(names)
        self.update()

    # --- 마우스 ---
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:                 # 왼쪽 클릭에서만 동작해요 (오른쪽 클릭은 메뉴로 넘겨요)
            e.ignore()
            return
        if self.hit_at(self.lpos(e)) == "place" and self.on_tab and len(self.names) > 1:
            self.on_tab((self.idx + 1) % len(self.names))
        else:
            e.ignore()

    def mouseMoveEvent(self, e):
        name = self.hit_at(self.lpos(e))
        self.update_cursor(name if len(self.names) > 1 else None)

    # --- 조각 ---
    def place_label(self):
        if not self.names:
            return ""
        n = self.names[min(self.idx, len(self.names) - 1)]
        sub = self.subs[min(self.idx, len(self.subs) - 1)] if self.subs else ""
        return f"{n} · {sub}" if sub and sub != n else n

    def _place(self, p, x, y, w, px=10):
        label = self.place_label()
        r = QRectF(x, y, w, px + 6)
        tw = min(text_w(label, px), w - (12 if len(self.names) > 1 else 0))
        draw_text(p, r, label, px, T.text2)
        if len(self.names) > 1:
            draw_chevron(p, x + tw + 8, y + (px + 6) / 2 + 0.5, 6, "d", T.text3, 1.4)
        self.add_hit(QRectF(x, y, tw + 18, px + 6), "place")

    HEAD_DAYS = 3                                      # 머리에 보여 주는 날 수: 오늘·내일·모레

    def _head(self, p, x, y, w, h, big=42):
        """왼쪽에 큰 기온, 오른쪽에 오늘·내일·모레를 가로 한 줄씩 (아이콘 왼쪽, 글자 오른쪽)."""
        d = self.data
        self._place(p, x, y, w * 0.7)
        draw_text(p, QRectF(x - 1, y + 12, w * 0.5, big + 10), f"{d['temp']}°", big, T.text, True, elide=False)
        days = (d.get("days") or [])[:self.HEAD_DAYS]
        if not days:
            return
        bw = min(w * 0.60, 190.0)
        x0 = x + w - bw
        rh = (h - 2.0) / len(days)
        show_text = self.opt("show_text", True)
        for i, day in enumerate(days):
            ry = y + 2 + i * rh
            cond = d["cond"] if i == 0 else day["cond"]                   # 오늘은 지금 날씨, 나머지는 그날 예보
            draw_text(p, QRectF(x0, ry, 30, rh), day_label(i, day["date"]), 10.5, T.text_hi, True, Qt.AlignLeft | Qt.AlignVCenter)
            draw_weather_icon(p, cond, x0 + 42, ry + rh / 2, min(20.0, rh * 0.9))
            hl = f"{day['high']}° / {day['low']}°"
            hw = text_w(hl, 10) + 2
            draw_text(p, QRectF(x0 + bw - hw, ry, hw, rh), hl, 10, T.text2, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)
            tx = x0 + 56
            if show_text and x0 + bw - hw - 4 - tx >= 26:
                draw_text(p, QRectF(tx, ry, x0 + bw - hw - 4 - tx, rh), COND_KO.get(cond, ""), 10.5, T.text_hi, i == 0, Qt.AlignLeft | Qt.AlignVCenter)

    def _chips(self, p, x, y, w):
        d = self.data
        chips = []
        if d.get("feels") is not None:
            chips.append(f"체감 {d['feels']}°")
        if d.get("humidity") is not None:
            chips.append(f"습도 {d['humidity']}%")
        if d.get("wind") is not None:
            chips.append(f"바람 {d['wind']}m/s")
        cx = x
        for c in chips:
            cw = text_w(c, 10) + 16
            if cx + cw > x + w:
                break
            p.setPen(Qt.NoPen)
            p.setBrush(T.track)
            p.drawRoundedRect(QRectF(cx, y, cw, 18), 9, 9)
            draw_text(p, QRectF(cx, y, cw, 18), c, 10, T.text_mid, False, Qt.AlignCenter, elide=False)
            cx += cw + 6

    def _curve(self, p, rect):
        """시간대별 기온을 부드러운 곡선으로. 위에 기온, 아래에 시각."""
        d = self.data
        step = int(self.opt("step_hours", 2) or 2)
        n = max(4, min(9, int(rect.width() // 38)))
        pts_src = (d.get("hourly") or [])[::step][:n]
        if len(pts_src) < 2:
            return
        h24 = self.opt("hour24", False)
        temps = [x["temp"] for x in pts_src]
        lo, hi = min(temps), max(temps)
        span = max(hi - lo, 4)
        mid = (hi + lo) / 2.0
        lo, hi = mid - span / 2, mid + span / 2
        top_pad, bot_pad = 15.0, 14.0
        plot = QRectF(rect.x() + 10, rect.y() + top_pad, rect.width() - 20, max(12.0, rect.height() - top_pad - bot_pad - 4))
        pts = []
        for i, hr in enumerate(pts_src):
            x = plot.x() + plot.width() * i / (len(pts_src) - 1)
            y = plot.bottom() - (hr["temp"] - lo) / (hi - lo) * plot.height()
            pts.append(QPointF(x, y))
        line = smooth_path(pts)
        area = QPainterPath(line)
        area.lineTo(pts[-1].x(), plot.bottom() + 3)
        area.lineTo(pts[0].x(), plot.bottom() + 3)
        area.closeSubpath()
        g = QLinearGradient(0, plot.top(), 0, plot.bottom() + 3)
        g.setColorAt(0.0, with_alpha(T.accent, 96))
        g.setColorAt(1.0, with_alpha(T.accent, 0))
        p.setPen(Qt.NoPen)
        p.fillPath(area, QBrush(g))
        p.setPen(QPen(QBrush(accent_grad(line.boundingRect().left(), 0, line.boundingRect().right() + 1, 0)), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(line)
        for i, (pt, hr) in enumerate(zip(pts, pts_src)):
            p.setPen(QPen(QColor(T.card_bg), 1.6))
            p.setBrush(QColor(T.accent))
            p.drawEllipse(pt, 3.6 if i == 0 else 2.8, 3.6 if i == 0 else 2.8)
            draw_text(p, QRectF(pt.x() - 16, pt.y() - 17, 32, 12), f"{hr['temp']}°", 10, T.text if i == 0 else T.text_mid, i == 0, Qt.AlignCenter, elide=False)
            hour = hr["hour"]
            lab = "지금" if i == 0 else (f"{hour}시" if h24 else f"{hour % 12 or 12}시")
            draw_text(p, QRectF(pt.x() - 18, rect.bottom() - bot_pad + 1, 36, bot_pad), lab, 10, T.text2 if i == 0 else T.text3, i == 0, Qt.AlignCenter, elide=False)

    def _day_row(self, p, rect, idx, day, last=False):
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        cond_x = x + 82
        label = day_label(idx, day["date"])
        wd = date.fromisoformat(day["date"]).weekday()
        col = T.text_hi if idx <= 3 else (T.sun if wd == 6 else T.sat if wd == 5 else T.text_hi)
        draw_text(p, QRectF(x, y, 36, h), label, 12, col, True)
        draw_weather_icon(p, day["cond"], x + 56, y + h / 2, min(27.0, h * 0.64))
        right = x + w
        draw_text(p, QRectF(right - 28, y, 28, h), f"{day['high']}°", 12, T.text, True, Qt.AlignRight | Qt.AlignVCenter, elide=False)
        draw_text(p, QRectF(right - 58, y, 28, h), f"{day['low']}°", 12, T.text2, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)
        edge = right - 62
        if self.opt("show_pop", True) and day.get("pop", 0) >= 30 and w >= 210:
            draw_text(p, QRectF(edge - 34, y, 34, h), f"{day['pop']}%", 10, T.sat, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)
            edge -= 36
        if self.opt("show_text", True) and edge - cond_x >= 30:
            draw_text(p, QRectF(cond_x, y, edge - cond_x, h), COND_KO.get(day["cond"], ""), 11, T.text_mid)
        if not last and h >= 24:
            p.setPen(QPen(T.divider, 0.8))
            p.drawLine(QPointF(x, y + h), QPointF(x + w, y + h))

    def _rows(self, p, rect, first=1, max_rows=7, min_h=24.0, max_h=40.0):
        days = self.data.get("days") or []
        want = min(int(self.opt("forecast_days", 7) or 7), max_rows)
        avail = days[first:first + want]
        n = max(0, min(len(avail), int(rect.height() // min_h)))
        if n == 0:
            return
        rh = min(max_h, rect.height() / n)
        for i in range(n):
            self._day_row(p, QRectF(rect.x(), rect.y() + i * rh, rect.width(), rh), first + i, avail[i], i == n - 1)

    def _note(self, p, x, y, w):
        if self.note:
            draw_text(p, QRectF(x, y, w, 14), self.note, 10, T.sun)

    # --- 크기별 모양 ---
    def paintEvent(self, _):
        p = self.begin()
        try:
            w, h = self.lw, self.lh
            d = self.data
            if not d:
                draw_text(p, QRectF(0, 0, w, h), self.note or "날씨를 불러오는 중…", 12, T.text2, align=Qt.AlignLeft | Qt.AlignVCenter)
                return
            if w < 180 and h < 100:
                self._tiny(p, w, h)
            elif h < 100 and w < 400:
                self._row(p, w, h)
            elif h < 100:
                self._row_wide(p, w, h)
            elif w >= 400:
                self._wide(p, w, h)
            else:
                self._stack(p, w, h)
        finally:
            p.end()

    def _tiny(self, p, w, h):
        d = self.data
        draw_weather_icon(p, d["cond"], 20, h / 2, 34)
        draw_text(p, QRectF(42, 2, w - 42, 34), f"{d['temp']}°", 28, T.text, True, elide=False)
        if self.opt("show_text", True):
            draw_text(p, QRectF(43, 36, w - 43, 16), COND_KO.get(d["cond"], ""), 11, T.text_hi, True)
        self.add_hit(QRectF(0, 0, 0, 0), "none")

    def _row(self, p, w, h):
        d = self.data
        draw_text(p, QRectF(0, 0, 100, 40), f"{d['temp']}°", 34, T.text, True, elide=False)
        draw_weather_icon(p, d["cond"], 11, 50, 15)
        if self.opt("show_text", True):
            draw_text(p, QRectF(24, 42, 70, 16), COND_KO.get(d["cond"], ""), 11, T.text_hi, True)
        days = (d.get("days") or [])[1:4]
        x0, rh = 104.0, h / 3.0
        for i, day in enumerate(days):
            y = i * rh
            draw_text(p, QRectF(x0, y, 30, rh), day_label(i + 1, day["date"]), 10.5, T.text_hi, True)
            draw_weather_icon(p, day["cond"], x0 + 42, y + rh / 2, 13)
            if self.opt("show_text", True):
                draw_text(p, QRectF(x0 + 54, y, 50, rh), COND_KO.get(day["cond"], ""), 10, T.text_mid)
            draw_text(p, QRectF(w - 58, y, 28, rh), f"{day['low']}°", 10.5, T.text2, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)
            draw_text(p, QRectF(w - 30, y, 30, rh), f"{day['high']}°", 10.5, T.text, True, Qt.AlignRight | Qt.AlignVCenter, elide=False)

    def _row_wide(self, p, w, h):
        d = self.data
        draw_weather_icon(p, d["cond"], 20, h / 2, 34)
        draw_text(p, QRectF(44, 0, 80, h), f"{d['temp']}°", 34, T.text, True, elide=False)
        x = 44 + text_w(f"{d['temp']}°", 34, True) + 10
        if d.get("days"):
            t = d["days"][0]
            draw_text(p, QRectF(x, h / 2 - 17, 110, 16), COND_KO.get(d["cond"], "") if self.opt("show_text", True) else "", 13, T.text_hi, True)
            draw_text(p, QRectF(x, h / 2 + 1, 110, 14), f"{t['high']}° / {t['low']}°", 10, T.text2)
        x0 = max(x + 112, w * 0.42)
        days = (d.get("days") or [])[1:6]
        if days:
            cw = (w - x0) / len(days)
            p.setPen(QPen(T.divider, 1))
            p.drawLine(QPointF(x0 - 8, 6), QPointF(x0 - 8, h - 6))
            for i, day in enumerate(days):
                cx = x0 + cw * i
                draw_text(p, QRectF(cx, 4, cw, 14), day_label(i + 1, day["date"]), 10.5, T.text_hi, True, Qt.AlignCenter)
                draw_weather_icon(p, day["cond"], cx + cw / 2, 29, 20)
                draw_text(p, QRectF(cx, h - 18, cw, 14), f"{day['low']}° {day['high']}°", 10, T.text_mid, False, Qt.AlignCenter, elide=False)

    def _stack(self, p, w, h):
        """2열 세로 배치: 머리(현재) → 시간대별 곡선(높이가 되면) → 다음 며칠."""
        reserve = 16 if self.note else 0
        self._head(p, 0, 0, w, 66)
        y = 68.0
        p.setPen(QPen(T.divider, 1))
        p.drawLine(QPointF(0, y), QPointF(w, y))
        y += 4
        if h - y - reserve >= 76 + 5 + 3 * 24 + 6 and self.data.get("hourly"):          # 곡선을 넣고도 3줄은 남을 때
            ch = 80.0 if h < 300 else min(110.0, 80 + (h - 300) / 3)
            self._curve(p, QRectF(0, y, w, ch))
            y += ch + 2
            p.setPen(QPen(T.divider, 1))
            p.drawLine(QPointF(0, y), QPointF(w, y))
            y += 3
        if h >= 300 and self.opt("show_details", True):
            self._chips(p, 0, y + 2, w)
            y += 26
        rows_h = h - y - reserve
        self._rows(p, QRectF(0, y, w, rows_h), self.HEAD_DAYS, 7, 24.0, 30.0)
        self._note(p, 0, h - 14, w)

    def _wide(self, p, w, h):
        """4열: 왼쪽 = 현재 + (칩) + 곡선, 오른쪽 = 주간 예보."""
        reserve = 16 if self.note else 0
        half = (w - 17) * (0.60 if h >= 200 else 0.41)        # 4*3 이상은 그래프 쪽이 가로 60%, 4*2는 주간 예보를 넓게
        self._head(p, 0, 0, half, 70, 44)
        y = 74.0
        if h >= 135 and self.opt("show_details", True):
            self._chips(p, 0, y, half)
            y += 26
        if self.data.get("hourly") and h - y - reserve >= 66:
            self._curve(p, QRectF(0, y, half, min(h - y - reserve, 190.0)))
        x = half + 8
        p.setPen(QPen(T.divider, 1))
        p.drawLine(QPointF(x, 4), QPointF(x, h - reserve - 4))
        self._rows(p, QRectF(x + 9, 0, w - x - 9, h - reserve), self.HEAD_DAYS, 7, 30.0, 46.0)
        self._note(p, 0, h - 14, w)
