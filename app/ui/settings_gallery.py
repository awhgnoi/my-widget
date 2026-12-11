"""위치 설정 화면 왼쪽의 위젯 모음: 페이지 전환 + 위젯마다 만들 수 있는 크기별 모양 (너비는 화면의 1/3, 넘치면 다음 줄).
격자의 위젯을 이 위로 끌어다 놓으면 지워져요. 모양을 끌어서 격자에 놓으면 그 크기로 들어가고, 한 번 누르면 빈자리에 들어가요."""
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QPixmap, QRegion
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

import layout_store as LS

STYLE = ("QFrame#gal{background:rgba(20,21,26,242);border:1px solid rgba(255,255,255,26);border-radius:26px;}"
         "QLabel{color:rgba(255,255,255,235);font-size:17px;background:transparent;}"
         "QLabel#cap{color:rgba(255,255,255,120);font-size:13px;}"
         "QLabel#kind{font-weight:bold;font-size:18px;letter-spacing:1px;color:rgba(255,255,255,245);}"
         "QLabel#msg{color:rgba(255,200,120,230);font-size:14px;}"
         "QPushButton{color:rgba(255,255,255,200);background:rgba(255,255,255,18);border:none;border-radius:16px;padding:7px 16px;font-size:16px;}"
         "QPushButton:hover{background:rgba(255,255,255,40);color:white;}"
         "QPushButton#cur{background:#0a84ff;color:white;font-weight:bold;}"
         "QPushButton#cancel{background:transparent;color:rgba(255,255,255,150);}"
         "QPushButton#cancel:hover{color:white;background:rgba(255,255,255,24);}"
         "QFrame#gal[danger=\"true\"]{background:rgba(42,18,22,246);border:2px solid rgba(255,90,95,210);}"
         "QFrame#sep{background:rgba(255,255,255,22);max-height:1px;min-height:1px;}"
         "QScrollArea{background:transparent;border:none;}QWidget#inner{background:transparent;}"
         "QScrollBar:vertical{background:transparent;width:8px;}QScrollBar::handle:vertical{background:rgba(255,255,255,60);border-radius:4px;min-height:30px;}"
         "QScrollBar::add-line,QScrollBar::sub-line{height:0;}")


class _Scroll(QScrollArea):
    def wheelEvent(self, e):
        super().wheelEvent(e)
        e.accept()                       # 끝까지 내려가도 위젯 쪽(페이지 넘김)으로 넘기지 않아요


class Thumb(QLabel):
    """크기별 모양 그림 하나. 끌면 격자에 놓을 수 있고, 누르기만 하면 빈자리에 넣어요."""

    def __init__(self, panel, kind, w, h, pm):
        super().__init__()
        self.panel, self.kind, self.size_cells, self.pm = panel, kind, (w, h), pm
        self.setPixmap(pm)
        self.setCursor(Qt.OpenHandCursor)
        self.press = None
        self.dragging = False

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.press = e.globalPosition().toPoint()
            self.dragging = False

    def mouseMoveEvent(self, e):
        if self.press is None:
            return
        g = e.globalPosition().toPoint()
        if not self.dragging and (g - self.press).manhattanLength() > 8:
            self.dragging = True
            self.setCursor(Qt.ClosedHandCursor)
        if self.dragging:
            self.panel.drag_moved.emit(self.kind, self.size_cells[0], self.size_cells[1], g)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self.press is None:
            return
        g = e.globalPosition().toPoint()
        was = self.dragging
        self.press, self.dragging = None, False
        self.setCursor(Qt.OpenHandCursor)
        if was:
            self.panel.drag_dropped.emit(self.kind, self.size_cells[0], self.size_cells[1], g)
        else:
            self.panel.clicked_thumb.emit(self.kind, self.size_cells[0], self.size_cells[1])


class GalleryPanel(QFrame):
    drag_moved = Signal(str, int, int, QPoint)
    drag_dropped = Signal(str, int, int, QPoint)
    clicked_thumb = Signal(str, int, int)
    page_go = Signal(int)
    page_add = Signal()
    cancel = Signal()

    def __init__(self, ctl, parent=None, shown=0.42):
        super().__init__(parent)
        self.ctl, self.shown, self.done = ctl, shown, False
        self.setObjectName("gal")
        self.setStyleSheet(STYLE)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 12, 18)
        lay.setSpacing(12)
        self.head = QHBoxLayout()
        self.head.setSpacing(8)
        lay.addLayout(self.head)
        self.msg = QLabel("")
        self.msg.setObjectName("msg")
        self.msg.setWordWrap(True)
        self.msg.hide()
        lay.addWidget(self.msg)
        sep = QFrame()
        sep.setObjectName("sep")
        lay.addWidget(sep)
        self.scroll = _Scroll()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.inner = QWidget()
        self.inner.setObjectName("inner")
        self.box = QVBoxLayout(self.inner)
        self.box.setContentsMargins(0, 4, 12, 0)
        self.box.setSpacing(18)
        self.box.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.inner)
        lay.addWidget(self.scroll, 1)

    def set_pages(self, n, cur, maxp):
        """위쪽 줄: 페이지 전환 알약 + 오른쪽 끝 취소."""
        while self.head.count():
            it = self.head.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for i in range(n):
            b = QPushButton(str(i + 1))
            if i == cur:
                b.setObjectName("cur")
            b.setFixedWidth(44)
            b.clicked.connect(lambda _=False, i=i: self.page_go.emit(i))
            self.head.addWidget(b)
        if n < maxp:
            b = QPushButton("+")
            b.setFixedWidth(44)
            b.clicked.connect(lambda _=False: self.page_add.emit())
            self.head.addWidget(b)
        self.head.addStretch(1)
        c = QPushButton("취소")
        c.setObjectName("cancel")
        c.clicked.connect(lambda _=False: self.cancel.emit())
        self.head.addWidget(c)
        self.setStyleSheet(STYLE)

    def set_danger(self, on):
        """위젯을 끌어다 이 위에 놓으면 지워진다는 표시 (빨간 테두리)."""
        if bool(self.property("danger")) != on:
            self.setProperty("danger", on)
            self.style().unpolish(self)
            self.style().polish(self)

    def say(self, text):
        self.msg.setText(text)
        self.msg.setVisible(bool(text))

    def _shot(self, kind, w, h):
        k = self.ctl.geo.scale
        cw = round((w * LS.CELL_W + (w - 1) * LS.GAP) * k)
        ch = round((h * LS.CELL_H + (h - 1) * LS.GAP) * k)
        host = QWidget()
        card = self.ctl.make_card(kind, host)
        if kind == "weather":
            self.ctl.update_weather()
        card.setGeometry(0, 0, cw, ch)
        for _ in range(2):
            card.layout().activate()
        pm = QPixmap(card.size())
        pm.fill(Qt.transparent)
        card.render(pm, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        self.ctl.views[kind] = [v for v in self.ctl.views[kind] if v is not card.view]
        card.deleteLater()
        return pm.scaledToWidth(max(40, int(pm.width() * self.shown)), Qt.SmoothTransformation)

    def render(self):
        """종류마다 이름 한 줄 + 그 아래에 크기별 모양을 가로로 나열해요 (칸이 모자라면 아래줄로)."""
        if self.done:
            return
        self.done = True
        avail = max(300, self.width() - 60)
        for kind in LS.IDS:
            sec = QWidget()
            sl = QVBoxLayout(sec)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.setSpacing(8)
            name = QLabel(LS.NAMES[kind])
            name.setObjectName("kind")
            sl.addWidget(name)
            rows = QVBoxLayout()
            rows.setSpacing(8)
            cur, x = None, 0
            for (w, h) in LS.preset_sizes(kind):
                pm = self._shot(kind, w, h)
                holder = QWidget()
                hl = QVBoxLayout(holder)
                hl.setContentsMargins(0, 0, 0, 0)
                hl.setSpacing(3)
                hl.addWidget(Thumb(self, kind, w, h, pm))
                cap = QLabel(f"{w}*{h}")
                cap.setObjectName("cap")
                hl.addWidget(cap)
                if cur is None or (x + pm.width() > avail and x):
                    cur = QHBoxLayout()
                    cur.setSpacing(14)
                    cur.setAlignment(Qt.AlignLeft | Qt.AlignTop)
                    rows.addLayout(cur)
                    x = 0
                cur.addWidget(holder, 0, Qt.AlignTop)
                x += pm.width() + 14
            sl.addLayout(rows)
            self.box.addWidget(sec)
