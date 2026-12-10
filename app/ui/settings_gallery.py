"""위치 설정 화면 아래쪽에 보이는 '크기별 모양': 위젯마다 만들 수 있는 크기와 지금 모양을 종류별 한 줄로 보여 줘요."""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPixmap, QRegion
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

import layout_store as LS

STYLE = ("QFrame#gal{background:rgba(30,30,34,235);border-radius:21px;}"
         "QLabel{color:white;font-size:18px;background:transparent;}"
         "QLabel#cap{color:rgba(255,255,255,150);font-size:14px;}"
         "QLabel#kind{font-weight:bold;font-size:20px;}"
         "QScrollArea{background:transparent;border:none;}QWidget#inner{background:transparent;}"
         "QScrollBar:vertical{background:transparent;width:10px;}QScrollBar::handle:vertical{background:rgba(255,255,255,70);border-radius:5px;}"
         "QScrollBar::add-line,QScrollBar::sub-line{height:0;}")


class GalleryPanel(QFrame):
    def __init__(self, ctl, parent=None, shown=0.42):
        super().__init__(parent)
        self.ctl, self.shown, self.done = ctl, shown, False
        self.setObjectName("gal")
        self.setStyleSheet(STYLE)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 12, 18)
        head = QLabel("크기별 모양")
        head.setObjectName("kind")
        lay.addWidget(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.inner = QWidget()
        self.inner.setObjectName("inner")
        self.box = QVBoxLayout(self.inner)
        self.box.setContentsMargins(0, 0, 12, 0)
        self.box.setSpacing(14)
        self.box.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.inner)
        lay.addWidget(self.scroll, 1)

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
        """종류마다 이름 한 줄 + 그 아래에 크기별 모양을 가로로 한 줄로 나열해요 (칸이 모자라면 아래줄로)."""
        if self.done:
            return
        self.done = True
        avail = max(300, self.width() - 60)
        k = self.ctl.geo.scale
        fit = self.shown                                   # 종류별 한 줄에 다 들어가도록 모든 모양을 같은 비율로 줄여요
        for kind in LS.IDS:
            sizes = LS.preset_sizes(kind)
            full = sum((w * LS.CELL_W + (w - 1) * LS.GAP) * k for (w, h) in sizes)
            if full:
                fit = min(fit, (avail - 14 * len(sizes)) / full)
        self.shown = max(0.2, fit)
        for kind in LS.IDS:
            sec = QWidget()
            sl = QVBoxLayout(sec)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.setSpacing(6)
            name = QLabel(LS.NAMES[kind])
            name.setObjectName("kind")
            sl.addWidget(name)
            rows = QVBoxLayout()
            rows.setSpacing(6)
            cur, x = None, 0
            for (w, h) in LS.preset_sizes(kind):
                pm = self._shot(kind, w, h)
                holder = QWidget()
                hl = QVBoxLayout(holder)
                hl.setContentsMargins(0, 0, 0, 0)
                hl.setSpacing(2)
                img = QLabel()
                img.setPixmap(pm)
                cap = QLabel(f"{w}*{h}")
                cap.setObjectName("cap")
                hl.addWidget(img)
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
