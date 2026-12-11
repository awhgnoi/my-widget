"""시간 알림 팝업: 정해 둔 자리로 미끄러져 들어와 머문 뒤, 서서히 사라지거나(기본) 다시 밀려 나가요."""
from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from common import fmt_time, make_font
from theme import T

DAYS = "월화수목금토일"
PLACES = (("top_center", "위쪽 가운데"), ("top_right", "위쪽 오른쪽"), ("top_left", "위쪽 왼쪽"),
          ("bottom_center", "아래쪽 가운데"), ("bottom_right", "아래쪽 오른쪽"), ("bottom_left", "아래쪽 왼쪽"))
PAD = 14                                    # 그림자가 들어갈 바깥 여백(px)


class ChimePopup(QWidget):
    BASE_W, BASE_H = 300, 102                      # 기본 크기(px, 배율 1.0 기준). 하위 팝업은 바꿔 써요

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.now, self.h24, self.k = None, False, 1.0
        self.left = 1.0                                         # 남은 시간 비율 (아래 가는 막대)
        self.state = "idle"                                     # idle / up / hold / down
        self.slide = QPropertyAnimation(self, b"pos", self)
        self.slide.finished.connect(self._slid)
        self.bar = QVariantAnimation(self)
        self.bar.setStartValue(1.0)
        self.bar.setEndValue(0.0)
        self.bar.valueChanged.connect(self._bar)
        self.hold = QTimer(self, singleShot=True)
        self.hold.timeout.connect(self.leave)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)          # 사라질 때 서서히 투명해져요
        self.fade.finished.connect(self._slid)
        self.title, self.bg, self.fg, self.opacity, self.exit_mode, self.fade_ms = "정시 알림", "", "", 94, "fade", 600

    def show_at(self, now, screen, scale, hold_sec=5.0, anim_ms=350, hour24=False, place="top_center", size_pct=100,
                title="정시 알림", bg="", fg="", opacity=94, exit_mode="fade", fade_ms=600):
        """screen: 알림을 띄울 화면(QScreen), scale: 위젯 배율, place: 위치(PLACES), size_pct: 크기(%). 위쪽이면 위에서 내려오고 아래쪽이면 아래에서 올라와요. 이미 떠 있으면 새로 시작해요."""
        self.slide.stop()
        self.fade.stop()
        self.hold.stop()
        self.bar.stop()
        self.setWindowOpacity(1.0)
        self.title, self.bg, self.fg = str(title or "정시 알림"), str(bg or ""), str(fg or "")
        self.opacity = max(10, min(100, int(opacity)))
        self.exit_mode, self.fade_ms = ("slide" if exit_mode == "slide" else "fade"), max(0, int(fade_ms))
        self.now, self.h24 = now, bool(hour24)
        self.k = max(0.4, float(scale) * max(30, min(300, int(size_pct))) / 100.0)      # 위젯 배율 × 알림 크기(%)
        self.state = "up"
        w, h = round(self.BASE_W * self.k) + PAD * 2, round(self.BASE_H * self.k) + PAD * 2
        self.resize(w, h)
        sg, ag = screen.geometry(), screen.availableGeometry()
        margin = round(14 * self.k)
        top = str(place).startswith("top")
        side = str(place).split("_")[-1]
        if side == "left":                                      # 안쪽 상자가 작업 영역 가장자리에서 margin 만큼 떨어지게
            x = ag.left() - PAD + margin
        elif side == "right":
            x = ag.right() + 1 - w + PAD - margin
        else:
            x = ag.left() + (ag.width() - w) // 2
        y = ag.top() - PAD + margin if top else ag.bottom() + 1 - h + PAD - margin
        self.rest = QPoint(x, y)
        self.below = QPoint(x, sg.top() - h if top else sg.bottom() + 1)   # 화면 바깥 (위쪽이면 위, 아래쪽이면 아래에서 와요)
        self.hold_ms = max(500, int(float(hold_sec) * 1000))
        self.anim_ms = max(0, int(anim_ms))
        self.left = 1.0
        self.move(self.below)
        self.show()
        self.raise_()
        self.slide.setDuration(self.anim_ms)
        self.slide.setEasingCurve(QEasingCurve.OutCubic)
        self.slide.setStartValue(self.below)
        self.slide.setEndValue(self.rest)
        self.slide.start()
        self.update()

    def _slid(self):
        if self.state == "up":
            self.state = "hold"
            self.hold.start(self.hold_ms)
            self.bar.setDuration(self.hold_ms)
            self.bar.start()
        elif self.state == "down":
            self.state = "idle"
            self.hide()
            self.setWindowOpacity(1.0)

    def _bar(self, v):
        self.left = float(v)
        self.update()

    def leave(self):
        """아래로 내려가요 (머무는 시간이 끝났거나 클릭했을 때)."""
        if self.state in ("down", "idle"):
            return
        self.hold.stop()
        self.bar.stop()
        self.slide.stop()
        self.state = "down"
        if self.exit_mode == "fade":                            # 제자리에서 서서히 투명해지며 사라져요
            self.fade.setDuration(max(1, self.fade_ms))
            self.fade.setEasingCurve(QEasingCurve.InOutQuad)
            self.fade.setStartValue(1.0)
            self.fade.setEndValue(0.0)
            self.fade.start()
            return
        self.slide.setDuration(self.anim_ms)
        self.slide.setEasingCurve(QEasingCurve.InCubic)
        self.slide.setStartValue(self.pos())
        self.slide.setEndValue(self.below)
        self.slide.start()

    def mousePressEvent(self, e):
        self.leave()

    def paintEvent(self, _):
        if self.now is None:
            return
        k = self.k
        p = QPainter(self)
        box, main, sub = self.draw_frame(p)
        self.draw_content(p, box, k, main, sub)
        p.end()

    def draw_frame(self, p):
        """그림자·배경 상자를 그리고 (상자, 글자색, 보조 글자색)을 돌려줘요."""
        k = self.k
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(PAD, PAD, self.width() - PAD * 2, self.height() - PAD * 2)
        rad = 18 * k
        for i in range(6, 0, -1):                               # 부드러운 그림자
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 7 + (6 - i) * 2))
            p.drawRoundedRect(box.adjusted(-i * 1.6, -i * 1.2, i * 1.6, i * 2.0), rad + i, rad + i)
        bg = QColor(self.bg) if self.bg else QColor()
        if not bg.isValid():
            bg = QColor(T.card_bg)
        bg.setAlpha(round(self.opacity * 2.55))                 # 상자 배경의 불투명도 (글자는 그대로 또렷해요)
        fg = QColor(self.fg) if self.fg else QColor()
        main = fg if fg.isValid() else QColor(T.text)
        sub = QColor(main) if fg.isValid() else QColor(T.text2)
        if fg.isValid():
            sub.setAlpha(190)
        p.setBrush(bg)
        p.setPen(QPen(T.border, 1))
        p.drawRoundedRect(box, rad, rad)
        return box, main, sub

    def draw_content(self, p, box, k, main, sub):
        x = box.left() + 20 * k
        p.setPen(sub)
        p.setFont(make_font(round(12 * k)))
        p.drawText(QRectF(x, box.top() + 12 * k, box.width() - 40 * k, 18 * k), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setPen(main)
        p.setFont(make_font(round(34 * k), True))
        p.drawText(QRectF(x, box.top() + 28 * k, box.width() - 40 * k, 42 * k), Qt.AlignLeft | Qt.AlignVCenter,
                   fmt_time(self.now.replace(second=0, microsecond=0), self.h24))
        d = self.now
        p.setPen(sub)
        p.setFont(make_font(round(12 * k)))
        p.drawText(QRectF(x, box.top() + 66 * k, box.width() - 40 * k, 18 * k), Qt.AlignLeft | Qt.AlignVCenter,
                   f"{d.month}월 {d.day}일 {DAYS[d.weekday()]}요일")
        bw = (box.width() - 40 * k) * self.left                 # 남은 시간 막대
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.accent))
        p.drawRoundedRect(QRectF(x, box.bottom() - 12 * k, max(0.0, bw), 3 * k), 1.5 * k, 1.5 * k)
