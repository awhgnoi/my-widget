"""블루투스 배터리 박스와 프로그램 바로가기 박스."""
import colorsys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QMenu, QToolTip

from common import find_shortcut, open_target, resolve_icon
from theme import T
from vbase import BaseView, css_color, device_kind, draw_device_icon, draw_ring, draw_text


# ───────────────────────── 블루투스 ─────────────────────────
class BluetoothView(BaseView):
    """윈도우에 등록된 블루투스 기기 + 로지텍 기기의 배터리. 배터리를 알려 주지 않는 기기는 '배터리 정보 없음'."""

    def __init__(self, hide=()):
        super().__init__()
        self.hide = [x.lower() for x in hide if x.strip()]
        self.found = []
        self.note = ""
        self.checked = False
        self.on_setup = None

    def set_devices(self, devices, note=""):
        self.found, self.note, self.checked = devices, note, True
        self.update()

    def items(self):
        hide = self.hide + [str(x).lower() for x in (self.opt("hide") or []) if str(x).strip()]
        return [(d["name"], d.get("battery")) for d in self.found
                if not any(h in d["name"].lower() for h in hide)]

    def low(self):
        return int(self.opt("low_threshold", 20) or 20)

    def level_color(self, v):
        return QColor(T.sun) if v <= self.low() else QColor(T.accent)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:                 # 왼쪽 클릭에서만 동작해요 (오른쪽 클릭은 메뉴로 넘겨요)
            e.ignore()
            return
        if self.hit_at(self.lpos(e)) == "setup":
            if self.on_setup:
                self.on_setup()
        else:
            e.ignore()

    def mouseMoveEvent(self, e):
        self.update_cursor(self.hit_at(self.lpos(e)))

    def _empty(self, p, rect):
        """보여 줄 기기가 없으면 안내 글 없이 비워 둬요."""

    def _mini(self, p, cx, cy, name, lv, r=14.0):
        draw_ring(p, cx, cy, r, (lv or 0) / 100.0, self.level_color(lv) if lv is not None else T.text3, 3.4, dim=lv is None)
        draw_device_icon(p, device_kind(name), cx, cy, r * 1.15, T.text_hi if lv is not None else T.text3)

    def paintEvent(self, _):
        p = self.begin()
        try:
            w, h = self.lw, self.lh
            items = self.items()
            if h < 100:                                              # 2*1 이하: 원형 게이지만 (기기 아이콘 + 퍼센트)
                if not items:
                    self._empty(p, QRectF(0, 0, w, h))
                    return
                n = min(len(items), 6 if w >= 400 else 4 if w >= 180 else 3)
                cw = w / n
                r = min(cw * 0.36, h * 0.3, 24.0)
                for i, (name, lv) in enumerate(items[:n]):
                    cx = cw * i + cw / 2
                    self._mini(p, cx, h / 2 - 9, name, lv, r)
                    draw_text(p, QRectF(cw * i, h / 2 + r - 5, cw, 16), f"{lv}%" if lv is not None else "–", 11.5,
                              T.text if lv is not None else T.text3, True, Qt.AlignCenter, elide=False)
                return
            reserve = 0                                              # 2*2 이상: 줄마다 아이콘·이름·막대·퍼센트
            draw_text(p, QRectF(0, 0, w * 0.6, 18), "배터리", 12, T.text_hi, True)
            sr = QRectF(w - 80, 0, 80, 18)
            draw_text(p, sr, "설정 ›", 11, T.accent_text, False, Qt.AlignRight | Qt.AlignVCenter)
            self.add_hit(sr, "setup")
            if not items:
                self._empty(p, QRectF(0, 22, w, 26))
            avail = h - 22 - reserve
            n = len(items)
            rh = max(28.0, min(40.0, avail / n)) if n else 34.0
            rows = max(0, int(avail // rh))
            for i, (name, lv) in enumerate(items[:rows]):
                y = 22 + i * rh
                draw_device_icon(p, device_kind(name), 12, y + rh / 2, 20, T.text_mid)
                two = rh >= 36 and lv is None
                draw_text(p, QRectF(30, y + (2 if two else 0), w - 30 - 96, rh / 2 + 2 if two else rh), name, 13, T.text, True,
                          Qt.AlignLeft | (Qt.AlignBottom if two else Qt.AlignVCenter))
                if two:
                    draw_text(p, QRectF(30, y + rh / 2 + 3, w - 30 - 96, 14), "배터리 정보 없음", 10, T.text3)
                bx = w - 92
                p.setPen(Qt.NoPen)
                p.setBrush(T.track2)
                p.drawRoundedRect(QRectF(bx, y + rh / 2 - 2, 44, 4), 2, 2)
                if lv is not None:
                    p.setBrush(self.level_color(lv))
                    p.drawRoundedRect(QRectF(bx, y + rh / 2 - 2, max(4.0, 44 * lv / 100.0), 4), 2, 2)
                draw_text(p, QRectF(w - 44, y, 44, rh), f"{lv}%" if lv is not None else "–", 13 if lv is not None else 12,
                          T.text if lv is not None else T.text3, True, Qt.AlignRight | Qt.AlignVCenter, elide=False)
        finally:
            p.end()


# ───────────────────────── 프로그램 바로가기 ─────────────────────────
def tile_color(name):
    """아이콘을 못 찾았을 때 쓰는 이름 기반 색 (같은 이름은 늘 같은 색)."""
    h = sum(ord(c) * (i + 3) for i, c in enumerate(name)) % 360
    r, g, b = colorsys.hls_to_rgb(h / 360.0, 0.5, 0.62)
    return QColor(int(r * 255), int(g * 255), int(b * 255))


class AppsView(BaseView):
    """프로그램 바로가기. 칸 크기와 개수에 맞춰 아이콘 크기가 자동으로 정해져요. 다 못 넣으면 '+n' 으로 묶어요."""
    SIZES = (72, 64, 56, 52, 48, 44, 40, 36, 32, 28)
    GAPX, GAPY = 18.0, 20.0                      # 아이콘 사이 가로·세로 여백

    def __init__(self, apps):
        super().__init__()
        self.apps = list(apps)
        self.icons = [resolve_icon(a) for a in self.apps]
        self.hover = None
        self.press = self.drag = None                  # 누른 아이콘 / 끌고 있는 중인 아이콘
        self.on_reorder = None                         # (이전 번호, 새 번호, 이 화면) -> 설정에 저장 (controller 가 연결)

    def shown_apps(self):
        n = int(self.opt("count", 0) or 0)
        idx = list(range(len(self.apps)))
        return idx[:n] if n > 0 else idx

    def fit(self, w, h, n):
        """(크기, 열, 줄, 이름 표시, 보이는 개수) — 모두 들어가는 가장 큰 크기를 찾아요."""
        gx, gy = self.GAPX, self.GAPY
        names = bool(self.opt("names", True))
        sizes = list(self.SIZES) + ([24, 20] if self.opt("overflow", "menu") == "shrink" else [])
        best = None
        for s in sizes:
            label = 13.0 if (names and s >= 40) else 0.0
            cols = int((w + gx) // (s + gx))
            rows = int((h + gy) // (s + label + gy))
            if cols < 1 or rows < 1:
                continue
            best = (s, cols, rows, label > 0)
            if cols * rows >= n:
                return best + (n,)
        if best is None:
            return (24, 1, 1, False, 1)
        s, cols, rows, lab = best
        cap = cols * rows
        return (s, cols, rows, lab, n if (self.opt("overflow", "menu") == "shrink" or n <= cap) else max(0, cap - 1))

    def layout(self):
        idx = self.shown_apps()
        w, h = self.lw, self.lh
        s, cols, rows, lab, show = self.fit(w, h, len(idx))
        gx, gy = self.GAPX, self.GAPY
        more = len(idx) - show
        slots = show + (1 if more > 0 else 0)
        per_row = min(cols, max(1, slots))
        n_rows = (slots + per_row - 1) // per_row
        row_h = s + (13.0 if lab else 0.0)
        total_w = per_row * (s + gx) - gx
        total_h = n_rows * (row_h + gy) - gy
        x0, y0 = (w - total_w) / 2, max(0.0, (h - total_h) / 2)
        rects = []
        for i in range(slots):
            r, c = divmod(i, per_row)
            rects.append(QRectF(x0 + c * (s + gx), y0 + r * (row_h + gy), s, s))
        return idx, s, lab, show, more, rects

    def _at(self, pos):
        idx, s, lab, show, more, rects = self.layout()
        for i, r in enumerate(rects):
            box = r.adjusted(-3, -3, 3, 16 if lab else 3)
            if box.contains(pos):
                return ("more",) if (more > 0 and i == show) else ("app", idx[i])
        return None

    DRAG_PX = 6.0                                # 이만큼 움직이면 '끌기'로 봐요 (그보다 작으면 그냥 클릭)

    def mouseMoveEvent(self, e):
        pos = self.lpos(e)
        if self.press is not None and (e.buttons() & Qt.LeftButton):
            if self.drag is None and (pos - self.press[1]).manhattanLength() > self.DRAG_PX:
                self.drag = {"src": self.press[0][1], "pos": pos, "dst": None}          # 끌기 시작
                QToolTip.hideText()
            if self.drag is not None:
                hit = self._at(pos)
                self.drag["pos"] = pos
                self.drag["dst"] = (hit[1] if hit[0] == "app" else len(self.apps) - 1) if hit else None
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
                return
        hit = self._at(pos)
        if hit != self.hover:
            self.hover = hit
            self.update()
        self.update_cursor(hit)
        if hit and hit[0] == "app" and not self.opt("names", True):
            QToolTip.showText(e.globalPosition().toPoint(), self.apps[hit[1]]["name"], self)

    def leaveEvent(self, _):
        if self.drag is None:
            self.hover = None
            self.update()

    def open_app(self, i):
        a = self.apps[i]
        target = (a.get("path") or "").strip() or find_shortcut([a["name"]])
        if target:
            open_target(target)

    def reorder(self, src, dst, notify=True):
        """src 번째 프로그램을 dst 번째 자리로 옮겨요. notify 면 관리자(controller)에게 알려서 설정에 저장하게 해요."""
        n = len(self.apps)
        if not (0 <= src < n and 0 <= dst < n) or src == dst:
            return False
        self.apps.insert(dst, self.apps.pop(src))
        self.icons.insert(dst, self.icons.pop(src))
        self.__dict__.pop("_pm", None)                       # 아이콘 그림 캐시는 번호로 기억해서 비워요
        self.update()
        if notify and self.on_reorder:
            self.on_reorder(src, dst, self)
        return True

    def mousePressEvent(self, e):
        hit = self._at(self.lpos(e))
        if e.button() != Qt.LeftButton or not hit:       # 왼쪽 클릭에서만 열어요 (오른쪽 클릭은 메뉴로 넘겨요)
            e.ignore()
            return
        if hit[0] == "app":
            self.press, self.drag = (hit, self.lpos(e)), None        # 떼었을 때 열거나(클릭), 움직이면 끌어서 순서를 바꿔요
            return
        idx, s, lab, show, more, rects = self.layout()
        m = QMenu(self)
        for i in idx[show:]:
            m.addAction(self.apps[i]["name"]).setData(i)
        act = m.exec(e.globalPosition().toPoint())
        if act is not None:
            self.open_app(act.data())

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self.press is None:
            e.ignore()
            return
        press, drag = self.press, self.drag
        self.press, self.drag = None, None
        if drag is not None:
            if drag["dst"] is not None:
                self.reorder(drag["src"], drag["dst"])
            self.hover = self._at(self.lpos(e))
            self.update_cursor(self.hover)
            self.update()
        elif self._at(self.lpos(e)) == press[0]:             # 같은 아이콘 위에서 뗐을 때만 열어요
            self.open_app(press[0][1])

    def icon_pm(self, k, ic, px):
        """가장 큰 원본에서 화면 픽셀 크기로 부드럽게 줄여 둬요 (작은 원본을 억지로 키우지 않아요)."""
        cache = self.__dict__.setdefault("_pm", {})
        if (k, px) not in cache:
            sizes = ic.availableSizes()
            big = max(sizes, key=lambda z: z.width()) if sizes else None
            src = ic.pixmap(big) if big else ic.pixmap(px, px)
            if src.width() > px:
                src = src.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            cache[(k, px)] = src
        return cache[(k, px)]

    def paintEvent(self, _):
        p = self.begin()
        try:
            idx, s, lab, show, more, rects = self.layout()
            a, b, _c = T.btn
            drag = self.drag

            def tile(r, k, hov, name_below=True):
                p.setPen(Qt.NoPen)
                p.setBrush(css_color(b if hov else a))
                p.drawRoundedRect(r, s * 0.27, s * 0.27)
                ic = self.icons[k]
                if ic is not None:
                    side = s * 0.68
                    pm = self.icon_pm(k, ic, int(side * self.k * self.devicePixelRatioF() + 0.5))
                    p.drawPixmap(QRectF(r.center().x() - side / 2, r.center().y() - side / 2, side, side), pm, QRectF(pm.rect()))
                else:
                    p.setBrush(tile_color(self.apps[k]["name"]))
                    p.drawRoundedRect(r.adjusted(s * .12, s * .12, -s * .12, -s * .12), s * .2, s * .2)
                    draw_text(p, r, self.apps[k]["name"][:1].upper(), max(11, s * 0.4), "#ffffff", True, Qt.AlignCenter, elide=False)
                if lab and name_below:
                    lx, rx = max(0.0, r.x() - 4), min(self.lw, r.right() + 4)          # 이름이 칸 밖으로 잘리지 않게 안쪽으로 맞춰요
                    draw_text(p, QRectF(lx, r.bottom() + 1, rx - lx, 12), self.apps[k]["name"], 9.5, T.text2, False, Qt.AlignCenter)

            for i, r in enumerate(rects):
                is_more = more > 0 and i == show
                if is_more:
                    hov = self.hover == ("more",)
                    p.setPen(Qt.NoPen)
                    p.setBrush(css_color(b if hov else a))
                    p.drawRoundedRect(r, s * 0.27, s * 0.27)
                    draw_text(p, r, f"+{more}", max(10, s * 0.32), T.text_hi, True, Qt.AlignCenter, elide=False)
                    continue
                k = idx[i]
                dim = drag is not None and k == drag["src"]
                if dim:
                    p.setOpacity(0.3)                                  # 끌고 있는 아이콘의 원래 자리는 흐리게
                tile(r, k, self.hover == ("app", k) and drag is None)
                p.setOpacity(1.0)
                if drag is not None and drag["dst"] == k and k != drag["src"]:          # 놓을 자리
                    p.setPen(QPen(QColor(T.accent), 2.0))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), s * 0.3, s * 0.3)
            if drag is not None:                                       # 손가락(마우스)을 따라다니는 아이콘
                c = drag["pos"]
                p.setOpacity(0.92)
                tile(QRectF(c.x() - s / 2, c.y() - s / 2, s, s), drag["src"], True, False)
                p.setOpacity(1.0)
        finally:
            p.end()
