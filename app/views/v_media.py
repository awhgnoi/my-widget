"""음악(유튜브 뮤직) 박스와 볼륨 박스."""
import os
import time

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QToolTip

import anim as ANIM
import media
from anim import Anim
from common import resolve_icon
from theme import T
from vbase import (BaseView, draw_chevron, draw_marquee, draw_ring, draw_slider, draw_speaker, draw_text,
                   draw_transport_icon, draw_wave, text_w, with_alpha)


def clock_text(sec):
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


# ───────────────────────── 음악 ─────────────────────────
class MusicView(BaseView):
    tight = True
    """지금 재생 중인 곡. 재생바는 물결, 볼륨바는 곧은 선. 긴 제목은 옆으로 흘러요. 크기에 따라 배치가 바뀌어요."""

    def __init__(self):
        super().__init__()
        self.info = {"title": None, "artist": "", "album": "", "playing": False, "pos": None, "dur": None}
        self.info_ts = time.monotonic()
        self.art = None
        self.phase, self.amp = 0.0, 0.0
        self.vol, self.vol_found = -1, True
        self.on_volume = None
        self.on_cmd = None                              # (이름, 값) 명령을 내보내요: next·prev·shuffle·repeat·local_repeat
        self.on_launch = None                           # 재생 중인 곡이 없을 때 재생을 누르면 유튜브 뮤직을 열고 재생까지 이어 줘요
        self.drag = None
        self.animating = False
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(ANIM.interval_ms())
        self._last_tick = time.monotonic()
        self.timer.timeout.connect(self._tick)

    # --- 데이터 ---
    def set_info(self, info):
        merged = dict(self.info)
        merged.update({k: v for k, v in info.items() if k != "thumb"})
        if info.get("title") is None:
            merged.update(playing=False, artist="", album="", pos=None, dur=None)
        if "pos" in info:
            self.info_ts = time.monotonic()
        self.info = merged
        if "thumb" in info:
            pm = QPixmap()
            self.art = pm if (info["thumb"] and pm.loadFromData(info["thumb"])) else None
        self.update()

    def set_volume(self, pct, found=True):
        if self.drag is None:
            self.vol, self.vol_found = pct, found
            self.update()

    def position(self):
        pos, dur = self.info.get("pos"), self.info.get("dur")
        if pos is None or not dur:
            return None
        if self.info.get("playing"):
            pos += time.monotonic() - self.info_ts
        return max(0.0, min(pos, dur))

    # --- 애니메이션 (보이는 동안만) ---
    def showEvent(self, e):
        self.timer.setInterval(ANIM.interval_ms())
        self._last_tick = time.monotonic()
        self.timer.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def _tick(self):
        now = time.monotonic()
        steps = max(0.0, min(5.0, (now - self._last_tick) / 0.04))     # 예전 40ms 한 칸 기준으로 시간에 맞춰 움직여요
        self._last_tick = now
        playing = self.info.get("playing", False) and self.opt("wave", True)
        target = 2.3 if playing else 0.0
        self.amp += (target - self.amp) * (1 - 0.86 ** steps)
        if abs(self.amp - target) < 0.02:
            self.amp = target
        if playing:
            self.phase += 0.19 * steps
        if self.animating or playing or self.amp > 0:
            self.update()

    # --- 마우스 ---
    def _vol_at(self, x):
        x0, x1 = self.drag
        return int(round(max(0.0, min(1.0, (x - x0) / (x1 - x0))) * 100))

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:                 # 왼쪽 클릭에서만 동작해요 (오른쪽 클릭은 메뉴로 넘겨요)
            e.ignore()
            return
        name = self.hit_at(self.lpos(e))
        if name in ("prev", "next"):
            if self.on_cmd:
                self.on_cmd(name, None)
            else:
                media.send_media_key(media.VK_MEDIA_PREV if name == "prev" else media.VK_MEDIA_NEXT)
        elif name == "shuffle":
            if self.on_cmd and self.info.get("can_shuffle"):
                on = not bool(self.info.get("shuffle"))
                self.info["shuffle"] = on                                 # 앱이 알려 주기 전에 먼저 보여 줘요
                self.on_cmd("shuffle", on)
                self.update()
        elif name == "repeat":
            nxt = self.next_repeat()
            if self.on_cmd:
                if nxt == "local":
                    self.info["local_repeat"] = True
                    self.on_cmd("local_repeat", True)
                elif nxt == "off" and self.info.get("local_repeat"):
                    self.info["local_repeat"] = False
                    self.on_cmd("local_repeat", False)
                else:
                    self.info["repeat"] = nxt
                    self.on_cmd("repeat", nxt)
                self.update()
        elif name == "play" and self.on_launch and not self.info.get("title") and not self.info.get("error"):
            self.on_launch()                                      # 재생 정보가 아직 없음 = 열려 있는 음악 앱이 없음 → 앱을 열고 자동 재생
        elif name == "play":
            media.send_media_key(media.VK_MEDIA_PLAY_PAUSE)
            self.info["playing"] = not self.info.get("playing", False)
            self.info_ts = time.monotonic()
            self.update()
        elif isinstance(name, tuple) and name[0] == "vol":
            if self.vol_found and self.on_volume:
                self.drag = (name[1], name[2])
                self._set_vol(self._vol_at(self.lpos(e).x()))
        else:
            e.ignore()

    def repeat_state(self):
        """지금 반복 상태: "off" · "one" · "all"."""
        if self.info.get("local_repeat"):
            return "one"
        return self.info.get("repeat") or "off"

    def next_repeat(self):
        """누를 때마다 바뀌는 순서. 앱이 반복 설정을 지원하면 끔 → 전체 → 한 곡 → 끔, 지원하지 않으면 끔 ↔ 한 곡(위젯이 직접 처리)."""
        cur = self.repeat_state()
        if self.info.get("can_repeat"):
            return {"off": "all", "all": "one", "one": "off"}[cur]
        return "off" if cur == "one" else "local"

    def _set_vol(self, pct):
        self.vol = pct
        if self.on_volume:
            self.on_volume(pct)
        self.update()

    def mouseMoveEvent(self, e):
        if self.drag:
            self._set_vol(self._vol_at(self.lpos(e).x()))
            return
        name = self.hit_at(self.lpos(e))
        self.update_cursor(name)
        if isinstance(name, tuple) and not self.vol_found:
            QToolTip.showText(e.globalPosition().toPoint(), "음량을 조절할 앱을 찾지 못했어요 (상태 점검 참고)", self)

    def mouseReleaseEvent(self, _):
        self.drag = None

    def wheelEvent(self, e):
        if not self.opt("wheel", True):
            e.ignore()
            return
        name = self.hit_at(self.lpos(e))
        if isinstance(name, tuple) and name[0] == "vol" and self.vol_found and self.vol >= 0:
            self._set_vol(max(0, min(100, self.vol + (5 if e.angleDelta().y() > 0 else -5))))
            e.accept()
        else:
            e.ignore()

    # --- 그리기 조각 ---
    def _lines(self):
        title = self.info.get("title")
        if title:
            return title, self.info.get("artist", ""), True
        return "재생 중인 음악 없음", self.info.get("error") or "유튜브 뮤직을 재생하면 표시돼요", False

    def _art_pixmap(self, size, radius):
        """앨범 그림을 칸 크기에 맞게 한 번만 줄이고 둥근 모서리까지 잘라서 기억해 둬요.
        (움직이는 동안 프레임마다 큰 그림을 줄이면 컴퓨터가 많이 일해요. 곡이 바뀌거나 크기가 바뀔 때만 다시 만들어요.)"""
        dpr = self.k * self.devicePixelRatioF()
        px = max(1, round(size * dpr))
        key = (self.art.cacheKey(), px, round(radius * 10))
        cached = self.__dict__.get("_art_cache")
        if cached and cached[0] == key:
            return cached[1]
        src = self.art.scaled(px, px, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        out = QPixmap(px, px)
        out.fill(Qt.transparent)
        q = QPainter(out)
        q.setRenderHint(QPainter.Antialiasing)
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, px, px), radius * dpr, radius * dpr)
        q.setClipPath(clip)
        q.drawPixmap(round((px - src.width()) / 2), round((px - src.height()) / 2), src)
        q.end()
        out.setDevicePixelRatio(dpr)
        self._art_cache = (key, out)
        return out

    def _art(self, p, rect, radius=12):
        if self.art:
            p.drawPixmap(QPointF(rect.x(), rect.y()), self._art_pixmap(rect.width(), radius))
        else:
            clip = QPainterPath()
            clip.addRoundedRect(rect, radius, radius)
            p.fillPath(clip, with_alpha(T.accent, 70))
            draw_text(p, rect, "♪", max(14, int(rect.width() * 0.45)), T.accent_text, True, Qt.AlignCenter, elide=False)

    def _title(self, p, x, y, w, px1, px2, align=Qt.AlignLeft, album=False):
        l1, l2, has = self._lines()
        speed = {"slow": 18.0, "normal": 28.0, "fast": 42.0}.get(self.opt("marquee_speed", "normal"), 28.0)
        on = self.opt("marquee", True)
        t = time.monotonic()
        a = draw_marquee(p, QRectF(x, y, w, px1 + 7), l1, px1, T.text if has else T.text2, t, True, on, speed, align=align)
        self.animating = self.animating or a
        a = draw_marquee(p, QRectF(x, y + px1 + 6, w, px2 + 6), l2, px2, T.text2, t, False, on, speed, align=align)
        self.animating = self.animating or a
        if album and has and self.info.get("album"):
            draw_text(p, QRectF(x, y + px1 + px2 + 11, w, px2 + 5), self.info["album"], px2 - 1, T.text3, False, align | Qt.AlignVCenter)

    def _wave(self, p, x0, x1, cy, times=True, width=2.0):
        pos, dur = self.position(), self.info.get("dur")
        frac = (pos / dur) if (pos is not None and dur) else 0.0
        amp = self.amp if (pos is not None and self.opt("wave", True)) else 0.0
        draw_wave(p, x0, x1, cy, frac, self.phase, amp, QColor(T.accent), width)
        if times and pos is not None and dur:
            draw_text(p, QRectF(x0, cy + 5, 50, 13), clock_text(pos), 10, T.text3, elide=False)
            draw_text(p, QRectF(x1 - 50, cy + 5, 50, 13), "-" + clock_text(dur - pos), 10, T.text3, False,
                      Qt.AlignRight | Qt.AlignVCenter, elide=False)

    def _controls(self, p, cx, cy, r, spread):
        playing = self.info.get("playing", False)
        for name, dx in (("prev", -spread), ("next", spread)):
            draw_transport_icon(p, name, cx + dx, cy, r * 0.85, T.text_hi)
            self.add_hit(QRectF(cx + dx - r, cy - r, 2 * r, 2 * r), name)
        draw_transport_icon(p, "pause" if playing else "play", cx, cy, r * 1.25, T.text)
        self.add_hit(QRectF(cx - r, cy - r, 2 * r, 2 * r), "play")
        ex = spread + r * 2.6                                     # 셔플(왼쪽)·반복(오른쪽): 자리가 넉넉할 때만
        if cx - ex - r >= 2 and cx + ex + r <= self.lw - 2:
            on = bool(self.info.get("shuffle"))
            col = QColor(T.accent) if on else QColor(T.text3)
            if not on and not self.info.get("can_shuffle"):
                col.setAlpha(110)                                 # 이 앱은 셔플을 바꿀 수 없다고 알려 옴 (또는 아직 모름)
            draw_transport_icon(p, "shuffle", cx - ex, cy, r * 0.95, col)
            self.add_hit(QRectF(cx - ex - r, cy - r, 2 * r, 2 * r), "shuffle")
            st = self.repeat_state()
            draw_transport_icon(p, "repeat1" if st == "one" else "repeat", cx + ex, cy, r * 0.95, QColor(T.accent) if st != "off" else QColor(T.text3))
            self.add_hit(QRectF(cx + ex - r, cy - r, 2 * r, 2 * r), "repeat")

    def _volume(self, p, x0, x1, cy):
        if not self.opt("show_volume", True):
            return
        sx0, sx1 = x0 + 22, x1 - 24
        draw_speaker(p, x0 + 8, cy, 13, None, False, T.text3)
        draw_speaker(p, x1 - 11, cy, 14, 100, False, T.text3)
        frac = max(0.0, self.vol) / 100.0 if self.vol_found else 0.5
        draw_slider(p, sx0, sx1, cy, frac, dim=not self.vol_found, knob=6.0, th=3.5)
        self.add_hit(QRectF(sx0 - 6, cy - 11, sx1 - sx0 + 12, 22), ("vol", sx0, sx1))

    # --- 크기별 모양 ---
    def paintEvent(self, _):
        p = self.begin()
        self.animating = False
        try:
            w, h = self.lw, self.lh
            if h < 100:
                if w < 180:
                    self._t1(p, w, h)
                elif w < 400:
                    self._t2(p, w, h)
                else:
                    self._t3(p, w, h)
            elif w < 400:
                (self._t8 if h >= 300 else self._t5 if h >= 200 else self._t4)(p, w, h)
            else:
                (self._t7 if h >= 200 else self._t6)(p, w, h)
        finally:
            p.end()

    def _t1(self, p, w, h):                                   # 1*1: 그림 + 재생/일시정지
        self._art(p, QRectF(0, 0, h, h), 12)
        cx = h + (w - h) / 2
        draw_transport_icon(p, "pause" if self.info.get("playing") else "play", cx, h / 2, 20, T.text)
        self.add_hit(QRectF(h, 0, w - h, h), "play")

    def _t2(self, p, w, h):                                   # 2*1
        self._art(p, QRectF(0, 0, h, h), 12)
        x0, right = h + 10, w - 34
        self._title(p, x0, 2, right - x0 - 4, 13, 11)
        self._wave(p, x0, right - 4, h - 9, False, 1.8)
        draw_transport_icon(p, "pause" if self.info.get("playing") else "play", w - 15, h / 2, 20, T.text)
        self.add_hit(QRectF(w - 32, 0, 32, h), "play")

    def _t3(self, p, w, h):                                   # 4*1
        self._art(p, QRectF(0, 0, h, h), 12)
        x0, right = h + 12, w - 120
        self._title(p, x0, 2, right - x0, 13, 11)
        self._wave(p, x0, right, h - 9, False, 1.8)
        self._controls(p, w - 56, h / 2, 12, 40)

    def _t4(self, p, w, h):                                   # 2*2
        self._art(p, QRectF(0, 0, 46, 46), 10)
        self._title(p, 56, 3, w - 56, 14, 12)
        self._wave(p, 0, w, 64)
        self._controls(p, w / 2, 98, 14, 54)
        self._volume(p, 0, w, 134)

    def _t5(self, p, w, h):                                   # 2*3 이상
        a = max(64.0, min(w - 16.0, h - 118.0))
        self._art(p, QRectF((w - a) / 2, 0, a, a), 16)
        y = a + 6
        self._title(p, 0, y, w, 15, 12, Qt.AlignHCenter)
        wave_y = y + 40
        self._wave(p, 0, w, wave_y)
        self._controls(p, w / 2, wave_y + 30, 16, 58)
        self._volume(p, 0, w, min(h - 8, wave_y + 62))

    def _t8(self, p, w, h):                                   # 2*4: 그림을 줄여 아래 컨트롤 사이에 여유를 둬요
        m = 20.0                                                   # 위·아래 바깥 여백
        a = min(w - 2 * 38.0, max(60.0, h - 158.0))                # 그림 (좌우는 컨트롤과 같은 선에 맞춰요, 가로가 넓으면 높이에 맞춰 줄여요)
        sx = (w - a) / 2
        self._art(p, QRectF(sx, m, a, a), 18)
        y0 = m + a + 10
        bh = max(80.0, h - m - y0)
        self._title(p, sx, y0, w - 2 * sx, 13, 11)
        self._wave(p, sx, w - sx, y0 + bh * 0.50, True, 1.8)
        self._controls(p, w / 2, y0 + bh * 0.76, 14, 56)
        self._volume(p, sx, w - sx, y0 + bh - 4)

    def _t6(self, p, w, h):                                   # 4*2
        a = min(h, w * 0.4)
        self._art(p, QRectF(0, (h - a) / 2, a, a), 16)
        x0 = a + 16
        sy = max(0.9, min(h / 150.0, 1.3))
        self._title(p, x0, 2 * sy, w - x0, 16, 12)
        self._wave(p, x0, w, 64 * sy)
        self._controls(p, x0 + (w - x0) / 2, 98 * sy, 15, 56)
        self._volume(p, x0, w, min(h - 6, 134 * sy))

    def _t7(self, p, w, h):                                   # 4*3 이상
        zone = w * 0.40                                            # 가로형: 썸네일(여백 포함) 약 40%, 컨트롤 약 60%
        lx = 22.0
        if h < 300:                                                # 4*3
            a = min(zone - lx - 12, h * 0.9)
            self._art(p, QRectF(lx, (h - a) / 2, a, a), 20)
            x0, x1 = zone, w - lx
            self._title(p, x0, h * 0.14, x1 - x0, 17, 12.5)
            self._wave(p, x0, x1, h * 0.46, True, 2.2)
            self._controls(p, (x0 + x1) / 2, h * 0.65, 17, 62)
            self._volume(p, x0, x1, h * 0.84)
            return
        a = min(zone - lx - 12, h * 0.9)                           # 4*4
        self._art(p, QRectF(lx, (h - a) / 2, a, a), 22)
        x0, x1 = zone, w - lx
        self._title(p, x0, h * 0.23, x1 - x0, 18, 13, album=True)
        self._wave(p, x0, x1, h * 0.52, True, 2.2)
        self._controls(p, (x0 + x1) / 2, h * 0.625, 18, 56)
        self._volume(p, x0, x1, h * 0.71)


# ───────────────────────── 볼륨 ─────────────────────────
class VolumeView(BaseView):
    """마스터 볼륨 + 앱별 믹서. 칸이 크면 믹서가 바로 보이고, 한 줄이면 '믹서' 를 눌러 아래로 펼쳐요."""
    grow_request = Signal(int)
    ROW = 34.0

    def __init__(self):
        super().__init__()
        self.pct, self.muted = -1, False
        self.apps = []                 # [(이름, 0~100, 실행파일)]
        self.expanded = False
        self.exp = 0.0
        self.base_h = 0                # 펼치기 직전 화면 높이(px)
        self.on_set = self.on_mute = self.on_app = None
        self.drag = None
        self.icons = {}
        self.anim = Anim(parent=self)
        self.anim.setDuration(220)
        self.anim.valueChanged.connect(self._set_exp)

    def _set_exp(self, v):
        self.exp = float(v)
        self.update()

    # --- 상태 ---
    def set_state(self, pct, muted):
        if self.drag is None:
            self.pct, self.muted = pct, muted
            self.update()

    def visible_apps(self):
        hide = [x.lower() for x in (self.opt("hide_apps") or []) if str(x).strip()]
        out = [a for a in self.apps if not any(h in a[0].lower() for h in hide)]
        n = int(self.opt("mixer_count", 0) or 0)
        return out[:n] if n > 0 else out

    def set_apps(self, apps):
        if self.drag is None:
            self.apps = apps
            if self.expanded:
                self.grow_request.emit(self._extra())
            self.update()

    def inline(self):
        """믹서가 처음부터 보이는 크기인가 (높이 100 이상)."""
        return (self.base_h or self.height()) / self.k >= 100

    def wants_apps(self):
        return self.expanded or (self.inline() and self.width() / self.k >= 180)

    def _rows(self):
        return max(1, min(len(self.visible_apps()), 5))

    def _extra(self):
        need = 60 + self._rows() * self.ROW + 4
        return max(0, int(round(need * self.k - self.base_h)))

    def toggle(self):
        if self.inline():
            return
        self.expanded = not self.expanded
        if self.expanded:
            self.base_h = self.height()
        self.anim.stop()
        self.anim.setStartValue(self.exp)
        self.anim.setEndValue(1.0 if self.expanded else 0.0)
        self.anim.start()
        self.grow_request.emit(self._extra() if self.expanded else 0)

    def reset(self):
        self.anim.stop()
        self.expanded, self.exp, self.base_h = False, 0.0, 0
        self.update()

    # --- 마우스 ---
    def _pct_at(self, x, x0, x1):
        return int(round(max(0.0, min(1.0, (x - x0) / (x1 - x0))) * 100))

    def _apply(self, key, pct):
        if key == "master":
            if pct != self.pct:
                self.pct = pct
                if self.on_set:
                    self.on_set(pct)
        else:
            self.apps = [(n, pct if n == key else v, e) for n, v, e in self.apps]
            if self.on_app:
                self.on_app(key, pct)
        self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:                 # 왼쪽 클릭에서만 동작해요 (오른쪽 클릭은 메뉴로 넘겨요)
            e.ignore()
            return
        pos = self.lpos(e)
        name = self.hit_at(pos)
        if name == "mute":
            if self.on_mute and self.pct >= 0:
                self.on_mute()
            else:
                media.send_media_key(media.VK_VOLUME_MUTE)
        elif name == "toggle":
            self.toggle()
        elif isinstance(name, tuple) and name[0] == "slider":
            _k, key, x0, x1 = name
            if key != "master" or self.pct >= 0:
                self.drag = (key, x0, x1)
                self._apply(key, self._pct_at(pos.x(), x0, x1))
        else:
            e.ignore()

    def mouseMoveEvent(self, e):
        if self.drag:
            key, x0, x1 = self.drag
            self._apply(key, self._pct_at(self.lpos(e).x(), x0, x1))
            return
        name = self.hit_at(self.lpos(e))
        self.update_cursor(name)
        if isinstance(name, tuple) and name[0] == "icon":
            QToolTip.showText(e.globalPosition().toPoint(), name[1], self)

    def mouseReleaseEvent(self, _):
        self.drag = None

    def wheelEvent(self, e):
        if not self.opt("wheel", True):
            e.ignore()
            return
        name = self.hit_at(self.lpos(e))
        step = 5 if e.angleDelta().y() > 0 else -5
        if name == "mute" or (isinstance(name, tuple) and name[0] == "slider"):
            key = "master" if name == "mute" else name[1]
            cur = self.pct if key == "master" else next((v for n, v, _e in self.apps if n == key), None)
            if cur is not None and cur >= 0:
                self._apply(key, max(0, min(100, cur + step)))
            e.accept()
        else:
            e.ignore()                       # 슬라이더 밖에서는 페이지 넘김으로 전달

    # --- 그리기 ---
    def _icon(self, name, exe):
        key = (name, exe)
        if key not in self.icons:
            ic = resolve_icon({"name": name, "path": exe}) if exe and os.path.exists(exe) else None
            self.icons[key] = ic.pixmap(48, 48) if ic is not None else None
        return self.icons[key]

    def _master_row(self, p, w, cy, right_pad=0.0):
        right = w - 42 - right_pad
        draw_speaker(p, 11, cy, 20, self.pct, self.muted)
        self.add_hit(QRectF(0, cy - 15, 24, 30), "mute")
        if self.pct < 0:
            draw_text(p, QRectF(30, cy - 12, w - 30, 24), "볼륨 값을 읽을 수 없어요 (pycaw 필요)", 11, T.text2)
            return
        draw_slider(p, 30, right, cy, self.pct / 100.0, dim=self.muted)
        self.add_hit(QRectF(24, cy - 12, right - 24 + 12, 24), ("slider", "master", 30.0, float(right)))
        draw_text(p, QRectF(right + 8, cy - 11, 34, 22), f"{self.pct}%", 12, T.text2, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)

    def _app_rows(self, p, w, top, h):
        apps = self.visible_apps()
        if not apps:
            draw_text(p, QRectF(0, top, w, 28), "소리를 내는 앱이 없어요", 11, T.text3)
            return
        right = w - 42
        n = max(0, int((h - top + 2) // self.ROW))
        shown = min(len(apps), n)
        rh = min(48.0, max(self.ROW, (h - top) / shown)) if shown else self.ROW      # 칸이 남으면 줄 간격을 넓혀 채워요
        for i, (name, pct, exe) in enumerate(apps[:n]):
            sy = top + i * rh + rh / 2
            pm = self._icon(name, exe)
            tile = QRectF(0, sy - 11, 22, 22)
            if pm is not None:
                p.drawPixmap(tile, pm, QRectF(pm.rect()))
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.accent))
                p.drawRoundedRect(tile, 6, 6)
                draw_text(p, tile, name[:1].upper(), 11, T.accent_on, True, Qt.AlignCenter, elide=False)
            self.add_hit(tile, ("icon", name))
            draw_slider(p, 34, right, sy, pct / 100.0, knob=6.0, th=3.5)
            self.add_hit(QRectF(28, sy - 12, right - 28 + 12, 24), ("slider", name, 34.0, float(right)))
            draw_text(p, QRectF(right + 8, sy - 11, 34, 22), f"{pct}%", 11, T.text2, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)

    def paintEvent(self, _):
        p = self.begin()
        try:
            w, h = self.lw, self.lh
            if h < 100 and w < 180:                        # 1*1: 둥근 게이지
                pct = max(self.pct, 0)
                draw_ring(p, 27, h / 2, 21, pct / 100.0, QColor(T.accent), 5, dim=self.muted)
                draw_text(p, QRectF(6, h / 2 - 11, 42, 22), "–" if self.pct < 0 else str(pct), 14, T.text, True, Qt.AlignCenter, elide=False)
                self.add_hit(QRectF(0, 0, 56, h), "mute")
                if self.muted:
                    draw_text(p, QRectF(58, h / 2 - 8, w - 58, 16), "음소거", 11, T.sun)
                return
            if h < 100 or not self.inline():
                self._master_row(p, w, 18)
                label = "믹서"
                tw = text_w(label, 10.5)
                rx = w - tw - 18
                draw_text(p, QRectF(rx, 33, tw + 4, 18), label, 10.5, T.text2, True, elide=False)
                draw_chevron(p, w - 7, 42.5, 7, "u" if self.expanded else "d", T.text2, 1.5)
                self.add_hit(QRectF(rx - 8, 30, w - rx + 8, 24), "toggle")
                if self.exp > 0.02:
                    p.setOpacity(self.exp)
                    p.setPen(QPen(T.divider, 1))
                    p.drawLine(QPointF(0, 56), QPointF(w, 56))
                    self._app_rows(p, w, 60.0, h)
                    p.setOpacity(1.0)
                return
            self._master_row(p, w, 20)                   # 칸이 크면 믹서가 처음부터 보여요
            p.setPen(QPen(T.divider, 1))
            p.drawLine(QPointF(0, 42), QPointF(w, 42))
            self._app_rows(p, w, 46.0, h)
        finally:
            p.end()
