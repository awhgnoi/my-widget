"""마우스를 화면 오른쪽 아래 모서리에 올렸을 때만 나타나는 작은 위젯 창 (배터리).
평소에는 숨어 있고, 마우스가 벗어나면 잠시 뒤 사라져요. 안의 내용은 위젯의 박스(Card)를 그대로 써요.
(화면 위쪽 가운데에서 나오던 시계는 독이 올라오는 자리와 겹쳐 서로 번갈아 뜨는 문제가 있어서 없앴어요.)"""
import time

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, Qt
from PySide6.QtWidgets import QWidget

from setwindow import paint_shadow
from theme import T

# 이름: (위젯 종류, 마우스를 올릴 곳)
SPOTS = {"bt": ("bt", "bottom_right")}


class HoverPopup(QWidget):
    def __init__(self, ctl, key, spec):
        super().__init__()
        self.ctl, self.key = ctl, key
        self.kind, self.spot = SPOTS[key]
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        geo = ctl.geo
        k = geo.scale
        self.w_cells, self.h_cells = int(spec.get("w", 2)), int(spec.get("h", 2))
        self.cw = self.w_cells * geo.cw + (self.w_cells - 1) * geo.g          # 박스 크기 (칸 수 기준)
        self.ch = self.h_cells * geo.rh + (self.h_cells - 1) * geo.g
        self.sh = max(10, round(22 * k))                                          # 그림자 여백
        self.resize(self.cw + 2 * self.sh, self.ch + 2 * self.sh)
        self.card = ctl.make_card(self.kind, self)
        self.card.setGeometry(self.sh, self.sh, self.cw, self.ch)
        self.card.show()
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.finished.connect(self._faded)
        self.setWindowOpacity(0.0)
        self.on = False                                                          # 나타나 있어야 하는 상태인가
        self.anchor = None                                                       # 독 상태 막대에서 눌러 열었을 때 그 막대의 범위 (이 위·아래에 붙여요)
        self.place()

    @property
    def name(self):                                                              # 우클릭 메뉴가 쓰는 이름
        return self.ctl.home() or "simple"

    # --- 위치 ---
    def place(self):
        scr = self.ctl.geo.screen
        ag = scr.availableGeometry()
        m = max(6, round(10 * self.ctl.geo.scale))
        a = self.anchor
        if a is not None:                                                        # 상태 막대 바로 위 (자리가 없으면 아래), 막대의 오른쪽 끝에 맞춰요
            x = min(max(a.right() + 1 - self.cw, ag.left() + m), ag.right() + 1 - m - self.cw)
            y = a.top() - m - self.ch
            if y < ag.top() + m:
                y = a.bottom() + 1 + m
            self.move(x - self.sh, y - self.sh)
            return
        x = ag.right() + 1 - m - self.cw                                         # 오른쪽 아래: 작업표시줄 위에 붙여요
        y = ag.bottom() + 1 - m - self.ch
        self.move(x - self.sh, y - self.sh)

    def box_rect(self):
        """화면 좌표의 박스 범위 (마우스가 이 안이나 가까이에 있으면 계속 보여요)."""
        return QRect(self.x() + self.sh, self.y() + self.sh, self.cw, self.ch)

    def zone(self):
        """마우스를 올릴 곳 (화면 좌표)."""
        sg = self.ctl.geo.screen.geometry()
        k = self.ctl.geo.scale
        c = max(4, round(float(self.ctl.cfg.get("hover", {}).get("corner_px", 14)) * k))
        return QRect(sg.right() + 1 - c, sg.bottom() + 1 - c, c, c)

    # --- 나타남 / 사라짐 ---
    def appear(self):
        if self.on:
            return
        self.on = True
        self.place()
        self.card.reset()
        if not self.isVisible():
            self.show()
        self._fade(1.0, int(self.ctl.cfg.get("fade_in_ms", 200)))

    def appear_at(self, rect, grace=4.0):
        """상태 막대의 배터리 칸을 눌러 열기: rect(상태 막대) 옆에 띄우고, 마우스가 없어도 grace 초는 그대로 둬요."""
        self.anchor = QRect(rect)
        self._last = time.monotonic() + float(grace)
        if self.on:
            self.place()
        else:
            self.appear()

    def disappear(self):
        if not self.on:
            return
        self.anchor = None
        self.on = False
        self._fade(0.0, int(self.ctl.cfg.get("fade_out_ms", 200)))

    def _fade(self, target, ms):
        self.fade.stop()
        if ms <= 0:
            self.setWindowOpacity(target)
            self._faded()
            return
        self.fade.setDuration(ms)
        self.fade.setEasingCurve(QEasingCurve.OutCubic)
        self.fade.setStartValue(self.windowOpacity())
        self.fade.setEndValue(target)
        self.fade.start()

    def _faded(self):
        if not self.on and self.windowOpacity() <= 0.01:
            self.hide()

    # --- 그리기·입력 ---
    def paintEvent(self, _):
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRect(self.sh, self.sh, self.cw, self.ch)
        paint_shadow(p, rect, 24 * self.ctl.geo.scale, self.sh, T.shadow / 255.0 * 0.75, self.sh * 0.22)

    def contextMenuEvent(self, e):
        self.ctl.window_menu(self, e.globalPos(), self.kind)
