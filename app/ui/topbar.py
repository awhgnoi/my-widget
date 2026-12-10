"""화면 옆 가장자리(위젯 붙인 쪽)의 세로 흰색 안내 막대. 위젯을 열려면 마우스를 어디에 대야 하는지 알려 줘요. 사라지지 않고, 마우스 클릭은 그대로 아래 창으로 지나가요."""
from PySide6.QtCore import QEasingCurve, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


class TopBar(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self._a = 1.0                                   # 투명도 (0~1)
        self.want = True                                # 보여야 하는 상태인가
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(240)
        self.anim.setEasingCurve(QEasingCurve.InOutQuad)
        self.anim.valueChanged.connect(self._tick)
        self.anim.finished.connect(self._done)

    def place(self, x, y, w, h):
        """x, y, w, h: 화면 좌표(픽셀). 두께는 최소 3."""
        self.setGeometry(int(x), int(y), max(3, int(w)), max(3, int(h)))
        if self.want or self._a > 0.0:
            self.show()
            self.raise_()

    def _tick(self, v):
        self._a = float(v)
        self.update()

    def _done(self):
        if self._a <= 0.001:
            self.hide()

    def fade(self, on):
        """부드럽게 나타나거나(on=True) 사라져요 (위젯이 나타나면 사라지고, 없어지면 다시 나타나요)."""
        on = bool(on)
        if on == self.want:
            return
        self.want = on
        self.anim.stop()
        self.anim.setStartValue(self._a)
        self.anim.setEndValue(1.0 if on else 0.0)
        if on and not self.isVisible():
            self.show()
            self.raise_()
        self.anim.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setOpacity(self._a)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = min(r.width(), r.height()) / 2
        p.setPen(QPen(QColor(0, 0, 0, 70), 1))
        p.setBrush(QColor(255, 255, 255, 238))
        p.drawRoundedRect(r, rad, rad)
        p.end()
