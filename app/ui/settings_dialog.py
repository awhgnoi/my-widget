"""설정 창 (탭: 일반 / 위치·크기 / 날씨 장소 / 캘린더 / 연결·앱 / 위젯별 / 상태 점검 / 백업).
위젯 하나하나의 세부 설정은 위젯 위에서 오른쪽 클릭 → '… 설정' 으로 열어요."""
import copy
import json
import sys

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QApplication, QComboBox, QDialog, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget, QFileDialog)

import calendar_sync
import layout_store as LS
import ui_style as UI
from appconfig import DEFAULT_CONFIG, from_raw
from common import BASE, load_json
from settings_apps import AppsTab
from settings_cals import CalendarsTab
from settings_dockapps import DockAppsTab
from settings_places import PlacesTab
from settings_status import BackupTab, StatusTab
from nowheel import protect
from zorder import BackWhenInactive


# ───────────── 윈도우 시작 시 자동 실행 ─────────────
def autostart_key():
    import winreg
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_ALL_ACCESS)


def is_autostart():
    if sys.platform != "win32":
        return False
    try:
        import winreg
        winreg.QueryValueEx(autostart_key(), "TopRightWidget")
        return True
    except Exception:                                   # noqa: BLE001
        return False


def set_autostart(on):
    if sys.platform != "win32":
        return
    import winreg
    k = autostart_key()
    if on:
        exe = sys.executable.replace("python.exe", "pythonw.exe")
        winreg.SetValueEx(k, "TopRightWidget", 0, winreg.REG_SZ, f'"{exe}" "{BASE / "main.py"}"')
    else:
        try:
            winreg.DeleteValue(k, "TopRightWidget")
        except OSError:
            pass


def scrolled(page):
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(page)
    return sa


def hline():
    ln = QFrame()
    ln.setFrameShape(QFrame.HLine)
    ln.setStyleSheet("color: rgba(128,128,128,0.25);")
    return ln


def _adopt(widget_or_layout, page_layout):
    if isinstance(widget_or_layout, QWidget):
        page_layout.addWidget(widget_or_layout)
    else:
        page_layout.addLayout(widget_or_layout)


def split_sections(w):
    """한 화면에 길게 이어진 설정을 제목(UI.title) 기준으로 잘라 [(제목, 화면)] 으로 돌려줘요. 구분선·빈 공간은 버려요."""
    lay = w.layout()
    groups, cur = [], None
    while lay.count():
        it = lay.takeAt(0)
        wd, sub = it.widget(), it.layout()
        if wd is not None and isinstance(wd, QLabel) and wd.property("title"):
            cur = [wd.text(), [wd]]
            groups.append(cur)
            continue
        if wd is not None and isinstance(wd, QFrame) and wd.frameShape() == QFrame.HLine:
            wd.deleteLater()
            continue
        if wd is None and sub is None:                          # 빈 공간
            continue
        if cur is None:
            cur = ["", []]
            groups.append(cur)
        cur[1].append(wd if wd is not None else sub)
    out = []
    for title, items in groups:
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(6, 6, 6, 6)
        for x in items:
            _adopt(x, pl)
        page._src = w                                          # 원래 화면을 붙들어 둬요 (안의 글 칸이 함께 사라지지 않게)
        out.append((title, page))
    return out


def stack(*pages):
    """잘라 낸 화면 여러 개를 세로로 이어 한 화면으로 만들어요."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    for p in pages:
        lay.addWidget(p)
    lay.addStretch(1)
    return box


class SettingsDialog(BackWhenInactive, QDialog):
    def __init__(self, ctl):
        super().__init__()
        self._zorder_init()
        protect(self)
        self.ctl = ctl
        cfg = copy.deepcopy(ctl.cfg)
        self.profiles = cfg["profiles"]
        self.stored = set()               # 화면에서 읽어 저장한 프로필 키 (장소 번호가 '지금 목록' 기준인 것들)
        self.cur_key = None
        self.dplace_id = None
        self.setWindowTitle("위젯 설정")
        UI.apply(self)
        self.resize(940, 760)
        self.places_tab = PlacesTab(cfg)
        self.cals_tab = CalendarsTab()
        self.apps_tab = AppsTab(cfg)
        self.status_tab = StatusTab(ctl)
        self.backup_tab = BackupTab(ctl, self)
        self.backup_tab.restored.connect(self.accept)
        gen = dict(split_sections(self.tab_general(cfg)))
        pos = dict(split_sections(self.tab_pos(cfg)))
        dock = dict(split_sections(self.tab_dock(cfg)))
        self.dockapps_tab = DockAppsTab(ctl)
        self._auto_state = self.auto.isChecked()          # 마지막으로 레지스트리에 반영한 '자동 실행' 상태 (바뀔 때만 다시 써요)
        # (묶음 이름, 페이지 이름, 화면, 값 바꾸면 바로 반영할 화면인지, 스크롤 여부)
        nav = [
            ("화면", "모양", gen["모양"], True, True),
            ("화면", "위치·크기", stack(pos["위치·크기"], pos["격자와 애니메이션"]), True, True),
            ("화면", "나타남·숨김", stack(gen["나타나는 방식"], pos["위젯이 나타나고 사라지기"]), True, True),
            ("화면", "전체 화면에서", gen["작업 중 오작동 방지"], True, True),
            ("화면", "마우스 올리면 팝업", gen["마우스를 올리면 나타나는 팝업"], True, True),
            ("독", "독 기본", dock["독"], True, True),
            ("독", "독 위치", dock["독 위치"], True, True),
            ("독", "독 숨김", dock["독이 내려가는 때"], True, True),
            ("독", "독 프로그램", self.dockapps_tab, False, True),
            ("독", "서랍·미리보기", dock["서랍·미리보기"], True, True),
            ("독", "키·검색창", dock["키·검색창"], True, True),
            ("독", "상태 막대", dock["상태 막대"], True, True),
            ("알림", "정시 알림", gen["정시 알림"], True, True),
            ("알림", "에어팟", gen["에어팟 팝업"], True, True),
            ("연결", "날씨 장소", self.places_tab, False, True),
            ("연결", "캘린더", self.cals_tab, False, True),
            ("연결", "연결·앱", self.apps_tab, False, True),
            ("관리", "업데이트·시작", stack(gen["자동 업데이트"], gen["시작"]), True, True),
            ("관리", "상태 점검", self.status_tab, False, False),
            ("관리", "백업", self.backup_tab, False, False),
        ]
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(176)
        self.nav.setFocusPolicy(Qt.NoFocus)
        self.stack = QStackedWidget()
        self._rows = {}
        live_pages, last = [], None
        for group, label, page, live, scroll in nav:
            if hasattr(page, "_src"):
                page = stack(page)                              # 맨 아래에 빈 공간을 둬서 위쪽부터 차곡차곡 쌓이게 해요
            if group != last:
                last = group
                h = QListWidgetItem(group)
                h.setFlags(Qt.NoItemFlags)
                f = h.font()
                f.setPointSizeF(max(7.5, f.pointSizeF() - 1.5))
                f.setBold(True)
                h.setFont(f)
                h.setForeground(QColor("#9ca3af"))
                self.nav.addItem(h)
            it = QListWidgetItem(label)
            self.nav.addItem(it)
            self._rows[self.nav.row(it)] = self.stack.count()
            self.stack.addWidget(scrolled(page) if scroll else page)
            if live:
                live_pages.append(page)
        self.nav.currentRowChanged.connect(lambda r: self.stack.setCurrentIndex(self._rows[r]) if r in self._rows else None)
        self.nav.setCurrentRow(min(self._rows))
        self.backup_tab.restored.connect(self.accept)
        lay = QVBoxLayout(self)
        body = QHBoxLayout()
        body.addWidget(self.nav)
        pane = QFrame()
        pane.setObjectName("pane")
        pl = QVBoxLayout(pane)
        pl.setContentsMargins(4, 4, 4, 4)
        pl.addWidget(self.stack)
        body.addWidget(pane, 1)
        lay.addLayout(body, 1)
        row = QHBoxLayout()
        self.note = QLabel()
        self.note.setProperty("hint", True)
        cancel, apply_btn, ok = QPushButton("닫기"), QPushButton("적용"), UI.primary(QPushButton("확인"))
        cancel.clicked.connect(self.reject)
        apply_btn.clicked.connect(self.apply_)
        ok.clicked.connect(self.ok)
        row.addWidget(self.note, 1)
        row.addWidget(cancel)
        row.addWidget(apply_btn)
        row.addWidget(ok)
        lay.addLayout(row)
        # 값을 바꾸면 잠깐 뒤에 바로 위젯에 반영해요 (확인을 누르지 않아도 돼요)
        self.live = QTimer(self)
        self.live.setSingleShot(True)
        self.live.setInterval(350)
        self.live.timeout.connect(self.live_apply)
        self.dockapps_tab.changed.connect(self.live.start)
        if cfg.get("auto_update") and str(cfg.get("update_repo") or "").strip():                      # 저장소가 적혀 있으면 열 때 새 버전이 있는지 한 번 확인해요
            QTimer.singleShot(600, self.peek_update)
        for page in live_pages:
            for c in page.findChildren(QComboBox):
                c.currentIndexChanged.connect(self.live.start)
            for c in page.findChildren(QSpinBox) + page.findChildren(QDoubleSpinBox):
                c.valueChanged.connect(self.live.start)
            for c in page.findChildren(QSlider):
                c.valueChanged.connect(self.live.start)
            for c in page.findChildren(QCheckBox):
                c.toggled.connect(self.live.start)
            for c in page.findChildren(QLineEdit):
                c.textEdited.connect(self.live.start)
            for c in page.findChildren(QPlainTextEdit):
                c.textChanged.connect(self.live.start)
            for c in page.findChildren(UI.ColorButton):
                c.changed.connect(self.live.start)

    def live_apply(self):
        try:
            self.apply_()
            UI.apply(self)
        except Exception as exc:                                # noqa: BLE001
            print("즉시 반영 실패:", exc)

    # ───────────── 일반 ─────────────
    def tab_general(self, c):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(UI.title("자동 업데이트"))
        f5 = UI.left_form()
        self.sw_upd = UI.Switch()
        self.sw_upd.setChecked(bool(c.get("auto_update", False)))
        self.upd_repo = QLineEdit(str(c.get("update_repo") or "awhgnoi/my-widget"))
        self.upd_repo.setPlaceholderText("사용자이름/저장소이름")
        self.upd_branch = QLineEdit(str(c.get("update_branch", "main")))
        self.upd_hours = QSpinBox()
        self.upd_hours.setRange(1, 168)
        self.upd_hours.setValue(int(c.get("update_hours", 6)))
        f5.addRow("자동으로 업데이트", self.sw_upd)
        UI.row(f5, "GitHub 저장소", self.upd_repo, "공개(public) 저장소만 돼요. 저장소에는 개인 주소·설정 파일을 올리지 마세요. (예: honggildong/my-widget)")
        f5.addRow("브랜치", self.upd_branch)
        f5.addRow("확인 간격(시간)", self.upd_hours)
        lay.addLayout(f5)
        self.upd_status = QLabel("새 버전이 있으면 '업데이트 받기' 버튼이 켜져요.")
        self.upd_status.setProperty("hint", True)
        self.upd_status.setWordWrap(True)
        urow = QHBoxLayout()
        self.upd_check = QPushButton("업데이트 확인")
        self.upd_check.clicked.connect(self.peek_update)
        self.upd_go = QPushButton("업데이트 받기")
        self.upd_go.setEnabled(False)
        self.upd_go.clicked.connect(self.update_now)
        urow.addWidget(self.upd_check)
        urow.addWidget(self.upd_go)
        urow.addStretch(1)
        lay.addLayout(urow)
        lay.addWidget(self.upd_status)
        lay.addWidget(UI.hint("처음 켠 뒤 첫 확인은 현재 상태를 기준으로 기록만 해요. 그 다음부터 저장소에 새 커밋이 생기면 코드만 바꾸고 다시 시작해요. 내 설정·일정 주소·배치 파일은 건드리지 않고, 바뀌기 전 파일은 backups 폴더에 남아요."))
        lay.addWidget(hline())
        f = UI.left_form()
        lay.addWidget(UI.title("모양"))
        self.theme = QComboBox()
        for v, t in (("auto", "자동 (윈도우 설정을 따라가요)"), ("light", "라이트"), ("dark", "다크")):
            self.theme.addItem(t, v)
        self.theme.setCurrentIndex(max(0, self.theme.findData(c["theme"])))
        self.accent_mode = QComboBox()
        for v, t in (("auto", "기본 파랑 (라이트·다크 같은 색)"), ("windows", "윈도우 강조 색"), ("custom", "직접 고르기")):
            self.accent_mode.addItem(t, v)
        acc = c.get("accent", "auto")
        self.accent_pick = UI.ColorButton(acc if acc.startswith("#") else "", "#0a84ff")
        self.accent_mode.setCurrentIndex(max(0, self.accent_mode.findData(acc if acc in ("auto", "windows") else "custom")))
        self.accent_mode.currentIndexChanged.connect(self.on_accent_mode)
        arow = QHBoxLayout()
        arow.addWidget(self.accent_mode, 1)
        arow.addWidget(self.accent_pick)
        arow.setContentsMargins(0, 0, 0, 0)
        ahost = QWidget()
        ahost.setLayout(arow)
        self.on_accent_mode()
        self.sw_panel = UI.Switch()
        self.sw_panel.setChecked(bool(c.get("panel_background", True)))
        self.sw_shadow = UI.Switch()
        self.sw_shadow.setChecked(bool(c.get("shadow", True)))
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(10, 100)
        self.opacity.setValue(int(round(float(c["background_opacity"]) * 100)))
        self.opacity_label = QLabel(f"{self.opacity.value()}%")
        self.opacity.valueChanged.connect(lambda v: self.opacity_label.setText(f"{v}%"))
        orow = QHBoxLayout()
        orow.addWidget(self.opacity, 1)
        orow.addWidget(self.opacity_label)
        orow.setContentsMargins(0, 0, 0, 0)
        ohost = QWidget()
        ohost.setLayout(orow)
        f.addRow("테마", self.theme)
        f.addRow("강조 색", ahost)
        f.addRow("박스 묶음 뒤 배경", self.sw_panel)
        f.addRow("뒤쪽 부드러운 그림자", self.sw_shadow)
        UI.row(f, "박스 배경 불투명도", ohost, "낮출수록 박스 뒤가 비쳐요. '박스 묶음 뒤 배경'이 켜져 있으면 뒤가 뿌옇게 깔려 있어서 변화가 작게 보여요. 뚜렷하게 보려면 그 배경을 끄세요.")
        lay.addLayout(f)
        lay.addWidget(hline())

        lay.addWidget(UI.title("나타나는 방식"))
        f2 = UI.left_form()
        self.page_pos = QComboBox()
        self.page_pos.addItem("항상 1페이지부터", "first")
        self.page_pos.addItem("마지막에 보던 페이지 기억", "remember")
        self.page_pos.setCurrentIndex(0 if c["page_on_show"] == "first" else 1)
        f2.addRow("나타날 때 페이지", self.page_pos)
        lay.addLayout(f2)
        lay.addWidget(hline())

        lay.addWidget(UI.title("작업 중 오작동 방지"))
        s = c.get("suppress", {})
        f3 = UI.left_form()
        self.sw_full_screen = UI.Switch()
        self.sw_full_screen.setChecked(bool(s.get("fullscreen", True)))
        self.sw_maximized = UI.Switch()
        self.sw_maximized.setChecked(bool(s.get("maximized", False)))
        self.sup_apps = QPlainTextEdit("\n".join(s.get("apps", [])))
        self.sup_apps.setFixedHeight(64)
        self.sup_apps.setPlaceholderText("예: game.exe")
        self.sup_key = QComboBox()
        for v, t in (("none", "누르지 않아도 나타나요"), ("ctrl", "Ctrl 키를 누른 채로 올릴 때만"), ("shift", "Shift 키를 누른 채로 올릴 때만"), ("alt", "Alt 키를 누른 채로 올릴 때만")):
            self.sup_key.addItem(t, v)
        self.sup_key.setCurrentIndex(max(0, self.sup_key.findData(s.get("require_key", "none"))))
        UI.row(f3, "전체 화면이면 띄우지 않기", self.sw_full_screen, "영상·게임·발표처럼 마우스가 있는 모니터를 꽉 채운 프로그램이 앞에 있을 때예요.")
        UI.row(f3, "최대화한 창도 전체 화면으로 보기", self.sw_maximized, "꺼두면(기본) 제목 줄이 있는 최대화 창(크롬 등)이 앞에 있어도 위젯과 가장자리 팝업이 나와요. 독이 작업 표시줄을 숨기면 최대화한 창도 화면을 꽉 채우기 때문에 따로 구분해요.")
        UI.row(f3, "띄우지 않을 프로그램", self.sup_apps, "실행 파일 이름을 한 줄에 하나씩 적어요. 그 프로그램이 앞에 있으면 위젯이 나오지 않아요.")
        f3.addRow("나타나게 하려면", self.sup_key)
        lay.addLayout(f3)
        lay.addWidget(UI.hint("이 기능은 윈도우에서만 동작하고, 실제 동작은 확인 불가예요. 위젯이 안 나오면 여기를 끄고, '상태 점검' 탭에서 앞 창 판정을 확인하세요."))
        lay.addWidget(hline())

        lay.addWidget(UI.title("정시 알림"))
        ch = c.get("chime", {})
        f6 = UI.left_form()
        self.sw_chime = UI.Switch()
        self.sw_chime.setChecked(bool(ch.get("on", True)))
        self.chime_hold = QDoubleSpinBox()
        self.chime_hold.setRange(0.5, 60.0)
        self.chime_hold.setSingleStep(0.5)
        self.chime_hold.setDecimals(1)
        self.chime_hold.setSuffix(" 초")
        self.chime_hold.setValue(float(ch.get("hold_sec", 5.0)))
        self.chime_size = QSpinBox()
        self.chime_size.setRange(50, 250)
        self.chime_size.setSingleStep(10)
        self.chime_size.setSuffix(" %")
        self.chime_size.setValue(int(ch.get("size_pct", 100)))
        prev = QPushButton("미리 보기")
        prev.clicked.connect(lambda: self.ctl.show_chime(conf=self.chime_conf(), title="미리 보기"))
        self.sw_times = UI.Switch()
        self.sw_times.setChecked(bool(ch.get("times_on", True)))
        self.chime_list = QListWidget()
        self.chime_list.setFixedHeight(96)
        self.chime_list.setMaximumWidth(160)
        for t in sorted(set(str(x) for x in (ch.get("times") or []))):
            self.chime_list.addItem(t)
        self.chime_h, self.chime_m = QSpinBox(), QSpinBox()                      # 시·분 (시각 목록에 넣을 값)
        self.chime_h.setRange(0, 23)
        self.chime_h.setSuffix(" 시")
        self.chime_h.setValue(12)
        self.chime_m.setRange(0, 59)
        self.chime_m.setSuffix(" 분")
        self.chime_m.setSingleStep(5)
        add_t, del_t = QPushButton("시간 추가"), QPushButton("선택한 시간 지우기")
        add_t.clicked.connect(self.chime_add_time)
        del_t.clicked.connect(self.chime_del_time)
        trow = QWidget()
        th = QHBoxLayout(trow)
        th.setContentsMargins(0, 0, 0, 0)
        th.addWidget(self.chime_list)
        tv = QVBoxLayout()
        hm = QHBoxLayout()
        hm.addWidget(self.chime_h)
        hm.addWidget(self.chime_m)
        tv.addLayout(hm)
        tv.addWidget(add_t)
        tv.addWidget(del_t)
        tv.addStretch(1)
        th.addLayout(tv)
        th.addStretch(1)
        self.chime_bg = UI.ColorButton(str(ch.get("bg_color") or ""), "#ffffff")
        self.chime_fg = UI.ColorButton(str(ch.get("text_color") or ""), "#000000")
        reset = QPushButton("색 기본값으로")
        reset.clicked.connect(lambda: (self.chime_bg.set_value(""), self.chime_fg.set_value("")))
        crow = QWidget()
        ch_ = QHBoxLayout(crow)
        ch_.setContentsMargins(0, 0, 0, 0)
        ch_.addWidget(QLabel("배경"))
        ch_.addWidget(self.chime_bg)
        ch_.addSpacing(12)
        ch_.addWidget(QLabel("글자"))
        ch_.addWidget(self.chime_fg)
        ch_.addSpacing(12)
        ch_.addWidget(reset)
        ch_.addStretch(1)
        self.chime_op = QSpinBox()
        self.chime_op.setRange(10, 100)
        self.chime_op.setSingleStep(5)
        self.chime_op.setSuffix(" %")
        self.chime_op.setValue(int(ch.get("bg_opacity", 94)))
        self.chime_shake = UI.Switch()
        self.chime_shake.setChecked(bool(ch.get("shake", True)))
        self.chime_fmt = QComboBox()
        self.chime_fmt.addItem("오전/오후 (12시간)", "ampm")
        self.chime_fmt.addItem("24시간", "h24")
        self.chime_fmt.addItem("위젯 시계 설정을 따름", "follow")
        self.chime_fmt.setCurrentIndex(max(0, self.chime_fmt.findData(ch.get("time_fmt", "ampm"))))
        self.todo_keep = QSpinBox()
        self.todo_keep.setRange(0, 30)
        self.todo_keep.setSuffix(" 일")
        self.todo_keep.setValue(int((self.ctl.cfg.get("todo") or {}).get("keep_days", 3)))
        self.chime_fade = QDoubleSpinBox()
        self.chime_fade.setRange(0.1, 5.0)
        self.chime_fade.setSingleStep(0.1)
        self.chime_fade.setDecimals(1)
        self.chime_fade.setSuffix(" 초")
        self.chime_fade.setValue(int(ch.get("fade_ms", 600)) / 1000.0)
        UI.row(f6, "정각마다 알림", self.sw_chime, "정각(예: 오후 3:00)이 되면 알림 상자가 화면 오른쪽 끝에서 상태 막대 위로 들어와 한 번 떨린 뒤, 정해 둔 시간이 지나면 서서히 사라져요.")
        UI.row(f6, "정해 둔 시간에도 알림", self.sw_times, "아래 목록에 넣은 시각(예: 12:30)에도 같은 알림을 띄워요.")
        UI.row(f6, "알림 시각 목록", trow, "시각을 고르고 '시간 추가'를 누르세요. 여러 개 넣을 수 있고, 저장하면 적용돼요.")
        UI.row(f6, "시간 표시", self.chime_fmt, "알림에 보이는 시각의 모양이에요. 기본은 '오전 3:00'처럼 오전/오후가 앞에 붙어요.")
        UI.row(f6, "크기", self.chime_size, "알림 상자의 크기예요 (위젯 크기에 이 비율을 곱해요). 100%가 기본이에요.")
        UI.row(f6, "지난 할 일 보관", self.todo_keep, "날짜가 지난 할 일은 완료(취소선)로 바뀌고, 이 날짜만큼 지나면 저절로 지워져요. 오늘과 앞으로의 할 일은 그대로 남고 날짜·시간 순으로 정렬돼요. 메모는 건드리지 않아요.")
        f6.addRow("", prev)
        lay.addLayout(f6)
        fold6 = UI.Fold()
        f6b = UI.left_form()
        UI.row(f6b, "색", crow, "비워 두면(무지개 원) 테마 색을 써요. 누르면 색을 고르는 창이 열려요.")
        UI.row(f6b, "배경 투명도", self.chime_op, "배경 상자의 불투명도예요. 낮을수록 투명하고 글자는 그대로 또렷해요.")
        UI.row(f6b, "떨리기", self.chime_shake, "알림이 자리에 들어온 직후 좌우로 짧게 떨려요. 끄면 가만히 멈춰 있어요.")
        UI.row(f6b, "머무는 시간", self.chime_hold, "떨림이 끝난 뒤 사라지기 전까지 머무는 시간이에요 (0.5초 단위). 알림을 누르면 바로 사라져요.")
        UI.row(f6b, "사라지는 시간", self.chime_fade, "서서히 투명해지며 사라지는 데 걸리는 시간이에요.")
        fold6.addLayout(f6b)
        lay.addWidget(fold6)
        lay.addWidget(hline())

        lay.addWidget(UI.title("에어팟 팝업"))
        ap = c.get("airpods", {})
        f7 = UI.left_form()
        self.sw_ap = UI.Switch()
        self.sw_ap.setChecked(bool(ap.get("on", True)))
        self.sw_ap_anim = UI.Switch()
        self.sw_ap_anim.setChecked(bool(ap.get("anim", True)))
        self.ap_spin = QComboBox()
        for v, t_ in (("once", "나타날 때 한 바퀴 돌기"), ("loop", "계속 천천히 회전"), ("none", "회전 없음")):
            self.ap_spin.addItem(t_, v)
        self.ap_spin.setCurrentIndex(max(0, self.ap_spin.findData(ap.get("spin", "once"))))
        self.ap_hold = QDoubleSpinBox()
        self.ap_hold.setRange(1.0, 60.0)
        self.ap_hold.setSingleStep(0.5)
        self.ap_hold.setDecimals(1)
        self.ap_hold.setSuffix(" 초")
        self.ap_hold.setValue(float(ap.get("hold_sec", 6.0)))
        self.ap_rssi = QComboBox()
        for v, label in ((-55, "아주 가까이 (바로 옆)"), (-70, "가까이 (기본)"), (-85, "조금 멀어도")):
            self.ap_rssi.addItem(label, v)
        self.ap_rssi.setCurrentIndex(max(0, self.ap_rssi.findData(int(ap.get("min_rssi", -70)))))
        self.ap_status = UI.hint("")
        ap_prev = QPushButton("미리 보기")
        ap_prev.clicked.connect(self.ap_preview)
        UI.row(f7, "에어팟 팝업", self.sw_ap, "에어팟 케이스 뚜껑을 열거나 귀에서 빼면 배터리 팝업을 띄워요. 에어팟이 보내는 블루투스 신호를 읽는 방식이에요.")
        f7.addRow("", UI.hint("자리·색·크기·투명도·사라지는 시간은 위의 '정시 알림' 설정을 따라요 (상태 막대 위, 오른쪽 맞춤)."))
        f7.addRow("", self.ap_status)
        f7.addRow("", ap_prev)
        lay.addLayout(f7)
        fold7 = UI.Fold()
        f7b = UI.left_form()
        UI.row(f7b, "움직이는 효과", self.sw_ap_anim, "사진이 올라오고 링이 차오르는 움직임이에요. 끄면 바로 완성된 모습으로 나와요.")
        UI.row(f7b, "회전", self.ap_spin, "사진이 세로 축으로 도는 효과예요. '움직이는 효과'를 켜 둬야 보여요.")
        UI.row(f7b, "머무는 시간", self.ap_hold, "팝업이 떠 있는 시간이에요. 누르면 바로 사라져요.")
        UI.row(f7b, "인식 거리", self.ap_rssi, "신호가 이 정도 이상 셀 때만 반응해요. 다른 사람의 에어팟이 잡히면 '가까이'를 더 좁혀 보세요.")
        fold7.addLayout(f7b)
        lay.addWidget(fold7)
        self.ap_refresh_status()
        lay.addWidget(hline())

        lay.addWidget(UI.title("마우스를 올리면 나타나는 팝업"))
        hv = c.get("hover", {})
        f8 = UI.left_form()
        self.sw_hv_bt = UI.Switch()
        self.sw_hv_bt.setChecked(bool(hv.get("bt", {}).get("on", True)))
        self.hv_dwell = QSpinBox()
        self.hv_dwell.setRange(0, 1500)
        self.hv_dwell.setSingleStep(20)
        self.hv_dwell.setSuffix(" ms")
        self.hv_dwell.setValue(int(hv.get("dwell_ms", 120)))
        self.hv_corner = QSpinBox()
        self.hv_corner.setRange(4, 60)
        self.hv_corner.setSuffix(" px")
        self.hv_corner.setValue(int(hv.get("corner_px", 14)))
        UI.row(f8, "오른쪽 아래 모서리 → 배터리", self.sw_hv_bt, "마우스를 화면 오른쪽 맨 아래 모서리(작업표시줄 끝)에 올리면 배터리가 팝업으로 나타나요.")
        UI.row(f8, "올리고 기다리는 시간", self.hv_dwell, "스쳐 지나갈 때 잘못 뜨지 않도록 이 시간 동안 머물러야 나타나요.")
        UI.row(f8, "오른쪽 아래 인식 범위", self.hv_corner, "모서리에서 이 크기의 정사각형 안에 마우스가 있으면 반응해요.")
        lay.addLayout(f8)
        lay.addWidget(hline())

        lay.addWidget(UI.title("시작"))
        f4 = UI.left_form()
        self.auto = UI.Switch()
        self.auto.setChecked(is_autostart())
        f4.addRow("윈도우 시작할 때 자동 실행", self.auto)
        lay.addLayout(f4)
        lay.addWidget(hline())
        lay.addStretch(1)
        return w

    def on_same_scale(self, on):
        self.scale_g.setEnabled(on)
        self.scale_auto.setEnabled(not on)
        self.scale_pct.setEnabled(not on and not self.scale_auto.isChecked())

    def peek_update(self, *_):
        import updater
        repo = self.upd_repo.text().strip()
        self.upd_go.setEnabled(False)
        if not updater.valid_repo(repo):
            self.upd_status.setText("저장소 이름을 '사용자/저장소' 모양으로 적어 주세요.")
            return
        self.ctl.cfg["update_repo"], self.ctl.cfg["update_branch"] = repo, self.upd_branch.text().strip() or "main"
        self.upd_status.setText("확인하는 중이에요…")
        if not self.ctl.updater.peek(self.on_peek):
            self.upd_status.setText("이미 확인하는 중이에요.")

    def on_peek(self, res):
        try:
            self.ctl.updater.set_available(res)
            self.upd_status.setText(res.get("msg", ""))
            self.upd_go.setEnabled(res.get("status") == "available")
        except RuntimeError:                                 # 설정 창이 이미 닫힌 경우
            pass

    def update_now(self):
        import updater
        repo, br = self.upd_repo.text().strip(), self.upd_branch.text().strip() or "main"
        if not updater.valid_repo(repo):
            self.upd_status.setText("저장소 이름을 '사용자/저장소' 모양으로 적어 주세요.")
            return
        self.ctl.cfg["update_repo"], self.ctl.cfg["update_branch"] = repo, br
        self.upd_status.setText("받는 중이에요…")
        if not self.ctl.updater.run(True):
            self.upd_status.setText("이미 확인하는 중이에요.")
            return
        self.upd_go.setEnabled(False)
        self.ctl.updater.finished.connect(lambda r: self.upd_status.setText(r.get("msg", "")), Qt.SingleShotConnection)

    def on_accent_mode(self):
        self.accent_pick.setEnabled(self.accent_mode.currentData() == "custom")

    # ───────────── 위치·크기 ─────────────
    def prof_default(self):
        return {"margin_right": 20, "margin_top": 40, "scale": "auto", "default_place": 0, "side": "right", "valign": "center"}

    def mon_key(self):
        scr = QApplication.screens()
        i = self.monitor.currentIndex() - 1
        s = scr[i] if 0 <= i < len(scr) else QApplication.primaryScreen()
        return f"{s.geometry().width()}x{s.geometry().height()}"

    # ───────────── 독 ─────────────
    def _spin(self, lo, hi, val, step=1, suffix="", special=None):
        sp = QSpinBox()
        sp.setRange(lo, hi)
        sp.setSingleStep(step)
        if suffix:
            sp.setSuffix(suffix)
        if special:
            sp.setSpecialValueText(special)
        sp.setValue(max(lo, min(hi, int(val))))
        return sp

    def tab_dock(self, c):
        d = {**DEFAULT_CONFIG["dock"], **(c.get("dock") or {})}
        if d.get("hide_mode") == "fullscreen" and d.get("autohide"):
            d["hide_mode"] = "always"
        w = QWidget()
        lay = QVBoxLayout(w)

        # ── 독 ──
        lay.addWidget(UI.title("독"))
        lay.addWidget(UI.hint("화면 가장자리의 앱 막대예요. 값을 바꾸면 바로 반영돼요."))
        f = UI.left_form()
        self.dk_on = UI.Switch()
        self.dk_on.setChecked(bool(d["on"]))
        f.addRow("독 사용", self.dk_on)
        self.dk_size = self._spin(50, 200, d["size_pct"], 5, " %")
        UI.row(f, "크기", self.dk_size, "아이콘이 많아 화면 폭을 넘으면 자동으로 줄어요.")
        self.dk_clock = self._spin(60, 250, d["clock_pct"], 5, " %")
        UI.row(f, "시계 글자 크기", self.dk_clock, "기본 130%예요.")
        self.dk_shadow = self._spin(0, 100, d["icon_shadow"], 5, " %")
        UI.row(f, "아이콘 그림자 세기", self.dk_shadow, "0이면 그림자가 없어요.")
        self.dk_hidetb = UI.Switch()
        self.dk_hidetb.setChecked(bool(d["hide_taskbar"]))
        UI.row(f, "윈도우 작업 표시줄 숨기기", self.dk_hidetb, "독이 켜진 동안만 숨기고, 끌 때 원래대로 돌려요.")
        lay.addLayout(f)
        fold = UI.Fold()
        f = UI.left_form()
        self.dk_max = self._spin(30, 100, d["max_pct"], 5, " %")
        UI.row(f, "화면 가로에서 차지할 최대 폭", self.dk_max)
        fold.addLayout(f)
        lay.addWidget(fold)

        # ── 위치 ──
        lay.addWidget(UI.title("독 위치"))
        lay.addWidget(UI.hint("독 판의 빈 곳(또는 Ctrl+아무 곳)을 끌어서 옮길 수도 있어요. 놓은 자리가 아래 값으로 저장돼요."))
        f = UI.left_form()
        self.dk_va = QComboBox()
        for v, t in (("bottom", "화면 아래"), ("top", "화면 위"), ("center", "화면 세로 가운데")):
            self.dk_va.addItem(t, v)
        self.dk_va.setCurrentIndex(max(0, self.dk_va.findData(d["v_anchor"])))
        UI.row(f, "세로 위치", self.dk_va, "위쪽에 두면 아이콘은 아래로 커지고, 서랍·미리보기·메모·계산기도 아래로 열려요.")
        self.dk_gap = self._spin(-600, 6000, d["bottom_gap"], 5, " px")
        UI.row(f, "그 가장자리에서 떨어진 거리", self.dk_gap, "제한 없이 띄울 수 있어요. 가운데 기준에서는 아래로 +, 위로 -예요.")
        self.dk_ha = QComboBox()
        for v, t in (("center", "가운데"), ("left", "왼쪽 끝"), ("right", "오른쪽 끝")):
            self.dk_ha.addItem(t, v)
        self.dk_ha.setCurrentIndex(max(0, self.dk_ha.findData(d["h_anchor"])))
        UI.row(f, "가로 위치", self.dk_ha)
        self.dk_offx = self._spin(-6000, 6000, d["offset_x"], 10, " px")
        UI.row(f, "가로로 옮기기", self.dk_offx, "가운데 기준: 음수=왼쪽, 양수=오른쪽. 왼쪽·오른쪽 기준: 그 끝에서 안쪽으로 떨어진 거리예요.")
        self.dk_dir = QComboBox()
        for v, t in (("auto", "자동 (독이 위쪽이면 아래로, 아래쪽이면 위로)"), ("up", "항상 위로"), ("down", "항상 아래로")):
            self.dk_dir.addItem(t, v)
        self.dk_dir.setCurrentIndex(max(0, self.dk_dir.findData(d["drawer_dir"])))
        UI.row(f, "서랍·메모·계산기가 열리는 방향", self.dk_dir)
        self.dk_drag = UI.Switch()
        self.dk_drag.setChecked(bool(d["drag_move"]))
        UI.row(f, "끌어서 옮기기 허용", self.dk_drag)
        lay.addLayout(f)

        # ── 숨김 ──
        lay.addWidget(UI.title("독이 내려가는 때"))
        f = UI.left_form()
        self.dk_mode = QComboBox()
        self.dk_mode.addItem("앞 창이 화면을 꽉 채우면 내려가요", "fullscreen")
        self.dk_mode.addItem("항상 자동으로 숨겨요 (마우스가 떠나면)", "always")
        self.dk_mode.addItem("항상 보여요 (내려가지 않아요)", "never")
        self.dk_mode.setCurrentIndex(max(0, self.dk_mode.findData(d["hide_mode"])))
        f.addRow("숨김 방식", self.dk_mode)
        self.dk_tiled = UI.Switch()
        self.dk_tiled.setChecked(bool(d["hide_tiled"]))
        UI.row(f, "창을 나란히 붙여 채워도 내려가기", self.dk_tiled, "창 두 개를 좌우로 붙여 화면이 가득 차면 '꽉 채움'으로 봐요.")
        self.dk_hide = QDoubleSpinBox()
        self.dk_hide.setRange(0.5, 30.0)
        self.dk_hide.setSingleStep(0.5)
        self.dk_hide.setSuffix(" 초")
        self.dk_hide.setValue(float(d["hide_sec"]))
        UI.row(f, "마우스가 떠난 뒤 내려가기까지", self.dk_hide)
        lay.addLayout(f)
        fold = UI.Fold()
        f = UI.left_form()
        self.dk_uncover = self._spin(0, 5000, d["uncover_ms"], 100, " ms")
        UI.row(f, "꽉 채운 창에서 다른 창으로 넘어갈 때 기다리는 시간", self.dk_uncover, "창을 바꾸는 사이에 독이 잠깐 올라오지 않도록 이만큼 기다린 뒤에 판단해요. 0이면 바로 판단해요.")
        self.dk_wake_ms = self._spin(0, 1500, d["wake_ms"], 10, " ms")
        UI.row(f, "가장자리에 머물러야 올라오는 시간", self.dk_wake_ms, "0이면 닿자마자 올라와요.")
        self.dk_wake_w = self._spin(100, 3000, d["wake_w"], 50, " px")
        UI.row(f, "올라오게 하는 영역 가로", self.dk_wake_w)
        self.dk_wake_h = self._spin(2, 80, d["wake_h"], 1, " px")
        UI.row(f, "올라오게 하는 영역 세로", self.dk_wake_h)
        self.dk_show_ms = self._spin(0, 1500, d["show_ms"], 20, " ms")
        f.addRow("올라오는 시간", self.dk_show_ms)
        self.dk_hide_ms = self._spin(0, 1500, d["hide_ms"], 20, " ms")
        f.addRow("내려가는 시간", self.dk_hide_ms)
        fold.addLayout(f)
        lay.addWidget(fold)

        # ── 서랍·미리보기 ──
        lay.addWidget(UI.title("서랍·미리보기"))
        f = UI.left_form()
        self.dk_handle = QComboBox()
        self.dk_handle.addItem("늘 보여요 (아이콘이 겹치면 흐려져요)", "show")
        self.dk_handle.addItem("마우스를 올릴 때만 보여요", "hover")
        self.dk_handle.addItem("숨겨요 (서랍을 쓰지 않아요)", "off")
        self.dk_handle.setCurrentIndex(max(0, self.dk_handle.findData(d["drawer_handle"])))
        UI.row(f, "더보기 손잡이", self.dk_handle, "서랍에 넣을 프로그램은 왼쪽의 '독 프로그램' 페이지에서 골라요.")
        self.dk_prev = self._spin(0, 2000, d["preview_ms"], 10, " ms")
        UI.row(f, "미리보기가 뜨기까지", self.dk_prev, "아이콘 위에 마우스를 올리고 기다리는 시간이에요.")
        self.dk_prevmin = UI.Switch()
        self.dk_prevmin.setChecked(bool(d["preview_minimized"]))
        UI.row(f, "최소화된 창도 미리보기", self.dk_prevmin)
        self.dk_dl = self._spin(1, 12, d["downloads"])
        f.addRow("다운로드 최근 파일 개수", self.dk_dl)
        lay.addLayout(f)

        # ── 키·검색 ──
        lay.addWidget(UI.title("키·검색창"))
        f = UI.left_form()
        self.dk_winkey = UI.Switch()
        self.dk_winkey.setChecked(bool(d["win_search"]))
        UI.row(f, "윈도우 키를 독에 쓰기", self.dk_winkey, "한 번 누르면 독이 나타나요. 시작 메뉴는 열리지 않고, Win+E 같은 조합은 그대로예요.")
        self.dk_winopen = QComboBox()
        for v, t in (("both", "길게 누르기 · 두 번 누르기 둘 다"), ("hold", "길게 누르기만"), ("double", "두 번 누르기만")):
            self.dk_winopen.addItem(t, v)
        self.dk_winopen.setCurrentIndex(max(0, self.dk_winopen.findData(d["win_open"])))
        UI.row(f, "검색창 여는 방법", self.dk_winopen, "윈도우 키를 길게 누르거나 빠르게 두 번 누르면 독 검색창이 열려요.")
        self.dk_widgetkey = UI.Switch()
        self.dk_widgetkey.setChecked(bool(d["widget_key"]))
        UI.row(f, "` 키를 길게 누르면 위젯 열기·닫기", self.dk_widgetkey)
        self.dk_spos = QComboBox()
        for v, t in (("dock", "독 옆"), ("center", "화면 위쪽 가운데"), ("top", "화면 맨 위쪽")):
            self.dk_spos.addItem(t, v)
        self.dk_spos.setCurrentIndex(max(0, self.dk_spos.findData(d["search_pos"])))
        UI.row(f, "검색창 위치", self.dk_spos)
        lay.addLayout(f)
        fold = UI.Fold()
        f = UI.left_form()
        self.dk_winhold = self._spin(150, 3000, d["win_hold_ms"], 50, " ms")
        UI.row(f, "윈도우 키 길게 누르는 시간", self.dk_winhold)
        self.dk_windbl = self._spin(150, 1000, d["win_double_ms"], 50, " ms")
        UI.row(f, "윈도우 키 두 번 누르는 간격", self.dk_windbl, "첫 번째와 두 번째 누름 사이가 이 시간 안이면 두 번 누른 것으로 쳐요.")
        self.dk_bthold = self._spin(150, 3000, d["bt_hold_ms"], 50, " ms")
        UI.row(f, "` 키 길게 누르는 시간", self.dk_bthold)
        self.dk_sdx = self._spin(-6000, 6000, d["search_dx"], 10, " px")
        UI.row(f, "검색창 가로 미세 조정", self.dk_sdx, "음수는 왼쪽, 양수는 오른쪽이에요.")
        self.dk_sdy = self._spin(-6000, 6000, d["search_dy"], 10, " px")
        UI.row(f, "검색창 세로 미세 조정", self.dk_sdy, "음수는 위쪽, 양수는 아래쪽이에요.")
        fold.addLayout(f)
        lay.addWidget(fold)

        # ── 상태 막대 ──
        lay.addWidget(UI.title("상태 막대"))
        lay.addWidget(UI.hint("날씨·배터리·소리·트레이 칸이에요. 소리 칸은 오른쪽 클릭 = 볼륨, 왼쪽 클릭 = 음악 조절이고, 막대를 끌어서 옮길 수 있어요."))
        f = UI.left_form()
        self.dk_status = UI.Switch()
        self.dk_status.setChecked(bool(d["status_bar"]))
        f.addRow("상태 막대 보이기", self.dk_status)
        self.dk_st_always = UI.Switch()
        self.dk_st_always.setChecked(bool(d["status_always"]))
        UI.row(f, "독이 내려가도 계속 보이기", self.dk_st_always)
        self.dk_st_tray = UI.Switch()
        self.dk_st_tray.setChecked(bool(d["status_tray"]))
        UI.row(f, "트레이(^) 단추", self.dk_st_tray, "누르면 윈도우의 '숨겨진 아이콘' 창이 ^ 단추 위에 열려요.")
        self.dk_mq = UI.Switch()
        self.dk_mq.setChecked(bool(d["music_marquee"]))
        UI.row(f, "음악 창의 긴 제목 흐르기", self.dk_mq, "소리 칸을 눌러 여는 음악 창에서, 칸보다 긴 제목·가수 이름이 옆으로 흘러요.")
        self.dk_mqs = QComboBox()
        for v, t in (("slow", "느리게"), ("normal", "보통"), ("fast", "빠르게")):
            self.dk_mqs.addItem(t, v)
        self.dk_mqs.setCurrentIndex(max(0, self.dk_mqs.findData(d["music_marquee_speed"])))
        UI.row(f, "흐르는 속도", self.dk_mqs)
        self.dk_st_h = QComboBox()
        for v, t in (("right", "오른쪽 모서리"), ("left", "왼쪽 모서리")):
            self.dk_st_h.addItem(t, v)
        self.dk_st_h.setCurrentIndex(max(0, self.dk_st_h.findData(d["status_h"])))
        UI.row(f, "가로 위치", self.dk_st_h)
        self.dk_st_v = QComboBox()
        for v, t in (("bottom", "화면 아래"), ("top", "화면 위")):
            self.dk_st_v.addItem(t, v)
        self.dk_st_v.setCurrentIndex(max(0, self.dk_st_v.findData(d["status_v"])))
        UI.row(f, "세로 위치", self.dk_st_v)
        lay.addLayout(f)
        fold = UI.Fold()
        f = UI.left_form()
        self.dk_st_right = self._spin(-1, 6000, d["status_right"], 5, " px", "자동")
        UI.row(f, "모서리에서 가로로 떨어진 거리", self.dk_st_right, "자동 = 오른쪽 기준일 때 위젯의 오른쪽 끝에 맞춰요.")
        self.dk_st_bottom = self._spin(-1, 6000, d["status_bottom"], 5, " px", "자동")
        UI.row(f, "모서리에서 세로로 떨어진 거리", self.dk_st_bottom, "자동 = 독이 아래쪽일 때 독 판의 세로 가운데에 맞춰요. 숫자를 넣으면 독과 따로 움직여요.")
        self.dk_st_gap = self._spin(0, 40, d["status_gap"], 1, " px")
        UI.row(f, "칸 사이 간격", self.dk_st_gap)
        self.dk_st_pad = self._spin(0, 30, d["status_pad"], 1, " px")
        UI.row(f, "막대 안쪽 여백", self.dk_st_pad)
        fold.addLayout(f)
        lay.addWidget(fold)
        lay.addStretch(1)
        return w

    def dock_conf(self):
        mode = self.dk_mode.currentData()
        return {"on": self.dk_on.isChecked(), "size_pct": self.dk_size.value(), "max_pct": self.dk_max.value(),
                "hide_mode": mode, "autohide": mode == "always", "hide_sec": round(self.dk_hide.value(), 1),
                "wake_ms": self.dk_wake_ms.value(), "wake_w": self.dk_wake_w.value(), "wake_h": self.dk_wake_h.value(),
                "show_ms": self.dk_show_ms.value(), "hide_ms": self.dk_hide_ms.value(),
                "bottom_gap": self.dk_gap.value(), "offset_x": self.dk_offx.value(), "v_anchor": self.dk_va.currentData(), "h_anchor": self.dk_ha.currentData(),
                "drawer_dir": self.dk_dir.currentData(), "drag_move": self.dk_drag.isChecked(), "clock_pct": self.dk_clock.value(), "icon_shadow": self.dk_shadow.value(),
                "win_hold_ms": self.dk_winhold.value(), "win_double_ms": self.dk_windbl.value(), "win_open": self.dk_winopen.currentData(), "bt_hold_ms": self.dk_bthold.value(), "search_pos": self.dk_spos.currentData(),
                "search_dx": self.dk_sdx.value(), "search_dy": self.dk_sdy.value(), "hide_tiled": self.dk_tiled.isChecked(), "uncover_ms": self.dk_uncover.value(),
                "status_h": self.dk_st_h.currentData(), "status_v": self.dk_st_v.currentData(), "status_always": self.dk_st_always.isChecked(),
                "status_tray": self.dk_st_tray.isChecked(), "music_marquee": self.dk_mq.isChecked(), "music_marquee_speed": self.dk_mqs.currentData(),
                "hide_taskbar": self.dk_hidetb.isChecked(), "win_search": self.dk_winkey.isChecked(), "widget_key": self.dk_widgetkey.isChecked(),
                "drawer_handle": self.dk_handle.currentData(), "preview_ms": self.dk_prev.value(), "preview_minimized": self.dk_prevmin.isChecked(),
                "downloads": self.dk_dl.value(), "status_bar": self.dk_status.isChecked(),
                "status_gap": self.dk_st_gap.value(), "status_pad": self.dk_st_pad.value(),
                "status_right": self.dk_st_right.value(), "status_bottom": self.dk_st_bottom.value()}

    def tab_pos(self, c):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(UI.title("위치·크기"))
        f = UI.left_form()
        self.monitor = QComboBox()
        self.monitor.addItem("주 모니터")
        screens = QApplication.screens()
        for i, s in enumerate(screens):
            self.monitor.addItem(f"{i}번 모니터 ({s.geometry().width()}x{s.geometry().height()})")
        self.monitor.setCurrentIndex(c["monitor"] + 1 if 0 <= c["monitor"] < len(screens) else 0)
        f.addRow("위젯을 띄울 모니터", self.monitor)
        self.prof_label = QLabel()
        f.addRow("해상도 프로필", self.prof_label)
        self.mr, self.mt = QSpinBox(), QSpinBox()
        for sp in (self.mr, self.mt):
            sp.setRange(0, 600)
            sp.setSingleStep(5)
        self.same_scale = QCheckBox("모든 모니터에 같은 배율")
        self.same_scale.setChecked(bool(c.get("same_scale", True)))
        self.scale_g = QSpinBox()
        self.scale_g.setRange(50, 300)
        self.scale_g.setSingleStep(5)
        self.scale_g.setSuffix(" %")
        self.scale_g.setValue(max(50, min(300, int(c.get("scale_pct", 100)))))
        g_box = QWidget()
        g_l = QHBoxLayout(g_box)
        g_l.setContentsMargins(0, 0, 0, 0)
        g_l.addWidget(self.same_scale)
        g_l.addWidget(self.scale_g)
        g_l.addStretch(1)
        self.scale_auto = QCheckBox("자동 (해상도에 맞춤)")
        self.scale_pct = QSpinBox()
        self.scale_pct.setRange(50, 300)
        self.scale_pct.setSingleStep(5)
        self.scale_pct.setSuffix(" %")
        self.scale_auto.toggled.connect(lambda on: self.scale_pct.setEnabled(not on and not self.same_scale.isChecked()))
        self.same_scale.toggled.connect(self.on_same_scale)
        sc_box = QWidget()
        sc_l = QHBoxLayout(sc_box)
        sc_l.setContentsMargins(0, 0, 0, 0)
        sc_l.addWidget(self.scale_auto)
        sc_l.addWidget(self.scale_pct)
        sc_l.addStretch(1)
        self.dplace = QComboBox()
        self.side = QComboBox()
        self.side.addItem("오른쪽", "right")
        self.side.addItem("왼쪽", "left")
        f.addRow("위젯을 붙일 쪽", self.side)
        f.addRow("옆 여백(px)", self.mr)
        self.valign = QComboBox()
        self.valign.addItem("화면 세로 가운데", "center")
        self.valign.addItem("위쪽에 붙임 (아래 위쪽 여백만큼 띄움)", "top")
        self.valign.addItem("아래쪽에 붙임 (아래 여백만큼 띄움)", "bottom")
        self.valign.currentIndexChanged.connect(lambda *_: self.mt.setEnabled(self.valign.currentData() in ("top", "bottom")))
        f.addRow("위젯 세로 위치", self.valign)
        f.addRow("위/아래 여백(px)", self.mt)
        UI.row(f, "크기 배율", g_box, "켜 두면 모니터를 바꿔도 위젯 크기(배율)가 그대로예요. 5% 단위로 바꾸거나 직접 입력하세요.")
        UI.row(f, "모니터별 배율", sc_box, "위 '같은 배율'을 끄면 이 모니터(해상도)만의 배율을 따로 정해요. 자동은 화면의 긴 쪽 ÷ 1920 이에요.")
        f.addRow("처음 보여줄 날씨 장소", self.dplace)
        lay.addLayout(f)
        lay.addWidget(UI.hint("위 값들은 해상도(예: 1920x1080, 1080x1920)별로 따로 저장돼요. 모니터를 세로로 돌리면 해상도가 가로세로 바뀐 새 프로필이 생겨요. 회사·집 모니터가 다르면 각각 열어서 맞추세요."))
        lay.addWidget(hline())
        lay.addWidget(UI.title("격자와 애니메이션"))
        fg = UI.left_form()
        self.gcols, self.grows = QSpinBox(), QSpinBox()
        self.gcols.setRange(3, 6)
        self.grows.setRange(6, 16)
        self.gcols.setValue(int(c.get("grid_cols", 4)))
        self.grows.setValue(int(c.get("grid_rows", 11)))
        self.fps = QSpinBox()
        self.fps.setRange(30, 144)
        self.fps.setValue(int(c.get("anim_fps", 120)))
        self.ranim = QSpinBox()
        self.ranim.setRange(0, 1000)
        self.ranim.setSingleStep(20)
        self.ranim.setValue(int(c.get("resize_anim_ms", 220)))
        UI.row(fg, "격자 가로 칸 수", self.gcols, "3~6. 바꾸면 칸에 맞춰 박스가 줄거나 옮겨져요 (위치 설정에서 다시 다듬을 수 있어요).")
        UI.row(fg, "격자 세로 칸 수", self.grows, "6~16. 줄이면 아래쪽 박스가 위로 올라와요.")
        UI.row(fg, "애니메이션 부드러움(초당)", self.fps, "높을수록 부드러워요 (30~144). 모니터 주사율보다 높일 필요는 없어요.")
        UI.row(fg, "크기 바뀔 때 늘어나는 시간(ms)", self.ranim, "위치 설정에서 박스 크기를 바꿀 때 늘어나는 애니메이션 시간이에요. 0 이면 바로 바뀌어요.")
        lay.addLayout(fg)
        lay.addWidget(hline())
        lay.addWidget(UI.title("위젯이 나타나고 사라지기"))
        f2 = UI.left_form()
        self.trig = QSpinBox()
        self.trig.setRange(2, 200)
        self.trig.setValue(int(c["trigger_height"]))
        self.hd = QDoubleSpinBox()
        self.hd.setRange(0, 10)
        self.hd.setSingleStep(0.1)
        self.hd.setValue(float(c["hide_delay_sec"]))
        self.fi, self.fo = QSpinBox(), QSpinBox()
        for sp, v in ((self.fi, c["fade_in_ms"]), (self.fo, c["fade_out_ms"])):
            sp.setRange(0, 2000)
            sp.setValue(int(v))
        UI.row(f2, "마우스 인식 띠 두께(px)", self.trig, "화면 옆 가장자리(위젯을 붙인 쪽)에서 이 두께만큼 마우스를 대면 나타나요. 세로 범위는 위젯 높이만큼이에요.")
        self.sw_widget = UI.Switch()
        self.sw_widget.setChecked(bool(c.get("widget_on", True)))
        UI.row(f2, "위젯 켜기", self.sw_widget, "끄면 오른쪽(또는 왼쪽) 위젯과 흰색 안내 막대, 화면 모서리의 배터리 팝업이 나타나지 않아요. 독과 상태 막대는 그대로예요. 독 우클릭 메뉴에서도 켜고 끌 수 있어요.")
        self.sw_bar = UI.Switch()
        self.sw_bar.setChecked(bool(c.get("show_bar", True)))
        UI.row(f2, "화면 옆 흰색 안내 막대", self.sw_bar, "위젯을 열 때 마우스를 댈 자리를 흰색 막대로 항상 보여줘요. 클릭은 막대를 그대로 통과해요.")
        self.bar_gap = QSpinBox()
        self.bar_gap.setRange(0, 200)
        self.bar_gap.setSingleStep(1)
        self.bar_gap.setSuffix(" px")
        self.bar_gap.setValue(int(c.get("bar_gap", 10)))
        UI.row(f2, "흰색 막대 — 화면 가장자리에서 안쪽으로", self.bar_gap, "클수록 화면 끝에서 안쪽으로 들어와요. 마우스 인식 띠도 막대를 포함하도록 늘어나요.")
        self.bar_shift = QSpinBox()
        self.bar_shift.setRange(-2000, 2000)
        self.bar_shift.setSingleStep(5)
        self.bar_shift.setSuffix(" px")
        self.bar_shift.setValue(int(c.get("bar_shift", 0)))
        UI.row(f2, "흰색 막대 — 위·아래 옮기기", self.bar_shift, "기본은 위젯 세로 중심이에요. 양수는 아래로, 음수는 위로 옮겨요.")
        f2.addRow("사라지기까지 기다림(초)", self.hd)
        f2.addRow("나타나는 시간(ms, 0=바로)", self.fi)
        f2.addRow("사라지는 시간(ms, 0=바로)", self.fo)
        lay.addLayout(f2)
        lay.addStretch(1)
        self.cur_key = self.mon_key()
        self.refill_places()
        self.load_prof()
        self.monitor.currentIndexChanged.connect(self.on_monitor)
        self.dplace.activated.connect(self.on_dplace)
        self.places_tab.changed.connect(self.refill_places)
        return w

    def refill_places(self):
        names = self.places_tab.names()
        self.dplace.blockSignals(True)
        self.dplace.clear()
        self.dplace.addItems(names)
        i = self.places_tab.index_of(self.dplace_id) if self.dplace_id is not None else None
        self.dplace.setCurrentIndex(i if i is not None else min(max(self.dplace.currentIndex(), 0), len(names) - 1))
        self.dplace.blockSignals(False)
        self.on_dplace()

    def on_dplace(self, *_):
        i = self.dplace.currentIndex()
        if 0 <= i < len(self.places_tab.places):
            self.dplace_id = self.places_tab.places[i]["_id"]

    def load_prof(self):
        key = self.cur_key
        p = self.profiles.setdefault(key, self.prof_default())
        self.prof_label.setText(key)
        self.side.setCurrentIndex(1 if p.get("side") == "left" else 0)
        self.mr.setValue(int(p.get("margin_right", 20)))
        self.mt.setValue(int(p.get("margin_top", 40)))
        self.valign.setCurrentIndex({"top": 1, "bottom": 2}.get(p.get("valign"), 0))
        self.mt.setEnabled(self.valign.currentData() in ("top", "bottom"))
        sc = p.get("scale", "auto")
        auto = not isinstance(sc, (int, float)) or sc <= 0
        self.scale_auto.setChecked(auto)
        self.scale_pct.setValue(100 if auto else max(50, min(300, int(round(float(sc) * 100 / 5) * 5))))
        self.scale_pct.setEnabled(not auto and not self.same_scale.isChecked())
        self.scale_auto.setEnabled(not self.same_scale.isChecked())
        dp = int(p.get("default_place", 0))
        if key not in self.stored:
            dp = self.places_tab.remap(dp)
        dp = max(0, min(dp, len(self.places_tab.places) - 1))
        self.dplace.setCurrentIndex(dp)
        self.on_dplace()

    def store_prof(self, key):
        p = self.profiles.setdefault(key, self.prof_default())
        p["margin_right"], p["margin_top"] = self.mr.value(), self.mt.value()
        p["side"] = self.side.currentData()
        p["valign"] = self.valign.currentData()
        p["scale"] = "auto" if self.scale_auto.isChecked() else self.scale_pct.value() / 100.0
        p["default_place"] = max(0, self.dplace.currentIndex())
        self.stored.add(key)

    def on_monitor(self, *_):
        self.store_prof(self.cur_key)
        self.cur_key = self.mon_key()
        self.load_prof()

    # ───────────── 저장 ─────────────
    def ap_refresh_status(self):
        import airpods
        r = airpods.WATCHER.latest(600)
        txt = f"상태: {airpods.WATCHER.status}"
        if r:
            f = lambda v: f"{v}%" if v >= 0 else "?"
            txt += f" · 마지막으로 읽은 값: 왼쪽 {f(r['left'])}, 오른쪽 {f(r['right'])}, 케이스 {f(r['case'])}"
        self.ap_status.setText(txt)

    def hv_conf(self):
        base = self.ctl.cfg.get("hover") or DEFAULT_CONFIG["hover"]
        out = copy.deepcopy(base)
        out.pop("clock", None)
        out.setdefault("bt", {})["on"] = self.sw_hv_bt.isChecked()
        out["dwell_ms"], out["corner_px"] = self.hv_dwell.value(), self.hv_corner.value()
        return out

    def ap_conf(self):
        return {"on": self.sw_ap.isChecked(), "hold_sec": round(self.ap_hold.value(), 1),
                "min_rssi": int(self.ap_rssi.currentData()), "anim": self.sw_ap_anim.isChecked(), "spin": self.ap_spin.currentData()}

    def ap_preview(self):
        import airpods
        r = airpods.WATCHER.latest(600) or {"left": 100, "right": 100, "case": 90, "charging_left": True, "charging_right": False, "charging_case": False}
        self.ctl.show_airpods(r, conf=self.ap_conf())

    def chime_add_time(self):
        t = f"{self.chime_h.value():02d}:{self.chime_m.value():02d}"
        have = [self.chime_list.item(i).text() for i in range(self.chime_list.count())]
        if t not in have:
            have.append(t)
            self.chime_list.clear()
            self.chime_list.addItems(sorted(have))

    def chime_del_time(self):
        for it in self.chime_list.selectedItems():
            self.chime_list.takeItem(self.chime_list.row(it))

    def select_page(self, label):
        """왼쪽 목록에서 이름이 label 인 화면으로 이동해요 (독·상태 막대 우클릭 메뉴가 써요). 없으면 그대로 둬요."""
        for r in range(self.nav.count()):
            it = self.nav.item(r)
            if it.text() == label and r in self._rows:
                self.nav.setCurrentRow(r)
                return True
        return False

    def chime_conf(self):
        """설정창에 지금 입력된 알림 설정 (저장 전이어도 '미리 보기'에 쓰려고 따로 모아요)."""
        return {"on": self.sw_chime.isChecked(), "hold_sec": round(self.chime_hold.value(), 1),
                "size_pct": self.chime_size.value(), "shake": self.chime_shake.isChecked(), "times_on": self.sw_times.isChecked(),
                "times": [self.chime_list.item(i).text() for i in range(self.chime_list.count())],
                "bg_color": self.chime_bg.value(), "text_color": self.chime_fg.value(), "bg_opacity": self.chime_op.value(),
                "fade_ms": round(self.chime_fade.value() * 1000), "time_fmt": self.chime_fmt.currentData()}

    def collect(self):
        c = copy.deepcopy(self.ctl.cfg)          # 위젯별 설정창에서 바꾼 값을 덮어쓰지 않게 가장 최근 설정에서 시작해요
        c["theme"] = self.theme.currentData()
        mode = self.accent_mode.currentData()
        c["accent"] = (self.accent_pick.value() or "auto") if mode == "custom" else mode
        c["panel_background"], c["shadow"] = self.sw_panel.isChecked(), self.sw_shadow.isChecked()
        c["background_opacity"] = round(self.opacity.value() / 100.0, 2)
        c["page_on_show"] = self.page_pos.currentData()
        c["chime"] = {**DEFAULT_CONFIG["chime"], **(self.ctl.cfg.get("chime") or {}), **self.chime_conf()}
        c["dock"] = {**DEFAULT_CONFIG["dock"], **(self.ctl.cfg.get("dock") or {}), **self.dock_conf()}
        c["todo"] = {**DEFAULT_CONFIG["todo"], **(self.ctl.cfg.get("todo") or {}), "keep_days": self.todo_keep.value()}
        c["hover"] = self.hv_conf()
        c["airpods"] = {**DEFAULT_CONFIG["airpods"], **(self.ctl.cfg.get("airpods") or {}), **self.ap_conf()}
        c["suppress"] = {"fullscreen": self.sw_full_screen.isChecked(), "maximized": self.sw_maximized.isChecked(),
                         "apps": [x.strip() for x in self.sup_apps.toPlainText().splitlines() if x.strip()],
                         "require_key": self.sup_key.currentData()}
        c["monitor"] = self.monitor.currentIndex() - 1
        self.store_prof(self.cur_key)
        profs = copy.deepcopy(self.profiles)
        for key, p in profs.items():
            if key not in self.stored:
                p["default_place"] = self.places_tab.remap(int(p.get("default_place", 0)))
        c["profiles"] = profs
        c["same_scale"], c["scale_pct"] = self.same_scale.isChecked(), self.scale_g.value()
        c["show_bar"] = self.sw_bar.isChecked()
        c["widget_on"] = self.sw_widget.isChecked()
        c["bar_gap"], c["bar_shift"] = self.bar_gap.value(), self.bar_shift.value()
        c["auto_update"] = self.sw_upd.isChecked()
        c["update_repo"] = self.upd_repo.text().strip()
        c["update_branch"] = self.upd_branch.text().strip() or "main"
        c["update_hours"] = self.upd_hours.value()
        c["trigger_height"], c["hide_delay_sec"] = self.trig.value(), round(self.hd.value(), 2)
        c["grid_cols"], c["grid_rows"] = self.gcols.value(), self.grows.value()
        c["anim_fps"], c["resize_anim_ms"] = self.fps.value(), self.ranim.value()
        c["fade_in_ms"], c["fade_out_ms"] = self.fi.value(), self.fo.value()
        c["places"] = self.places_tab.collect()
        c["weather_url"] = self.places_tab.wurl.text().strip() or DEFAULT_CONFIG["weather_url"]
        c["weather_model"] = self.places_tab.wmodel.currentData() or ""
        c["weather_kma_key"] = self.places_tab.wkey.text().strip()
        c["apps"] = self.apps_tab.collect()
        c["app_paths"] = self.apps_tab.paths()
        return c

    def apply_(self):
        """화면의 값을 저장하고 위젯에 반영해요. 바뀐 것이 없으면 아무것도 다시 하지 않아요."""
        cfg = self.collect()
        cals = self.cals_tab.collect()
        cals_changed = False
        if cals or calendar_sync.CALENDARS_FILE.exists():
            cals_changed = calendar_sync.save_calendars(cals)
        want = self.auto.isChecked()
        if want != self._auto_state:                              # 자동 실행은 바꿨을 때만 레지스트리에 써요
            self._auto_state = want                               # 실패해도 같은 경고가 계속 뜨지 않게 먼저 기록해요
            try:
                set_autostart(want)
            except Exception as exc:                              # noqa: BLE001
                QMessageBox.warning(self, "자동 실행", f"자동 실행 설정에 실패했어요: {exc}")
        changed = self.ctl.apply_config(cfg)
        dock_changed = self.dockapps_tab.apply()
        if cals_changed:
            self.ctl.calendars_changed()
        if changed or cals_changed or dock_changed:
            self.backup_tab.fill()
        self.note.setText("적용했어요." if (changed or cals_changed or dock_changed) else "바뀐 내용이 없어요.")
        return True

    def reject(self):
        """닫기: 바꾼 값은 버리지 않고 자동으로 저장해요 (내보내기가 필요 없어요)."""
        try:
            self.apply_()
        except Exception as exc:                                # noqa: BLE001
            print("자동 저장 실패:", exc)
        super().reject()

    def ok(self):
        if self.apply_():
            self.accept()

    # ───────────── 내보내기 · 가져오기 ─────────────
    def export_cfg(self, with_ical=False):
        path, _ = QFileDialog.getSaveFileName(self, "설정 내보내기", "widget_settings.json", "JSON (*.json)")
        if not path:
            return
        data = {"config": self.collect(), "layout": load_json("layout.json", {})}
        data["config"].pop("weather_kma_key", None)                 # 인증키는 내보낸 파일에 넣지 않아요
        if with_ical:
            data["calendars"] = self.cals_tab.collect()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        self.note.setText("내보냈어요." + ("" if with_ical else " (카카오 캘린더 주소는 빠졌어요)"))

    def import_cfg(self):
        path, _ = QFileDialog.getOpenFileName(self, "설정 가져오기", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            cfg = from_raw(data.get("config", {}))
            lay = {k: LS.normalize(v) for k, v in (data.get("layout") or {}).items() if k in ("simple", "full") and LS.valid_pages(v)}
            self.ctl.layouts = {**self.ctl.layouts, **lay}
            LS.save_layouts(self.ctl.layouts)
            if "calendars" in data:
                calendar_sync.save_calendars(data["calendars"])
            self.ctl.apply_config(cfg, force=True)                 # 배치도 바뀌었을 수 있어서 전부 새로 반영해요
            self.accept()
        except Exception as exc:                                # noqa: BLE001
            QMessageBox.warning(self, "가져오기", f"가져오지 못했어요: {exc}")
