"""알림 팝업 (정시·시간·할 일·에어팟 알림이 모두 써요): 상태 막대 바로 위에 막대의 오른쪽 끝에 맞춰 자리 잡고,
화면 오른쪽 끝에서 미끄러져 들어온 뒤 한 번 떨리고, 잠시 머물다가 서서히 사라져요."""
import math

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QRegion
from PySide6.QtWidgets import QWidget

import glass as GL
from common import fmt_time, make_font
from theme import T

DAYS = "월화수목금토일"
PAD = 28                                    # 그림자가 들어갈 바깥 여백(px): 위젯·독과 같은 그림자가 잘리지 않을 만큼
SHAKE_MS = 650                              # 떨리는 시간
SHAKE_PX = 11.0                             # 처음 흔들림 크기(px, 배율 곱해요)


def rest_pos(bw, bh, anchor, sg, k):
    """알림 상자(바깥 여백을 뺀 크기 bw×bh)가 머물 왼쪽 위 (화면 좌표). anchor = 상태 막대의 사각형(없으면 None), sg = 화면 사각형, k = 배율.
    상태 막대의 오른쪽 끝에 맞춰 막대 바로 위에 (막대가 화면 위쪽 절반이면 바로 아래에) 조금 띄워서 놓고, 상태 막대가 없으면 화면 오른쪽 아래 모서리에 놓아요."""
    gap, margin = round(10 * k), round(14 * k)
    if anchor is None:
        x, y = sg.right() + 1 - margin - bw, sg.bottom() + 1 - margin - bh
    else:
        x = anchor.right() + 1 - bw
        if anchor.center().y() < sg.top() + sg.height() / 2.0:
            y = anchor.bottom() + 1 + gap
        else:
            y = anchor.top() - gap - bh
    x = max(sg.left() + margin, min(x, sg.right() + 1 - bw))
    y = max(sg.top() + margin, min(y, sg.bottom() + 1 - bh))
    return int(x), int(y)


class ChimePopup(QWidget):
    BASE_W, BASE_H = 300, 102                      # 기본 크기(px, 배율 1.0 기준). 하위 팝업은 바꿔 써요

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.now, self.h24, self.k = None, False, 1.0
        self.state = "idle"                                     # idle / in(들어오는 중) / shake(떨리는 중) / hold(머무는 중) / out(사라지는 중)
        self.rest = self.start = QPoint(0, 0)
        self.edge = 0                                           # 화면의 오른쪽 끝(이 x 부터는 화면 바깥)
        self.hold_ms = self.anim_ms = 0
        self.slide = QPropertyAnimation(self, b"pos", self)
        self.slide.valueChanged.connect(self._clip)
        self.slide.finished.connect(self._arrived)
        self.shake = QVariantAnimation(self)
        self.shake.setStartValue(0.0)
        self.shake.setEndValue(1.0)
        self.shake.setDuration(SHAKE_MS)
        self.shake.valueChanged.connect(self._shake_tick)
        self.shake.finished.connect(self._shake_end)
        self.hold = QTimer(self, singleShot=True)
        self.hold.timeout.connect(self.leave)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)          # 사라질 때 서서히 투명해져요
        self.fade.finished.connect(self._gone)
        self.title, self.bg, self.fg, self.opacity, self.fade_ms, self.do_shake = "정시 알림", "", "", 94, 600, True

    def show_at(self, now, screen, scale, hold_sec=5.0, anim_ms=350, hour24=False, size_pct=100,
                title="정시 알림", bg="", fg="", opacity=94, fade_ms=600, anchor=None, shake=True):
        """screen: 알림을 띄울 화면(QScreen), scale: 위젯 배율, size_pct: 크기(%), anchor: 상태 막대의 화면 좌표 사각형 (없으면 화면 오른쪽 아래).
        화면 오른쪽 끝에서 들어와 (anim_ms) → 떨리고(shake) → hold_sec 동안 머물다가 → fade_ms 동안 사라져요. 이미 떠 있으면 새로 시작해요."""
        self._stop_all()
        self.setWindowOpacity(1.0)
        self.title, self.bg, self.fg = str(title or "정시 알림"), str(bg or ""), str(fg or "")
        self.opacity = max(10, min(100, int(opacity)))
        self.fade_ms, self.do_shake = max(0, int(fade_ms)), bool(shake)
        self.now, self.h24 = now, bool(hour24)
        self.k = max(0.4, float(scale) * max(30, min(300, int(size_pct))) / 100.0)      # 위젯 배율 × 알림 크기(%)
        self.state = "in"
        bw, bh = round(self.BASE_W * self.k), round(self.BASE_H * self.k)
        w, h = bw + PAD * 2, bh + PAD * 2
        self.resize(w, h)
        sg = screen.geometry()
        x, y = rest_pos(bw, bh, anchor, sg, self.k)
        self.rest = QPoint(x - PAD, y - PAD)
        self.start = QPoint(sg.right() + 1, self.rest.y())                  # 화면 오른쪽 바깥 (여기서 미끄러져 들어와요)
        self.edge = sg.right() + 1
        self.hold_ms = max(500, int(float(hold_sec) * 1000))
        self.anim_ms = max(0, int(anim_ms))
        self.move(self.start)
        self._clip()
        self.show()
        self.raise_()
        self.slide.setDuration(self.anim_ms)
        self.slide.setEasingCurve(QEasingCurve.OutCubic)
        self.slide.setStartValue(self.start)
        self.slide.setEndValue(self.rest)
        self.slide.start()
        self.update()

    def _stop_all(self):
        for a in (self.slide, self.fade, self.shake):
            a.stop()
        self.hold.stop()

    def _clip(self, *_):
        """화면 안에 들어온 부분만 보이게 해요 (오른쪽에 다른 모니터가 있어도 거기로 새어 나가지 않아요)."""
        if self.state != "in":
            return
        vis = max(1, min(self.width(), self.edge - self.x()))
        if vis >= self.width():
            self.clearMask()
        else:
            self.setMask(QRegion(0, 0, vis, self.height()))

    def _arrived(self):
        if self.state != "in":
            return
        self.clearMask()
        self.move(self.rest)
        if self.do_shake:
            self.state = "shake"
            self.shake.start()
        else:
            self._start_hold()

    def offset(self, t):
        """떨림 t(0~1) 일 때의 (가로, 세로) 흔들림: 점점 줄어드는 서로 다른 빠르기의 흔들림."""
        decay = (1 - t) ** 1.6
        a = SHAKE_PX * self.k
        return a * decay * math.sin(t * 2 * math.pi * 7.0), 0.6 * a * decay * math.sin(t * 2 * math.pi * 9.5 + 1.2)

    def _shake_tick(self, t):
        if self.state != "shake":
            return
        dx, dy = self.offset(float(t))
        self.move(QPoint(round(self.rest.x() + dx), round(self.rest.y() + dy)))

    def _shake_end(self):
        if self.state == "shake":
            self.move(self.rest)
            self._start_hold()

    def _start_hold(self):
        self.state = "hold"
        self.hold.start(self.hold_ms)

    def _gone(self):
        if self.state == "out":
            self.state = "idle"
            self.hide()
            self.setWindowOpacity(1.0)

    def leave(self):
        """서서히 사라져요 (머무는 시간이 끝났거나 클릭했을 때)."""
        if self.state in ("out", "idle"):
            return
        self._stop_all()
        self.clearMask()
        self.state = "out"
        if self.fade_ms <= 0:
            self._gone()
            return
        self.fade.setDuration(max(1, self.fade_ms))
        self.fade.setEasingCurve(QEasingCurve.InOutQuad)
        self.fade.setStartValue(self.windowOpacity())
        self.fade.setEndValue(0.0)
        self.fade.start()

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
        """그림자·배경 상자를 그리고 (상자, 글자색, 보조 글자색)을 돌려줘요. 색을 따로 정하지 않으면 위젯·독과 같은 유리 판이에요."""
        k = self.k
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(PAD, PAD, self.width() - PAD * 2, self.height() - PAD * 2)
        rad = GL.R_POP * k
        bg = QColor(self.bg) if self.bg else QColor()
        spread = PAD / (1.0 + GL.SHADOW_DY) - 1.0
        if bg.isValid():                                        # 직접 고른 배경색: 같은 그림자 위에 단색 판
            bg.setAlpha(round(self.opacity * 2.55))
            GL.paint_outer_shadow(p, box, rad, spread, QRectF(self.rect()))
            GL.paint_panel(p, box, rad, bg, grain=False)
        else:                                                   # 기본: 우윳빛 유리 판 (불투명도 설정은 판의 투명한 정도만 바꿔요)
            col = QColor(T.panel_bg)
            col.setAlpha(max(90, min(255, round(self.opacity * 2.55) + (col.alpha() - 240))))
            GL.paint_glass(p, box, rad, QRectF(self.rect()), spread, col)
        fg = QColor(self.fg) if self.fg else QColor()
        main = fg if fg.isValid() else QColor(T.text)
        sub = QColor(main) if fg.isValid() else QColor(T.text2)
        if fg.isValid():
            sub.setAlpha(190)
        return box, main, sub

    def draw_content(self, p, box, k, main, sub):
        x = box.left() + 20 * k
        p.setPen(sub)
        p.setFont(make_font(round(12 * k)))
        p.drawText(QRectF(x, box.top() + 14 * k, box.width() - 40 * k, 18 * k), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setPen(main)
        t = self.now.replace(second=0, microsecond=0)
        big = make_font(round(34 * k), True)
        trect = QRectF(x, box.top() + 32 * k, box.width() - 40 * k, 42 * k)
        if self.h24:
            p.setFont(big)
            p.drawText(trect, Qt.AlignLeft | Qt.AlignVCenter, fmt_time(t, True))
        else:                                                   # 오전/오후는 작게 앞에, 시각은 크게
            ap = "오전" if t.hour < 12 else "오후"
            small = make_font(round(17 * k), True)
            p.setFont(small)
            aw = QFontMetricsF(small).horizontalAdvance(ap) + 8 * k
            p.drawText(QRectF(x, trect.top() + 4 * k, aw, trect.height()), Qt.AlignLeft | Qt.AlignVCenter, ap)
            p.setFont(big)
            p.drawText(QRectF(x + aw, trect.top(), trect.width() - aw, trect.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       f"{t.hour % 12 or 12}:{t.minute:02d}")
        d = self.now
        p.setPen(sub)
        p.setFont(make_font(round(12 * k)))
        p.drawText(QRectF(x, box.top() + 72 * k, box.width() - 40 * k, 18 * k), Qt.AlignLeft | Qt.AlignVCenter,
                   f"{d.month}월 {d.day}일 {DAYS[d.weekday()]}요일")
