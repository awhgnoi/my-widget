"""할 일 알림: 정해 둔 시간이 되면 상태 막대 위로 오른쪽 끝에서 미끄러져 들어와 떨린 뒤 잠시 머물다가 사라져요.
정시 알림 팝업(ChimePopup)을 그대로 써서 색·머무는 시간 설정을 같이 따라요 (떨림은 ChimePopup 에 들어 있어요)."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPen

import glass as GL
from chime import ChimePopup
from common import make_font
from theme import T


class TodoAlertPopup(ChimePopup):
    def __init__(self):
        super().__init__()
        self.text = ""

    def show_todo(self, now, text, count, *a, **k):
        self.text = text + (f"  외 {count - 1}건" if count > 1 else "")
        self.show_at(now, *a, title="할 일", **k)

    def draw_frame(self, p):
        box, main, sub = super().draw_frame(p)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(T.accent), 1.4 * self.k))               # 알림이라는 걸 알리는 강조색 테두리
        rad = GL.R_POP * self.k
        p.drawRoundedRect(box.adjusted(0.7, 0.7, -0.7, -0.7), rad, rad)
        return box, main, sub

    def draw_content(self, p, box, k, main, sub):
        x = box.left() + 20 * k
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.accent))
        p.drawEllipse(QRectF(x, box.top() + 19 * k, 8 * k, 8 * k))
        p.setPen(sub)
        p.setFont(make_font(round(12 * k)))
        p.drawText(QRectF(x + 14 * k, box.top() + 14 * k, 200 * k, 18 * k), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        d = self.now
        ts = f"{d.hour:02d}:{d.minute:02d}" if self.h24 else f"{d.hour % 12 or 12}:{d.minute:02d}"
        p.setPen(main)
        p.setFont(make_font(round(34 * k), True))
        tw = p.fontMetrics().horizontalAdvance(ts)
        p.drawText(QRectF(x, box.top() + 36 * k, tw + 4, 44 * k), Qt.AlignLeft | Qt.AlignVCenter, ts)
        tx = x + tw + 20 * k
        p.setFont(make_font(round(15 * k), True))
        room = int(box.right() - 20 * k - tx)
        p.drawText(QRectF(tx, box.top() + 38 * k, max(10, room), 40 * k), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.text, Qt.ElideRight, max(10, room)))
