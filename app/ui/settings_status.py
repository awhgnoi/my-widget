"""설정창 '상태 점검' 탭과 '백업' 탭."""
from datetime import datetime

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHBoxLayout, QHeaderView, QLabel, QListWidget, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import backup
import diagnostics
import ui_style as UI

STATE_COLOR = {diagnostics.OK: "#30d158", diagnostics.WARN: "#ff9f0a", diagnostics.FAIL: "#ff453a", diagnostics.NA: "#8e8e93"}


class StatusTab(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.rows = []
        self.ran = False
        lay = QVBoxLayout(self)
        lay.addWidget(UI.title("상태 점검"))
        lay.addWidget(UI.hint("각 기능이 지금 제대로 되는지 항목별로 확인해요. 윈도우에서만 되는 기능은 윈도우에서 실행할 때만 확인되고, 그 밖에서는 '확인 불가'로 나와요."))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["항목", "상태", "내용"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setWordWrap(True)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        run, cp, fg = UI.primary(QPushButton("다시 점검")), QPushButton("결과 복사"), QPushButton("5초 뒤 앞 창 확인")
        run.clicked.connect(self.run)
        cp.clicked.connect(self.copy)
        fg.clicked.connect(self.check_foreground)
        row.addWidget(run)
        row.addWidget(cp)
        row.addWidget(fg)
        row.addStretch(1)
        self.summary = QLabel()
        self.summary.setProperty("hint", True)
        row.addWidget(self.summary)
        lay.addLayout(row)

    def showEvent(self, e):
        super().showEvent(e)
        if not self.ran:
            self.run()

    def run(self):
        self.ran = True
        self.rows = diagnostics.run_checks(self.ctl)
        self.table.setRowCount(len(self.rows))
        counts = {}
        for i, r in enumerate(self.rows):
            counts[r["state"]] = counts.get(r["state"], 0) + 1
            for c, text in enumerate((r["name"], diagnostics.LABEL[r["state"]], r["detail"])):
                it = QTableWidgetItem(text)
                it.setFlags(it.flags() ^ Qt.ItemIsEditable)
                if c == 1:
                    it.setForeground(QColor(STATE_COLOR[r["state"]]))
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.table.setItem(i, c, it)
        self.table.resizeRowsToContents()
        self.summary.setText("  ·  ".join(f"{diagnostics.LABEL[s]} {counts[s]}" for s in (diagnostics.OK, diagnostics.WARN, diagnostics.FAIL, diagnostics.NA) if s in counts)
                             + f"   ({datetime.now():%H:%M:%S} 점검)")

    def check_foreground(self):
        """5초 뒤에 앞에 있는 창이 '전체 화면'으로 판정되는지 확인해요 (그 사이 확인할 프로그램을 앞으로 가져오세요)."""
        self.summary.setText("5초 뒤에 앞 창을 확인해요. 확인할 프로그램을 앞으로 가져오세요…")
        QTimer.singleShot(5000, self._foreground_done)

    def _foreground_done(self):
        import guard
        info = guard.describe()
        if info is None:
            text = "윈도우에서만 확인 가능"
        else:
            why = guard.blocked(self.ctl.cfg.get("suppress"))
            text = info + (f" · 판정: 위젯이 막혀요 ({why})" if why else " · 판정: 위젯이 나와요")
        self.summary.setText(text)
        self.ctl.notify("앞 창 확인", text)

    def copy(self):
        if not self.rows:
            self.run()
        QApplication.clipboard().setText(diagnostics.as_text(self.rows))
        self.summary.setText("점검 결과를 복사했어요.")


class BackupTab(QWidget):
    restored = Signal()

    def __init__(self, ctl, dlg):
        super().__init__()
        self.ctl, self.dlg = ctl, dlg
        lay = QVBoxLayout(self)
        lay.addWidget(UI.title("자동 백업"))
        lay.addWidget(UI.hint(f"설정이 바뀔 때마다 자동으로 백업해요 (최근 {int(ctl.cfg.get('backup_keep', 10))}개만 남겨요). 백업은 이 컴퓨터의 backups 폴더에만 있고, "
                              "카카오 캘린더 주소가 들어 있을 수 있어서 다른 곳에 올리지 마세요."))
        self.list = QListWidget()
        self.list.setMinimumHeight(150)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        now, res = QPushButton("지금 백업"), QPushButton("선택한 백업으로 되돌리기")
        now.clicked.connect(self.backup_now)
        res.clicked.connect(self.restore)
        row.addWidget(now)
        row.addWidget(res)
        row.addStretch(1)
        lay.addLayout(row)
        self.status = QLabel()
        self.status.setProperty("hint", True)
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        lay.addWidget(UI.title("설정 내보내기·가져오기"))
        lay.addWidget(UI.hint("다른 컴퓨터로 옮길 때 써요. 내보낸 파일에는 기본으로 카카오 캘린더 주소가 들어가지 않아요."))
        r2 = QHBoxLayout()
        ex, im = QPushButton("설정 내보내기…"), QPushButton("설정 가져오기…")
        ex.clicked.connect(lambda: self.dlg.export_cfg(self.with_ical.isChecked()))
        im.clicked.connect(self.dlg.import_cfg)
        self.with_ical = UI.Switch("카카오 캘린더 주소도 포함")
        r2.addWidget(ex)
        r2.addWidget(im)
        r2.addSpacing(10)
        r2.addWidget(self.with_ical)
        r2.addStretch(1)
        lay.addLayout(r2)
        self.fill()

    @staticmethod
    def pretty(name):
        try:
            return datetime.strptime(name[:15], "%Y%m%d-%H%M%S").strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            return name

    def fill(self):
        self.list.clear()
        for name, files in backup.list_backups():
            self.list.addItem(f"{self.pretty(name)}   ·   {', '.join(files)}")
            self.list.item(self.list.count() - 1).setData(Qt.UserRole, name)
        if not self.list.count():
            self.status.setText("아직 백업이 없어요.")

    def backup_now(self):
        try:
            dest = backup.make_backup(int(self.ctl.cfg.get("backup_keep", 10)))
        except Exception as exc:                          # noqa: BLE001
            self.status.setText(f"백업하지 못했어요: {exc}")
            return
        self.status.setText("백업했어요." if dest else "마지막 백업과 같아서 새로 만들지 않았어요.")
        self.fill()

    def restore(self):
        it = self.list.currentItem()
        if it is None:
            self.status.setText("되돌릴 백업을 먼저 고르세요.")
            return
        if QMessageBox.question(self, "백업으로 되돌리기", f"{it.text().split('   ·')[0]} 상태로 되돌릴까요?\n지금 설정은 먼저 백업해 둬요.") != QMessageBox.Yes:
            return
        try:
            done = backup.restore(it.data(Qt.UserRole))
        except Exception as exc:                          # noqa: BLE001
            self.status.setText(f"되돌리지 못했어요: {exc}")
            return
        self.ctl.reload_settings()
        self.status.setText(f"되돌렸어요: {', '.join(done)}")
        self.restored.emit()
