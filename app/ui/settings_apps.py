"""설정창 '연결·앱' 탭: 유튜브 뮤직·카카오 캘린더 앱 경로, '프로그램 버튼' 박스에 들어갈 프로그램 목록(아이콘은 자동)."""
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QVBoxLayout,
                               QWidget)

import ui_style as UI
from common import resolve_icon, search_shortcuts


def path_row(parent, edit, title="바로가기 선택"):
    row = QHBoxLayout()
    b = QPushButton("찾기")
    b.clicked.connect(lambda: edit.setText(QFileDialog.getOpenFileName(parent, title)[0] or edit.text()))
    row.addWidget(edit, 1)
    row.addWidget(b)
    row.setContentsMargins(0, 0, 0, 0)
    host = QWidget()
    host.setLayout(row)
    return host


def norm_path(p):
    return os.path.normcase(os.path.normpath(str(p or "").strip().strip('"')))


class ShortcutPicker(QDialog):
    """시작 메뉴·바탕화면의 바로가기를 검색해서 체크로 여러 개 고르는 작은 창. 이미 목록에 있는 것은 나오지 않아요."""

    MAX_ROWS = 200                         # 한 번에 보여 줄 최대 개수 (아이콘을 읽는 시간이 길어지지 않게)

    def __init__(self, parent=None, existing=()):
        super().__init__(parent)
        self.setWindowTitle("프로그램 찾기")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        UI.apply(self)
        self.resize(440, 480)
        self.existing = {norm_path(x) for x in existing}
        self.checked = {}                     # 경로 -> 이름 (검색어를 바꿔도 체크가 남아요)
        self.picked = []
        self.loading = False
        lay = QVBoxLayout(self)
        lay.addWidget(UI.hint("시작 메뉴와 바탕화면의 바로가기에서 이름으로 찾아요. 체크해서 여러 개를 한 번에 추가할 수 있어요. 이미 목록에 있는 프로그램은 나오지 않아요."))
        self.q = QLineEdit()
        self.q.setPlaceholderText("이름 일부를 입력하세요 (비우면 전체)")
        self.q.textChanged.connect(self.fill)
        lay.addWidget(self.q)
        self.list = QListWidget()
        self.list.setIconSize(QSize(24, 24))
        self.list.itemChanged.connect(self.on_check)
        self.list.itemDoubleClicked.connect(lambda it: it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked))
        lay.addWidget(self.list, 1)
        self.note = QLabel()
        self.note.setProperty("hint", True)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        all_b, none_b = QPushButton("보이는 것 모두 체크"), QPushButton("체크 모두 해제")
        all_b.clicked.connect(lambda: self.set_all(Qt.Checked))
        none_b.clicked.connect(lambda: self.set_all(Qt.Unchecked))
        file_b = QPushButton("파일로 찾기…")
        file_b.clicked.connect(self.pick_file)
        self.ok = UI.primary(QPushButton("추가"))
        cancel = QPushButton("취소")
        cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self.accept_pick)
        row.addWidget(all_b)
        row.addWidget(none_b)
        row.addWidget(file_b)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(self.ok)
        lay.addLayout(row)
        self.fill()

    def fill(self):
        self.loading = True
        self.list.clear()
        found = [(n, p) for n, p in search_shortcuts(self.q.text(), limit=100000) if norm_path(p) not in self.existing]   # 이미 있는 것을 뺀 뒤에 개수를 자르려고 전부 받아요
        res = found[:self.MAX_ROWS]
        for name, path in res:
            self.list.addItem(name)
            it = self.list.item(self.list.count() - 1)
            it.setData(Qt.UserRole, path)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if path in self.checked else Qt.Unchecked)
            ic = resolve_icon({"name": name, "path": path})
            if ic is not None:
                it.setIcon(ic)
        self.loading = False
        if not res:
            self.note.setText("추가할 바로가기를 찾지 못했어요 (윈도우에서만 확인 가능). '파일로 찾기…'를 쓰세요.")
        elif len(found) > len(res):
            self.note.setText(f"{len(found)}개 중 앞의 {len(res)}개만 보여요. 이름을 입력하면 더 찾아요.")
        else:
            self.note.setText("")
        self.show_count()

    def pick_file(self):
        paths = QFileDialog.getOpenFileNames(self, "프로그램 파일 선택 (여러 개 선택 가능)")[0]
        for x in paths:
            if norm_path(x) not in self.existing:
                self.checked[x] = os.path.splitext(os.path.basename(x))[0]
        if self.checked:
            self.accept_pick()

    def on_check(self, it):
        if self.loading:
            return
        path = it.data(Qt.UserRole)
        if it.checkState() == Qt.Checked:
            self.checked[path] = it.text()
        else:
            self.checked.pop(path, None)
        self.show_count()

    def set_all(self, state):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def show_count(self):
        self.ok.setText(f"추가 ({len(self.checked)})" if self.checked else "추가")

    def accept_pick(self):
        if not self.checked:
            it = self.list.currentItem()
            if it is not None:
                self.checked[it.data(Qt.UserRole)] = it.text()
        self.picked = [(n, p) for p, n in self.checked.items()]
        if self.picked:
            self.accept()


class AppsTab(QWidget):
    def __init__(self, cfg):
        super().__init__()
        self.apps = [dict(a) for a in cfg.get("apps", [])]
        self.next_id = 1
        for a in self.apps:
            a["_id"] = self.next_id
            self.next_id += 1
        self.row = -1
        self.loading = False
        lay = QVBoxLayout(self)
        lay.addWidget(UI.title("연결·앱"))
        f = UI.left_form()
        self.p_music = QLineEdit(cfg["app_paths"].get("music", ""))
        self.p_cal = QLineEdit(cfg["app_paths"].get("calendar", ""))
        self.p_music.setPlaceholderText("비우면 시작 메뉴에서 자동으로 찾아요")
        self.p_cal.setPlaceholderText("비우면 시작 메뉴에서 자동으로 찾아요")
        f.addRow("유튜브 뮤직 앱", path_row(self, self.p_music))
        f.addRow("카카오 캘린더 앱", path_row(self, self.p_cal))
        host = QWidget()
        host.setLayout(f)
        lay.addWidget(host)
        lay.addWidget(UI.hint("뮤직·시계·달력 박스를 누르면 이 앱이 열려요. 크롬 앱 바로가기(.lnk)를 고르면 돼요."))

        lay.addWidget(UI.title("프로그램 버튼 목록"))
        lay.addWidget(UI.hint("'프로그램 버튼' 박스에 나오는 목록이에요. 체크해서 한꺼번에 삭제하고, 끌어서 순서를 바꿔요. 아이콘은 자동으로 가져오고, 보일 개수와 이름 표시는 그 박스를 오른쪽 클릭 → 설정에서 바꿔요."))
        top = QHBoxLayout()
        self.list = QListWidget()
        self.list.setIconSize(QSize(24, 24))
        self.list.setMinimumHeight(150)
        self.list.setDragDropMode(QAbstractItemView.InternalMove)       # 끌어서 순서 바꾸기
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.currentRowChanged.connect(self.select)
        self.list.model().rowsMoved.connect(lambda *_: self.sync_order())
        top.addWidget(self.list, 1)
        side = QVBoxLayout()
        for text, fn in (("시작 메뉴에서 추가", self.add_search), ("파일로 추가", self.add_file),
                         ("모두 체크", lambda: self.check_all(Qt.Checked)), ("체크 해제", lambda: self.check_all(Qt.Unchecked)),
                         ("체크한 것 삭제", self.delete),
                         ("위로", lambda: self.move(-1)), ("아래로", lambda: self.move(1))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            if text == "체크한 것 삭제":
                UI.danger(b)
            side.addWidget(b)
        side.addStretch(1)
        top.addLayout(side)
        lay.addLayout(top)
        df = UI.left_form()
        self.name = QLineEdit()
        self.name.textEdited.connect(self.on_name)
        self.path = QLineEdit()
        self.path.textEdited.connect(self.on_path)
        self.path.editingFinished.connect(self.touch)
        self.icon = QLineEdit()
        self.icon.setPlaceholderText("비우면 자동")
        self.icon.textEdited.connect(self.on_icon)
        self.icon.editingFinished.connect(self.touch)
        df.addRow("이름", self.name)
        df.addRow("경로", path_row(self, self.path, "프로그램 선택"))
        df.addRow("아이콘 (선택)", path_row(self, self.icon, "아이콘 선택"))
        self.detail = QWidget()
        self.detail.setLayout(df)
        lay.addWidget(self.detail)
        lay.addStretch(1)
        self.refresh_list(0)

    def icon_of(self, a):
        ic = resolve_icon(a)
        return ic if ic is not None else QIcon()

    def refresh_list(self, select):
        self.loading = True
        self.list.clear()
        for a in self.apps:
            if "_id" not in a:
                a["_id"] = self.next_id
                self.next_id += 1
            self.list.addItem(a.get("name") or "(이름 없음)")
            it = self.list.item(self.list.count() - 1)
            it.setData(Qt.UserRole, a["_id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            it.setCheckState(Qt.Unchecked)
            it.setIcon(self.icon_of(a))
        self.loading = False
        self.detail.setEnabled(bool(self.apps))
        if self.apps:
            self.list.setCurrentRow(max(0, min(select, len(self.apps) - 1)))
        else:
            self.row = -1
            for e in (self.name, self.path, self.icon):
                e.clear()

    def by_id(self, i):
        for a in self.apps:
            if a.get("_id") == i:
                return a
        return None

    def sync_order(self):
        """목록 화면의 순서(끌어서 바꾼 것 포함)를 self.apps 에 맞춰요."""
        ids = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        new = [self.by_id(i) for i in ids]
        if None not in new and len(new) == len(self.apps):
            self.apps = new
        self.row = self.list.currentRow()

    def cur(self):
        it = self.list.currentItem()
        return self.by_id(it.data(Qt.UserRole)) if it is not None else None

    def select(self, row):
        if self.loading or row < 0:
            return
        self.row = row
        a = self.cur()
        if a is None:
            return
        self.name.setText(a.get("name", ""))
        self.path.setText(a.get("path", ""))
        self.icon.setText(a.get("icon", ""))

    def touch(self):
        a = self.cur()
        if a is not None:
            it = self.list.currentItem()
            it.setText(a.get("name") or "(이름 없음)")
            it.setIcon(self.icon_of(a))

    def on_name(self, t):
        a = self.cur()
        if a is not None:
            a["name"] = t
            self.list.currentItem().setText(t or "(이름 없음)")

    def on_path(self, t):
        a = self.cur()
        if a is not None:
            a["path"] = t.strip()

    def on_icon(self, t):
        a = self.cur()
        if a is not None:
            if t.strip():
                a["icon"] = t.strip()
            else:
                a.pop("icon", None)

    def existing_paths(self):
        return [a.get("path", "") for a in self.apps]

    def add_items(self, pairs):
        """(이름, 경로) 여러 개를 추가해요. 이미 있는 경로는 건너뛰고 몇 개를 건너뛰었는지 돌려줘요."""
        have = {norm_path(x) for x in self.existing_paths()}
        added = skipped = 0
        for name, path in pairs:
            key = norm_path(path)
            if key in have:
                skipped += 1
                continue
            have.add(key)
            self.apps.append({"name": name, "path": path, "_id": self.next_id})
            self.next_id += 1
            added += 1
        if added:
            self.refresh_list(len(self.apps) - 1)
        return added, skipped

    def add_search(self):
        self.sync_order()
        d = ShortcutPicker(self, self.existing_paths())
        ok = d.exec()
        picked = d.picked
        d.deleteLater()                                   # 부모(설정창)가 닫힐 때까지 남지 않게 바로 지워요
        if ok and picked:
            self.add_items(picked)

    def add_file(self):
        self.sync_order()
        paths = QFileDialog.getOpenFileNames(self, "프로그램 선택 (여러 개 선택 가능)")[0]
        if paths:
            added, skipped = self.add_items([(os.path.splitext(os.path.basename(x))[0], x) for x in paths])
            if skipped:
                QMessageBox.information(self, "프로그램 추가", f"이미 목록에 있는 {skipped}개는 건너뛰었어요.")

    def check_all(self, state):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def delete(self):
        """체크한 항목을 모두 지워요. 체크한 것이 없으면 선택한 한 개를 지워요."""
        self.sync_order()
        ids = {self.list.item(i).data(Qt.UserRole) for i in range(self.list.count()) if self.list.item(i).checkState() == Qt.Checked}
        if not ids and self.cur() is not None:
            ids = {self.cur()["_id"]}
        if not ids:
            return
        first = self.list.currentRow()
        self.apps = [a for a in self.apps if a["_id"] not in ids]
        self.refresh_list(first)

    def move(self, d):
        self.sync_order()
        i, j = self.row, self.row + d
        if 0 <= i < len(self.apps) and 0 <= j < len(self.apps):
            self.apps[i], self.apps[j] = self.apps[j], self.apps[i]
            self.refresh_list(j)

    def collect(self):
        self.sync_order()
        apps = []
        for a in self.apps:
            if (a.get("name") or "").strip() and (a.get("path") or "").strip():
                d = {"name": a["name"].strip(), "path": a["path"].strip()}
                if (a.get("icon") or "").strip():
                    d["icon"] = a["icon"].strip()
                apps.append(d)
        return apps

    def paths(self):
        return {"music": self.p_music.text().strip(), "calendar": self.p_cal.text().strip()}
