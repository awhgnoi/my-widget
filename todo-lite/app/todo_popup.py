"""할 일 위젯을 누르면 그 자리에서 커지며 열리는 팝업.
 + 버튼: 새 항목 입력 (엔터 = 줄바꿈). 다른 곳을 누르거나 창이 비활성이 되면 저장하고 원래 크기로 줄어들어요.
 동그라미: 완료 체크 (취소선 + 흐린 회색). 글자를 누르면 그 항목을 고쳐요 (글을 모두 지우면 삭제)."""
import time

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QTextBlockFormat, QTextCursor, QTextOption
from PySide6.QtWidgets import QPlainTextEdit, QWidget

import glass as GL
from glass import paint_shadow
from theme import T
from vbase import font, with_alpha
from datetime import datetime, timedelta

import todo_store
from v_todo import LINE_H, draw_time_panel, draw_todo

PX = 12.5


class _Editor(QPlainTextEdit):
    def __init__(self, parent, done):
        super().__init__(parent)
        self.done = done
        self.setFrameShape(QPlainTextEdit.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapAnywhere)
        self.document().setDocumentMargin(0)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet(f"QPlainTextEdit{{background:transparent;border:none;padding:0;color:{QColor(T.text_hi).name()};"
                           f"selection-background-color:{QColor(T.accent).name()};}}")

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.done()
            return
        super().keyPressEvent(e)                       # 엔터는 줄바꿈 그대로


def default_time(now=None):
    """새 할 일의 알림 시간 기본값: 지금 시각 다음의 5분 단위 (예: 21:53 → 21:55). 필요 없으면 시간 칸의 X 로 지워요."""
    t = (now or datetime.now()).replace(second=0, microsecond=0)
    t = t + timedelta(minutes=5 - t.minute % 5)
    return t.strftime("%H:%M")


class TodoPopup(QWidget):
    def __init__(self, ctl, anchor_rect, items, on_change, add=False, on_closed=None, title="할 일", timed=True, bullet="circle",
                 place="center", tabs=None, tab=0, on_tab=None, add_date=None):
        """title/timed/bullet: 메모 창으로 쓸 때 (제목, 알림 시간 없음, 점 모양). place="above"/"below": 기준 자리 위쪽/아래쪽에 떠요 (독의 타일용).
        tabs: 여러 면을 둘 때 [{"title", "items", "on_change", "timed", "bullet"}, ...] (독의 '메모 | 할 일'). tab = 처음 보일 면, on_tab(번호) = 면을 바꿀 때 부르는 함수."""
        super().__init__()
        self.ctl, self.items, self.on_change, self.on_closed = ctl, items, on_change, on_closed
        self.add_date = add_date if todo_store.valid_date(add_date) else None      # 새 항목의 처음 날짜 (달력에서 날짜를 골라 열 때)
        self.title, self.timed, self.bullet = title, timed, bullet
        self.tabs, self.tab, self.on_tab = (list(tabs) if tabs else None), 0, on_tab
        if self.tabs:
            self.tab = max(0, min(len(self.tabs) - 1, int(tab)))
            self._apply_tab()
        self.k = ctl.geo.scale
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.sh = max(12, round(GL.SHADOW_SPREAD * self.k))
        self.pop = place in ("above", "below")                 # 독 타일에서 열릴 때: 카드에서 커지는 대신 계산기처럼 제자리에서 살짝 커지며 나타나요
        scr = ctl.geo.screen.availableGeometry()
        ar = QRect(anchor_rect)
        k = self.k
        bw = max(round(ar.width() * 1.3), round(340 * k))
        bh = max(round(ar.height() * 1.45), round(340 * k))
        bw, bh = min(bw, scr.width() - 20), min(bh, scr.height() - 20)
        bx = min(max(ar.center().x() - bw // 2, scr.left() + 8), scr.right() - 8 - bw)
        by = min(max(ar.center().y() - bh // 2, scr.top() + 8), scr.bottom() - 8 - bh)
        if place == "above":
            by = max(scr.top() + 8, min(ar.top() - round(14 * k) - bh, scr.bottom() - 8 - bh))
        elif place == "below":                                  # 독이 화면 위쪽에 있을 때: 독을 가리지 않게 아래로 열려요
            by = max(scr.top() + 8, min(ar.bottom() + round(14 * k), scr.bottom() - 8 - bh))
        self.end = QRect(bx, by, bw, bh)                       # 열린 모습 (화면 좌표)
        self.start = ar                                        # 처음 모습 = 카드 자리
        if self.pop:                                           # 독 타일은 창 바깥(독 위)에 있어서 거기서 커지면 잘려 보여요 → 독 쪽 가장자리를 붙들고 90% 에서 시작
            sw, shh = round(bw * 0.9), round(bh * 0.9)
            self.start = QRect(bx + (bw - sw) // 2, by + (bh - shh) if place == "above" else by, sw, shh)
        self.setGeometry(self.end.adjusted(-self.sh, -self.sh, self.sh, self.sh))
        self.t = 0.0
        self.edit = None                                       # (번호 또는 None=새 항목)
        self.edit_time = None                                  # 입력 중인 항목의 알림 시간 "HH:MM" 또는 None
        self.edit_date = None                                  # 입력 중인 항목의 날짜 "YYYY-MM-DD" (할 일 면에서만)
        self.ed = None
        self.closing = False
        self._was_active = False
        self._born = time.monotonic()
        self.hits, self.rects = [], {}
        if self.pop:
            self.setWindowOpacity(0.0)
        self.anim = QVariantAnimation(self)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(self._tick)
        self.anim.finished.connect(self._anim_done)
        self._add_first = add
        self.show()
        self.raise_()
        self.activateWindow()
        self._run(0.0, 1.0, 190 if self.pop else 230)
        QTimer.singleShot(1200, self._never_active)
        if add:
            QTimer.singleShot(0, lambda: self.begin_edit(None))

    def _apply_tab(self):
        t = self.tabs[self.tab]
        self.items, self.on_change = t["items"], t["on_change"]
        self.title, self.timed, self.bullet = t.get("title", ""), t.get("timed", True), t.get("bullet", "circle")

    def set_tab(self, i):
        """면 바꾸기: 입력 중인 글을 저장한 뒤 다른 면의 목록을 보여줘요."""
        if not self.tabs or i == self.tab or not (0 <= i < len(self.tabs)):
            return
        self.commit()
        self.tab = i
        self._apply_tab()
        if self.on_tab:
            self.on_tab(i)
        self.update()

    # --- 열고 닫는 애니메이션 ---
    def _run(self, a, b, ms):
        self.anim.stop()
        self.anim.setDuration(ms)
        self.anim.setStartValue(float(a))
        self.anim.setEndValue(float(b))
        self.anim.start()

    def _tick(self, v):
        self.t = float(v)
        if self.pop:
            self.setWindowOpacity(max(0.0, min(1.0, self.t * 2.4)))        # 계산기처럼 서서히 나타나고 사라져요
        self._place_editor()
        self.update()

    def _anim_done(self):
        if self.closing:
            self.hide()
            self.deleteLater()
            if self.on_closed:
                self.on_closed()

    def box(self):
        """지금 그릴 박스 (창 안 좌표): 카드 자리 -> 열린 크기."""
        a = QRectF(self.start.translated(-self.x(), -self.y()))
        b = QRectF(self.end.translated(-self.x(), -self.y()))
        t = self.t
        return QRectF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t,
                      a.width() + (b.width() - a.width()) * t, a.height() + (b.height() - a.height()) * t)

    def close_now(self):
        """저장하고 원래 자리로 줄어들어요."""
        if self.closing:
            return
        self.commit()
        self.closing = True
        self._run(self.t, 0.0, 150 if self.pop else 190)

    # --- 편집 ---
    def begin_edit(self, idx):
        self.commit()
        self.edit = idx
        text = "" if idx is None else self.items[idx]["text"]
        self.edit_time = (default_time() if self.timed else None) if idx is None else self.items[idx].get("time")
        self.edit_date = ((self.add_date or todo_store.today_str()) if idx is None else (self.items[idx].get("date") or todo_store.today_str())) if self.timed else None
        self.ed = _Editor(self, self.close_now)
        self.ed.setPlainText(text)
        self.ed.setFont(font(PX * self.k))
        self.ed.textChanged.connect(self._text_changed)
        c = self.ed.textCursor()
        c.movePosition(QTextCursor.End)
        self.ed.setTextCursor(c)
        self._fix_lines()
        self.ed.show()
        self.ed.setFocus()
        self._place_editor()
        self.update()

    def _fix_lines(self):
        if not self.ed:
            return
        self.ed.blockSignals(True)
        c = QTextCursor(self.ed.document())
        c.select(QTextCursor.Document)
        f = QTextBlockFormat()
        f.setLineHeight(LINE_H * self.k, QTextBlockFormat.FixedHeight.value if hasattr(QTextBlockFormat.FixedHeight, "value") else 2)
        c.mergeBlockFormat(f)
        self.ed.blockSignals(False)

    def _text_changed(self):
        self._fix_lines()
        self._place_editor()
        self.update()

    def commit(self):
        """입력 중인 글을 목록에 반영하고 저장해요."""
        if self.ed is None:
            return
        text = self.ed.toPlainText().strip("\n")
        idx = self.edit
        self.ed.hide()
        self.ed.deleteLater()
        self.ed, self.edit = None, None
        tm, self.edit_time = self.edit_time, None
        dt, self.edit_date = self.edit_date, None
        if idx is None:
            if text.strip():
                it = {"text": text, "done": False}
                if tm:
                    it["time"] = tm
                if dt:
                    it["date"] = dt
                self.items.append(it)
        elif 0 <= idx < len(self.items):
            if text.strip():
                it = self.items[idx]
                it["text"] = text
                if tm != it.get("time") or (dt and dt != it.get("date")):    # 시간·날짜를 바꾸면 '알림 보냄' 표시도 새로 시작해요
                    it.pop("alerted", None)
                if dt:
                    old_d = it.get("date")
                    it["date"] = dt
                    if old_d and old_d < todo_store.today_str() <= dt:      # 지난 날짜(자동 완료)의 일을 오늘·앞날로 옮기면 다시 할 일로
                        it["done"] = False
                if tm:
                    it["time"] = tm
                else:
                    it.pop("time", None)
            else:
                del self.items[idx]
        if self.timed:                                                # 날짜 → 시간 순으로 자리를 잡아요 (같은 날·시간은 넣은 순서 그대로)
            todo_store.sort_items(self.items, todo_store.today_str())
        self.on_change()
        self.update()

    def _edit_state(self):
        if self.edit is None and self.ed is None:
            return None
        return (self.edit, self.ed.toPlainText() if self.ed else "", self.edit_time, self.edit_date)

    def _place_editor(self):
        if not self.ed:
            return
        r = self.rects.get("edit")
        if r is None:
            return
        b = self.box()
        k = self.k
        self.ed.setGeometry(round(b.x() + 14 * k + r.x() * k), round(b.y() + 12 * k + r.y() * k),
                            max(10, round(r.width() * k)), max(10, round(r.height() * k) + 2))
        self.ed.verticalScrollBar().setValue(0)
        self.ed.setVisible(self.t > 0.97)

    # --- 그리기 ---
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = self.k
        b = self.box()
        rad = 24 * k
        path = QPainterPath()
        path.addRoundedRect(b.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
        if self.pop:                                           # 독에서 열린 창: 독·계산기와 같은 유리 판
            GL.paint_glass(p, b, rad, QRectF(self.rect()), self.sh / (1.0 + GL.SHADOW_DY) - 1.0, GL.panel_color(24))
        else:
            paint_shadow(p, b, rad, self.sh, T.shadow / 255.0 * 0.75 * min(1.0, self.t + 0.3), self.sh * 0.22)
            bg = QColor(T.card_bg)
            bg.setAlphaF(min(1.0, self.ctl.cfg["background_opacity"] + 0.04))
            p.fillPath(path, bg)
            hi = QLinearGradient(0, b.top(), 0, b.bottom())
            hi.setColorAt(0.0, T.card_hi)
            hi.setColorAt(0.5, with_alpha(T.card_hi, 0))
            p.fillPath(path, QBrush(hi))
            p.setPen(QPen(T.border, 1))
            p.drawPath(path)
        p.setClipPath(path)
        p.translate(b.x() + 14 * k, b.y() + 12 * k)
        p.scale(k, k)
        self.hits = []
        self.rects = {}
        w = (b.width() - 28 * k) / k
        h = (b.height() - 24 * k) / k
        # 내용은 박스가 거의 다 열린 뒤에 부드럽게 나타나요 (작은 카드와 겹쳐 보이지 않게)
        p.setOpacity(max(0.0, min(1.0, (self.t - 0.15) / 0.5)))
        end_w = (self.end.width() - 28 * k) / k
        draw_todo(p, min(w, end_w) if self.t < 1 else w, h, self.items, PX, self._edit_state(), False, self.hits, title=self.title,
                  rects=self.rects, real_editor=True, timed=self.timed, bullet=self.bullet,
                  tabs=[t["title"] for t in self.tabs] if self.tabs else None, tab_idx=self.tab)
        if self.ed is not None and self.timed:
            self.hits[:0] = []                                   # (패널 칸이 목록 칸보다 먼저 눌리도록 앞에 넣어요)
            panel = []
            draw_time_panel(p, w, h, self.edit_time, panel, self.edit_date)
            self.hits[:0] = panel
        if self.ed is not None and self.rects.get("edit") is not None:
            self._place_editor()

    def _hit(self, pos):
        k = self.k
        b = self.box()
        x, y = (pos.x() - b.x() - 14 * k) / k, (pos.y() - b.y() - 12 * k) / k
        for r, name in self.hits:
            if r.contains(QPointF(x, y)):
                return name
        return None

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or self.closing:
            return
        name = self._hit(e.position())
        if isinstance(name, tuple) and name[0] in ("th", "tm", "chip", "tclear", "dd", "dchip"):
            self.time_action(name[0], name[1])
            return
        if isinstance(name, tuple) and name[0] == "tab":
            self.set_tab(name[1])
        elif name == "add":
            self.begin_edit(None)
        elif isinstance(name, tuple) and name[0] == "check":
            self.commit()
            i = name[1]
            if 0 <= i < len(self.items):
                self.items[i]["done"] = not self.items[i]["done"]
                self.on_change()
            self.update()
        elif isinstance(name, tuple) and name[0] == "edit":
            self.begin_edit(name[1])
        elif isinstance(name, tuple) and name[0] == "panel":
            pass
        else:
            self.close_now()                                  # 목록이 아닌 빈 곳을 누르면 저장하고 원래 자리로 줄어들어요

    def time_action(self, kind, v):
        """알림 시간 바꾸기: 시(±1시간), 분(±5분), +n분(지금부터), 지우기."""
        if self.ed is None:
            return
        if kind in ("dd", "dchip"):                                    # 날짜: dd = ±1일 (가운데 누르면 오늘), dchip = 오늘로부터 n일 뒤
            today = todo_store.today_str()
            cur = self.edit_date or today
            if kind == "dchip":
                self.edit_date = todo_store.shift_date(today, int(v))
            elif int(v) == 0:
                self.edit_date = today
            else:
                self.edit_date = todo_store.shift_date(cur, int(v))
            self.update()
            return
        if kind == "tclear":
            self.edit_time = None
        elif kind == "chip":
            self.edit_time = (datetime.now() + timedelta(minutes=int(v))).strftime("%H:%M")
        else:
            h, m = (int(x) for x in self.edit_time.split(":")) if self.edit_time else (datetime.now().hour, datetime.now().minute // 5 * 5)
            if self.edit_time:
                if kind == "th":
                    h = (h + v) % 24
                else:
                    m = (m + 5 * v) % 60
            self.edit_time = f"{h:02d}:{m:02d}"
        self.update()

    def wheelEvent(self, e):
        name = self._hit(e.position())
        if isinstance(name, tuple) and name[0] in ("th", "tm", "dd"):
            self.time_action(name[0], 1 if e.angleDelta().y() > 0 else -1)
        e.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_now()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.closing:
            if self.isActiveWindow():
                self._was_active = True
            elif self._was_active:                         # 활성이었다가 다른 곳으로 넘어가면 저장하고 닫아요
                QTimer.singleShot(60, self._maybe_close)
        super().changeEvent(e)

    def _never_active(self):
        if not self._was_active and not self.closing:       # 창이 끝내 활성이 되지 못했으면 입력을 받을 수 없으니 닫아요
            self.close_now()

    def _maybe_close(self):
        if self.closing or self.isActiveWindow():
            return
        if time.monotonic() - self._born < 0.5:             # 열리는 순간에 클릭한 창이 늦게 활성이 되는 경우는 다시 가져와요
            self.activateWindow()
            if self.ed:
                self.ed.setFocus()
            return
        self.close_now()
