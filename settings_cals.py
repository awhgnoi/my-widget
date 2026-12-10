"""설정창 '캘린더' 탭: 카카오 캘린더(iCal) 추가·삭제·이름 바꾸기·순서·사용 여부·색, 연결 확인.
iCal 주소는 비밀번호처럼 다뤄서 목록에는 보이지 않고, 입력칸에서도 기본은 가려 둬요."""
from urllib.parse import urlparse

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QVBoxLayout, QWidget

import calendar_sync
import ui_style as UI
from settings_places import Job

SWATCHES = ["#60a5fa", "#34d399", "#fbbf24", "#f472b6", "#a78bfa", "#f87171", "#fb923c", "#22d3ee", "#a3e635", "#94a3b8"]


def dot_icon(color, enabled=True):
    pm = QPixmap(18, 18)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    if not enabled:
        c.setAlpha(80)
    p.setBrush(c)
    p.setPen(Qt.NoPen)
    p.drawEllipse(2, 2, 14, 14)
    p.end()
    return QIcon(pm)


class CalendarsTab(QWidget):
    def __init__(self):
        super().__init__()
        self.cals = [dict(c) for c in calendar_sync.load_calendars(include_disabled=True)]
        for i, c in enumerate(self.cals):
            c.setdefault("color", SWATCHES[i % len(SWATCHES)])
            c.setdefault("enabled", True)
        self.row = -1
        self.loading = False
        self.jobs = []

        lay = QVBoxLayout(self)
        lay.addWidget(UI.title("캘린더"))
        lay.addWidget(UI.hint("카카오 캘린더(톡캘린더 웹)에서 복사한 iCal 주소를 넣어요. 주소는 이 컴퓨터의 calendars.json 에만 저장되고, 설정 내보내기에는 기본으로 빠져요."))
        top = QHBoxLayout()
        self.list = QListWidget()
        self.list.setIconSize(QSize(18, 18))
        self.list.setMinimumHeight(120)
        self.list.currentRowChanged.connect(self.select)
        top.addWidget(self.list, 1)
        side = QVBoxLayout()
        for text, fn in (("추가", self.add), ("삭제", self.delete), ("위로", lambda: self.move(-1)), ("아래로", lambda: self.move(1))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            if text == "삭제":
                UI.danger(b)
            side.addWidget(b)
        side.addStretch(1)
        top.addLayout(side)
        lay.addLayout(top)

        form = UI.left_form()
        self.name = QLineEdit()
        self.name.setPlaceholderText("예: MY, Off, Office")
        self.name.textEdited.connect(self.on_name)
        self.url = QLineEdit()
        self.url.setEchoMode(QLineEdit.Password)
        self.url.setPlaceholderText("https://… (iCal 주소)")
        self.url.textEdited.connect(self.on_url)
        self.show_url = UI.Switch("주소 보기")
        self.show_url.toggled.connect(lambda on: self.url.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        urow = QHBoxLayout()
        urow.addWidget(self.url, 1)
        urow.addWidget(self.show_url)
        h1 = QWidget()
        h1.setLayout(urow)
        urow.setContentsMargins(0, 0, 0, 0)
        self.sw = []
        crow = QHBoxLayout()
        for col in SWATCHES:
            b = UI.Swatch(col)
            b.clicked.connect(lambda _=False, c=col: self.set_color(c))
            crow.addWidget(b)
            self.sw.append(b)
        self.picker = UI.ColorButton("", "#60a5fa")
        self.picker.changed.connect(self.set_color)
        crow.addWidget(self.picker)
        crow.addStretch(1)
        h2 = QWidget()
        h2.setLayout(crow)
        crow.setContentsMargins(0, 0, 0, 0)
        self.enabled = UI.Switch("이 캘린더 사용")
        self.enabled.toggled.connect(self.on_enabled)
        self.test_btn = QPushButton("연결 확인")
        self.test_btn.clicked.connect(self.test)
        trow = QHBoxLayout()
        trow.addWidget(self.enabled)
        trow.addStretch(1)
        trow.addWidget(self.test_btn)
        h3 = QWidget()
        h3.setLayout(trow)
        trow.setContentsMargins(0, 0, 0, 0)
        form.addRow("이름", self.name)
        form.addRow("iCal 주소", h1)
        form.addRow("표시 색", h2)
        form.addRow("", h3)
        self.status = UI.wrapped(QLabel())
        form.addRow("", self.status)
        self.form_host = QWidget()
        self.form_host.setLayout(form)
        lay.addWidget(self.form_host)
        lay.addWidget(UI.hint("색은 달력의 일정 점, 이달 일정 목록, 시계 옆 일정에 같이 쓰여요. 주소가 비어 있는 캘린더는 저장되지 않아요."))
        lay.addStretch(1)
        self.refresh_list(0)

    # --- 목록 ---
    @staticmethod
    def host(url):
        try:
            return urlparse(url).netloc or "주소 없음"
        except Exception:                             # noqa: BLE001
            return "주소 없음"

    def label(self, c):
        return f"{c.get('name') or '(이름 없음)'}   ·   {self.host(c.get('url', ''))}/…" + ("" if c.get("enabled", True) else "   ·   사용 안 함")

    def refresh_list(self, select):
        self.loading = True
        self.list.clear()
        for c in self.cals:
            self.list.addItem(self.label(c))
            self.list.item(self.list.count() - 1).setIcon(dot_icon(c["color"], c["enabled"]))
        self.loading = False
        self.form_host.setEnabled(bool(self.cals))
        if self.cals:
            self.list.setCurrentRow(max(0, min(select, len(self.cals) - 1)))
        else:
            self.row = -1
            self.name.clear()
            self.url.clear()

    def cur(self):
        return self.cals[self.row] if 0 <= self.row < len(self.cals) else None

    def select(self, row):
        if self.loading or row < 0:
            return
        self.row = row
        c = self.cur()
        self.name.setText(c.get("name", ""))
        self.url.setText(c.get("url", ""))
        self.picker.set_value(c["color"] if c["color"] not in SWATCHES else "")
        self.mark(c["color"])
        self.enabled.setChecked(c["enabled"])
        self.status.clear()

    def touch(self):
        c = self.cur()
        if c is not None:
            it = self.list.item(self.row)
            it.setText(self.label(c))
            it.setIcon(dot_icon(c["color"], c["enabled"]))

    # --- 편집 ---
    def add(self):
        self.cals.append({"name": f"캘린더 {len(self.cals) + 1}", "url": "", "color": SWATCHES[len(self.cals) % len(SWATCHES)], "enabled": True})
        self.refresh_list(len(self.cals) - 1)
        self.name.setFocus()
        self.name.selectAll()

    def delete(self):
        if self.cur() is not None:
            del self.cals[self.row]
            self.refresh_list(min(self.row, len(self.cals) - 1))

    def move(self, d):
        i, j = self.row, self.row + d
        if 0 <= i < len(self.cals) and 0 <= j < len(self.cals):
            self.cals[i], self.cals[j] = self.cals[j], self.cals[i]
            self.refresh_list(j)

    def on_name(self, text):
        c = self.cur()
        if c is not None:
            c["name"] = text
            self.touch()

    def on_url(self, text):
        c = self.cur()
        if c is not None:
            c["url"] = text.strip()
            self.touch()

    def mark(self, col):
        for b in self.sw:
            b.set_selected(b.color == col)

    def set_color(self, col):
        c = self.cur()
        if c is not None:
            c["color"] = col
            self.picker.set_value(col if col not in SWATCHES else "")
            self.mark(col)
            self.touch()

    def on_enabled(self, on):
        c = self.cur()
        if c is not None and not self.loading:
            c["enabled"] = bool(on)
            self.touch()

    # --- 연결 확인 ---
    def test(self):
        c = self.cur()
        if c is None or not c.get("url"):
            self.status.setText("주소를 먼저 입력해 주세요.")
            return
        url, row = c["url"], self.row
        self.status.setText("연결 확인 중…")
        job = Job()
        self.jobs.append(job)

        def work():
            text = calendar_sync._download(url)
            return len(calendar_sync.parse_ics(text, c.get("name", ""), c["color"]))
        job.done.connect(lambda res, err, row=row, job=job: self.tested(row, res, err, job))
        job.run(work)

    def tested(self, row, res, err, job):
        if job in self.jobs:
            self.jobs.remove(job)
        if row != self.row:
            return
        if err is not None:
            self.status.setText(f"연결하지 못했어요: {err}")
        else:
            self.status.setText(f"연결됐어요. 앞뒤로 일정 {res}건을 읽었어요.")

    # --- 저장용 ---
    def collect(self):
        out = []
        for c in self.cals:
            if (c.get("url") or "").strip():
                out.append({"name": (c.get("name") or "").strip() or "캘린더", "url": c["url"].strip(), "color": c["color"], "enabled": bool(c.get("enabled", True))})
        return out
