"""할 일 알림: 정해 둔 시간이 되면 시계 알림 자리(기본: 화면 위쪽 가운데)에 내려와서, 좌우·상하로 빠르게 진동한 뒤
잠시 머물다가 사라져요. 정시 알림 팝업(ChimePopup)을 그대로 써서 위치·색·머무는 시간 설정을 같이 따라요."""
import math

from PySide6.QtCore import QPoint, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPen

from chime import ChimePopup
from common import make_font
from theme import T

SHAKE_MS = 650                 # 진동하는 시간
SHAKE_PX = 11.0                # 처음 흔들림 크기(px, 배율 곱해요)


class TodoAlertPopup(ChimePopup):
    def __init__(self):
        super().__init__()
        self.text = ""
        self.shake = QVariantAnimation(self)
        self.shake.setStartValue(0.0)
        self.shake.setEndValue(1.0)
        self.shake.setDuration(SHAKE_MS)
        self.shake.valueChanged.connect(self._shake_tick)
        self.shake.finished.connect(self._shake_end)

    def show_todo(self, now, text, count, *a, **k):
        self.text = text + (f"  외 {count - 1}건" if count > 1 else "")
        self.shake.stop()
        self.show_at(now, *a, title="할 일", **k)

    def _slid(self):
        was = self.state
        super()._slid()
        if was == "up" and self.state == "hold":              # 다 내려온 뒤에 진동 시작
            self.shake.start()

    def offset(self, t):
        """진동 t(0~1) 일 때의 (가로, 세로) 흔들림: 점점 줄어드는 서로 다른 빠르기의 흔들림."""
        decay = (1 - t) ** 1.6
        a = SHAKE_PX * self.k
        return a * decay * math.sin(t * 2 * math.pi * 7.0), 0.6 * a * decay * math.sin(t * 2 * math.pi * 9.5 + 1.2)

    def _shake_tick(self, t):
        dx, dy = self.offset(float(t))
        self.move(QPoint(round(self.rest.x() + dx), round(self.rest.y() + dy)))

    def _shake_end(self):
        if self.state == "hold":
            self.move(self.rest)

    def leave(self):
        self.shake.stop()
        super().leave()

    def draw_frame(self, p):
        box, main, sub = super().draw_frame(p)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(T.accent), 1.4 * self.k))               # 알림이라는 걸 알리는 강조색 테두리
        p.drawRoundedRect(box, 18 * self.k, 18 * self.k)
        return box, main, sub

    def draw_content(self, p, box, k, main, sub):
        x = box.left() + 20 * k
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.accent))
        p.drawEllipse(QRectF(x, box.top() + 17 * k, 8 * k, 8 * k))
        p.setPen(sub)
        p.setFont(make_font(round(12 * k)))
        p.drawText(QRectF(x + 14 * k, box.top() + 12 * k, 200 * k, 18 * k), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        d = self.now
        ts = f"{d.hour:02d}:{d.minute:02d}" if self.h24 else f"{d.hour % 12 or 12}:{d.minute:02d}"
        p.setPen(main)
        p.setFont(make_font(round(34 * k), True))
        tw = p.fontMetrics().horizontalAdvance(ts)
        p.drawText(QRectF(x, box.top() + 28 * k, tw + 4, 44 * k), Qt.AlignLeft | Qt.AlignVCenter, ts)
        tx = x + tw + 20 * k
        p.setFont(make_font(round(15 * k), True))
        room = int(box.right() - 20 * k - tx)
        p.drawText(QRectF(tx, box.top() + 30 * k, max(10, room), 40 * k), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.text, Qt.ElideRight, max(10, room)))
        bw = (box.width() - 40 * k) * self.left
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.accent))
        p.drawRoundedRect(QRectF(x, box.bottom() - 12 * k, max(0.0, bw), 3 * k), 1.5 * k, 1.5 * k)
