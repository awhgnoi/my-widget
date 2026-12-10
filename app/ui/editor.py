"""배치 편집 화면: 화면 전체를 어둡게 덮고 격자 위에서 박스를 끌어 옮기고 크기를 바꿔요. 오른쪽 위 '저장'으로 저장해요."""
import copy
import math
import time

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

import anim as ANIM
import layout_store as LS
from common import make_font
from geometry import cell_rect
from theme import T


class EditOverlay(QWidget):
    def __init__(self, ctl, name):
        super().__init__()
        self.ctl, self.name = ctl, name
        self.geo = ctl.geo
        self.sets = {n: copy.deepcopy(ctl.layouts[n]) for n in ("simple", "full")}
        self.tmps = {"simple": {}, "full": {}}   # (페이지, 박스) -> 화면 좌표 QRect  (임시 배치, 저장 안 됨)
        self.cur = 0
        self.vis = {}                            # (세트, 페이지, 박스) -> 지금 화면에 보이는 위치 (늘어나는 애니메이션용)
        self.vlast = time.monotonic()
        self.vtimer = QTimer(self)
        self.vtimer.setTimerType(Qt.PreciseTimer)
        self.vtimer.timeout.connect(self.vtick)
        self.drag = None
        self.hover = (None, None)
        self.msg = ""
        self.setMouseTracking(True)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(self.geo.screen.geometry())
        self.bar = None
        from settings_gallery import GalleryPanel
        self.gal = GalleryPanel(ctl, self)
        self.gal.hide()
        self.del_btn = QPushButton("삭제", self)       # 현재 페이지 삭제 (격자 오른쪽 위)
        self.del_btn.setStyleSheet("QPushButton{color:white;background:#e5484d;border:none;border-radius:15px;font-weight:bold;font-size:18px;padding:9px 24px;}"
                                   "QPushButton:hover{background:#ff5a5f;}QPushButton:disabled{background:rgba(229,72,77,90);color:rgba(255,255,255,140);}")
        self.del_btn.clicked.connect(self.del_page)
        self.save_btn = QPushButton("저장", self)      # 삭제 오른쪽의 파란 저장 버튼: 간편·전체 배치를 모두 저장하고 닫아요
        self.save_btn.setStyleSheet("QPushButton{color:white;background:#0a84ff;border:none;border-radius:15px;font-weight:bold;font-size:18px;padding:9px 27px;}"
                                    "QPushButton:hover{background:#2b95ff;}")
        self.save_btn.clicked.connect(self.finish)
        self.build_bar()

    @property
    def pages(self):
        return self.sets[self.name]

    @property
    def tmp(self):
        return self.tmps[self.name]

    def switch_set(self, name):
        self.name, self.cur, self.drag = name, 0, None
        self.build_bar()
        self.update()

    # --- 도구 막대 ---
    BAR_STYLE = ("QFrame{background:rgba(30,30,34,235);border-radius:21px;}"
                 "QPushButton{color:white;background:rgba(255,255,255,30);border:none;border-radius:14px;padding:9px 18px;font-size:18px;}"
                 "QPushButton:hover{background:rgba(255,255,255,60);}"
                 "QPushButton:disabled{color:rgba(255,255,255,70);background:rgba(255,255,255,12);}"
                 "QLabel{color:white;font-size:18px;}")

    def build_bar(self):
        if self.bar is not None:              # 도구 막대는 매번 새로 만들어요 (예전 것은 바로 치워요)
            self.bar.hide()
            self.bar.setParent(None)
            self.bar.deleteLater()
        self.bar = QFrame(self)
        self.bar.setStyleSheet(self.BAR_STYLE)
        lay = QVBoxLayout(self.bar)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(14)
        r1, r2 = QHBoxLayout(), QHBoxLayout()
        title = QLabel("위치 설정")
        title.setStyleSheet("font-weight:bold;font-size:22px;color:white;")
        r1.addWidget(title)
        r1.addSpacing(15)
        for i in range(len(self.pages)):
            b = QPushButton(f"{i + 1}페이지")
            if i == self.cur:
                b.setStyleSheet("background:rgba(80,140,255,200);")
            b.clicked.connect(lambda _=False, i=i: self.go(i))
            r1.addWidget(b)
        if len(self.pages) < LS.MAXP:
            b = QPushButton("+")
            b.clicked.connect(self.add_page)
            r1.addWidget(b)
        r1.addStretch(1)
        cancel = QPushButton("취소")
        cancel.clicked.connect(self.close)
        r1.addWidget(cancel)
        lay.addLayout(r1)
        r2.addWidget(QLabel("박스 추가:"))
        have = self.pages[self.cur]
        for wid in LS.IDS:                   # 이미 있는 박스도 칸을 유지한 채 흐리게 보여요 (목록이 움직이지 않게)
            b = QPushButton(LS.NAMES[wid])
            b.setEnabled(wid not in have)
            b.clicked.connect(lambda _=False, wid=wid: self.add_box(wid))
            r2.addWidget(b)
        r2.addStretch(1)
        lay.addLayout(r2)
        self.msg_label = QLabel(self.msg or "상자를 끌어 옮기고, 오른쪽 아래 모서리로 크기를 바꿔요. 격자 밖에 놓으면 임시 배치예요. 끝나면 오른쪽 위 '저장'을 누르세요.")
        self.msg_label.setStyleSheet("color:rgba(255,255,255,170);font-size:18px;")
        self.msg_label.setWordWrap(True)
        lay.addWidget(self.msg_label)
        sg = self.geo.screen.geometry()
        sw = sg.width()
        gw0 = LS.COLS * (self.geo.cw + self.geo.g) - self.geo.g
        room = sw - gw0 - 80                                               # 박스 격자를 가리지 않는 쪽의 가로 여유
        wide = room >= 900
        self.bar.setMaximumWidth(min(1500, room) if wide else 1000)
        self.bar.adjustSize()
        bx = 24 if getattr(self.geo, "side", "right") != "left" else max(24, self.geo.x0 + gw0 + 40)
        by = 40                                                            # 화면 맨 위에서 띄움
        self.bar.move(bx, by)
        self.bar.show()
        self.place_gallery(wide, bx, by)
        self.del_btn.setEnabled(len(self.pages) > 1)
        self.del_btn.setText("삭제")
        self.del_btn.adjustSize()
        self.save_btn.adjustSize()
        gw = LS.COLS * (self.geo.cw + self.geo.g) - self.geo.g
        y = max(4, self.geo.y0 - self.del_btn.height() - 6)
        self.save_btn.move(self.geo.x0 + gw - self.save_btn.width(), y)
        self.del_btn.move(self.save_btn.x() - 8 - self.del_btn.width(), y)

    def place_gallery(self, wide, bx, by):
        """도구 막대 아래에 크기별 모양 목록을 둬요 (가로 여유가 모자라면 숨겨요)."""
        if not wide:
            self.gal.hide()
            return
        top = by + self.bar.height() + 16
        self.gal.setGeometry(bx, top, self.bar.width(), max(200, self.height() - top - 24))
        self.gal.show()
        self.gal.raise_()
        self.bar.raise_()
        if not self.gal.done:
            QTimer.singleShot(30, self.gal.render)

    def say(self, text):
        self.msg = text
        self.msg_label.setText(text)

    def go(self, i):
        self.cur, self.drag = i, None
        self.build_bar()
        self.update()

    def add_page(self):
        if len(self.pages) < LS.MAXP:
            self.pages.append({})
            self.go(len(self.pages) - 1)

    def del_page(self):
        if len(self.pages) > 1:
            gone = self.cur
            del self.pages[gone]
            # 임시 배치는 페이지 번호로 기억하니, 지운 페이지 것은 버리고 뒤 페이지 것은 번호를 하나씩 당겨요
            self.tmps[self.name] = {((k[0] - 1 if k[0] > gone else k[0]), k[1]): v for k, v in self.tmp.items() if k[0] != gone}
            self.go(min(self.cur, len(self.pages) - 1))

    def add_box(self, wid, page=None):
        pg = self.cur if page is None else page
        if wid in self.pages[pg]:
            self.say(f"{pg + 1}페이지에는 이미 같은 박스가 있어요.")
            return
        w, h = LS.DEFAULT_SIZE[wid]
        spot = LS.find_free(self.pages[pg], self.tmp_ids(pg), wid, w, h)
        if spot is None:
            self.say("자리가 모자라요. 다른 박스를 줄이거나 지우고 다시 해 주세요.")
            return
        self.pages[pg][wid] = spot
        self.msg = ""
        if pg == self.cur:
            self.build_bar()
        self.update()

    def tmp_ids(self, pg=None):
        pg = self.cur if pg is None else pg
        return {k[1] for k in self.tmp if k[0] == pg}

    # --- 그리기 ---
    def px(self, b):
        return cell_rect(self.geo, b["c"], b["r"], b["w"], b["h"])

    def preview(self, wid, size):
        """그 크기에서 위젯이 실제로 어떻게 보이는지 그려 둔 그림 (같은 크기는 다시 쓰려고 기억해 둬요)."""
        key = (wid, size.width(), size.height())
        cache = self.__dict__.setdefault("_pv", {})
        if key not in cache:
            host = QWidget()
            card = self.ctl.make_card(wid, host)
            if wid == "weather":
                self.ctl.update_weather()
            card.setGeometry(0, 0, size.width(), size.height())
            card.layout().activate()
            pm = QPixmap(size)
            pm.fill(Qt.transparent)
            card.render(pm, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
            self.ctl.views[wid] = [v for v in self.ctl.views[wid] if v is not card.view]
            card.deleteLater()
            host.deleteLater()
            cache[key] = pm
            if len(cache) > 60:
                cache.pop(next(iter(cache)))
        return cache[key]

    def box_rect(self, wid):
        if (self.cur, wid) in self.tmp:
            return self.tmp[(self.cur, wid)]
        return self.px(self.pages[self.cur][wid])

    def shown_rect(self, wid):
        """화면에 그리는 박스 위치. 크기·자리가 바뀌면 이전 모양에서 새 모양으로 부드럽게 늘어나요 (이 박스의 실제 칸은 box_rect)."""
        key = (self.name, self.cur, wid)
        target = QRectF(self.box_rect(wid))
        ms = int(self.ctl.cfg.get("resize_anim_ms", 220))
        now = self.vis.get(key)
        if ms <= 0 or now is None or (self.cur, wid) in self.tmp:
            self.vis[key] = target
            return target.toRect()
        if now != target:
            if not self.vtimer.isActive():
                self.vlast = time.monotonic()
                self.vtimer.setInterval(ANIM.interval_ms())
                self.vtimer.start()
        return now.toRect()

    def vtick(self):
        now_t = time.monotonic()
        dt, self.vlast = now_t - self.vlast, now_t
        ms = max(1, int(self.ctl.cfg.get("resize_anim_ms", 220)))
        f = 1 - math.exp(-dt * 1000 / (ms / 3.5))                    # 시간 기준으로 움직여서 갱신 속도와 상관없이 같은 길이예요
        moving = False
        for key, cur in list(self.vis.items()):
            name, pg, wid = key
            if name != self.name or pg != self.cur or wid not in self.pages[self.cur] or (pg, wid) in self.tmp:
                continue
            tgt = QRectF(self.box_rect(wid))
            if cur == tgt:
                continue
            dx = [tgt.x() - cur.x(), tgt.y() - cur.y(), tgt.width() - cur.width(), tgt.height() - cur.height()]
            if max(abs(v) for v in dx) < 0.6:
                self.vis[key] = tgt
            else:
                self.vis[key] = QRectF(cur.x() + dx[0] * f, cur.y() + dx[1] * f, cur.width() + dx[2] * f, cur.height() + dx[3] * f)
                moving = True
        if not moving:
            self.vtimer.stop()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(0, 0, 0, 120))
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(Qt.NoBrush)
        for c in range(LS.COLS):
            for r in range(LS.ROWS):
                p.drawRoundedRect(cell_rect(self.geo, c, r, 1, 1), 8, 8)
        if self.drag and self.drag.get("preview"):
            pv = self.drag["preview"]
            p.setPen(QPen(QColor(255, 255, 255, 200), 2, Qt.DashLine))
            p.drawRoundedRect(self.px(pv), 14, 14)
        for wid, b in self.pages[self.cur].items():
            r = self.shown_rect(wid)
            tgt_size = self.box_rect(wid).size()
            tmp = (self.cur, wid) in self.tmp
            active = (self.drag and self.drag["id"] == wid) or self.hover[0] == wid
            if active:                                      # 올려 둔/잡은 상자는 테두리가 빛나요
                glow = QColor(255, 255, 255)
                for width, alpha in ((14, 25), (9, 55), (5, 110)):
                    glow.setAlpha(alpha)
                    p.setPen(QPen(glow, width))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(QRectF(r), 16, 16)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(30, 32, 40, 235))
            p.drawRoundedRect(QRectF(r), 24 * self.geo.scale, 24 * self.geo.scale)       # 뒤가 비쳐 글자가 안 읽히지 않게 바탕을 깔아요
            p.setOpacity(0.55 if tmp else 1.0)
            p.drawPixmap(r, self.preview(wid, tgt_size))               # 늘어나는 동안은 최종 모양을 늘려서 보여줘요
            p.setOpacity(1.0)
            p.setPen(QPen(QColor(255, 255, 255, 255 if active else 150), 2.5 if active else 1.5, Qt.DashLine if tmp else Qt.SolidLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(r), 24 * self.geo.scale, 24 * self.geo.scale)
            tag = f"{LS.NAMES[wid]} {b['w']}*{b['h']}" + (" · 임시" if tmp else "")
            p.setFont(make_font(max(10, int(11 * self.geo.scale)), True))
            tw = p.fontMetrics().horizontalAdvance(tag) + 16
            tr = QRectF(r.center().x() - tw / 2, r.bottom() - 22 * self.geo.scale, tw, 18 * self.geo.scale)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 170))
            p.drawRoundedRect(tr, tr.height() / 2, tr.height() / 2)
            p.setPen(QColor("white"))
            p.drawText(tr, Qt.AlignCenter, tag)
            # 지우기 배지, 크기 조절 손잡이
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(40, 40, 44, 230))
            p.drawEllipse(r.topLeft() + QPoint(2, 2), 11, 11)
            p.setPen(QPen(QColor("white"), 2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(r.topLeft() + QPoint(-3, 2), r.topLeft() + QPoint(7, 2))
            if wid not in LS.FIXED:
                big = (self.hover == (wid, "resize")) or (self.drag and self.drag["id"] == wid and self.drag["what"] == "resize")
                p.setPen(QPen(QColor(255, 255, 255, 255 if big else 230), 5 if big else 3, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(QRectF(r.right() - 24, r.bottom() - 24, 22, 22), 270 * 16, 90 * 16)

    # --- 마우스 ---
    def hit(self, pos):
        for wid in reversed(list(self.pages[self.cur])):
            r = self.box_rect(wid)
            if (pos - (r.topLeft() + QPoint(2, 2))).manhattanLength() <= 16:
                return wid, "remove"
            if wid not in LS.FIXED and QRect(r.right() - 26, r.bottom() - 26, 28, 28).contains(pos):
                return wid, "resize"
            if r.contains(pos):
                return wid, "move"
        return None, None

    def cell_at(self, x, y):
        return round((x - self.geo.x0) / (self.geo.cw + self.geo.g)), round((y - self.geo.y0) / (self.geo.rh + self.geo.g))

    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        wid, what = self.hit(pos)
        if e.button() == Qt.RightButton:
            self.menu(wid, e.globalPosition().toPoint())
            return
        if wid is None:
            return
        if what == "remove":
            del self.pages[self.cur][wid]
            self.tmp.pop((self.cur, wid), None)
            self.build_bar()
            self.update()
            return
        r = self.box_rect(wid)
        self.drag = {"id": wid, "what": what, "off": pos - r.topLeft(), "start": QRect(r), "rect": QRect(r), "preview": None}

    def mouseMoveEvent(self, e):
        d = self.drag
        pos = e.position().toPoint()
        if not d:
            h = self.hit(pos)
            if h != self.hover:
                self.hover = h
                self.setCursor({"resize": Qt.SizeFDiagCursor, "move": Qt.OpenHandCursor, "remove": Qt.PointingHandCursor}.get(h[1], Qt.ArrowCursor))
                self.update()
            return
        wid, b = d["id"], self.pages[self.cur][d["id"]]
        if d["what"] == "move":
            r = QRect(d["rect"])
            r.moveTopLeft(pos - d["off"])
            d["rect"] = r
            self.tmp[(self.cur, wid)] = r
            gx0, gy0 = self.geo.x0, self.geo.y0
            gw = LS.COLS * (self.geo.cw + self.geo.g)
            gh = LS.ROWS * (self.geo.rh + self.geo.g)
            inside = QRect(gx0, gy0, gw, gh).contains(r.center())
            d["preview"] = None
            if inside:
                c, rr = self.cell_at(r.x(), r.y())
                c, rr = max(0, min(LS.COLS - b["w"], c)), max(0, min(LS.ROWS - b["h"], rr))
                res = LS.resolve(self.pages[self.cur], self.tmp_ids() - {wid}, wid, {"c": c, "r": rr, "w": b["w"], "h": b["h"]})
                if res is not None:
                    d["preview"] = res[wid]
        else:
            r0 = self.px(b)
            w = round((pos.x() - r0.x() + self.geo.g) / (self.geo.cw + self.geo.g))
            h = round((pos.y() - r0.y() + self.geo.g) / (self.geo.rh + self.geo.g))
            mw, mh = LS.min_size(wid)
            w, h = min(LS.COLS - b["c"], max(mw, w)), min(LS.ROWS - b["r"], max(mh, h))
            if (w, h) != (b["w"], b["h"]):
                res = LS.resolve(self.pages[self.cur], self.tmp_ids(), wid, {"c": b["c"], "r": b["r"], "w": w, "h": h})
                if res is not None:
                    self.pages[self.cur] = res
        self.update()

    def mouseReleaseEvent(self, e):
        d, self.drag = self.drag, None
        if not d:
            return
        wid = d["id"]
        if d["what"] == "move":
            if d["preview"]:
                res = LS.resolve(self.pages[self.cur], self.tmp_ids() - {wid}, wid, d["preview"])
                if res is not None:
                    self.pages[self.cur] = res
                    self.tmp.pop((self.cur, wid), None)
            else:
                gw = LS.COLS * (self.geo.cw + self.geo.g)
                gh = LS.ROWS * (self.geo.rh + self.geo.g)
                if QRect(self.geo.x0, self.geo.y0, gw, gh).contains(d["rect"].center()):
                    self.tmp.pop((self.cur, wid), None)         # 격자 안인데 자리가 없으면 원래대로
                    self.say("그 자리에는 놓을 수 없어요 (칸이 모자라요).")
                    b = self.pages[self.cur][wid]
                    taken = any(LS.hit(b, o) for k, o in self.pages[self.cur].items() if k != wid and k not in self.tmp_ids())
                    if taken:                                    # 임시로 밖에 있던 박스는 원래 자리를 다른 박스가 차지했을 수 있어요
                        spot = LS.find_free(self.pages[self.cur], self.tmp_ids(), wid, b["w"], b["h"], 0)
                        if spot is not None:
                            self.pages[self.cur][wid] = spot
                            self.say("원래 자리가 차 있어서 빈자리로 옮겼어요.")
                        else:
                            self.tmp[(self.cur, wid)] = QRect(d["rect"])
                            self.say("자리가 없어서 임시 배치로 남겨 뒀어요. 다른 박스를 줄이거나 지워 주세요.")
        self.update()

    def wheelEvent(self, e):
        self.go(max(0, min(len(self.pages) - 1, self.cur + (-1 if e.angleDelta().y() > 0 else 1))))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close()

    def menu(self, wid, gpos):
        m = QMenu(self)
        if wid:
            b = self.pages[self.cur][wid]
            sm = m.addMenu("크기")
            for w, h in LS.preset_sizes(wid):
                a = sm.addAction(f"{w}*{h}")
                a.setData(("size", w, h))
            if wid not in LS.FIXED:
                m.addAction("크기 직접 입력…").setData(("custom",))
            cm = m.addMenu("다른 페이지에 복사")
            for i in range(len(self.pages)):
                if i != self.cur and wid not in self.pages[i]:
                    cm.addAction(f"{i + 1}페이지").setData(("copy", i))
            cm.setEnabled(not cm.isEmpty())
            m.addAction("이 박스 지우기").setData(("remove",))
            m.addSeparator()
        if len(self.pages) < LS.MAXP:
            m.addAction("페이지 추가").setData(("addpage",))
        if len(self.pages) > 1:
            m.addAction(f"{self.cur + 1}페이지 삭제").setData(("delpage",))
        act = m.exec(gpos)
        if not act:
            return
        k = act.data()
        if k[0] == "size":
            b = self.pages[self.cur][wid]
            res = LS.resolve(self.pages[self.cur], self.tmp_ids(), wid, {"c": min(b["c"], LS.COLS - k[1]), "r": b["r"], "w": k[1], "h": k[2]})
            if res is None:
                self.say("그 크기는 자리가 모자라요.")
            else:
                self.pages[self.cur] = res
        elif k[0] == "custom":
            text, ok = QInputDialog.getText(self, "크기 직접 입력", f"가로x세로 (가로 2~{LS.COLS}, 세로 2~{LS.ROWS}) 예: 3x4", text="2x2")
            if ok:
                try:
                    w, h = [int(x) for x in text.lower().replace("*", "x").split("x")]
                    b = self.pages[self.cur][wid]
                    assert LS.min_size(wid)[0] <= w <= LS.COLS and LS.min_size(wid)[1] <= h <= LS.ROWS
                    res = LS.resolve(self.pages[self.cur], self.tmp_ids(), wid, {"c": min(b["c"], LS.COLS - w), "r": min(b["r"], LS.ROWS - h), "w": w, "h": h})
                    if res is None:
                        self.say("그 크기는 자리가 모자라요.")
                    else:
                        self.pages[self.cur] = res
                except Exception:
                    self.say("크기를 '가로x세로' 로 적어 주세요. 예: 3x4")
        elif k[0] == "copy":
            self.add_box(wid, k[1])
        elif k[0] == "remove":
            del self.pages[self.cur][wid]
            self.tmp.pop((self.cur, wid), None)
            self.build_bar()
        elif k[0] == "addpage":
            self.add_page()
        elif k[0] == "delpage":
            self.del_page()
        self.update()

    def settle(self):
        """저장 전에 임시로 밖에 둔 박스를 정리해요: 원래 자리가 비어 있으면 그대로, 다른 박스가 차지했으면 빈자리로 옮겨요."""
        for name in self.sets:
            for i, page in enumerate(self.sets[name]):
                low = {k[1] for k in self.tmps[name] if k[0] == i}
                self.sets[name][i] = LS.fix_overlaps(page, low)

    def finish(self):
        self.settle()
        self.ctl.save_layouts(self.sets)               # 간편·전체 모두 저장, 임시 배치(tmp)는 버려져요
        self.close()

    def closeEvent(self, e):
        self.ctl.edit_closed()
        super().closeEvent(e)
