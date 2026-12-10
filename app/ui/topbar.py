"""화면 맨 위의 흰색 안내 막대. 위젯을 열려면 마우스를 어디에 대야 하는지 알려 줘요. 사라지지 않고, 마우스 클릭은 그대로 아래 창으로 지나가요."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


class TopBar(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)

    def place(self, x, y, w, h):
        """x, y, w, h: 화면 좌표(픽셀). 높이는 최소 3."""
        self.setGeometry(int(x), int(y), max(8, int(w)), max(3, int(h)))
        self.show()
        self.raise_()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = r.height() / 2
        p.setPen(QPen(QColor(0, 0, 0, 70), 1))
        p.setBrush(QColor(255, 255, 255, 238))
        p.drawRoundedRect(r, rad, rad)
        p.end()
