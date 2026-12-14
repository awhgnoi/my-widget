"""독에서 뜨는 작은 창들: 이름표(TipLabel), 열린 창 미리보기(PreviewPanel), 다운로드 최근 파일(DownloadStrip),
서랍(DrawerPanel), 계산기(CalcPopup). 모두 둥근 반투명 판(GlassPopup) 위에 그려요."""
import math
import time

from PySide6.QtCore import QEvent, QPointF, QPropertyAnimation, QRect, QRectF, QEasingCurve, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QLineEdit, QWidget

import dock_model as M
import media
import glass as GL
from dock_view import palette
from theme import T
from vbase import draw_marquee, draw_text, draw_weather_icon, font, text_w


class GlassPopup(QWidget):
    """둥근 반투명 판 + 그림자. 크기는 resize_content(내용 폭, 높이), 그림은 draw(p, 내용 사각형) 에서 그려요."""
    focusable = False

    def __init__(self, ctl):
        flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        if not self.focusable:
            flags |= Qt.WindowDoesNotAcceptFocus
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        if not self.focusable:
            self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.ctl = ctl
        self.cw, self.ch = 100, 60
        self.on = False
        self.radius = GL.R_POP
        self.thin = False                                   # True 면 작은 판(이름표 등): 테두리를 가늘게
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.finished.connect(self._faded)
        self.setWindowOpacity(0.0)

    @property
    def ue(self):
        return self.ctl.ue

    @property
    def sh(self):
        """창 가장자리 여백 = 그림자가 번지는 폭 (독·위젯과 같은 그림자라서 24 단위)."""
        return max(12, round(GL.SHADOW_SPREAD * self.ctl.ue))

    def spread(self):
        """그림자가 실제로 번지는 폭: 아래로 내려앉는 몫까지 합쳐서 창 여백 안에 들어오게 해요."""
        return self.sh / (1.0 + GL.SHADOW_DY) - 1.0

    # --- 크기·자리 ---
    def resize_content(self, w, h):
        self.cw, self.ch = max(20, int(w)), max(20, int(h))
        self.resize(self.cw + 2 * self.sh, self.ch + 2 * self.sh)

    def content_rect(self):
        return QRectF(self.sh, self.sh, self.cw, self.ch)

    def rect_global(self):
        return QRect(self.x() + self.sh, self.y() + self.sh, self.cw, self.ch)

    def _go_below(self, anchor, scr):
        """anchor 아래에 놓을까 (설정 drawer_dir: down=항상 아래, up=항상 위, auto=화면에서 anchor 가 위쪽 절반이면 아래)."""
        try:
            d = self.ctl.conf().get("drawer_dir", "auto")
        except Exception:                                            # noqa: BLE001
            d = "auto"
        if d == "down":
            return True
        if d == "up":
            return False
        return anchor.center().y() < scr.top() + scr.height() / 2.0

    def place_above(self, anchor, gap=None, scr=None):
        """anchor(화면 좌표 사각형) 위에 가운데 맞춰 놓되 화면 안으로 맞춰요. 독·상태 막대가 화면 위쪽에 있으면 아래에 놓아요."""
        scr = scr or self.ctl.screen_rect()
        if self._go_below(anchor, scr):
            self.place_below(anchor, gap, scr)
            return
        gap = round((gap if gap is not None else 10) * self.ue)
        left = M.clamp_left(anchor.center().x(), self.cw, scr.left(), scr.right() + 1)
        self.move(round(left) - self.sh, max(scr.top(), round(anchor.top() - gap - self.ch)) - self.sh)

    def place_below(self, anchor, gap=None, scr=None):
        scr = scr or self.ctl.screen_rect()
        gap = round((gap if gap is not None else 10) * self.ue)
        left = M.clamp_left(anchor.center().x(), self.cw, scr.left(), scr.right() + 1)
        self.move(round(left) - self.sh, min(round(anchor.bottom() + gap), scr.bottom() + 1 - self.ch) - self.sh)

    # --- 나타남·사라짐 ---
    def appear(self, ms=110):
        self.on = True
        if not self.isVisible():
            self.show()
        self.raise_()
        self._fade(1.0, ms)

    def disappear(self, ms=130):
        if not self.on and not self.isVisible():
            return
        self.on = False
        self._fade(0.0, ms)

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
        if not self.on and self.windowOpacity() <= 0.02:
            self.hide()

    # --- 그리기 ---
    def paint_glass(self, p, r=None, radius=None, color=None):
        """위젯과 같은 재료의 판 (우윳빛 + 유리 결 + 두께 테두리 + 바깥으로만 깔리는 그림자)."""
        r = r or self.content_rect()
        radius = self.radius if radius is None else radius
        GL.paint_glass(p, r, radius, QRectF(self.rect()), self.spread(), color if color is not None else palette()["popup"], self.thin)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        self.paint_glass(p)
        self.draw(p, self.content_rect(), palette())
        p.end()

    def draw(self, p, r, P):
        pass

    def enterEvent(self, e):
        self.ctl.popup_enter(self)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.ctl.popup_leave(self)
        super().leaveEvent(e)


# ───────────────────────── 이름표 ─────────────────────────
class TipLabel(GlassPopup):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.text = ""
        self.thin = True
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def show_text(self, text, anchor, gap=8):
        self.text = text
        ue = self.ue
        w = QFontMetrics(font(11.5 * ue, True)).horizontalAdvance(text) + 26 * ue
        self.resize_content(w, 26 * ue)
        self.radius = min(GL.R_POP, 26 * ue / 2.0)                      # 알약 모양 (상태 막대와 같은 결)
        self.place_above(anchor, gap)
        self.appear(90)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.paint_glass(p)
        draw_text(p, self.content_rect(), self.text, 11.5 * self.ue, palette()["text"], True, Qt.AlignCenter, elide=False)
        p.end()


# ───────────────────────── 열린 창 미리보기 ─────────────────────────
class PreviewPanel(GlassPopup):
    """창마다 카드 하나. 카드의 폭은 그 창의 가로세로 비율에 맞춰요(가로로 긴 창은 넓게, 세로로 긴 창은 좁게).
    사진이 아직 안 왔거나 최소화된 창은 기본 비율(16:10)로 놓고, 사진이 오면 그 창의 비율로 바꿔요."""
    TITLE_H, THUMB_H, FOOT = 30.0, 96.0, 6.0
    CARD_H = TITLE_H + THUMB_H + FOOT
    PAD, GAP_, SIDE = 8.0, 8.0, 6.0
    MIN_TW, MAX_TW, DEF_ASPECT = 104.0, 244.0, 1.6

    def __init__(self, ctl):
        super().__init__(ctl)
        self.wins, self.key, self.name, self.path = [], None, "", ""
        self.thumbs = {}                                    # hwnd → QPixmap
        self.hot = None                                     # (카드 번호, 닫기 단추 위인가)
        self.anchor = None
        self.tws = []                                       # 카드마다의 폭(단위)
        self._sig = None

    def aspect_of(self, w):
        pm = self.thumbs.get(w["hwnd"])
        if pm is not None and not pm.isNull() and pm.height() > 0:
            return pm.width() / pm.height()
        return self.DEF_ASPECT

    def relayout(self):
        """카드 폭을 창 비율로 다시 계산하고, 화면 가로를 넘으면 폭만 줄여요. 크기가 바뀌었으면 자리도 다시 잡아요."""
        ue = self.ue
        n = len(self.wins)
        raw = [max(self.MIN_TW, min(self.MAX_TW, self.THUMB_H * self.aspect_of(w) + 2 * self.SIDE)) for w in self.wins]
        scr = self.ctl.screen_rect()
        room = (scr.width() - 20 - 16 * ue) / ue - self.GAP_ * (n + 1)
        k = max(0.3, min(1.0, room / sum(raw))) if raw else 1.0
        self.tws = [x * k for x in raw]
        self.resize_content((sum(self.tws) + self.GAP_ * (n + 1)) * ue, (self.CARD_H + 2 * self.PAD - 8) * ue + 8 * ue)
        if self.anchor is not None:
            self.place_above(self.anchor, 14)

    def show_windows(self, key, name, path, wins, anchor):
        ue = self.ue
        self.key, self.name, self.path, self.wins = key, name, path, list(wins)
        self.radius = GL.R_POP * ue
        self.thumbs = {w["hwnd"]: self.thumbs[w["hwnd"]] for w in self.wins if w["hwnd"] in self.thumbs}
        self.anchor = anchor
        self.relayout()
        self._sig = self._signature()
        self.hot = None
        self.appear(100)
        self.update()

    def _signature(self):
        return tuple(round(self.aspect_of(w), 2) for w in self.wins)

    def set_thumb(self, hwnd, pm):
        self.thumbs[hwnd] = pm
        sig = self._signature()
        if sig != self._sig and self.wins:                  # 창 비율이 달라졌을 때만 카드 크기를 다시 잡아요
            self._sig = sig
            self.relayout()
        self.update()

    def card_rect(self, i):
        ue = self.ue
        x = self.sh + (self.GAP_ + sum(self.tws[:i]) + i * self.GAP_) * ue
        return QRectF(x, self.sh + self.PAD * ue, self.tws[i] * ue, self.CARD_H * ue)

    def close_rect(self, i):
        c, ue = self.card_rect(i), self.ue
        return QRectF(c.right() - 25 * ue, c.top() + 5 * ue, 20 * ue, 20 * ue)

    def hit(self, pos):
        for i in range(len(self.wins)):
            if self.card_rect(i).contains(pos):
                return (i, self.close_rect(i).contains(pos))
        return None

    def draw(self, p, r, P):
        ue = self.ue
        for i, w in enumerate(self.wins):
            c = self.card_rect(i)
            hot = self.hot is not None and self.hot[0] == i
            if hot:
                p.setPen(Qt.NoPen)
                p.setBrush(P["card_hot"])
                p.drawRoundedRect(c, 10 * ue, 10 * ue)
            ic = self.ctl.bank.big(self.key, self.name, self.path, max(16, round(12 * ue * self.ctl.dpr)))
            p.drawPixmap(QRectF(c.left() + 8 * ue, c.top() + 8 * ue, 14 * ue, 14 * ue), ic, QRectF(ic.rect()))
            title = w.get("title") or self.name
            draw_text(p, QRectF(c.left() + 27 * ue, c.top() + 6 * ue, c.width() - 27 * ue - 30 * ue, 18 * ue), title, 11 * ue, P["text"], True)
            tr = QRectF(c.left() + self.SIDE * ue, c.top() + self.TITLE_H * ue, c.width() - 2 * self.SIDE * ue, self.THUMB_H * ue)
            p.setPen(QPen(P["tile_edge"], 1))
            p.setBrush(P["card"])
            p.drawRoundedRect(tr, 6 * ue, 6 * ue)
            pm = self.thumbs.get(w["hwnd"])
            if pm is not None and not pm.isNull():
                box = tr.adjusted(1, 1, -1, -1)
                sc = min(box.width() / pm.width(), box.height() / pm.height())
                dw, dh = pm.width() * sc, pm.height() * sc
                p.save()
                clip = QPainterPath()
                clip.addRoundedRect(box, 5 * ue, 5 * ue)
                p.setClipPath(clip)
                p.drawPixmap(QRectF(box.center().x() - dw / 2, box.center().y() - dh / 2, dw, dh), pm, QRectF(pm.rect()))
                if w.get("minimized"):                                 # 최소화된 창: 마지막으로 본 모습을 어둡게 + 표시
                    p.fillRect(box, QColor(0, 0, 0, 80))
                    draw_text(p, box.adjusted(0, 0, 0, -4 * ue), "최소화됨", 10.5 * ue, QColor("white"), True, Qt.AlignHCenter | Qt.AlignBottom)
                p.restore()
            else:
                big = self.ctl.bank.big(self.key, self.name, self.path, max(16, round(34 * ue * self.ctl.dpr)))
                p.save()
                p.setOpacity(0.9)
                p.drawPixmap(QRectF(tr.center().x() - 17 * ue, tr.center().y() - 22 * ue, 34 * ue, 34 * ue), big, QRectF(big.rect()))
                p.restore()
                draw_text(p, tr.adjusted(0, 0, 0, -6 * ue), "최소화됨" if w.get("minimized") else "미리보기 없음", 10.5 * ue, P["sub"], False, Qt.AlignHCenter | Qt.AlignBottom)
            cr = self.close_rect(i)
            xhot = hot and self.hot[1]
            if xhot:
                p.setPen(Qt.NoPen)
                p.setBrush(P["danger"])
                p.drawRoundedRect(cr, 6 * ue, 6 * ue)
            p.setPen(QPen(QColor("white") if xhot else P["sub"], 1.5 * ue, Qt.SolidLine, Qt.RoundCap))
            c0 = cr.center()
            d = 4 * ue
            p.drawLine(QPointF(c0.x() - d, c0.y() - d), QPointF(c0.x() + d, c0.y() + d))
            p.drawLine(QPointF(c0.x() + d, c0.y() - d), QPointF(c0.x() - d, c0.y() + d))

    def mouseMoveEvent(self, e):
        h = self.hit(e.position())
        if h != self.hot:
            self.hot = h
            self.setCursor(Qt.PointingHandCursor if h else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        self.hot = None
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        h = self.hit(e.position())
        if h is None:
            return
        hwnd = self.wins[h[0]]["hwnd"]
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and h[1]):
            self.ctl.preview_close(hwnd)
        elif e.button() == Qt.LeftButton:
            self.ctl.preview_pick(hwnd)


# ───────────────────────── 다운로드 최근 파일 ─────────────────────────
class DownloadStrip(GlassPopup):
    CELL_W, CELL_H = 84.0, 92.0

    def __init__(self, ctl):
        super().__init__(ctl)
        self.files = []
        self.hot = None

    def show_files(self, files, anchor):
        ue = self.ue
        self.radius = GL.R_POP * ue
        self.files = list(files)
        n = max(1, len(self.files))
        self.resize_content((n * self.CELL_W + 16) * ue if self.files else 170 * ue, (self.CELL_H + 12) * ue if self.files else 44 * ue)
        self.hot = None
        self.place_above(anchor, 14)
        self.appear(100)
        self.update()

    def cell(self, i):
        ue = self.ue
        return QRectF(self.sh + (8 + i * self.CELL_W) * ue, self.sh + 6 * ue, self.CELL_W * ue, self.CELL_H * ue)

    def draw(self, p, r, P):
        ue = self.ue
        if not self.files:
            draw_text(p, r, "최근 파일이 없어요", 12 * ue, P["sub"], False, Qt.AlignCenter)
            return
        for i, f in enumerate(self.files):
            c = self.cell(i)
            if self.hot == i:
                p.setPen(Qt.NoPen)
                p.setBrush(P["card_hot"])
                p.drawRoundedRect(c.adjusted(2 * ue, 0, -2 * ue, 0), 10 * ue, 10 * ue)
            page = QRectF(c.center().x() - 20 * ue, c.top() + 6 * ue, 40 * ue, 48 * ue)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 60))
            p.drawRoundedRect(page.translated(0, 1.5 * ue), 6 * ue, 6 * ue)
            p.setBrush(QColor("#ffffff"))
            p.drawRoundedRect(page, 6 * ue, 6 * ue)
            ext, col = M.ext_badge(f["name"])
            if ext:
                bw = QFontMetrics(font(8.5 * ue, True)).horizontalAdvance(ext) + 8 * ue
                br = QRectF(page.center().x() - bw / 2, page.bottom() - 17 * ue, bw, 12 * ue)
                p.setBrush(QColor(col))
                p.drawRoundedRect(br, 3 * ue, 3 * ue)
                draw_text(p, br, ext, 8.5 * ue, "#ffffff", True, Qt.AlignCenter, elide=False)
            draw_text(p, QRectF(c.left() + 4 * ue, c.top() + 60 * ue, c.width() - 8 * ue, 26 * ue), f["name"], 11 * ue, P["text"], False, Qt.AlignHCenter | Qt.AlignTop)

    def _hit(self, pos):
        for i in range(len(self.files)):
            if self.cell(i).contains(pos):
                return i
        return None

    def mouseMoveEvent(self, e):
        h = self._hit(e.position())
        if h != self.hot:
            self.hot = h
            self.setCursor(Qt.PointingHandCursor if h is not None else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        self.hot = None
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        h = self._hit(e.position())
        if h is not None and e.button() == Qt.LeftButton:
            self.ctl.open_download(self.files[h]["path"])


# ───────────────────────── 서랍 ─────────────────────────
class DrawerPanel(GlassPopup):
    """서랍: 아이콘만 한 줄로 가운데에 놓여요 (글자 줄이 없으니 위아래 여백도 같아요). 이름은 마우스를 올리면 이름표로 떠요."""
    CELL, GAP_, PADX, PADY, HINT = 34.0, 10.0, 14.0, 12.0, 24.0

    def __init__(self, ctl):
        super().__init__(ctl)
        self.entries = []
        self.hot = None
        self.press = None
        self.add = None
        self.drag_over = False                              # 독의 아이콘을 끌어서 이 위에 올려 둔 상태
        self.drag_id = None                                 # 서랍 안에서 끌고 있는 프로그램의 id (순서 바꾸는 중일 때만)
        self.dslot = None                                   # 그 프로그램을 지금 놓으면 들어갈 서랍 안 자리 번호
        self.cur = {}                                       # 프로그램 id → 지금 그려지는 칸 위치(소수 칸 번호): 목표 칸으로 미끄러져 가요
        self._tm = QTimer(self)
        self._tm.setInterval(16)
        self._tm.timeout.connect(self._glide)

    @classmethod
    def height_u(cls, n_entries):
        """서랍 높이(단위). 프로그램이 하나도 없을 때만 안내 글 한 줄이 더 붙어요."""
        return cls.CELL + 2 * cls.PADY + (cls.HINT if n_entries <= 0 else 0.0)

    @classmethod
    def width_u(cls, n_cells, hint=False):
        w = 2 * cls.PADX + n_cells * cls.CELL + max(0, n_cells - 1) * cls.GAP_
        return max(w, 230.0) if hint else max(w, 120.0)

    def show_entries(self, entries, anchor_x, top, add=None):
        """top = 서랍 윗변(화면 좌표). 아이콘 한 줄. 맨 끝의 + 칸을 누르면 add() 를 불러 프로그램을 더해요."""
        ue = self.ue
        self.radius = min(GL.R_POP, self.height_u(len(entries)) / 2.0) * ue
        self.entries = list(entries)
        self.add = add
        for k in [k for k in self.cur if k not in {x["id"] for x in self.entries}]:
            del self.cur[k]                                          # 사라진 프로그램의 위치는 버려요 (남은 것은 새 자리로 미끄러져요)
        n = max(1, len(self.entries) + (1 if add else 0))
        self.resize_content(self.width_u(n, not self.entries) * ue, self.height_u(len(self.entries)) * ue)
        scr = self.ctl.screen_rect()
        left = M.clamp_left(anchor_x, self.cw, scr.left(), scr.right() + 1)
        self.move(round(left) - self.sh, round(top) - self.sh)
        self.hot = None
        self.appear(100)
        self.update()

    def n_cells(self):
        return len(self.entries) + (1 if getattr(self, "add", None) else 0)

    def cell(self, i):
        """i 번째 아이콘 칸. 가로·세로 모두 판 한가운데에 맞춰요 (안내 글이 붙은 빈 서랍만 글줄 높이만큼 위로)."""
        ue = self.ue
        total = self.n_cells() * self.CELL + max(0, self.n_cells() - 1) * self.GAP_
        x0 = (self.cw / ue - total) / 2.0
        extra = self.HINT if not self.entries else 0.0
        y0 = (self.ch / ue - extra - self.CELL) / 2.0
        return QRectF(self.sh + (x0 + i * (self.CELL + self.GAP_)) * ue, self.sh + y0 * ue, self.CELL * ue, self.CELL * ue)

    # --- 끌어서 순서 바꾸기 (다른 칸이 비켜 주며 미끄러져요) ---
    def _target(self, i, e):
        """칸 i 의 프로그램 e 가 가야 할 칸 번호: 끌고 있으면 빈칸(dslot)이 생겨 뒤의 칸들이 한 칸씩 밀려요."""
        if self.drag_id is None or self.dslot is None:
            return float(i)
        if e["id"] == self.drag_id:
            return float(self.dslot)
        k = sum(1 for x in self.entries[:i] if x["id"] != self.drag_id)
        return float(k if k < self.dslot else k + 1)

    def _glide(self):
        moving = False
        for i, e in enumerate(self.entries):
            t = self._target(i, e)
            c = self.cur.get(e["id"], t)
            if abs(t - c) < 0.004:
                c = t
            else:
                c += (t - c) * 0.30
                moving = True
            self.cur[e["id"]] = c
        self.update()
        if not moving:
            self._tm.stop()

    def _kick(self):
        if not self._tm.isActive():
            self._tm.start()

    def slot_for(self, gx):
        """화면 x(gx)에서 놓으면 들어갈 자리: 가장 가까운 칸의 번호 (끌고 있는 칸도 한 칸으로 세요)."""
        n = len(self.entries)
        if n <= 0:
            return 0
        lx = gx - self.x()
        best, bd = 0, None
        for i in range(n):
            d = abs(self.cell(i).center().x() - lx)
            if bd is None or d < bd:
                best, bd = i, d
        return best

    def drag_hold(self, id_, gx):
        """서랍 안에서 프로그램을 끌고 있을 때 불러요: 놓일 자리를 정하고 다른 칸들이 비켜 가게 해요."""
        if id_ not in {x["id"] for x in self.entries}:
            return
        slot = self.slot_for(gx)
        if self.drag_id != id_ or self.dslot != slot:
            self.drag_id, self.dslot = id_, slot
            self._kick()
            self.update()

    def drag_release(self, gx=None):
        """끌기가 끝났거나 서랍 밖으로 나갔을 때: 빈칸을 없애요. gx 를 주면 놓은 자리에서 칸으로 미끄러져 들어가요."""
        if self.drag_id is None:
            return
        if gx is not None and self.drag_id in self.cur and self.entries:
            c0 = self.cell(0)
            step = (self.CELL + self.GAP_) * self.ue
            self.cur[self.drag_id] = (gx - self.x() - c0.center().x()) / step      # 놓은 자리(소수 칸 번호)에서 출발
        self.drag_id, self.dslot = None, None
        self._kick()
        self.update()

    def cell_global(self, i):
        """이름표를 띄울 기준: 그 칸의 가로, 서랍 전체의 세로 (이름표가 서랍 바깥쪽 가장자리에 떠요)."""
        c = self.cell(i)
        g = self.rect_global()
        return QRect(round(self.x() + c.left()), g.top(), round(c.width()), g.height())

    def draw(self, p, r, P):
        ue = self.ue
        if self.drag_over:
            p.setPen(QPen(P["accent"], 2 * ue))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), self.radius, self.radius)
        if getattr(self, "add", None):                                  # 맨 끝 + 칸
            c = self.cell(len(self.entries))
            hot = self.hot == len(self.entries)
            p.setPen(QPen(P["sub"], 1.4 * ue, Qt.DashLine))
            p.setBrush(P["card_hot"] if hot else P["card"])
            p.drawRoundedRect(c, 11 * ue, 11 * ue)
            p.setPen(QPen(P["text"], 2.0 * ue, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(c.center().x() - 7 * ue, c.center().y()), QPointF(c.center().x() + 7 * ue, c.center().y()))
            p.drawLine(QPointF(c.center().x(), c.center().y() - 7 * ue), QPointF(c.center().x(), c.center().y() + 7 * ue))
        for i, e in enumerate(self.entries):
            if self.drag_id is not None and e["id"] == self.drag_id and self.dslot is not None:
                c = self.cell(self.dslot)                                 # 끌고 있는 칸: 놓일 자리에 점선 빈칸 (아이콘은 마우스를 따라다녀요)
                p.setPen(QPen(P["accent"], 1.6 * ue, Qt.DashLine))
                p.setBrush(P["card"])
                p.drawRoundedRect(c, 11 * ue, 11 * ue)
                continue
            c = self.cell(self.cur.get(e["id"], float(i)))
            if self.hot == i:
                p.setPen(Qt.NoPen)
                p.setBrush(P["card_hot"])
                p.drawRoundedRect(c.adjusted(-6 * ue, -6 * ue, 6 * ue, 6 * ue), GL.R_CARD * ue, GL.R_CARD * ue)
            pm = self.ctl.bank.big(e["id"], e["name"], e["path"], max(16, round(M.IC * ue * M.MAG[0] * self.ctl.dpr)))
            p.drawPixmap(c, pm, QRectF(pm.rect()))
        if not self.entries:                                            # 비었을 때만: + 칸 아래 안내 한 줄
            draw_text(p, QRectF(r.left() + 10 * ue, r.bottom() - (self.HINT + 4) * ue, r.width() - 20 * ue, self.HINT * ue),
                      "프로그램을 끌어 놓거나 + 를 눌러 추가해요", 10.5 * ue, P["sub"], False, Qt.AlignCenter)

    def _hit(self, pos):
        for i in range(self.n_cells()):
            if self.cell(i).adjusted(-5 * self.ue, -6 * self.ue, 5 * self.ue, 6 * self.ue).contains(pos):
                return i
        return None

    def _tip_for(self, h):
        """마우스가 올라간 칸의 이름을 이름표로 보여 줘요 (서랍 안에 글줄을 두지 않아요)."""
        try:
            if h is None:
                self.ctl.tip.disappear(60)
            else:
                name = self.entries[h]["name"] if h < len(self.entries) else "프로그램 추가"
                self.ctl.tip.show_text(name, self.cell_global(h), 6)
        except Exception:                                            # noqa: BLE001
            pass

    def mouseMoveEvent(self, e):
        if self.press is not None and self.press.get("plus"):
            return
        if self.press is not None and e.buttons() & Qt.LeftButton:
            gp = e.globalPosition()
            d = gp - self.press["g"]
            if not self.press.get("drag") and math.hypot(d.x(), d.y()) > 6 * self.ue + 1:
                self.press["drag"] = True
                self.ctl.drag_begin_entry(self.entries[self.press["i"]], "drawer", gp)
            if self.press.get("drag"):
                self.ctl.drag_move(gp)
            return
        h = self._hit(e.position())
        if h != self.hot:
            self.hot = h
            self.setCursor(Qt.PointingHandCursor if h is not None else Qt.ArrowCursor)
            self._tip_for(h)
            self.update()

    def mousePressEvent(self, e):
        h = self._hit(e.position())
        if h is not None and h >= len(self.entries):                       # + 칸
            if e.button() == Qt.LeftButton and self.add:
                self.press = {"i": h, "g": e.globalPosition(), "plus": True}
            return
        if e.button() == Qt.RightButton and h is not None:
            self.ctl.drawer_context(self.entries[h], e.globalPosition())
        elif e.button() == Qt.LeftButton and h is not None:
            self.press = {"i": h, "g": e.globalPosition()}

    def mouseReleaseEvent(self, e):
        pr, self.press = self.press, None
        if pr is None:
            return
        if pr.get("plus"):
            if e.button() == Qt.LeftButton and self._hit(e.position()) == pr["i"] and self.add:
                self.add()
            return
        if pr.get("drag"):
            self.ctl.drag_end(e.globalPosition())
        elif e.button() == Qt.LeftButton and self._hit(e.position()) == pr["i"]:
            self.ctl.launch_entry(self.entries[pr["i"]])

    def leaveEvent(self, e):
        if self.press is None:
            if self.hot is not None:
                self._tip_for(None)
            self.hot = None
            self.update()
        super().leaveEvent(e)


# ───────────────────────── 계산기 ─────────────────────────
class CalcPopup(GlassPopup):
    """계산기. 위 왼쪽 '기본 | 공학용' 단추로 모드를 바꿔요. 결과 줄 위에 입력한 수식이 연한 색으로 보여요."""
    focusable = True
    ROWS = (("AC", "\u00b1", "%", "\u00f7"), ("7", "8", "9", "\u00d7"), ("4", "5", "6", "\u2212"), ("1", "2", "3", "+"), ("0", ".", "="))
    # 공학용 단추 (왼쪽 3칸 x 5줄): (글자, '2nd' 를 눌렀을 때 글자, 계산기에 넘길 값, '2nd' 일 때 값)
    SCI = (
        (("2nd", "2nd", "2nd", "2nd"), ("(", "(", "(", "("), (")", ")", ")", ")")),
        (("sin", "sin\u207b\u00b9", "sin(", "asin("), ("cos", "cos\u207b\u00b9", "cos(", "acos("), ("tan", "tan\u207b\u00b9", "tan(", "atan(")),
        (("ln", "e\u02e3", "ln(", "exp("), ("log", "10\u02e3", "log(", "tenpow("), ("\u221a", "\u221b", "\u221a(", "\u221b(")),
        (("x\u00b2", "x\u00b3", "\u00b2", "\u00b3"), ("x\u02b8", "x\u02b8", "^", "^"), ("1/x", "1/x", "\u207b\u00b9", "\u207b\u00b9")),
        (("\u03c0", "\u03c0", "\u03c0", "\u03c0"), ("e", "e", "e", "e"), ("n!", "n!", "!", "!")),
    )
    W_BASIC, W_SCI, H, BW, BH, BG, PAD, TOP = 296.0, 506.0, 386.0, 62.0, 46.0, 8.0, 12.0, 100.0

    def __init__(self, ctl, anchor, on_closed=None):
        super().__init__(ctl)
        self.calc = M.Calc()
        self.sci = M.SciCalc(deg=bool(getattr(ctl, "calc_deg", True)))
        self.use_sci = bool(getattr(ctl, "calc_sci", False))      # 마지막에 쓴 모드를 이어서 써요 (위젯을 끄기 전까지)
        self.inv = False                                           # '2nd' (역함수·e\u02e3 등) 켜짐
        self.anchor = anchor
        self.on_closed = on_closed
        self.pressed = None
        self.closing = False
        self._was_active = False
        self._born = time.monotonic()
        self.radius = GL.R_POP * self.ue
        self.resize_content(self.W * self.ue, self.H * self.ue)
        self.place_above(anchor, 14)
        self.setFocusPolicy(Qt.StrongFocus)
        self.appear(110)
        self.activateWindow()
        QTimer.singleShot(1200, self._never_active)

    @property
    def W(self):
        return self.W_SCI if self.use_sci else self.W_BASIC

    @property
    def cur(self):
        return self.sci if self.use_sci else self.calc

    def set_mode(self, sci):
        if bool(sci) == self.use_sci:
            return
        self.use_sci = bool(sci)
        self.ctl.calc_sci = self.use_sci
        self.resize_content(self.W * self.ue, self.H * self.ue)
        self.place_above(self.anchor, 14)
        self.update()

    def hdr_rects(self):
        ue = self.ue
        x, y = self.sh + self.PAD * ue, self.sh + self.PAD * ue
        h = 22 * ue
        out = {"basic": QRectF(x, y, 52 * ue, h), "sci": QRectF(x + 56 * ue, y, 64 * ue, h)}
        if self.use_sci:
            out["deg"] = QRectF(self.sh + (self.W - self.PAD - 52) * ue, y, 52 * ue, h)
        return out

    def key_rect(self, row, col, k):
        ue = self.ue
        x = self.sh + (self.PAD + col * (self.BW + self.BG)) * ue
        y = self.sh + (self.PAD + self.TOP + row * (self.BH + self.BG)) * ue
        w = (self.BW * 2 + self.BG if k == "0" else self.BW) * ue
        return QRectF(x, y, w, self.BH * ue)

    def key_defs(self):
        """(글자, 사각형, 계산기에 넘길 값, 종류) 전부. 종류: 'sci' 공학용, 'op' 연산, 'fn' AC·±·%, 'num' 숫자."""
        off = 3 if self.use_sci else 0
        if self.use_sci:
            for ri, row in enumerate(self.SCI):
                for ci, (lab, lab2, val, val2) in enumerate(row):
                    yield (lab2 if self.inv else lab), self.key_rect(ri, ci, lab), (val2 if self.inv else val), "sci"
        for ri, row in enumerate(self.ROWS):
            col = off
            for k in row:
                kind = "op" if k in ("\u00f7", "\u00d7", "\u2212", "+", "=") else ("fn" if k in ("AC", "\u00b1", "%") else "num")
                yield k, self.key_rect(ri, col, k), k, kind
                col += 2 if k == "0" else 1

    def keys(self):
        for lab, rect, _val, _kind in self.key_defs():
            yield lab, rect

    def draw(self, p, r, P):
        ue = self.ue
        c = self.cur
        # 모드 단추 (기본 | 공학용) 와 각도 단위
        hr = self.hdr_rects()
        for name, label in (("basic", "\uae30\ubcf8"), ("sci", "\uacf5\ud559\uc6a9")):
            rr = hr[name]
            on = (name == "sci") == self.use_sci
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#0a84ff") if on else (QColor(255, 255, 255, 30) if T.dark else QColor(0, 0, 0, 16)))
            p.drawRoundedRect(rr, rr.height() / 2, rr.height() / 2)
            draw_text(p, rr, label, 11 * ue, "#ffffff" if on else P["sub"], on, Qt.AlignCenter, elide=False)
        if "deg" in hr:
            draw_text(p, hr["deg"], "DEG" if self.sci.deg else "RAD", 11 * ue, P["sub"], True, Qt.AlignRight | Qt.AlignVCenter, elide=False)
        # 윗줄: 입력한 수식 (연한 색, 길면 앞을 줄여요)
        left, wid = r.left() + self.PAD * ue, r.width() - 2 * self.PAD * ue
        line = c.line or ""
        lf = QFontMetrics(font(13 * ue, False))
        if lf.horizontalAdvance(line) > wid:
            while len(line) > 2 and lf.horizontalAdvance("\u2026" + line) > wid:
                line = line[1:]
            line = "\u2026" + line
        faint = QColor(P["text"])
        faint.setAlpha(120)
        draw_text(p, QRectF(left, r.top() + (self.PAD + 26) * ue, wid, 18 * ue), line, 13 * ue, faint, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)
        # 결과 줄
        disp = c.disp
        px = 36 * ue
        fm = QFontMetrics(font(px, False))
        while fm.horizontalAdvance(disp) > wid - 8 and px > 16 * ue:
            px -= 2 * ue
            fm = QFontMetrics(font(px, False))
        draw_text(p, QRectF(left, r.top() + (self.PAD + 44) * ue, wid, 48 * ue), disp, px, P["text"], False, Qt.AlignRight | Qt.AlignBottom, elide=False)
        for k, kr, _val, kind in self.key_defs():
            op = kind == "op"
            fn = kind == "fn"
            if op:
                bg = QColor("#0a84ff")
            elif fn:
                bg = QColor(255, 255, 255, 72) if T.dark else QColor(0, 0, 0, 36)
            elif kind == "sci":
                bg = QColor(255, 255, 255, 24) if T.dark else QColor(0, 0, 0, 12)
                if k == "2nd" and self.inv:
                    bg = QColor("#0a84ff")
            else:
                bg = QColor(255, 255, 255, 36) if T.dark else QColor(0, 0, 0, 18)
            if self.pressed == k:
                bg = bg.lighter(135)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(kr, self.BH / 2 * ue, self.BH / 2 * ue)
            col = "#ffffff" if (op or (k == "2nd" and self.inv)) else P["text"]
            size = (15 if kind == "sci" else 19) * ue
            if k == "0":
                draw_text(p, kr.adjusted(19 * ue, 0, 0, 0), k, size, col, False, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
            else:
                draw_text(p, kr, k, size, col, False, Qt.AlignCenter, elide=False)

    def _key_at(self, pos):
        for k, kr, val, _kind in self.key_defs():
            if kr.contains(pos):
                return k, val
        return None

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        hr = self.hdr_rects()
        if hr["basic"].contains(e.position()):
            self.set_mode(False)
            return
        if hr["sci"].contains(e.position()):
            self.set_mode(True)
            return
        if "deg" in hr and hr["deg"].contains(e.position()):
            self.sci.deg = not self.sci.deg
            self.ctl.calc_deg = self.sci.deg
            self.sci._refresh()
            self.update()
            return
        hit = self._key_at(e.position())
        if hit:
            k, val = hit
            self.pressed = k
            if val == "2nd":
                self.inv = not self.inv
            else:
                self.cur.press(val)
            self.update()

    def mouseReleaseEvent(self, e):
        self.pressed = None
        self.update()

    def keyPressEvent(self, e):
        t = e.text()
        key = e.key()
        c = self.cur
        if key == Qt.Key_Escape:
            self.close_now()
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            c.press("=")
        elif key == Qt.Key_Backspace:
            c.press("\u232b")
        elif key == Qt.Key_Delete or t in ("c", "C"):
            c.press("AC")
        elif self.use_sci and t in ("(", ")", "^", "!"):
            c.press(t)
        elif self.use_sci and t in ("p", "P"):
            c.press("\u03c0")
        elif t and (t in tuple("0123456789") or t in tuple(".+-*/x=%")):
            c.press("\u00d7" if t == "x" else t)
        self.update()

    def close_now(self):
        if self.closing:
            return
        self.closing = True
        self.disappear(110)
        QTimer.singleShot(160, self._finish)

    def _finish(self):
        self.hide()
        self.deleteLater()
        if self.on_closed:
            self.on_closed()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.closing:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active:
                QTimer.singleShot(60, self._maybe_close)
        super().changeEvent(e)

    def _never_active(self):
        if not self._was_active and not self.closing:
            self.close_now()

    def _maybe_close(self):
        if self.closing or self.isActiveWindow():
            return
        if time.monotonic() - self._born < 0.5:
            self.activateWindow()
            return
        self.close_now()


# ───────────────────────── 검색창 ─────────────────────────
class SearchPopup(GlassPopup):
    """윈도우 키를 눌렀을 때 독 위에 뜨는 프로그램 검색창. 글자를 치면 시작 메뉴·바탕화면 바로가기에서 찾아 보여주고,
    ↑↓ 로 고르고 Enter 로 실행, Esc 로 닫아요. 글자 입력은 QLineEdit 이 맡아서 한글 입력기(조합 중인 글자)도 그대로 돼요."""
    focusable = True
    W, PAD, IN_H, ROW_H, MAXR = 440.0, 12.0, 40.0, 34.0, 8

    def __init__(self, ctl, anchor, find, launch, on_closed=None, mode="dock", dx=0, dy=0):
        super().__init__(ctl)
        self.anchor, self.find, self.launch, self.on_closed = anchor, find, launch, on_closed
        self.mode, self.dx, self.dy = mode, int(dx), int(dy)           # 위치: dock(독 옆) / center(화면 가운데) / top(화면 위쪽), 그리고 px 옮김
        self.hits, self.sel = [], 0
        self.closing = False
        self._was_active = False
        self._born = time.monotonic()
        self.radius = GL.R_POP * self.ue
        P = palette()
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("프로그램 검색")
        self.edit.setFont(font(17 * self.ue, False))
        self.edit.setStyleSheet(f"QLineEdit{{background:transparent;border:none;color:{QColor(P['text']).name()};selection-background-color:#0a84ff;}}")
        self.edit.textChanged.connect(self._changed)
        self.edit.installEventFilter(self)
        self.setFocusPolicy(Qt.StrongFocus)
        self._layout()
        self.appear(110)
        self.activateWindow()
        self.edit.setFocus()
        QTimer.singleShot(1200, self._never_active)

    def _h(self, n):
        return self.PAD * 2 + self.IN_H + (n * self.ROW_H + 8 if n else 0)

    def _layout(self):
        ue = self.ue
        self.resize_content(self.W * ue, self._h(len(self.hits)) * ue)
        scr = self.ctl.screen_rect()
        cx = self.anchor.center().x()
        if self.mode == "center":
            cx, top = scr.center().x(), scr.top() + round(scr.height() * 0.30)
        elif self.mode == "top":
            cx, top = scr.center().x(), scr.top() + round(90 * ue)
        elif self.ctl.flip or self._go_below(self.anchor, scr):               # 독이 위쪽: 독 아래에서 시작해서 결과가 아래로 늘어나요
            top = self.anchor.bottom() + round(14 * ue)
        else:
            top = self.anchor.top() - round(14 * ue) - round(self._h(self.MAXR) * ue)          # 맨 윗줄(입력칸) 자리는 고정, 결과만 아래로 늘어나요
        left = M.clamp_left(cx + self.dx, self.cw, scr.left(), scr.right() + 1)
        top = max(scr.top(), min(top + self.dy, scr.bottom() + 1 - round(self._h(self.MAXR) * ue)))
        self.move(round(left) - self.sh, top - self.sh)
        self.edit.setGeometry(round(self.sh + (self.PAD + 32) * ue), round(self.sh + self.PAD * ue), round((self.W - 2 * self.PAD - 32) * ue), round(self.IN_H * ue))

    def row_rect(self, i):
        ue = self.ue
        return QRectF(self.sh + self.PAD * ue, self.sh + (self.PAD + self.IN_H + 8 + i * self.ROW_H) * ue, (self.W - 2 * self.PAD) * ue, self.ROW_H * ue)

    def _changed(self, text):
        q = text.strip()
        try:
            self.hits = list(self.find(q))[: self.MAXR] if q else []
        except Exception as exc:                                 # noqa: BLE001
            print("검색 실패:", exc)
            self.hits = []
        self.sel = 0
        self._layout()
        self.update()

    def draw(self, p, r, P):
        ue = self.ue
        # 돋보기
        c = QPointF(r.left() + (self.PAD + 14) * ue, r.top() + (self.PAD + self.IN_H / 2 - 1) * ue)
        pen = QPen(QColor(P["sub"]), 2 * ue)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, 6 * ue, 6 * ue)
        p.drawLine(QPointF(c.x() + 4.6 * ue, c.y() + 4.6 * ue), QPointF(c.x() + 9 * ue, c.y() + 9 * ue))
        for i, (name, _path) in enumerate(self.hits):
            rr = self.row_rect(i).translated(-self.sh + r.left(), -self.sh + r.top())
            on = i == self.sel
            if on:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#0a84ff"))
                p.drawRoundedRect(rr, 9 * ue, 9 * ue)
            draw_text(p, rr.adjusted(12 * ue, 0, -12 * ue, 0), name, 14 * ue, "#ffffff" if on else P["text"], False, Qt.AlignLeft | Qt.AlignVCenter)

    def eventFilter(self, obj, e):
        if obj is self.edit and e.type() == QEvent.KeyPress:
            k = e.key()
            if k == Qt.Key_Escape:
                self.close_now()
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self.run(self.sel)
                return True
            if k in (Qt.Key_Down, Qt.Key_Tab) and self.hits:
                self.sel = (self.sel + 1) % len(self.hits)
                self.update()
                return True
            if k in (Qt.Key_Up, Qt.Key_Backtab) and self.hits:
                self.sel = (self.sel - 1) % len(self.hits)
                self.update()
                return True
        return super().eventFilter(obj, e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            for i in range(len(self.hits)):
                if self.row_rect(i).contains(e.position()):
                    self.run(i)
                    return

    def run(self, i):
        if 0 <= i < len(self.hits):
            self.launch(self.hits[i][1])
            self.close_now()

    def close_now(self):
        if self.closing:
            return
        self.closing = True
        self.disappear(110)
        QTimer.singleShot(160, self._finish)

    def _finish(self):
        self.hide()
        self.deleteLater()
        if self.on_closed:
            self.on_closed()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.closing:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active:
                QTimer.singleShot(60, self._maybe_close)
        super().changeEvent(e)

    def _never_active(self):
        if not self._was_active and not self.closing:
            self.close_now()

    def _maybe_close(self):
        if self.closing or self.isActiveWindow():
            return
        if time.monotonic() - self._born < 0.5:
            self.activateWindow()
            return
        self.close_now()


# ───────────────────────── 마스터 볼륨 창 ─────────────────────────
class VolumePopup(GlassPopup):
    """상태 막대의 소리 칸을 누르면 그 위에 뜨는 볼륨 창. 맨 위는 마스터 볼륨(스피커 단추 = 음소거 켜기/끄기),
    그 아래는 소리를 내는 앱마다 따로 조절하는 막대. 막대를 누르거나 끌면 조절, 휠은 5%씩. 다른 곳을 누르면 닫혀요."""
    focusable = True
    W, H0, PAD, ROW, MAX_APPS = 320.0, 76.0, 16.0, 34.0, 6

    def __init__(self, ctl, anchor, vol, muted, on_volume=None, on_mute=None, on_closed=None, on_app=None, apps=None):
        super().__init__(ctl)
        self.anchor, self.on_volume, self.on_mute, self.on_closed, self.on_app = anchor, on_volume, on_mute, on_closed, on_app
        self.vol, self.muted = int(vol), bool(muted)
        self.apps = []                                   # [[이름, 퍼센트], ...]
        self.drag = None                                 # None · -1(마스터) · 앱 번호
        self.closing = False
        self._was_active = False
        self._born = time.monotonic()
        self.radius = GL.R_POP * self.ue
        self._set_apps(apps or [])
        self.resize_content(self.W * self.ue, self.total_h() * self.ue)
        self.place_above(anchor, 12)
        self.setFocusPolicy(Qt.StrongFocus)
        self.appear(110)
        self.activateWindow()
        QTimer.singleShot(1200, self._never_active)

    # 크기·자리
    def total_h(self):
        n = len(self.apps)
        return self.H0 + (10 + self.ROW * n if n else 0) + 6

    def icon_rect(self):
        ue, c = self.ue, self.content_rect()
        return QRectF(c.left() + self.PAD * ue, c.top() + (44 - 11) * ue, 26 * ue, 22 * ue)

    def track(self, i=-1):
        """i=-1 마스터, 아니면 앱 번호. (왼쪽 x, 오른쪽 x, 가운데 y)"""
        ue, c = self.ue, self.content_rect()
        if i < 0:
            return c.left() + (self.PAD + 40) * ue, c.right() - (self.PAD + 50) * ue, c.top() + 44 * ue
        top = c.top() + (self.H0 + 10) * ue
        return c.left() + (self.PAD + 104) * ue, c.right() - (self.PAD + 50) * ue, top + (self.ROW * i + self.ROW / 2) * ue

    def _set_apps(self, apps):
        seen, out = set(), []
        for it in apps:
            name, pct = it[0], int(it[1])
            if name and name not in seen:
                seen.add(name)
                out.append([name, pct])
        out.sort(key=lambda x: x[0].lower())
        self.apps = out[: self.MAX_APPS]

    def set_apps(self, apps):
        """소리를 내는 앱 목록 갱신 (끌고 있는 동안에는 값을 건드리지 않아요)."""
        if isinstance(self.drag, int) and self.drag >= 0:
            return
        old = [x[0] for x in self.apps]
        before = [list(x) for x in self.apps]
        self._set_apps(apps)
        if [x[0] for x in self.apps] != old:
            self.resize_content(self.W * self.ue, self.total_h() * self.ue)
            self.place_above(self.anchor, 12)
            self.update()
        elif self.apps != before:
            self.update()

    def set_state(self, vol, muted):
        vol, muted = int(vol), bool(muted)
        if (vol, muted) != (self.vol, self.muted) and self.drag != -1:
            self.vol, self.muted = vol, muted
            self.update()

    def _bar(self, p, left, right, cy, pct, dim, txt):
        ue = self.ue
        h = 6 * ue
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(txt.red(), txt.green(), txt.blue(), 45))
        p.drawRoundedRect(QRectF(left, cy - h / 2, right - left, h), h / 2, h / 2)
        frac = 0.0 if pct < 0 else max(0, min(100, pct)) / 100.0
        p.setBrush(QColor(txt.red(), txt.green(), txt.blue(), 70) if dim else QColor("#0a84ff"))
        p.drawRoundedRect(QRectF(left, cy - h / 2, (right - left) * frac, h), h / 2, h / 2)
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(QColor(0, 0, 0, 50), 1))
        p.drawEllipse(QPointF(left + (right - left) * frac, cy), 8 * ue, 8 * ue)

    def draw(self, p, r, P):
        ue = self.ue
        txt = QColor(P["text"])
        soft = QColor(txt.red(), txt.green(), txt.blue(), 150)
        draw_text(p, QRectF(r.left() + self.PAD * ue, r.top() + 8 * ue, r.width() - 2 * self.PAD * ue, 20 * ue), "마스터 볼륨", 13 * ue,
                  soft, False, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
        StatusBar._speaker_icon(p, self.icon_rect(), self.vol, self.muted, txt)
        left, right, cy = self.track()
        self._bar(p, left, right, cy, self.vol, self.muted, txt)
        label = "--" if self.vol < 0 else ("0%" if self.muted else f"{self.vol}%")
        draw_text(p, QRectF(right + 10 * ue, cy - 12 * ue, 44 * ue, 24 * ue), label, 14 * ue, txt, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)
        if self.apps:
            y = r.top() + (self.H0 + 3) * ue
            p.setPen(QPen(QColor(txt.red(), txt.green(), txt.blue(), 40), 1))
            p.drawLine(QPointF(r.left() + self.PAD * ue, y), QPointF(r.right() - self.PAD * ue, y))
        for i, (name, pct) in enumerate(self.apps):
            left, right, cy = self.track(i)
            draw_text(p, QRectF(r.left() + self.PAD * ue, cy - 12 * ue, 96 * ue, 24 * ue), name, 13 * ue, txt, False, Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            self._bar(p, left, right, cy, pct, False, txt)
            draw_text(p, QRectF(right + 10 * ue, cy - 12 * ue, 44 * ue, 24 * ue), f"{pct}%", 13 * ue, soft, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)

    # 마우스·키
    def _pct_at(self, x, i=-1):
        left, right, _ = self.track(i)
        return int(round(max(0.0, min(1.0, (x - left) / max(1.0, right - left))) * 100))

    def _set(self, pct, i=-1):
        if i < 0:
            self.vol = pct
            self.muted = False if pct > 0 else self.muted
            if self.on_volume:
                self.on_volume(pct)
        elif i < len(self.apps):
            self.apps[i][1] = pct
            if self.on_app:
                self.on_app(self.apps[i][0], pct)
        self.update()

    def _hit(self, pos):
        """누른 자리가 어느 막대인지: -1 마스터, 0.. 앱, None 없음."""
        ue = self.ue
        left, right, cy = self.track()
        if left - 12 * ue <= pos.x() <= right + 12 * ue and abs(pos.y() - cy) <= 16 * ue:
            return -1
        for i in range(len(self.apps)):
            left, right, cy = self.track(i)
            if left - 12 * ue <= pos.x() <= right + 12 * ue and abs(pos.y() - cy) <= self.ROW / 2 * ue:
                return i
        return None

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        pos = e.position()
        if self.icon_rect().adjusted(-3 * self.ue, -4 * self.ue, 3 * self.ue, 4 * self.ue).contains(pos):
            if self.on_mute:
                self.on_mute()
            return
        h = self._hit(pos)
        if h is not None:
            self.drag = h
            self._set(self._pct_at(pos.x(), h), h)

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            self._set(self._pct_at(e.position().x(), self.drag), self.drag)

    def mouseReleaseEvent(self, e):
        self.drag = None

    def wheelEvent(self, e):
        step = 5 if e.angleDelta().y() > 0 else -5
        h = self._hit(e.position())
        if h is None:                                    # 막대 밖에서 돌리면 마스터
            h = -1
        cur = self.vol if h < 0 else (self.apps[h][1] if h < len(self.apps) else -1)
        if cur >= 0:
            self._set(max(0, min(100, cur + step)), h)
        e.accept()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            self.close_now()
        elif k in (Qt.Key_Left, Qt.Key_Down) and self.vol >= 0:
            self._set(max(0, self.vol - 5))
        elif k in (Qt.Key_Right, Qt.Key_Up) and self.vol >= 0:
            self._set(min(100, self.vol + 5))
        elif k == Qt.Key_M and self.on_mute:
            self.on_mute()

    # 닫기 (계산기와 같은 방식: 다른 창을 누르면 닫혀요)
    def close_now(self):
        if self.closing:
            return
        self.closing = True
        self.disappear(110)
        QTimer.singleShot(160, self._finish)

    def _finish(self):
        self.hide()
        self.deleteLater()
        if self.on_closed:
            self.on_closed()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.closing:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active:
                QTimer.singleShot(60, self._maybe_close)
        super().changeEvent(e)

    def _never_active(self):
        if not self._was_active and not self.closing:
            self.close_now()

    def _maybe_close(self):
        if self.closing or self.isActiveWindow():
            return
        if time.monotonic() - self._born < 0.5:
            self.activateWindow()
            return
        self.close_now()


# ───────────────────────── 상태 막대 ─────────────────────────
class StatusBar(GlassPopup):
    """화면 오른쪽 아래의 작은 막대: 날씨(현재 기온), 장치 배터리(가장 낮은 값), 소리. 작업 표시줄을 숨기면 사라지는 날씨·볼륨·배터리 표시를 대신해요.
    소리 칸: 누르면 마스터 볼륨 창이 열리고(음소거 켜기/끄기·음량 조절), 마우스 휠로 5%씩 조절. 배터리 자세한 내용은 오른쪽 아래 모서리에 마우스를 올리면 뜨는 배터리 팝업을 써요."""
    H, PAD, GAP = 40.0, 8.0, 2.0
    ICON_W, MIN_W, TRAY_W = 38.0, 54.0, 30.0                       # 아이콘 칸 너비, 칸 최소 너비, 트레이 단추 너비 (단위)

    def __init__(self, ctl, on_mute=None, on_volume=None, on_open_volume=None, on_open_music=None, on_tray=None, on_battery=None):
        super().__init__(ctl)
        self.on_mute, self.on_volume, self.on_open_volume = on_mute, on_volume, on_open_volume
        self.on_open_music, self.on_tray, self.on_battery = on_open_music, on_tray, on_battery
        self.tray = True
        self._press = None
        self.ue_last = 0.0
        self.batt, self.vol, self.muted = None, -1, False          # 배터리 % (없으면 None), 음량 % (모르면 -1), 음소거
        self.wx = None                                             # 날씨 (기온, 상태) — 아직 못 받았으면 None
        self.radius = min(GL.R_POP, self.H / 2.0) * self.ue
        self.tws = [self.MIN_W, self.MIN_W, self.MIN_W]
        self.relayout()

    def labels(self):
        """칸마다 지금 보이는 글자 (칸 너비를 글자 길이에 맞추려고)."""
        return ["날씨 --" if self.wx is None else f"{self.wx[0]}°",
                "--" if self.batt is None else f"{self.batt}%",
                "--" if self.vol < 0 else ("음소거" if self.muted else f"{self.vol}%")]

    def _calc_widths(self):
        ue = self.ue
        px = round(14 * ue)
        w = [max(self.MIN_W, self.ICON_W + text_w(t, px) / max(ue, 0.01) + 6) for t in self.labels()]
        if self.tray:
            w.append(self.TRAY_W)
        return w

    def set_tray(self, on):
        on = bool(on)
        if on != self.tray:
            self.tray = on
            self.relayout()
            self.update()

    def relayout(self):
        ue = self.ue
        self.radius = min(GL.R_POP, self.H / 2.0) * ue
        self.tws = self._calc_widths()
        self.resize_content((self.PAD * 2 + sum(self.tws) + self.GAP * (len(self.tws) - 1)) * ue, self.H * ue)

    def set_spacing(self, gap, pad):
        gap, pad = float(gap), float(pad)
        if (gap, pad) != (self.GAP, self.PAD):
            self.GAP, self.PAD = gap, pad
            self.relayout()
            self.update()

    def _refit(self):
        if [round(a, 1) for a in self._calc_widths()] != [round(a, 1) for a in self.tws]:
            self.relayout()
            try:
                self.ctl.place_status()
            except Exception:                                      # noqa: BLE001
                pass

    def tile(self, i):
        ue = self.ue
        x = self.PAD + sum(self.tws[:i]) + i * self.GAP
        return QRectF(self.sh + x * ue, self.sh + 4 * ue, self.tws[i] * ue, (self.H - 8) * ue)

    def set_state(self, batt, vol, muted):
        if (batt, vol, bool(muted)) != (self.batt, self.vol, self.muted):
            self.batt, self.vol, self.muted = batt, vol, bool(muted)
            self._refit()
            self.update()

    def set_weather(self, wx):
        if wx != self.wx:
            self.wx = wx
            self._refit()
            self.update()

    def draw(self, p, r, P):
        ue = self.ue
        txt = QColor(P["text"])
        # 날씨 칸
        tw = self.tile(0).translated(-self.sh + r.left(), -self.sh + r.top())
        if self.wx is not None:
            draw_weather_icon(p, self.wx[1], tw.left() + 20 * ue, tw.center().y(), 22 * ue)
            draw_text(p, tw.adjusted(38 * ue, 0, 0, 0), f"{self.wx[0]}°", 14 * ue, txt, False, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
        else:
            draw_text(p, tw.adjusted(8 * ue, 0, 0, 0), "날씨 --", 13 * ue, QColor(txt.red(), txt.green(), txt.blue(), 140), False, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
        # 배터리 칸
        t0 = self.tile(1).translated(-self.sh + r.left(), -self.sh + r.top())
        low = self.batt is not None and self.batt <= 20
        self._battery_icon(p, QRectF(t0.left() + 8 * ue, t0.center().y() - 6 * ue, 24 * ue, 12 * ue), self.batt, low, txt)
        draw_text(p, t0.adjusted(38 * ue, 0, 0, 0), "--" if self.batt is None else f"{self.batt}%", 14 * ue, QColor("#ff9f0a") if low else txt, False, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
        # 소리 칸
        t1 = self.tile(2).translated(-self.sh + r.left(), -self.sh + r.top())
        self._speaker_icon(p, QRectF(t1.left() + 8 * ue, t1.center().y() - 9 * ue, 22 * ue, 18 * ue), self.vol, self.muted, txt)
        label = "--" if self.vol < 0 else ("음소거" if self.muted else f"{self.vol}%")
        draw_text(p, t1.adjusted(38 * ue, 0, 0, 0), label, 14 * ue, txt, False, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
        if self.tray and len(self.tws) > 3:                            # 트레이(숨겨진 아이콘) 단추: ^
            t3 = self.tile(3).translated(-self.sh + r.left(), -self.sh + r.top())
            c = t3.center()
            p.setPen(QPen(txt, 1.8 * ue, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPolyline([QPointF(c.x() - 5 * ue, c.y() + 2.4 * ue), QPointF(c.x(), c.y() - 2.6 * ue), QPointF(c.x() + 5 * ue, c.y() + 2.4 * ue)])

    @staticmethod
    def _battery_icon(p, r, pct, low, col):
        ue = r.height() / 12.0
        pen = QPen(col, 1.4 * ue)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        body = QRectF(r.left(), r.top(), r.width() - 3 * ue, r.height())
        p.drawRoundedRect(body, 3 * ue, 3 * ue)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(QRectF(body.right() + 1 * ue, r.center().y() - 2.5 * ue, 2 * ue, 5 * ue), 1 * ue, 1 * ue)
        if pct is not None:
            w = max(1.5 * ue, (body.width() - 4 * ue) * max(0, min(100, pct)) / 100.0)
            p.setBrush(QColor("#ff9f0a") if low else QColor("#30d158"))
            p.drawRoundedRect(QRectF(body.left() + 2 * ue, body.top() + 2 * ue, w, body.height() - 4 * ue), 1.5 * ue, 1.5 * ue)

    @staticmethod
    def _speaker_icon(p, r, vol, muted, col):
        u = r.height() / 18.0
        cy = r.center().y()
        x = r.left()
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawPolygon(QPolygonF([QPointF(x, cy - 3.5 * u), QPointF(x + 4 * u, cy - 3.5 * u), QPointF(x + 9 * u, cy - 8 * u),
                                 QPointF(x + 9 * u, cy + 8 * u), QPointF(x + 4 * u, cy + 3.5 * u), QPointF(x, cy + 3.5 * u)]))
        pen = QPen(col, 1.6 * u)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if muted or vol == 0:
            p.drawLine(QPointF(x + 12 * u, cy - 4 * u), QPointF(x + 18 * u, cy + 4 * u))
            p.drawLine(QPointF(x + 18 * u, cy - 4 * u), QPointF(x + 12 * u, cy + 4 * u))
        else:
            waves = 1 if vol < 34 else (2 if vol < 67 else 3)
            for i in range(waves):
                rr = (4 + 3 * i) * u
                p.drawArc(QRectF(x + 9 * u - rr + 2 * u, cy - rr, rr * 2, rr * 2), -45 * 16, 90 * 16)

    def _tile_at(self, pos):
        for i in (2, 3):
            if i < len(self.tws) and self.tile(i).contains(pos):
                return i
        return None

    def mousePressEvent(self, e):
        pos = e.position()
        if e.button() == Qt.RightButton:
            if self._tile_at(pos) == 2 and self.on_open_volume:
                self.on_open_volume()                       # 소리 칸 오른쪽 클릭: 마스터 볼륨 창 (음소거는 그 창의 스피커 단추)
            else:
                self.ctl.status_context(e.globalPosition())  # 그 밖의 자리: 상태 막대 메뉴 (설정)
            return
        if e.button() == Qt.LeftButton:
            self._press = {"g": e.globalPosition(), "moved": False}

    def mouseMoveEvent(self, e):
        pr = self._press
        if pr is not None and e.buttons() & Qt.LeftButton:
            gp = e.globalPosition()
            if not pr["moved"]:
                d = gp - pr["g"]
                if math.hypot(d.x(), d.y()) > 8 * self.ue + 1 and self.ctl.move_begin(pr["g"], "status"):      # 막대를 끌면 옮겨져요
                    pr["moved"] = True
            if pr["moved"]:
                self.ctl.move_to(gp)
            return
        self.setCursor(Qt.PointingHandCursor if self._tile_at(e.position()) is not None else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        pr, self._press = self._press, None
        if pr is None or e.button() != Qt.LeftButton:
            return
        if pr["moved"]:
            self.ctl.move_end()
            return
        t = self._tile_at(e.position())
        if t == 2:                                          # 소리 칸 왼쪽 클릭: 음악 조절 창
            if self.on_open_music:
                self.on_open_music()
            elif self.on_open_volume:
                self.on_open_volume()
            elif self.on_mute:
                self.on_mute()
        elif t == 1 and self.on_battery:                    # 배터리 칸: 배터리 위젯(블루투스 기기 배터리)
            self.on_battery()
        elif t == 3 and self.on_tray:
            self.on_tray()

    def wheelEvent(self, e):
        if self.on_volume and self.vol >= 0 and self.tile(2).contains(e.position()):
            step = 5 if e.angleDelta().y() > 0 else -5
            self.on_volume(max(0, min(100, self.vol + step)))
            e.accept()


# ───────────────────────── 음악 조절 창 ─────────────────────────
class MusicPopup(VolumePopup):
    """상태 막대의 소리 칸을 왼쪽 클릭하면 뜨는 음악 조절 창: 앨범 그림, 제목·가수, 진행 막대, 이전·재생/멈춤·다음.
    닫는 방식은 볼륨 창과 같아요 (다른 곳을 누르거나 Esc). 재생 정보가 없으면 음악 앱 열기 단추가 나와요."""
    W, H = 352.0, 150.0
    ART_W, ART_H = 120.0, 67.5                    # 유튜브 썸네일 비율 16:9

    def __init__(self, ctl, anchor, on_closed=None):
        GlassPopup.__init__(self, ctl)
        self.anchor, self.on_closed = anchor, on_closed
        self.info, self._thumb, self._pm, self._sig = {}, None, None, None
        self.hot = None
        self._mq_t0 = time.monotonic()                       # 제목 흐르기 시작 시각 (곡이 바뀌면 처음부터)
        self._mq_on = False                                  # 지금 글자가 흐르는 중인가
        self._mq_rect = QRectF()
        self._mq = QTimer(self)
        self._mq.setInterval(33)
        self._mq.timeout.connect(self._mq_tick)
        self.closing = False
        self._was_active = False
        self._born = time.monotonic()
        self.radius = GL.R_POP * self.ue
        self.resize_content(self.W * self.ue, self.H * self.ue)
        self.place_above(anchor, 12)
        self.setFocusPolicy(Qt.StrongFocus)
        self.appear(110)
        self.activateWindow()
        QTimer.singleShot(1200, self._never_active)

    def set_info(self, info, thumb):
        info = dict(info or {})
        sig = (info.get("title"), info.get("artist"), bool(info.get("playing")), int(info.get("pos") or 0), id(thumb))
        if sig == self._sig:
            return
        self._sig = sig
        if (info.get("title"), info.get("artist")) != (self.info.get("title"), self.info.get("artist")):
            self._mq_t0 = time.monotonic()
        self.info = info
        if thumb is not self._thumb:
            self._thumb = thumb
            self._pm = None
            if thumb:
                pm = QPixmap()
                if pm.loadFromData(bytes(thumb)) and pm.width() > 0 and pm.height() > 0:
                    self._pm = self._compose(pm)
        self.update()

    @staticmethod
    def _compose(pm):
        """어떤 그림이든 16:9 썸네일 모양(512x288)으로 만들어요. 이미 16:9 에 가까우면 그대로 맞추고, 정사각형 같은 그림은 흐린 배경 위에 가운데 놓아요 (잘리지 않아요)."""
        W, H = 512, 288
        out = QPixmap(W, H)
        out.fill(QColor(0, 0, 0))
        q = QPainter(out)
        q.setRenderHint(QPainter.SmoothPixmapTransform, True)
        ratio = pm.width() / pm.height()
        if abs(ratio - 16 / 9) < 0.06:
            q.drawPixmap(QRectF(0, 0, W, H), pm, QRectF(pm.rect()))
        else:
            small = pm.scaled(32, 18, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            back = small.scaled(W, H, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            q.drawPixmap(QRectF(0, 0, W, H), back, QRectF((back.width() - W) / 2.0, (back.height() - H) / 2.0, W, H))
            q.fillRect(0, 0, W, H, QColor(0, 0, 0, 80))
            fit = pm.scaled(W, H, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            q.drawPixmap((W - fit.width()) // 2, (H - fit.height()) // 2, fit)
        q.end()
        return out

    def _mq_tick(self):
        """긴 제목·가수가 흐르는 동안만 그 자리를 다시 그려요 (흐르지 않으면 타이머를 멈춰요)."""
        if not self._mq_on or self.closing or not self.isVisible():
            self._mq.stop()
            return
        self.update(self._mq_rect.toAlignedRect())

    def btns(self):
        ue, c = self.ue, self.content_rect()
        cy = c.top() + 124 * ue
        mid = c.center().x()
        return {"prev": QRectF(mid - 70 * ue, cy - 18 * ue, 36 * ue, 36 * ue), "play": QRectF(mid - 22 * ue, cy - 22 * ue, 44 * ue, 44 * ue),
                "next": QRectF(mid + 34 * ue, cy - 18 * ue, 36 * ue, 36 * ue)}

    @staticmethod
    def _fmt(sec):
        sec = int(max(0, sec or 0))
        return f"{sec // 60}:{sec % 60:02d}"

    def draw(self, p, r, P):
        ue = self.ue
        txt = QColor(P["text"])
        soft = QColor(txt.red(), txt.green(), txt.blue(), 150)
        has = bool(self.info.get("title"))
        art = QRectF(r.left() + 16 * ue, r.top() + 16 * ue, self.ART_W * ue, self.ART_H * ue)
        if self._pm is not None:
            clip = QPainterPath()
            clip.addRoundedRect(art, 10 * ue, 10 * ue)
            p.save()
            p.setClipPath(clip)
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawPixmap(art, self._pm, QRectF(self._pm.rect()))
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 36), 1.0 * ue))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(art.adjusted(0.5, 0.5, -0.5, -0.5), 10 * ue, 10 * ue)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(P["card"])
            p.drawRoundedRect(art, 10 * ue, 10 * ue)
            draw_text(p, art, "♪", 26 * ue, soft, False, Qt.AlignCenter, elide=False)
        tx = QRectF(art.right() + 12 * ue, r.top() + 18 * ue, r.right() - art.right() - 28 * ue, 22 * ue)
        conf = self.ctl.conf()
        speed = {"slow": 18.0, "normal": 28.0, "fast": 42.0}.get(conf.get("music_marquee_speed", "normal"), 28.0) * ue
        on = bool(conf.get("music_marquee", True))
        t = time.monotonic() - self._mq_t0
        m1 = draw_marquee(p, tx, self.info.get("title") if has else "재생 중인 음악이 없어요", 14 * ue, txt, t, True, on, speed)
        m2 = draw_marquee(p, tx.translated(0, 24 * ue), (self.info.get("artist") or "") if has else "아래 단추로 음악 앱을 열어요", 12 * ue, soft, t, False, on, speed)
        self._mq_rect = tx.united(tx.translated(0, 24 * ue)).adjusted(-2, -2, 2, 2)
        self._mq_on = bool(m1 or m2)
        if self._mq_on and not self._mq.isActive():
            self._mq.start()
        pos, dur = self.info.get("pos"), self.info.get("dur")
        by = r.top() + 98 * ue
        left, right = r.left() + 16 * ue + 30 * ue, r.right() - 16 * ue - 30 * ue
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(txt.red(), txt.green(), txt.blue(), 45))
        p.drawRoundedRect(QRectF(left, by - 2 * ue, right - left, 4 * ue), 2 * ue, 2 * ue)
        if pos is not None and dur:
            p.setBrush(QColor("#0a84ff"))
            p.drawRoundedRect(QRectF(left, by - 2 * ue, (right - left) * max(0.0, min(1.0, pos / dur)), 4 * ue), 2 * ue, 2 * ue)
            draw_text(p, QRectF(r.left() + 12 * ue, by - 9 * ue, 34 * ue, 18 * ue), self._fmt(pos), 10.5 * ue, soft, False, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
            draw_text(p, QRectF(r.right() - 46 * ue, by - 9 * ue, 34 * ue, 18 * ue), self._fmt(dur), 10.5 * ue, soft, False, Qt.AlignRight | Qt.AlignVCenter, elide=False)
        b = self.btns()
        for name in ("prev", "next"):
            rc = b[name]
            if self.hot == name:
                p.setPen(Qt.NoPen)
                p.setBrush(P["card_hot"])
                p.drawEllipse(rc)
            c = rc.center()
            sgn = -1 if name == "prev" else 1
            p.setPen(Qt.NoPen)
            p.setBrush(txt if has else soft)
            tri = QPolygonF([QPointF(c.x() - sgn * 7 * ue, c.y() - 7 * ue), QPointF(c.x() - sgn * 7 * ue, c.y() + 7 * ue), QPointF(c.x() + sgn * 3 * ue, c.y())])
            p.drawPolygon(tri)
            p.drawRect(QRectF(c.x() + sgn * 4.5 * ue - 1.2 * ue, c.y() - 7 * ue, 2.4 * ue, 14 * ue))
        rc = b["play"]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0a84ff") if self.hot != "play" else QColor("#3b9cff"))
        p.drawEllipse(rc)
        c = rc.center()
        p.setBrush(QColor("white"))
        if has and self.info.get("playing"):
            p.drawRoundedRect(QRectF(c.x() - 7 * ue, c.y() - 8 * ue, 5 * ue, 16 * ue), 1.5 * ue, 1.5 * ue)
            p.drawRoundedRect(QRectF(c.x() + 2 * ue, c.y() - 8 * ue, 5 * ue, 16 * ue), 1.5 * ue, 1.5 * ue)
        else:
            p.drawPolygon(QPolygonF([QPointF(c.x() - 5 * ue, c.y() - 9 * ue), QPointF(c.x() - 5 * ue, c.y() + 9 * ue), QPointF(c.x() + 9 * ue, c.y())]))

    def _btn_at(self, pos):
        for k, rc in self.btns().items():
            if rc.adjusted(-4 * self.ue, -4 * self.ue, 4 * self.ue, 4 * self.ue).contains(pos):
                return k
        return None

    def _act(self, name):
        main = self.ctl.main
        if not self.info.get("title"):                       # 재생 정보가 없으면 음악 앱을 열어요
            main.launch_music()
            return
        if name == "play":
            media.send_media_key(media.VK_MEDIA_PLAY_PAUSE)
            self.info["playing"] = not self.info.get("playing")
            self._sig = None
            self.update()
        else:
            main.music_cmd(name)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            k = self._btn_at(e.position())
            if k:
                self._act(k)

    def mouseMoveEvent(self, e):
        k = self._btn_at(e.position())
        if k != self.hot:
            self.hot = k
            self.setCursor(Qt.PointingHandCursor if k else Qt.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, e):
        pass

    def wheelEvent(self, e):
        step = 5 if e.angleDelta().y() > 0 else -5
        main = self.ctl.main
        pct = main.vstate[0]
        if pct >= 0:
            main.vol.set_percent(max(0, min(100, pct + step)))
        e.accept()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            self.close_now()
        elif k == Qt.Key_Space and self.info.get("title"):
            self._act("play")
        elif k == Qt.Key_Left:
            self._act("prev")
        elif k == Qt.Key_Right:
            self._act("next")
