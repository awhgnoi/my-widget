"""할 일 위젯: 평소에는 작은 카드로 목록을 보여 주고, 누르면 그 자리에서 커지는 팝업으로 열려요.
왼쪽 위 + 버튼으로 새 항목을 만들고(엔터 = 줄바꿈), 다른 곳을 누르면 저장하며 원래 자리로 돌아가요.
항목 앞의 동그라미를 누르면 완료: 글자는 회색으로 흐려지고 취소선이 그어져요."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainterPath, QPen

from theme import T
from vbase import BaseView, draw_text, font, with_alpha

LINE_H = 16.0          # 글자 한 줄 높이
ROW_PAD = 5.0          # 항목 위아래 여백
CIRCLE_R = 8.0         # 선택 동그라미 반지름


def wrap_lines(text, px, width):
    """줄바꿈(엔터)과 칸 너비에 맞춘 자동 줄바꿈을 함께 적용한 줄 목록."""
    fm = QFontMetrics(font(px))
    out = []
    for para in (text or "").split("\n"):
        if not para:
            out.append("")
            continue
        cur = ""
        for ch in para:
            if fm.horizontalAdvance(cur + ch) > width and cur:
                out.append(cur)
                cur = ch
            else:
                cur += ch
        out.append(cur)
    return out or [""]


def row_height(text, px, text_w):
    return max(26.0, len(wrap_lines(text, px, text_w)) * LINE_H + 2 * ROW_PAD)


def draw_check(p, cx, cy, done):
    """원형 선택 상자. 완료면 채워진 원 + 체크 표시."""
    if done:
        p.setPen(Qt.NoPen)
        p.setBrush(with_alpha(T.accent, 235))
        p.drawEllipse(QPointF(cx, cy), CIRCLE_R, CIRCLE_R)
        path = QPainterPath()
        path.moveTo(cx - 3.6, cy + 0.2)
        path.lineTo(cx - 1.0, cy + 3.0)
        path.lineTo(cx + 4.0, cy - 3.0)
        p.setPen(QPen(QColor("white"), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    else:
        p.setPen(QPen(QColor(T.text3), 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), CIRCLE_R - 0.8, CIRCLE_R - 0.8)


def draw_dot(p, cx, cy):
    """메모 항목 앞의 작은 노란 점 (할 일의 동그라미 대신)."""
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ffd95c"))
    p.drawEllipse(QPointF(cx, cy), 3.8, 3.8)


def draw_plus(p, rect, hot=False):
    """왼쪽 위 + 버튼 (둥근 알약 안의 +)."""
    bg = with_alpha(T.accent, 60 if hot else 38)
    p.setPen(Qt.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    c = rect.center()
    p.setPen(QPen(QColor(T.accent), 1.9, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(c.x() - 5, c.y()), QPointF(c.x() + 5, c.y()))
    p.drawLine(QPointF(c.x(), c.y() - 5), QPointF(c.x(), c.y() + 5))


CHIP_W = 46.0          # 알림 시간 알약 너비


def draw_chip(p, rect, text, done=False):
    """오른쪽의 알림 시간 알약 (예: 14:00)."""
    p.setPen(Qt.NoPen)
    p.setBrush(with_alpha(T.accent, 14 if done else 34))
    p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    draw_text(p, rect, text, 10, T.text3 if done else T.accent_text, True, Qt.AlignCenter, elide=False)


PANEL_H = 112.0
DAYS_KO = "월화수목금토일"


def date_text(d):
    """"2026-12-15" → "12월 15일 (화)". 읽지 못하면 그대로."""
    try:
        from todo_store import parse_date
        x = parse_date(d)
        return f"{x.month}월 {x.day}일 ({DAYS_KO[x.weekday()]})"
    except (ValueError, TypeError, IndexError):
        return str(d)


def chip_label(it_date, tm, today):
    """줄 오른쪽 알약의 글자: 오늘이면 시간만, 다른 날이면 '12/18 17:00' 또는 '12/18'."""
    if it_date and it_date != today:
        try:
            m, d = int(it_date[5:7]), int(it_date[8:10])
            return f"{m}/{d} {tm}" if tm else f"{m}/{d}"
        except (ValueError, IndexError):
            pass
    return tm or ""


def draw_time_panel(p, w, h, tm, hits, date=None):
    """입력 중일 때 아래에 나오는 줄: 위쪽 = 날짜(◀ ▶ 로 하루씩, 오늘·내일·+7일), 아래쪽 = 알림 시간 (시·분 상자, +10분/+30분/+1시간, 지우기)."""
    y = h - PANEL_H - 4
    p.setPen(Qt.NoPen)
    p.setBrush(with_alpha(T.text, 12))
    p.drawRoundedRect(QRectF(0, y, w, PANEL_H), 12, 12)
    # 날짜 줄
    draw_text(p, QRectF(12, y + 8, 40, 22), "날짜", 11, T.text3, False, Qt.AlignLeft | Qt.AlignVCenter)
    dbox = QRectF(48, y + 7, 138, 24)
    p.setPen(Qt.NoPen)
    p.setBrush(with_alpha(T.text, 18))
    p.drawRoundedRect(dbox, 9, 9)
    draw_text(p, dbox, date_text(date) if date else "--", 11.5, T.text_hi, True, Qt.AlignCenter, elide=False)
    p.setPen(QPen(with_alpha(T.text3, 190), 1.4, Qt.SolidLine, Qt.RoundCap))
    cy = dbox.center().y()
    p.drawLine(QPointF(dbox.left() + 11, cy - 4), QPointF(dbox.left() + 7, cy)); p.drawLine(QPointF(dbox.left() + 7, cy), QPointF(dbox.left() + 11, cy + 4))
    p.drawLine(QPointF(dbox.right() - 11, cy - 4), QPointF(dbox.right() - 7, cy)); p.drawLine(QPointF(dbox.right() - 7, cy), QPointF(dbox.right() - 11, cy + 4))
    hits.append((QRectF(dbox.left(), dbox.top(), 24, dbox.height()), ("dd", -1)))
    hits.append((QRectF(dbox.right() - 24, dbox.top(), 24, dbox.height()), ("dd", 1)))
    hits.append((QRectF(dbox.left() + 24, dbox.top(), dbox.width() - 48, dbox.height()), ("dd", 0)))
    x = dbox.right() + 8
    for label, days in (("오늘", 0), ("내일", 1), ("+7일", 7)):
        tw = len(label) * 9 + 14
        r = QRectF(x, y + 9, tw, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(with_alpha(T.text, 14))
        p.drawRoundedRect(r, 10, 10)
        draw_text(p, r, label, 10.5, T.text2, False, Qt.AlignCenter, elide=False)
        hits.append((r, ("dchip", days)))
        x += tw + 5
    y += 36                                                          # 아래는 알림 시간 줄 (예전과 같은 모양)
    draw_text(p, QRectF(12, y + 3, 80, 18), "알림 시간", 11, T.text3, False, Qt.AlignLeft | Qt.AlignVCenter)
    hh, mm = (tm.split(":") if tm else ("--", "--"))
    x = 12.0
    for key, val in (("th", hh), ("tm", mm)):
        box = QRectF(x, y + 22, 50, 36)
        p.setPen(Qt.NoPen)
        p.setBrush(with_alpha(T.text, 18))
        p.drawRoundedRect(box, 9, 9)
        draw_text(p, box, val, 18, T.text_hi if tm else T.text3, True, Qt.AlignCenter, elide=False)
        p.setPen(QPen(with_alpha(T.text3, 150), 1.3, Qt.SolidLine, Qt.RoundCap))
        cx = box.center().x()
        p.drawLine(QPointF(cx - 3.5, box.top() + 6), QPointF(cx, box.top() + 3)); p.drawLine(QPointF(cx, box.top() + 3), QPointF(cx + 3.5, box.top() + 6))
        p.drawLine(QPointF(cx - 3.5, box.bottom() - 6), QPointF(cx, box.bottom() - 3)); p.drawLine(QPointF(cx, box.bottom() - 3), QPointF(cx + 3.5, box.bottom() - 6))
        hits.append((QRectF(box.x(), box.y(), box.width(), box.height() / 2), (key, 1)))
        hits.append((QRectF(box.x(), box.center().y(), box.width(), box.height() / 2), (key, -1)))
        x += 50
        if key == "th":
            draw_text(p, QRectF(x, y + 22, 14, 36), ":", 18, T.text3, True, Qt.AlignCenter, elide=False)
            x += 14
    x += 12
    for label, mins in (("+10분", 10), ("+30분", 30), ("+1시간", 60)):
        tw = len(label) * 9 + 16
        r = QRectF(x, y + 29, tw, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(with_alpha(T.text, 14))
        p.drawRoundedRect(r, 11, 11)
        draw_text(p, r, label, 10.5, T.text2, False, Qt.AlignCenter, elide=False)
        hits.append((r, ("chip", mins)))
        x += tw + 6
    if tm:
        r = QRectF(w - 30, y + 0, 22, 22)
        p.setPen(QPen(with_alpha(T.text3, 200), 1.5, Qt.SolidLine, Qt.RoundCap))
        c = r.center()
        p.drawLine(QPointF(c.x() - 4, c.y() - 4), QPointF(c.x() + 4, c.y() + 4))
        p.drawLine(QPointF(c.x() + 4, c.y() - 4), QPointF(c.x() - 4, c.y() + 4))
        hits.append((r, ("tclear", 0)))
    hits.append((QRectF(0, y - 36, w, PANEL_H), ("panel", 0)))          # 줄 바탕을 눌러도 팝업이 닫히지 않게


def draw_todo(p, w, h, items, px=12.5, edit=None, caret_on=True, hits=None, title="할 일", rects=None, real_editor=False,
              timed=True, bullet="circle", tabs=None, tab_idx=0):
    """목록 전체를 (0,0)-(w,h) 안에 그려요.
    items = [{"text": 글, "done": 완료 여부, "time": "HH:MM"(선택), "date": "YYYY-MM-DD"(선택)}], edit = (항목 번호 또는 None=새 항목, 입력 중인 글[, 알림 시간[, 날짜]]).
    timed=False 면 알림 시간 칩을 그리지 않고, bullet="dot" 이면 동그라미(완료 체크) 대신 작은 점을 그려요 (메모용).
    tabs = ["메모", "할 일"] 처럼 주면 제목 자리에 면 이름 알약을 그리고(누르면 ("tab", 번호)), tab_idx 번째가 선택된 면이에요."""
    done_n = sum(1 for it in items if it.get("done"))
    from todo_store import today_str
    today = today_str()
    plus = QRectF(0, 0, 30, 22)
    draw_plus(p, plus)
    if hits is not None:
        hits.append((plus, "add"))
    if tabs:
        tx = 38.0
        fm_tab = QFontMetrics(font(12.5, True))
        for ti, tname in enumerate(tabs):
            tw = fm_tab.horizontalAdvance(tname) + 22
            tr = QRectF(tx, 0, tw, 22)
            if ti == tab_idx:
                p.setPen(Qt.NoPen)
                p.setBrush(with_alpha(T.accent, 46))
                p.drawRoundedRect(tr, 11, 11)
            draw_text(p, tr, tname, 12.5, T.text_hi if ti == tab_idx else T.text3, ti == tab_idx, Qt.AlignHCenter | Qt.AlignVCenter, elide=False)
            if hits is not None:
                hits.append((tr, ("tab", ti)))
            tx += tw + 4
    else:
        draw_text(p, QRectF(38, 0, w - 38 - 50, 22), title, 13, T.text_hi, True)
    if items and bullet == "circle":
        draw_text(p, QRectF(w - 60, 0, 60, 22), f"{done_n}/{len(items)}", 10.5, T.text3, False, Qt.AlignRight | Qt.AlignVCenter)
    y = 28.0
    text_x, text_w = CIRCLE_R * 2 + 10, w - (CIRCLE_R * 2 + 10) - 4
    rows = list(enumerate(items))
    if edit is not None and edit[0] is None:
        rows.append((None, {"text": edit[1], "done": False}))
    full_w = text_w
    if not rows:
        return
    for idx, it in rows:
        editing = edit is not None and edit[0] == idx
        text = edit[1] if editing else it.get("text", "")
        tm = (edit[2] if len(edit) > 2 else None) if editing else it.get("time")      # 알림 시간 (없으면 None)
        dt = (edit[3] if len(edit) > 3 else None) if editing else it.get("date")      # 날짜 (없으면 None)
        if not timed:
            tm, dt = None, None
        label = chip_label(dt, tm, today) if (tm or dt) else ""
        chip_w = max(CHIP_W, QFontMetrics(font(10, True)).horizontalAdvance(label) + 16) if label else 0.0
        text_w = full_w - (chip_w + 6 if label else 0)
        rh = row_height(text if text else " ", px, text_w)
        if y + 20 > h:
            break
        row = QRectF(0, y, w, rh)
        if editing:                                                   # 입력 중인 항목은 옅은 바탕으로 눈에 띄게
            p.setPen(Qt.NoPen)
            p.setBrush(with_alpha(T.accent, 26))
            p.drawRoundedRect(row.adjusted(-4, 0, 4, 0), 8, 8)
        cy = y + ROW_PAD + LINE_H / 2
        done = bool(it.get("done")) and bullet == "circle"
        if bullet == "circle":
            draw_check(p, CIRCLE_R + 1, cy, done)
        else:
            draw_dot(p, CIRCLE_R + 1, cy)
        if hits is not None and idx is not None:
            if bullet == "circle":
                hits.append((QRectF(0, y, CIRCLE_R * 2 + 8, rh), ("check", idx)))
                hits.append((QRectF(text_x, y, full_w, rh), ("edit", idx)))
            else:
                hits.append((QRectF(0, y, w, rh), ("edit", idx)))
        if label:
            draw_chip(p, QRectF(w - chip_w - 2, y + ROW_PAD, chip_w, 18), label, done)
        col = with_alpha(T.text3, 150) if done else T.text_hi
        lines = wrap_lines(text, px, text_w)
        for i, ln in enumerate(lines if not (editing and real_editor) else []):
            ly = y + ROW_PAD + i * LINE_H
            draw_text(p, QRectF(text_x, ly, text_w, LINE_H), ln, px, col, False, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
            if done and ln:                                           # 취소선
                lw_ = QFontMetrics(font(px)).horizontalAdvance(ln)
                p.setPen(QPen(with_alpha(T.text3, 170), 1.2))
                p.drawLine(QPointF(text_x, ly + LINE_H / 2 + 0.5), QPointF(text_x + lw_, ly + LINE_H / 2 + 0.5))
        if editing and rects is not None:
            rects["edit"] = QRectF(text_x, y + ROW_PAD, text_w, rh - 2 * ROW_PAD)
        if editing and caret_on and not real_editor:                                      # 입력 위치 막대
            last = lines[-1]
            cx = text_x + QFontMetrics(font(px)).horizontalAdvance(last) + 1.5
            cy2 = y + ROW_PAD + (len(lines) - 1) * LINE_H
            p.setPen(QPen(QColor(T.accent), 1.5))
            p.drawLine(QPointF(cx, cy2 + 1.5), QPointF(cx, cy2 + LINE_H - 1.5))
        y += rh
        p.setPen(QPen(T.divider, 0.8))
        p.drawLine(QPointF(text_x, y), QPointF(w, y))


class TodoView(BaseView):
    """작은 카드 모양(읽기·완료 체크). 열기·편집·저장은 팝업이 맡아요."""

    def __init__(self, items=None):
        super().__init__()
        self.items = list(items or [])
        self.on_open = None
        self.on_toggle = None

    def set_items(self, items):
        self.items = list(items)
        self.update()

    def paintEvent(self, _):
        p = self.begin()
        try:
            draw_todo(p, self.lw, self.lh, self.items, hits=self.hits)
        finally:
            p.end()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            e.ignore()                                 # 오른쪽 클릭은 위쪽(설정 메뉴)으로 넘겨요
            return
        name = self.hit_at(self.lpos(e))
        if isinstance(name, tuple) and name[0] == "check" and self.on_toggle:
            self.on_toggle(name[1])
        elif self.on_open:
            self.on_open(name if name == "add" else None)
