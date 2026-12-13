"""설정창 '독 프로그램' 페이지: 독에 고정한 프로그램과 서랍(더보기)에 넣을 프로그램을 목록으로 관리해요.
'연결·앱'의 프로그램 버튼 목록과 같은 방식(시작 메뉴에서 추가 · 파일로 추가 · 체크해서 삭제 · 끌어서 순서 바꾸기)이고,
두 목록 사이는 끌어서 옮기거나 '서랍으로 / 독으로' 단추로 옮겨요."""
import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QListWidget, QMessageBox, QPushButton, QVBoxLayout, QWidget)

import dock_model as M
import dock_store as S
import ui_style as UI
from common import resolve_icon
from settings_apps import ShortcutPicker


class ProgramBox(QWidget):
    """프로그램 목록 한 개 (제목 + 목록 + 단추)."""

    def __init__(self, owner, title, hint, other_label):
        super().__init__()
        self.owner = owner
        self.other = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(UI.title(title))
        lay.addWidget(UI.hint(hint))
        top = QHBoxLayout()
        self.list = QListWidget()
        self.list.setIconSize(QSize(28, 28))
        self.list.setMinimumHeight(170)
        self.list.setDragDropMode(QAbstractItemView.DragDrop)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.model().rowsMoved.connect(lambda *_: owner.touched())
        self.list.model().rowsInserted.connect(lambda *_: owner.touched())
        self.list.model().rowsRemoved.connect(lambda *_: owner.touched())
        top.addWidget(self.list, 1)
        side = QVBoxLayout()
        self.btns = {}
        for key, text, fn in (("menu", "시작 메뉴에서 추가", self.add_search), ("file", "파일로 추가", self.add_file),
                              ("all", "모두 체크", lambda: self.check_all(Qt.Checked)), ("none", "체크 해제", lambda: self.check_all(Qt.Unchecked)),
                              ("del", "체크한 것 삭제", self.delete), ("up", "위로", lambda: self.move(-1)), ("down", "아래로", lambda: self.move(1)),
                              ("send", other_label, self.send)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            if key == "del":
                UI.danger(b)
            side.addWidget(b)
            self.btns[key] = b
        side.addStretch(1)
        top.addLayout(side)
        lay.addLayout(top)

    # ───────────── 목록 읽기·쓰기 ─────────────
    def fill(self, entries):
        self.list.blockSignals(True)
        self.list.model().blockSignals(True)
        self.list.clear()
        for e in entries:
            self.add_item(e)
        self.list.model().blockSignals(False)
        self.list.blockSignals(False)

    def add_item(self, e):
        self.owner.meta[e["id"]] = e
        self.list.addItem(e["name"])
        it = self.list.item(self.list.count() - 1)
        it.setData(Qt.UserRole, e["id"])
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
        it.setCheckState(Qt.Unchecked)
        ic = resolve_icon({"name": e["name"], "path": e["path"]})
        it.setIcon(ic if ic is not None else QIcon())

    def ids(self):
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]

    def entries(self):
        out = []
        for i in range(self.list.count()):
            e = self.owner.meta.get(self.list.item(i).data(Qt.UserRole))
            if e is not None:
                out.append(e)
        return out

    def paths(self):
        return [e["path"] for e in self.entries()]

    # ───────────── 단추 ─────────────
    def add_pairs(self, pairs):
        have = {e["id"] for e in self.owner.all_entries()}
        added = skipped = 0
        for name, path in pairs:
            e = M.clean_entry({"name": name, "path": path})
            if not e:
                continue
            if e["id"] in have:
                skipped += 1
                continue
            have.add(e["id"])
            self.add_item(e)
            added += 1
        if added:
            self.owner.touched()
            self.list.setCurrentRow(self.list.count() - 1)
        return added, skipped

    def add_search(self):
        d = ShortcutPicker(self, self.owner.all_paths())
        ok = d.exec()
        picked = d.picked
        d.deleteLater()
        if ok and picked:
            self.add_pairs(picked)

    def add_file(self):
        paths = QFileDialog.getOpenFileNames(self, "프로그램 선택 (여러 개 선택 가능)", "", "프로그램·바로가기 (*.exe *.lnk *.bat *.cmd *.url);;모든 파일 (*.*)")[0]
        if paths:
            added, skipped = self.add_pairs([(os.path.splitext(os.path.basename(x))[0], x) for x in paths])
            if skipped:
                QMessageBox.information(self, "프로그램 추가", f"이미 독이나 서랍에 있는 {skipped}개는 건너뛰었어요.")

    def check_all(self, state):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def checked_rows(self):
        rows = [i for i in range(self.list.count()) if self.list.item(i).checkState() == Qt.Checked]
        if not rows and self.list.currentRow() >= 0:
            rows = [self.list.currentRow()]
        return rows

    def delete(self):
        rows = self.checked_rows()
        for i in reversed(rows):
            self.list.takeItem(i)
        if rows:
            self.owner.touched()

    def move(self, d):
        i = self.list.currentRow()
        j = i + d
        if i < 0 or not 0 <= j < self.list.count():
            return
        it = self.list.takeItem(i)
        self.list.insertItem(j, it)
        self.list.setCurrentRow(j)
        self.owner.touched()

    def send(self):
        """체크한 항목(없으면 선택한 항목)을 다른 목록 맨 끝으로 보내요."""
        rows = self.checked_rows()
        if not rows or self.other is None:
            return
        moved = []
        for i in reversed(rows):
            it = self.list.takeItem(i)
            moved.append(self.owner.meta.get(it.data(Qt.UserRole)))
        for e in reversed(moved):
            if e is not None:
                self.other.add_item(e)
        self.owner.touched()


class DockAppsTab(QWidget):
    """독 프로그램 목록과 서랍 프로그램 목록을 한 화면에서 고쳐요. 바꾼 뒤 '적용'이나 '확인'을 누르면 독에 반영돼요."""

    changed = Signal()

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.meta = {}
        self.dirty = False
        self._loading = False
        lay = QVBoxLayout(self)
        self.dock_box = ProgramBox(self, "독에 고정한 프로그램", "독 막대에 늘 보이는 프로그램이에요. 끌어서 순서를 바꾸거나 서랍 목록으로 옮겨요.", "서랍으로 보내기")
        self.drawer_box = ProgramBox(self, "서랍(더보기)에 넣을 프로그램", "독의 '더보기' 손잡이를 누르면 열리는 서랍에 들어가는 프로그램이에요. 독에 두기엔 덜 쓰는 것을 넣어요.", "독으로 보내기")
        self.dock_box.other, self.drawer_box.other = self.drawer_box, self.dock_box
        lay.addWidget(self.dock_box)
        lay.addWidget(self.drawer_box)
        lay.addStretch(1)
        self.reload()

    def all_entries(self):
        return self.dock_box.entries() + self.drawer_box.entries()

    def all_paths(self):
        return self.dock_box.paths() + self.drawer_box.paths()

    def touched(self):
        if not self._loading:
            self.dirty = True
            self.changed.emit()

    def current_data(self):
        d = getattr(self.ctl, "dock", None)
        if d is not None and getattr(d, "data", None) is not None:
            return d.data
        return S.load() or M.DockData()

    def reload(self):
        self._loading = True
        try:
            data = self.current_data()
            self.meta = {}
            self.dock_box.fill(data.apps)
            self.drawer_box.fill(data.drawer)
            self.dirty = False
        finally:
            self._loading = False

    def showEvent(self, e):
        super().showEvent(e)
        if not self.dirty:                                   # 고친 게 없으면 독에서 바뀐 내용(끌어서 옮긴 것 등)을 다시 읽어요
            self.reload()

    def apply(self):
        """바꾼 것이 있으면 독에 반영해요. 반영했으면 True."""
        if not self.dirty:
            return False
        apps = [M.public(e) for e in self.dock_box.entries()]
        drawer = [M.public(e) for e in self.drawer_box.entries()]
        d = getattr(self.ctl, "dock", None)
        if d is not None:
            d.set_programs(apps, drawer)
        else:
            S.save(M.DockData(apps, drawer))
        self.dirty = False
        return True
