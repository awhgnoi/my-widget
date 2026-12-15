"""경량판 컨트롤러: 트레이 아이콘 + 할 일 팝업 + 정시 알림 + 할 일 시간 알림. (위젯·독·날씨·음악 등은 없어요)"""
import ctypes
import sys
from datetime import datetime
from types import SimpleNamespace

from PySide6.QtCore import QAbstractNativeEventFilter, QRect, QTimer, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QCursor, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

import errlog
import lite_update
import todo_store
from cal_dialog import CalDialog
from calendar_popup import CalendarPopup
from chime import ChimePopup
from common import load_json, save_json
from lite_events import LiteEvents
from paths import ROOT
from theme import T
from todo_alert import TodoAlertPopup
from todo_popup import TodoPopup

CONFIG = "lite.json"
DEFAULTS = {"chime_on": True, "todo_alert_on": True, "time_fmt": "ampm", "keep_days": 3, "scale_pct": 100,
            "hold_sec": 5.0, "hotkey_on": True, "grace_min": 10, "week_start": "sun", "cal_refresh_min": 30,
            "auto_update": True, "update_repo": "awhgnoi/my-widget", "update_branch": "main", "update_path": "todo-lite", "update_hours": 6}
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "TodoLite"
HOTKEY_TODO, HOTKEY_CAL = 0x7A11, 0x7A12
WM_HOTKEY = 0x0312


def clean_config(raw):
    """lite.json 에서 읽은 값을 허용 범위로 맞춰요 (손으로 고쳐도 프로그램이 멈추지 않게)."""
    c = dict(DEFAULTS)
    if isinstance(raw, dict):
        c.update({k: v for k, v in raw.items() if k in DEFAULTS})
    for k in ("chime_on", "todo_alert_on", "hotkey_on"):
        c[k] = bool(c[k])
    if c["time_fmt"] not in ("ampm", "h24"):
        c["time_fmt"] = "ampm"
    if c["week_start"] not in ("sun", "mon"):
        c["week_start"] = "sun"
    c["auto_update"] = bool(c["auto_update"])
    if not lite_update.valid_repo(c["update_repo"]):
        c["update_repo"] = DEFAULTS["update_repo"]
    if not lite_update.valid_path(c["update_path"]):
        c["update_path"] = DEFAULTS["update_path"]
    c["update_branch"] = str(c["update_branch"]).strip() or "main"
    for k, kind, lo, hi in (("keep_days", int, 0, 30), ("scale_pct", int, 50, 300), ("grace_min", int, 0, 120), ("cal_refresh_min", int, 5, 1440), ("update_hours", int, 1, 168), ("hold_sec", float, 0.5, 60.0)):
        try:
            c[k] = max(lo, min(hi, kind(c[k])))                 # 값마다 따로 맞춰요 (하나가 틀려도 나머지는 그대로)
        except (TypeError, ValueError):
            c[k] = DEFAULTS[k]
    return c


def make_icon():
    """트레이 아이콘: 둥근 네모 안에 체크 표시 (그림 파일 없이 코드로 그려요)."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(T.accent))
    p.drawRoundedRect(4, 4, 56, 56, 15, 15)
    path = QPainterPath()
    path.moveTo(19, 33)
    path.lineTo(28, 42)
    path.lineTo(46, 22)
    pen = QPen(QColor("#ffffff"), 6.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.end()
    return QIcon(pm)


def autostart_cmd():
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        exe = exe[:-10] + "pythonw.exe"                         # 콘솔 창이 뜨지 않게
    return f'"{exe}" "{ROOT / "main.py"}"'


def autostart_get():
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, RUN_NAME)[0])
    except OSError:
        return False


def autostart_set(on):
    """윈도우 시작 시 자동 실행 (현재 사용자의 Run 항목). 성공하면 True."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, autostart_cmd())
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, fns):
        super().__init__()
        self.fns = fns                                          # {단축키 번호: 부를 함수}

    def nativeEventFilter(self, event_type, message):
        try:
            if sys.platform == "win32" and bytes(event_type) == b"windows_generic_MSG":
                from ctypes import wintypes
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam in self.fns:
                    self.fns[msg.wParam]()
        except Exception as exc:                                # noqa: BLE001
            print("단축키 처리 실패:", exc)
        return False, 0


class LiteController:
    def __init__(self, app, cfg=None):
        self.app = app
        self.cfg = {"background_opacity": 0.86}                 # TodoPopup 이 읽는 값
        self.conf = clean_config(cfg if cfg is not None else load_json(CONFIG, {}))
        self.geo = SimpleNamespace(scale=self.conf["scale_pct"] / 100.0, screen=QGuiApplication.primaryScreen())
        self.chime = ChimePopup()
        self.todo_alert = TodoAlertPopup()
        self.todo_items = todo_store.load()
        now = datetime.now()
        todo_store.tidy(self.todo_items, now, self.conf["keep_days"])
        todo_store.sort_items(self.todo_items, todo_store.today_str(now))
        todo_store.save(self.todo_items)
        self.todo_pop = None
        self.cal_pop = None
        self.events = LiteEvents()
        self.updater = None
        self.cal_dlg = None
        self._manual_update = False
        self._key = None                                        # 마지막으로 살핀 '분'
        self._hk_filter = None
        self.last_err_note = 0.0
        self.tray = QSystemTrayIcon(make_icon(), app)
        self.tray.setToolTip("할 일 · 알림")
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.build_menu)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_click)
        self.tray.show()
        self.build_menu()
        self.timer = QTimer(app)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.apply_hotkey()
        self.ev_timer = QTimer(app)
        self.ev_timer.timeout.connect(self.refresh_events)
        self.ev_timer.start(self.conf["cal_refresh_min"] * 60000)
        QTimer.singleShot(1500, self.refresh_events)
        self.updater = lite_update.LiteUpdater(self)
        self.updater.finished.connect(self._update_done)
        self.tick()

    # ---------- 설정 ----------
    def save_conf(self):
        save_json(CONFIG, self.conf)

    def set_conf(self, key, value):
        self.conf = clean_config({**self.conf, key: value})
        self.geo.scale = self.conf["scale_pct"] / 100.0
        self.save_conf()
        if key == "hotkey_on":
            self.apply_hotkey()
        if key in ("auto_update", "update_hours") and self.updater is not None:
            self.updater.reschedule()
        if key == "cal_refresh_min":
            self.ev_timer.start(self.conf["cal_refresh_min"] * 60000)

    # ---------- 메뉴 ----------
    def build_menu(self):
        m = self.menu
        m.clear()
        c = self.conf
        m.addAction("할 일 열기", self.toggle_todo)
        m.addAction("달력 열기", self.toggle_calendar)
        m.addAction("새 할 일 추가", lambda: self.open_todo(add=True))
        m.addSeparator()
        self._check(m, "정시 알림", c["chime_on"], lambda v: self.set_conf("chime_on", v))
        self._check(m, "할 일 시간 알림", c["todo_alert_on"], lambda v: self.set_conf("todo_alert_on", v))
        sub = m.addMenu("시간 표시")
        self._radio(sub, [("오전/오후 (12시간)", "ampm"), ("24시간", "h24")], c["time_fmt"], lambda v: self.set_conf("time_fmt", v))
        sub = m.addMenu("지난 할 일 보관")
        self._radio(sub, [("보관 안 함", 0), ("1일", 1), ("3일", 3), ("7일", 7), ("14일", 14)], c["keep_days"], self._set_keep)
        sub = m.addMenu("주 시작 요일")
        self._radio(sub, [("일요일", "sun"), ("월요일", "mon")], c["week_start"], lambda v: self.set_conf("week_start", v))
        sub = m.addMenu("크기")
        self._radio(sub, [("작게", 85), ("보통", 100), ("크게", 120), ("아주 크게", 150)], c["scale_pct"], lambda v: self.set_conf("scale_pct", v))
        m.addAction("알림 미리 보기", self.preview_alert)
        m.addSeparator()
        m.addAction("캘린더 주소 설정…", self.open_cal_dialog)
        m.addAction("일정 지금 불러오기", lambda: self.refresh_events(True))
        m.addSeparator()
        m.addAction("업데이트 받기 (새 버전 있음)" if self.updater is not None and self.updater.available else "업데이트 받기", self.update_now)
        self._check(m, "자동 업데이트", c["auto_update"], lambda v: self.set_conf("auto_update", v))
        self._check(m, "단축키 사용 (Ctrl+Alt+T 할 일, Ctrl+Alt+C 달력)", c["hotkey_on"], lambda v: self.set_conf("hotkey_on", v))
        if sys.platform == "win32":
            self._check(m, "윈도우 시작 시 자동 실행", autostart_get(), self._set_autostart)
        m.addSeparator()
        m.addAction("종료", self.quit)

    def _check(self, menu, text, on, fn):
        a = QAction(text, menu)
        a.setCheckable(True)
        a.setChecked(bool(on))
        a.toggled.connect(fn)
        menu.addAction(a)

    def _radio(self, menu, items, cur, fn):
        g = QActionGroup(menu)
        g.setExclusive(True)
        for text, val in items:
            a = QAction(text, menu)
            a.setCheckable(True)
            a.setChecked(val == cur)
            a.triggered.connect(lambda _=False, v=val: fn(v))
            g.addAction(a)
            menu.addAction(a)

    def _set_keep(self, days):
        self.set_conf("keep_days", days)
        self.tidy(datetime.now(), force=True)

    def _set_autostart(self, on):
        if not autostart_set(on):
            self.notify("자동 실행", "윈도우 시작 설정을 바꾸지 못했어요.")

    # ---------- 할 일 ----------
    def _tray_click(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.toggle_todo()
        elif reason == QSystemTrayIcon.MiddleClick:
            self.toggle_calendar()

    def anchor_rect(self):
        """팝업이 뜰 기준 자리: 트레이 아이콘 근처(못 구하면 마우스 자리)."""
        g = self.tray.geometry()
        if g.isValid() and not g.isEmpty():
            return QRect(g)
        pos = QCursor.pos()
        return QRect(pos.x() - 16, pos.y() - 16, 32, 32)

    def toggle_todo(self):
        if self.todo_pop is not None:
            self.todo_pop.close_now()
        else:
            self.open_todo()

    def open_todo(self, add=False, date=None):
        if self.todo_pop is not None:
            return
        if self.cal_pop is not None:
            self.cal_pop.close_now()
        self.geo.screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        rect = self.anchor_rect()
        sg = self.geo.screen.geometry()
        place = "above" if rect.center().y() > sg.top() + sg.height() / 2 else "below"
        self.todo_pop = TodoPopup(self, rect, self.todo_items, self.todo_changed, add, on_closed=self._todo_closed, place=place, add_date=date)

    def _todo_closed(self):
        self.todo_pop = None

    def todo_changed(self):
        todo_store.save(self.todo_items)
        if self.cal_pop is not None:
            self.cal_pop.refresh()

    # ---------- 달력 ----------
    def toggle_calendar(self):
        if self.cal_pop is not None:
            self.cal_pop.close_now()
        else:
            self.open_calendar()

    def open_calendar(self):
        if self.cal_pop is not None:
            return
        if self.todo_pop is not None:
            self.todo_pop.close_now()
        self.geo.screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        rect = self.anchor_rect()
        sg = self.geo.screen.geometry()
        place = "above" if rect.center().y() > sg.top() + sg.height() / 2 else "below"
        self.cal_pop = CalendarPopup(self.todo_items, self.holidays(), rect, self.geo.screen, self.geo.scale,
                                     self.conf["week_start"], place, on_add=lambda d: self.open_todo(add=True, date=d),
                                     on_closed=self._cal_closed, h24=self.h24(), events=self.events)

    def holidays(self):
        """휴일: holidays.json(업데이트로 늘어나요) + holidays_user.json(내가 직접 넣은 것, 업데이트가 덮어쓰지 않아요)."""
        h = dict(load_json("holidays.json", {}))
        extra = load_json("holidays_user.json", {})
        if isinstance(extra, dict):
            h.update(extra)
        return h

    def _cal_closed(self):
        self.cal_pop = None

    def refresh_events(self, manual=False):
        started = self.events.refresh()
        if manual and not self.events.has:
            self.notify("일정", "등록된 캘린더 주소가 없어요. '캘린더 주소 설정'에서 추가해 주세요.")
        elif manual and not started:
            self.notify("일정", "이미 불러오는 중이에요.")

    def open_cal_dialog(self):
        if self.cal_dlg is not None:
            self.cal_dlg.raise_()
            self.cal_dlg.activateWindow()
            return
        self.cal_dlg = CalDialog(on_saved=lambda: self.refresh_events())
        self.cal_dlg.finished.connect(lambda *_: setattr(self, "cal_dlg", None))
        self.cal_dlg.show()
        self.cal_dlg.raise_()
        self.cal_dlg.activateWindow()

    def tidy(self, now, force=False):
        """날짜 정리: 지난 일은 완료로, 보관 일수를 넘기면 삭제 (입력 중에는 번호가 바뀌지 않게 건너뛰어요)."""
        if self.todo_pop is not None and not force:
            return False
        ch = todo_store.tidy(self.todo_items, now, self.conf["keep_days"])
        if force and self.todo_pop is None and todo_store.sort_items(self.todo_items, todo_store.today_str(now)):
            ch = True
        if ch:
            todo_store.save(self.todo_items)
        return ch

    # ---------- 알림 ----------
    def h24(self):
        return self.conf["time_fmt"] == "h24"

    def show_chime(self, now=None, title="정시 알림"):
        self.chime.show_at(now or datetime.now(), self.geo.screen, self.geo.scale, self.conf["hold_sec"], 350, self.h24(), 100,
                           title, "", "", 94, 600, anchor=None, shake=True)

    def show_todo_alert(self, items, now=None):
        self.todo_alert.show_todo(now or datetime.now(), items[0]["text"].split("\n")[0], len(items), self.geo.screen, self.geo.scale,
                                  self.conf["hold_sec"], 350, self.h24(), 100, bg="", fg="", opacity=94, fade_ms=600, anchor=None, shake=True)

    def preview_alert(self):
        self.geo.screen = QGuiApplication.primaryScreen()
        self.show_chime(title="알림 미리 보기")

    def tick(self):
        now = datetime.now()
        key = (now.day, now.hour, now.minute)
        if key != self._key:                                    # 분이 바뀔 때마다 한 번
            self._key = key
            self.geo.screen = QGuiApplication.primaryScreen()
            if now.minute == 0 and self.conf["chime_on"]:
                self.show_chime(now)
            self.tidy(now)
            due = todo_store.due(self.todo_items, now, self.conf["grace_min"])
            if due:
                todo_store.save(self.todo_items)               # '알림 보냄' 표시를 저장 (다시 켜도 또 울리지 않게)
                if self.conf["todo_alert_on"]:
                    self.show_todo_alert(due, now)
        if errlog.PENDING:                                      # 실행 중 생긴 오류는 트레이 알림으로 한 번 알려요
            last = errlog.PENDING[-1]
            errlog.PENDING.clear()
            self.notify("오류가 있었어요", f"{last}\n자세한 내용은 widget.log 에 있어요.")

    def notify(self, title, text):
        try:
            self.tray.showMessage(title, text, QSystemTrayIcon.Warning, 8000)
        except Exception:                                       # noqa: BLE001
            print("알림 표시 실패:", title, text)

    # ---------- 업데이트 ----------
    def update_now(self):
        self._manual_update = True
        if not self.updater.run(True):
            self.notify("업데이트", "이미 확인하는 중이에요.")

    def _update_done(self, res):
        st = res.get("status")
        if st == "error":
            self.notify("업데이트", res.get("msg", "확인하지 못했어요"))
        elif st == "same" and self._manual_update:
            self.notify("업데이트", "이미 최신이에요.")
        self._manual_update = False

    # ---------- 단축키 (윈도우 전용) ----------
    def apply_hotkey(self):
        if sys.platform != "win32":
            return
        try:
            u32 = ctypes.windll.user32
            for hid in (HOTKEY_TODO, HOTKEY_CAL):
                u32.UnregisterHotKey(None, hid)
            if self.conf["hotkey_on"]:
                if self._hk_filter is None:
                    self._hk_filter = _HotkeyFilter({HOTKEY_TODO: self.toggle_todo, HOTKEY_CAL: self.toggle_calendar})
                    self.app.installNativeEventFilter(self._hk_filter)
                mods = 0x0002 | 0x0001 | 0x4000                  # Ctrl + Alt (누르고 있어도 한 번만)
                for hid, ch in ((HOTKEY_TODO, "T"), (HOTKEY_CAL, "C")):
                    if not u32.RegisterHotKey(None, hid, mods, ord(ch)):
                        print(f"단축키 Ctrl+Alt+{ch} 를 등록하지 못했어요 (다른 프로그램이 쓰는 중일 수 있어요)")
        except Exception as exc:                                # noqa: BLE001
            print("단축키 설정 실패:", exc)

    def quit(self):
        try:
            if sys.platform == "win32":
                for hid in (HOTKEY_TODO, HOTKEY_CAL):
                    ctypes.windll.user32.UnregisterHotKey(None, hid)
        except Exception:                                       # noqa: BLE001
            pass
        self.todo_changed()
        self.tray.hide()
        self.app.quit()
