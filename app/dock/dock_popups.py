"""독에서 뜨는 작은 창들: 이름표(TipLabel), 열린 창 미리보기(PreviewPanel), 다운로드 최근 파일(DownloadStrip),
서랍(DrawerPanel), 계산기(CalcPopup). 모두 둥근 반투명 판(GlassPopup) 위에 그려요."""
import math
import time

from PySide6.QtCore import QEvent, QPointF, QPropertyAnimation, QRect, QRectF, QEasingCurve, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

import dock_model as M
from dock_view import palette
from setwindow import paint_shadow
from theme import T
from vbase import draw_text, font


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
        self.radius = 16.0
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.finished.connect(self._faded)
        self.setWindowOpacity(0.0)

    @property
    def ue(self):
        return self.ctl.ue

    @property
    def sh(self):
        return max(10, round(18 * self.ctl.ue))

    # --- 크기·자리 ---
    def resize_content(self, w, h):
        self.cw, self.ch = max(20, int(w)), max(20, int(h))
        self.resize(self.cw + 2 * self.sh, self.ch + 2 * self.sh)

    def content_rect(self):
        return QRectF(self.sh, self.sh, self.cw, self.ch)

    def rect_global(self):
        return QRect(self.x() + self.sh, self.y() + self.sh, self.cw, self.ch)

    def place_above(self, anchor, gap=None, scr=None):
        """anchor(화면 좌표 사각형) 위에 가운데 맞춰 놓되 화면 안으로 맞춰요."""
        scr = scr or self.ctl.screen_rect()
        gap = round((gap if gap is not None else 10) * self.ue)
        left = M.clamp_left(anchor.center().x(), self.cw, scr.left(), scr.right() + 1)
        self.move(round(left) - self.sh, round(anchor.top() - gap - self.ch) - self.sh)

    def place_below(self, anchor, gap=None, scr=None):
        scr = scr or self.ctl.screen_rect()
        gap = round((gap if gap is not None else 10) * self.ue)
        left = M.clamp_left(anchor.center().x(), self.cw, scr.left(), scr.right() + 1)
        self.move(round(left) - self.sh, round(anchor.bottom() + gap) - self.sh)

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
        P = palette()
        r = r or self.content_rect()
        radius = self.radius if radius is None else radius
        paint_shadow(p, r, radius, self.sh * 0.95, T.shadow / 255.0 * 0.7, self.sh * 0.2)
        path = QPainterPath()
        path.addRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        p.fillPath(path, color or P["popup"])
        p.setPen(QPen(P["popup_edge"], 1))
        p.drawPath(path)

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
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def show_text(self, text, anchor, gap=8):
        self.text = text
        ue = self.ue
        w = QFontMetrics(font(11 * ue, True)).horizontalAdvance(text) + 18 * ue
        self.resize_content(w, 25 * ue)
        self.radius = 8 * ue
        self.place_above(anchor, gap)
        self.appear(90)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.content_rect()
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        p.fillPath(path, QColor(24, 25, 34, 238))
        draw_text(p, r, self.text, 11 * self.ue, "#ffffff", True, Qt.AlignCenter, elide=False)
        p.end()


# ───────────────────────── 열린 창 미리보기 ─────────────────────────
class PreviewPanel(GlassPopup):
    CARD_H, PAD, GAP_, THUMB_H = 122.0, 8.0, 8.0, 86.0

    def __init__(self, ctl):
        super().__init__(ctl)
        self.wins, self.key, self.name, self.path = [], None, "", ""
        self.thumbs = {}                                    # hwnd → QPixmap
        self.hot = None                                     # (카드 번호, 닫기 단추 위인가)
        self.tw = 168.0

    def show_windows(self, key, name, path, wins, anchor):
        ue = self.ue
        self.key, self.name, self.path, self.wins = key, name, path, list(wins)
        self.radius = 16 * ue
        self.thumbs = {w["hwnd"]: self.thumbs[w["hwnd"]] for w in self.wins if w["hwnd"] in self.thumbs}
        scr = self.ctl.screen_rect()
        n = max(1, len(self.wins))
        self.tw = max(96.0, min(168.0, math.floor((scr.width() - 20 - 16 * ue) / ue / n) - 8))
        self.resize_content((n * (self.tw + self.GAP_) + self.GAP_) * ue, (self.CARD_H + 2 * self.PAD - 8) * ue + 8 * ue)
        self.hot = None
        self.place_above(anchor, 14)
        self.appear(100)
        self.update()

    def set_thumb(self, hwnd, pm):
        self.thumbs[hwnd] = pm
        self.update()

    def card_rect(self, i):
        ue = self.ue
        x = self.sh + (self.GAP_ + i * (self.tw + self.GAP_)) * ue
        return QRectF(x, self.sh + self.PAD * ue, self.tw * ue, self.CARD_H * ue)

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
            tr = QRectF(c.left() + 6 * ue, c.top() + 30 * ue, c.width() - 12 * ue, self.THUMB_H * ue)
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
                p.restore()
            else:
                draw_text(p, tr, "최소화됨" if w.get("minimized") else "미리보기 없음", 10.5 * ue, P["sub"], False, Qt.AlignCenter)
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
        self.radius = 18 * ue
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
    def __init__(self, ctl):
        super().__init__(ctl)
        self.entries = []
        self.hot = None
        self.press = None
        self.drag_over = False                              # 독의 아이콘을 끌어서 이 위에 올려 둔 상태

    def show_entries(self, entries, anchor_x, top):
        """top = 서랍 윗변(화면 좌표). 아이콘 한 줄 + 아래 한 줄(이름·안내)."""
        ue = self.ue
        self.radius = 16 * ue
        self.entries = list(entries)
        n = max(1, len(self.entries))
        self.resize_content(max(190.0, 12 + n * (34 + 10) - 10 + 12) * ue if self.entries else 210 * ue, 66 * ue)
        scr = self.ctl.screen_rect()
        left = M.clamp_left(anchor_x, self.cw, scr.left(), scr.right() + 1)
        self.move(round(left) - self.sh, round(top) - self.sh)
        self.hot = None
        self.appear(100)
        self.update()

    def cell(self, i):
        ue = self.ue
        total = len(self.entries) * (34 + 10) - 10
        x0 = (self.cw / ue - total) / 2
        return QRectF(self.sh + (x0 + i * 44) * ue, self.sh + 9 * ue, 34 * ue, 34 * ue)

    def draw(self, p, r, P):
        ue = self.ue
        if self.drag_over:
            p.setPen(QPen(P["accent"], 2 * ue))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), self.radius, self.radius)
        label = "여기에 놓으면 서랍에 들어가요" if self.drag_over else ("서랍이 비었어요. 독의 아이콘을 여기로 끌어 놓으세요" if not self.entries else "")
        for i, e in enumerate(self.entries):
            c = self.cell(i)
            if self.hot == i:
                p.setPen(Qt.NoPen)
                p.setBrush(P["card_hot"])
                p.drawRoundedRect(c.adjusted(-5 * ue, -4 * ue, 5 * ue, 4 * ue), 10 * ue, 10 * ue)
                label = e["name"]
            pm = self.ctl.bank.big(e["id"], e["name"], e["path"], max(16, round(M.IC * ue * M.MAG[0] * self.ctl.dpr)))
            p.drawPixmap(c, pm, QRectF(pm.rect()))
        draw_text(p, QRectF(r.left() + 8 * ue, r.bottom() - 22 * ue, r.width() - 16 * ue, 16 * ue), label or "끌어서 독으로 옮길 수 있어요", 10.5 * ue, P["sub"], False, Qt.AlignCenter)

    def _hit(self, pos):
        for i in range(len(self.entries)):
            if self.cell(i).adjusted(-5 * self.ue, -4 * self.ue, 5 * self.ue, 4 * self.ue).contains(pos):
                return i
        return None

    def mouseMoveEvent(self, e):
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
            self.update()

    def mousePressEvent(self, e):
        h = self._hit(e.position())
        if e.button() == Qt.RightButton and h is not None:
            self.ctl.drawer_context(self.entries[h], e.globalPosition())
        elif e.button() == Qt.LeftButton and h is not None:
            self.press = {"i": h, "g": e.globalPosition()}

    def mouseReleaseEvent(self, e):
        pr, self.press = self.press, None
        if pr is None:
            return
        if pr.get("drag"):
            self.ctl.drag_end(e.globalPosition())
        elif e.button() == Qt.LeftButton and self._hit(e.position()) == pr["i"]:
            self.ctl.launch_entry(self.entries[pr["i"]])

    def leaveEvent(self, e):
        if self.press is None:
            self.hot = None
            self.update()
        super().leaveEvent(e)


# ───────────────────────── 계산기 ─────────────────────────
class CalcPopup(GlassPopup):
    focusable = True
    ROWS = (("AC", "±", "%", "÷"), ("7", "8", "9", "×"), ("4", "5", "6", "−"), ("1", "2", "3", "+"), ("0", ".", "="))
    W, H, BW, BH, BG, PAD = 296.0, 364.0, 62.0, 46.0, 8.0, 12.0

    def __init__(self, ctl, anchor, on_closed=None):
        super().__init__(ctl)
        self.calc = M.Calc()
        self.on_closed = on_closed
        self.pressed = None
        self.closing = False
        self._was_active = False
        self._born = time.monotonic()
        self.radius = 20 * self.ue
        self.resize_content(self.W * self.ue, self.H * self.ue)
        self.place_above(anchor, 14)
        self.setFocusPolicy(Qt.StrongFocus)
        self.appear(110)
        self.activateWindow()
        QTimer.singleShot(1200, self._never_active)

    def key_rect(self, row, col, k):
        ue = self.ue
        x = self.sh + (self.PAD + col * (self.BW + self.BG)) * ue
        y = self.sh + (self.PAD + 76 + row * (self.BH + self.BG)) * ue
        w = (self.BW * 2 + self.BG if k == "0" else self.BW) * ue
        return QRectF(x, y, w, self.BH * ue)

    def keys(self):
        for ri, row in enumerate(self.ROWS):
            col = 0
            for k in row:
                yield k, self.key_rect(ri, col, k)
                col += 2 if k == "0" else 1

    def draw(self, p, r, P):
        ue = self.ue
        disp = self.calc.disp
        px = 36 * ue
        fm = QFontMetrics(font(px, False))
        while fm.horizontalAdvance(disp) > r.width() - 2 * self.PAD * ue - 8 and px > 16 * ue:
            px -= 2 * ue
            fm = QFontMetrics(font(px, False))
        draw_text(p, QRectF(r.left() + self.PAD * ue, r.top() + self.PAD * ue + 4 * ue, r.width() - 2 * self.PAD * ue, 60 * ue), disp, px, P["text"], False, Qt.AlignRight | Qt.AlignBottom, elide=False)
        for k, kr in self.keys():
            op = k in ("÷", "×", "−", "+", "=")
            fn = k in ("AC", "±", "%")
            if op:
                bg = QColor("#0a84ff")
            elif fn:
                bg = QColor(255, 255, 255, 72) if T.dark else QColor(0, 0, 0, 36)
            else:
                bg = QColor(255, 255, 255, 36) if T.dark else QColor(0, 0, 0, 18)
            if self.pressed == k:
                bg = bg.lighter(135)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(kr, self.BH / 2 * ue, self.BH / 2 * ue)
            col = "#ffffff" if op else P["text"]
            if k == "0":
                draw_text(p, kr.adjusted(19 * ue, 0, 0, 0), k, 19 * ue, col, False, Qt.AlignLeft | Qt.AlignVCenter, elide=False)
            else:
                draw_text(p, kr, k, 19 * ue, col, False, Qt.AlignCenter, elide=False)

    def _key_at(self, pos):
        for k, kr in self.keys():
            if kr.contains(pos):
                return k
        return None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            k = self._key_at(e.position())
            if k:
                self.pressed = k
                self.calc.press(k)
                self.update()

    def mouseReleaseEvent(self, e):
        self.pressed = None
        self.update()

    def keyPressEvent(self, e):
        t = e.text()
        key = e.key()
        if key == Qt.Key_Escape:
            self.close_now()
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            self.calc.press("=")
        elif key == Qt.Key_Backspace:
            self.calc.press("⌫")
        elif key == Qt.Key_Delete or t in ("c", "C"):
            self.calc.press("AC")
        elif t and (t.isdigit() or t in ".+-*/x=%"):
            self.calc.press("×" if t == "x" else t)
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
