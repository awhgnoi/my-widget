"""에어팟 팝업: 뚜껑을 열거나 연결되면 왼쪽·오른쪽·케이스 배터리를 보여 줘요 (모양·움직임은 시간 알림과 같은 방식)."""
import math
import time
from datetime import datetime

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
import os

from PySide6.QtGui import QColor, QPainterPath, QPen, QPixmap

from chime import ChimePopup
from common import make_font
from paths import ROOT

GREEN = QColor("#30d158")


def _clamp(x):
    return max(0.0, min(1.0, x))


def _smooth(x):
    return x * x * (3 - 2 * x)


def _out_cubic(x):
    return 1 - (1 - x) ** 3


def _out_back(x):
    c1, c3 = 1.4, 2.4
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


class ApBridge(QObject):
    """다른 스레드(블루투스 신호 읽기)에서 화면 스레드로 안전하게 알려 주는 다리."""
    seen = Signal(object)


class AirPodsPopup(ChimePopup):
    BASE_W, BASE_H = 340, 188

    def __init__(self):
        super().__init__()
        self.reading = None
        self.animate = True
        self.spin = "once"
        self._t0 = 0.0
        self._clock = QTimer(self)                                   # 움직이는 동안만 다시 그려요 (약 30프레임)
        self._clock.setInterval(33)
        self._clock.timeout.connect(self.update)

    def t(self):
        """팝업이 뜬 뒤 지난 시간(초). 움직임을 끄면 아주 큰 값이라 마지막 모습으로 바로 보여요."""
        return (time.monotonic() - self._t0) if self.animate else 99.0

    def hideEvent(self, e):
        self._clock.stop()
        super().hideEvent(e)

    def _arrived(self):
        was = self.state
        super()._arrived()
        if was == "in":
            self._t0 = time.monotonic()                              # 사진이 올라오고 링이 차오르는 움직임은 알림이 자리에 도착한 뒤부터 시작해요

    def show_reading(self, reading, name, screen, scale, hold_sec=6.0, anim_ms=350, size_pct=100,
                     bg="", fg="", opacity=94, fade_ms=600, animate=True, spin="once", anchor=None, shake=True):
        self.reading = dict(reading)
        self.spin = spin if spin in ("once", "loop", "none") else "once"
        self.animate = bool(animate)
        self._t0 = time.monotonic()
        self.show_at(datetime.now(), screen, scale, hold_sec, anim_ms, False, size_pct, name or "AirPods", bg, fg, opacity, fade_ms, anchor, shake)
        if self.animate:
            self._clock.start()
        else:
            self._clock.stop()

    # --- 그리기 ---
    def draw_content(self, p, box, k, main, sub):
        r = self.reading or {}
        p.setPen(main)
        p.setFont(make_font(round(14 * k), True))
        p.drawText(QRectF(box.left() + 16 * k, box.top() + 12 * k, box.width() - 32 * k, 24 * k), Qt.AlignCenter, self.title)
        cols = (("왼쪽", "left", "bud_l"), ("오른쪽", "right", "bud_r"), ("케이스", "case", "case"))
        cw = box.width() / 3.0
        t = self.t()
        for i, (label, key, icon) in enumerate(cols):
            cx = box.left() + cw * (i + 0.5)
            pct = r.get(key, -1)
            chg = bool(r.get("charging_" + key))
            d = 0.12 * i                                                         # 왼쪽 → 오른쪽 → 케이스 순서로 차례대로
            u = _clamp((t - 0.10 - d) / 0.55)                                    # 사진이 올라오는 정도 0~1
            rise = _out_back(u)
            sway = math.sin(max(0.0, t - d) * 2.1 + i * 1.3) * _smooth(_clamp((t - 0.7) / 0.6))   # 올라온 뒤 살랑살랑
            p.save()
            p.setOpacity(_smooth(u))
            p.translate(cx, box.top() + 66 * k + (1 - rise) * 26 * k + sway * 1.8 * k)
            if icon != "case":
                p.rotate(sway * 3.0)
            sx = self._spin_x(t, d)
            p.scale(sx, 1.0)
            p.setOpacity(p.opacity() * (0.55 + 0.45 * abs(sx)))                  # 옆으로 돌아선 순간은 살짝 어둡게
            self._icon(p, icon, 0, 0, k, main, chg and key == "case")
            p.restore()
            f = _out_cubic(_clamp((t - 0.30 - d) / 0.85))                        # 링이 차오르는 정도
            self._ring(p, cx, box.top() + 118 * k, 13 * k, pct, chg, main, sub, k, f, t)
            p.save()
            p.setOpacity(_smooth(_clamp((t - 0.35 - d) / 0.4)))
            p.setPen(sub)
            p.setFont(make_font(round(11 * k)))
            p.drawText(QRectF(cx - cw / 2, box.top() + 138 * k, cw, 16 * k), Qt.AlignCenter, f"{round(pct * f)}%" if pct >= 0 else "—")
            p.setFont(make_font(round(10 * k)))
            p.drawText(QRectF(cx - cw / 2, box.top() + 154 * k, cw, 16 * k), Qt.AlignCenter, label)
            p.restore()

    def _spin_x(self, t, d):
        """세로 축으로 도는 효과의 가로 배율 (1 = 정면, 0 = 옆면, 음수 = 뒷면)."""
        if self.spin == "loop":
            ang = max(0.0, t - 0.1 - d) * 1.9                                  # 계속 천천히 돌아요 (약 3.3초에 한 바퀴)
        elif self.spin == "once":
            ang = (1 - _out_cubic(_clamp((t - 0.1 - d) / 1.2))) * 2 * math.pi     # 나타나면서 한 바퀴 돌고 멈춰요
        else:
            return 1.0
        c = math.cos(ang)
        return c if abs(c) > 0.04 else (0.04 if c >= 0 else -0.04)

    def _ring(self, p, cx, cy, rad, pct, charging, main, sub, k, f=1.0, t=99.0):
        track = QColor(main)
        track.setAlpha(60)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(track, 2.4 * k))
        p.drawEllipse(QPointF(cx, cy), rad, rad)
        if pct < 0:
            return
        p.setPen(QPen(GREEN, 2.4 * k, Qt.SolidLine, Qt.RoundCap))
        rect = QRectF(cx - rad, cy - rad, rad * 2, rad * 2)
        sweep = 360.0 if (charging or pct >= 100) else 3.6 * pct
        sweep *= f
        if sweep >= 359.5:
            p.drawEllipse(QPointF(cx, cy), rad, rad)
        elif sweep > 0.5:
            p.drawArc(rect, 90 * 16, -round(sweep * 16))                    # 위에서 시계 방향으로 채워요
        if charging:                                                         # 번개 (천천히 깜빡여요)
            p.save()
            p.setOpacity(p.opacity() * (0.7 + 0.3 * math.sin(t * 3.2)) * f)
            bolt = QPainterPath()
            for j, (dx, dy) in enumerate(((1.5, -7), (-4.5, 1.5), (-0.5, 1.5), (-1.5, 7), (4.5, -1.5), (0.5, -1.5))):
                pt = QPointF(cx + dx * k, cy + dy * k * 0.9)
                bolt.moveTo(pt) if j == 0 else bolt.lineTo(pt)
            bolt.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(GREEN)
            p.drawPath(bolt)
            p.restore()

    IMG_DIR = os.path.join(str(ROOT), "images", "airpods")
    _pix = {}

    @classmethod
    def _image(cls, kind):
        """images/airpods/ 폴더의 실제 사진(left.png, right.png, case.png)을 읽어요. 없으면 None."""
        name = {"bud_l": "left", "bud_r": "right", "case": "case"}[kind]
        path = os.path.join(cls.IMG_DIR, name + ".png")
        try:
            stamp = os.path.getmtime(path)
        except OSError:
            cls._pix.pop(kind, None)
            return None
        got = cls._pix.get(kind)
        if got is None or got[0] != stamp:
            pm = QPixmap(path)
            got = (stamp, None if pm.isNull() else pm)
            cls._pix[kind] = got
        return got[1]

    def _icon(self, p, kind, cx, cy, k, main, led):
        pm = self._image(kind)
        if pm is not None:                                               # 실제 사진: 가로 56, 세로 52 칸 안에 비율 유지
            bw, bh = 64 * k, 56 * k
            sc = min(bw / pm.width(), bh / pm.height())
            w, h = pm.width() * sc, pm.height() * sc
            p.setRenderHint(p.RenderHint.SmoothPixmapTransform, True)
            p.drawPixmap(QRectF(cx - w / 2, cy - h / 2, w, h), pm, QRectF(pm.rect()))
            return
        body = QColor(main)
        body.setAlpha(235)
        edge = QColor(main)
        edge.setAlpha(110)
        p.setPen(QPen(edge, 1.0 * k))
        p.setBrush(body)
        if kind == "case":
            w, h = 46 * k, 36 * k
            p.drawRoundedRect(QRectF(cx - w / 2, cy - h / 2 + 2 * k, w, h), 10 * k, 10 * k)
            p.setPen(QPen(QColor(0, 0, 0, 40), 1.0 * k))
            p.drawLine(QPointF(cx - w / 2 + 3 * k, cy - 2 * k), QPointF(cx + w / 2 - 3 * k, cy - 2 * k))             # 뚜껑 선
            p.setPen(Qt.NoPen)
            p.setBrush(GREEN if led else QColor(150, 150, 150, 160))
            p.drawEllipse(QPointF(cx, cy + 7 * k), 1.8 * k, 1.8 * k)                                              # 표시등
            return
        d = -1 if kind == "bud_l" else 1                                    # 왼쪽은 머리가 왼쪽, 오른쪽은 머리가 오른쪽 (줄기는 안쪽으로)
        p.drawEllipse(QPointF(cx + d * 4 * k, cy - 8 * k), 11 * k, 10 * k)                                   # 머리
        p.drawRoundedRect(QRectF(cx - d * 5 * k - 4 * k, cy - 4 * k, 8 * k, 28 * k), 4 * k, 4 * k)           # 줄기
