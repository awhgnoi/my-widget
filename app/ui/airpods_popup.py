"""에어팟 팝업: 뚜껑을 열거나 연결되면 왼쪽·오른쪽·케이스 배터리를 보여 줘요 (모양·움직임은 시간 알림과 같은 방식)."""
from datetime import datetime

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
import os

from PySide6.QtGui import QColor, QPainterPath, QPen, QPixmap

from chime import ChimePopup
from common import make_font
from paths import ROOT

GREEN = QColor("#30d158")


class ApBridge(QObject):
    """다른 스레드(블루투스 신호 읽기)에서 화면 스레드로 안전하게 알려 주는 다리."""
    seen = Signal(object)


class AirPodsPopup(ChimePopup):
    BASE_W, BASE_H = 340, 188

    def __init__(self):
        super().__init__()
        self.reading = None

    def show_reading(self, reading, name, screen, scale, hold_sec=6.0, anim_ms=350, place="top_center", size_pct=100,
                     bg="", fg="", opacity=94, exit_mode="fade", fade_ms=600):
        self.reading = dict(reading)
        self.show_at(datetime.now(), screen, scale, hold_sec, anim_ms, False, place, size_pct, name or "AirPods", bg, fg, opacity, exit_mode, fade_ms)

    # --- 그리기 ---
    def draw_content(self, p, box, k, main, sub):
        r = self.reading or {}
        p.setPen(main)
        p.setFont(make_font(round(14 * k), True))
        p.drawText(QRectF(box.left() + 16 * k, box.top() + 12 * k, box.width() - 32 * k, 24 * k), Qt.AlignCenter, self.title)
        cols = (("왼쪽", "left", "bud_l"), ("오른쪽", "right", "bud_r"), ("케이스", "case", "case"))
        cw = box.width() / 3.0
        for i, (label, key, icon) in enumerate(cols):
            cx = box.left() + cw * (i + 0.5)
            self._icon(p, icon, cx, box.top() + 66 * k, k, main, bool(r.get("charging_" + key)) and key == "case")
            self._ring(p, cx, box.top() + 118 * k, 13 * k, r.get(key, -1), bool(r.get("charging_" + key)), main, sub, k)
            p.setPen(sub)
            p.setFont(make_font(round(11 * k)))
            p.drawText(QRectF(cx - cw / 2, box.top() + 138 * k, cw, 16 * k), Qt.AlignCenter, f"{r[key]}%" if r.get(key, -1) >= 0 else "—")
            p.setFont(make_font(round(10 * k)))
            p.drawText(QRectF(cx - cw / 2, box.top() + 154 * k, cw, 16 * k), Qt.AlignCenter, label)

    def _ring(self, p, cx, cy, rad, pct, charging, main, sub, k):
        track = QColor(main)
        track.setAlpha(60)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(track, 2.4 * k))
        p.drawEllipse(QPointF(cx, cy), rad, rad)
        if pct < 0:
            return
        p.setPen(QPen(GREEN, 2.4 * k, Qt.SolidLine, Qt.RoundCap))
        rect = QRectF(cx - rad, cy - rad, rad * 2, rad * 2)
        if charging or pct >= 100:
            p.drawEllipse(QPointF(cx, cy), rad, rad)
        else:
            p.drawArc(rect, 90 * 16, -round(3.6 * pct * 16))                # 위에서 시계 방향으로 채워요
        if charging:                                                         # 번개
            bolt = QPainterPath()
            for j, (dx, dy) in enumerate(((1.5, -7), (-4.5, 1.5), (-0.5, 1.5), (-1.5, 7), (4.5, -1.5), (0.5, -1.5))):
                pt = QPointF(cx + dx * k, cy + dy * k * 0.9)
                bolt.moveTo(pt) if j == 0 else bolt.lineTo(pt)
            bolt.closeSubpath()
            p.setPen(Qt.NoPen)
            p.setBrush(GREEN)
            p.drawPath(bolt)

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
            bw, bh = 56 * k, 52 * k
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
