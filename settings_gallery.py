"""설정 창의 '크기별 모양' 탭: 위젯마다 만들 수 있는 크기별로 지금 모양을 미리 보여 줘요."""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPixmap, QRegion
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

import layout_store as LS
import ui_style as UI


class GalleryTab(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.done = False
        lay = QVBoxLayout(self)
        lay.addWidget(UI.title("크기별 모양"))
        lay.addWidget(UI.hint("위젯마다 고를 수 있는 크기와 지금 모양이에요. 크기는 메인 화면에서 바꿔요."))
        self.host = QWidget()
        self.box = QVBoxLayout(self.host)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(14)
        self.box.setAlignment(Qt.AlignTop)
        lay.addWidget(self.host, 1)

    def showEvent(self, e):
        super().showEvent(e)
        self.render()

    def _shot(self, kind, w, h):
        k, shown = self.ctl.geo.scale, 0.55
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
        return pm.scaledToWidth(max(60, int(pm.width() * shown)), Qt.SmoothTransformation)

    def render(self):
        """모든 위젯의 크기별 모양을 위젯 이름별 구역으로 나눠 한 번에 보여줘요."""
        if self.done:
            return
        self.done = True
        while self.box.count():
            it = self.box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for kind in LS.IDS:
            sec = QWidget()
            sl = QVBoxLayout(sec)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.setSpacing(6)
            sl.addWidget(UI.title(LS.NAMES[kind]))
            rows = QVBoxLayout()
            rows.setSpacing(0)
            cur, x = None, 0
            for (w, h) in LS.preset_sizes(kind):
                pm = self._shot(kind, w, h)
                holder = QWidget()
                hl = QVBoxLayout(holder)
                hl.setContentsMargins(0, 0, 0, 6)
                img = QLabel()
                img.setPixmap(pm)
                cap = QLabel(f"{w}*{h}")
                cap.setProperty("hint", True)
                hl.addWidget(img)
                hl.addWidget(cap)
                if cur is None or (x + pm.width() > 560 and x):
                    cur = QHBoxLayout()
                    cur.setSpacing(12)
                    cur.setAlignment(Qt.AlignLeft | Qt.AlignTop)
                    rows.addLayout(cur)
                    x = 0
                cur.addWidget(holder, 0, Qt.AlignTop)
                x += pm.width() + 12
            sl.addLayout(rows)
            self.box.addWidget(sec)
