"""캘린더 주소 설정창: iCal 주소(톡캘린더 등)를 추가·수정·삭제하고 켜고 끌 수 있어요. 주소는 calendars.json 에만 저장돼요."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QVBoxLayout)

import calendar_sync


def mask(url):
    """목록에 보일 때는 주소를 가려요: 앞 8글자 + … + 뒤 6글자."""
    u = str(url or "")
    return u if len(u) <= 16 else u[:8] + "…" + u[-6:]


def valid_url(url):
    u = str(url or "").strip().lower()
    return u.startswith(("https://", "http://", "webcal://")) and len(u) > 12


def dot_icon(color):
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    from PySide6.QtGui import QPainter
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(1, 1, 12, 12)
    p.end()
    return QIcon(pm)


class CalDialog(QDialog):
    def __init__(self, on_saved=None, parent=None):
        super().__init__(parent)
        self.on_saved = on_saved
        self.setWindowTitle("캘린더 주소")
        self.setMinimumWidth(460)
        self.cals = calendar_sync.load_calendars(include_disabled=True)
        self.sel = -1
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("톡캘린더 등의 iCal 주소를 붙여 넣으면 달력에 일정이 보여요.\n주소는 이 컴퓨터의 calendars.json 에만 저장돼요."))
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.pick)
        lay.addWidget(self.list)
        self.name = QLineEdit()
        self.name.setPlaceholderText("이름 (예: 개인, 회사)")
        self.url = QLineEdit()
        self.url.setPlaceholderText("iCal 주소 (https:// 또는 webcal:// 로 시작)")
        self.on = QCheckBox("사용")
        self.on.setChecked(True)
        lay.addWidget(self.name)
        lay.addWidget(self.url)
        lay.addWidget(self.on)
        row = QHBoxLayout()
        self.b_save = QPushButton("추가")
        self.b_new = QPushButton("새로 입력")
        self.b_del = QPushButton("삭제")
        for b in (self.b_save, self.b_new, self.b_del):
            row.addWidget(b)
        row.addStretch(1)
        self.b_close = QPushButton("닫기")
        row.addWidget(self.b_close)
        lay.addLayout(row)
        self.msg = QLabel("")
        lay.addWidget(self.msg)
        self.b_save.clicked.connect(self.save_one)
        self.b_new.clicked.connect(self.new_one)
        self.b_del.clicked.connect(self.delete_one)
        self.b_close.clicked.connect(self.accept)
        self.fill()
        self.new_one()

    def fill(self):
        self.list.blockSignals(True)
        self.list.clear()
        for i, c in enumerate(self.cals):
            col = c.get("color") or calendar_sync.PALETTE[i % len(calendar_sync.PALETTE)]
            it = QListWidgetItem(dot_icon(col), f"{c.get('name', '')}   {mask(c.get('url'))}" + ("" if c.get("enabled", True) else "   (꺼짐)"))
            self.list.addItem(it)
        self.list.blockSignals(False)

    def pick(self, row):
        if 0 <= row < len(self.cals):
            c = self.cals[row]
            self.sel = row
            self.name.setText(c.get("name", ""))
            self.url.setText(c.get("url", ""))
            self.on.setChecked(c.get("enabled", True))
            self.b_save.setText("수정 저장")

    def new_one(self):
        self.sel = -1
        self.list.blockSignals(True)
        self.list.setCurrentRow(-1)
        self.list.blockSignals(False)
        self.name.clear()
        self.url.clear()
        self.on.setChecked(True)
        self.b_save.setText("추가")

    def save_one(self):
        name, url = self.name.text().strip(), self.url.text().strip()
        if not valid_url(url):
            self.msg.setText("주소가 올바르지 않아요. https:// 또는 webcal:// 로 시작해야 해요.")
            return
        if not name:
            name = f"캘린더{len(self.cals) + 1}"
        if any(c.get("name") == name and i != self.sel for i, c in enumerate(self.cals)):
            self.msg.setText("같은 이름이 이미 있어요. 다른 이름을 써 주세요.")
            return
        old = self.cals[self.sel] if 0 <= self.sel < len(self.cals) else {}
        new = {"name": name, "url": url, "color": old.get("color") or calendar_sync.PALETTE[len(self.cals) % len(calendar_sync.PALETTE)],
               "enabled": self.on.isChecked()}
        if 0 <= self.sel < len(self.cals):
            self.cals[self.sel] = new
        else:
            self.cals.append(new)
        self.commit()
        self.msg.setText("저장했어요. 일정을 불러오는 중이에요.")
        self.new_one()

    def delete_one(self):
        if not (0 <= self.sel < len(self.cals)):
            self.msg.setText("지울 캘린더를 목록에서 먼저 골라 주세요.")
            return
        if QMessageBox.question(self, "삭제", f"'{self.cals[self.sel].get('name', '')}' 캘린더를 지울까요?") != QMessageBox.Yes:
            return
        del self.cals[self.sel]
        self.commit()
        self.new_one()

    def commit(self):
        calendar_sync.save_calendars(self.cals)
        self.fill()
        if self.on_saved:
            self.on_saved()
