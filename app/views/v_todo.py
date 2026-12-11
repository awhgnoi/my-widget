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


def draw_todo(p, w, h, items, px=12.5, edit=None, caret_on=True, hits=None, title="할 일", rects=None, real_editor=False):
    """목록 전체를 (0,0)-(w,h) 안에 그려요.
    items = [{"text": 글, "done": 완료 여부}], edit = (항목 번호 또는 None=새 항목, 입력 중인 글)."""
    done_n = sum(1 for it in items if it.get("done"))
    plus = QRectF(0, 0, 30, 22)
    draw_plus(p, plus)
    if hits is not None:
        hits.append((plus, "add"))
    draw_text(p, QRectF(38, 0, w - 38 - 50, 22), title, 13, T.text_hi, True)
    if items:
        draw_text(p, QRectF(w - 60, 0, 60, 22), f"{done_n}/{len(items)}", 10.5, T.text3, False, Qt.AlignRight | Qt.AlignVCenter)
    y = 28.0
    text_x, text_w = CIRCLE_R * 2 + 10, w - (CIRCLE_R * 2 + 10) - 4
    rows = list(enumerate(items))
    if edit is not None and edit[0] is None:
        rows.append((None, {"text": edit[1], "done": False}))
    if not rows:
        return
    for idx, it in rows:
        editing = edit is not None and edit[0] == idx
        text = edit[1] if editing else it.get("text", "")
        rh = row_height(text if text else " ", px, text_w)
        if y + 20 > h:
            break
        row = QRectF(0, y, w, rh)
        if editing:                                                   # 입력 중인 항목은 옅은 바탕으로 눈에 띄게
            p.setPen(Qt.NoPen)
            p.setBrush(with_alpha(T.accent, 26))
            p.drawRoundedRect(row.adjusted(-4, 0, 4, 0), 8, 8)
        cy = y + ROW_PAD + LINE_H / 2
        done = bool(it.get("done"))
        draw_check(p, CIRCLE_R + 1, cy, done)
        if hits is not None and idx is not None:
            hits.append((QRectF(0, y, CIRCLE_R * 2 + 8, rh), ("check", idx)))
            hits.append((QRectF(text_x, y, text_w, rh), ("edit", idx)))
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
