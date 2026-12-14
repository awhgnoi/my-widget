"""독 컨트롤러: 독 창(DockView)과 팝업들을 묶어서 '무엇을 언제 할지' 정해요.
 - 열린 창을 1초마다 읽어 프로그램별로 묶고(점·겹친 아이콘), 아이콘 위에 마우스를 올리면 이름 → 0.15초 뒤 창 미리보기
 - 클릭(창으로 이동·실행), 휠 클릭(뒤에서 새로 실행), 오른쪽 클릭 메뉴, 끌어서 순서 바꾸기·서랍·제거, 바탕화면 바로가기 끌어다 놓기
 - 프로그램이 화면을 꽉 채우면 아래로 내려가고(바닥 가운데에 마우스를 대면 다시 올라와요), 위젯 판이 열려도 내려가요
윈도우 호출은 dock_win 이 맡고, 모두 실패해도 위젯 전체가 멈추지 않게 try 로 감싸요 (오류는 widget.log 에 남아요)."""
import functools
import os
import threading
import time
import traceback

from PySide6.QtCore import QEasingCurve, QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QImage, QPixmap

import anim
import dock_model as M
import dock_store as S
import dock_win as W
import media
import todo_store
import ui_style as UI
from appconfig import DEFAULT_CONFIG
from common import find_shortcut, open_target
from dock_icons import IconBank
from dock_clockpop import ClockPopup
from dock_popups import CalcPopup, DownloadStrip, DrawerPanel, MusicPopup, PreviewPanel, SearchPopup, StatusBar, VolumePopup, TipLabel
import dock_view as DV
from dock_view import DockView, DragGhost
from todo_popup import TodoPopup

DROP_EXT = (".lnk", ".exe", ".bat", ".cmd", ".url")          # 독에 끌어다 놓을 수 있는 파일 (폴더도 가능)


def safe(fn):
    """타이머·마우스 처리에서 오류가 나도 위젯이 멈추지 않게 하고, 같은 오류가 반복돼도 로그는 5초에 한 번만 남겨요."""
    @functools.wraps(fn)
    def run(self, *a, **k):
        try:
            return fn(self, *a, **k)
        except Exception:                                      # noqa: BLE001
            now = time.monotonic()
            if now - self._err_t > 5.0:
                self._err_t = now
                print(f"독 오류 ({fn.__name__}):")
                traceback.print_exc()
            return None
    return run


class ThumbLoader(QObject):
    """창 미리보기 사진을 뒤에서 읽어요 (화면이 멈추지 않게). 새로 요청하면 이전 요청은 멈춰요."""
    ready = Signal(int, QImage)

    CACHE_MAX = 48

    def __init__(self):
        super().__init__()
        self.gen = 0
        self.cache = {}                                    # 창 → 마지막으로 읽은 모습 (최소화된 창은 이걸로 미리보기)
        self._snapping = False
        self._rr = -1

    def remember(self, h, img):
        self.cache.pop(h, None)
        self.cache[h] = img
        while len(self.cache) > self.CACHE_MAX:
            self.cache.pop(next(iter(self.cache)))

    def snap(self, hwnd):
        """앞 창의 지금 모습을 뒤에서 읽어 기억해 둬요 (나중에 그 창이 최소화돼도 마지막 모습을 보여주려고)."""
        if self._snapping or not hwnd:
            return
        self._snapping = True

        def run():
            try:
                img = W.capture(hwnd, 360)
                if img is not None:
                    self.remember(int(hwnd), img)
            except Exception:                              # noqa: BLE001
                pass
            finally:
                self._snapping = False
        threading.Thread(target=run, daemon=True).start()

    def snap_round(self, hwnds):
        """보이는 창들을 한 번에 하나씩 돌아가며 기억해 둬요 (최소화돼도 마지막 모습을 보여주려고)."""
        hwnds = [int(h) for h in hwnds if h]
        if not hwnds or self._snapping:
            return
        self._rr = (self._rr + 1) % len(hwnds)
        self.snap(hwnds[self._rr])

    def load(self, hwnds):
        self.gen += 1
        gen = self.gen
        hwnds = list(hwnds)

        def run():
            for h in hwnds:
                if gen != self.gen:
                    return
                try:
                    img = W.capture(h)
                except Exception:                              # noqa: BLE001
                    img = None
                if img is not None:
                    self.remember(int(h), img)
                else:
                    img = self.cache.get(int(h))              # 최소화돼서 못 읽으면 마지막으로 기억해 둔 모습
                if gen != self.gen:
                    return
                self.ready.emit(int(h), img if img is not None else QImage())
        if hwnds:
            threading.Thread(target=run, daemon=True).start()


class DockController(QObject):
    SHIFT = 0.0                        # 서랍이 열려도 독은 올라가지 않아요 (서랍이 독 위쪽에 떠요)

    def __init__(self, main):
        super().__init__()
        self.main = main
        self._err_t = 0.0
        self.bank = IconBank()
        self.dpr, self.ue, self.u_base = 1.0, 1.0, 1.0
        self.max_pct, self._notes = 70.0, 0
        self.tb_hidden = False                    # 이 독이 윈도우 작업 표시줄을 숨기고 있는가
        self.vis, self.vis_target, self.covering = 0.0, False, False
        self.drawer_t, self.drawer_open, self.drawer_pinned = 0.0, False, False
        self.last_near = time.monotonic()
        self.wake_since = None
        self.drag, self.ext, self.ghost = None, None, None
        self.in_menu = False
        self.memo_pop = self.calc_pop = self.clock_pop = None
        self._clock_token = None
        self._bt_timer = self._win_timer = None
        self.vol_pop = None                                                              # 마스터 볼륨 창
        self.music_pop = None                                                            # 상태 막대 소리 칸을 왼쪽 클릭하면 뜨는 음악 조절 창
        self.flip = False                                                                # 독이 화면 위쪽이라 위아래를 뒤집어 쓰는 중인가
        self._mv = None                                                                  # 독·상태 막대를 끌어 옮기는 중의 정보
        self._tray_hold = 0.0                    # 트레이를 여는 동안(숨겨진 아이콘 창이 앞에 있는 동안)은 '앞 창이 바뀜'으로 독을 올리지 않아요: 이 시각까지
        self._tray_t = 0.0
        self._win_down_t, self._win_tap_t, self._win_long_done = 0.0, 0.0, False         # 윈도우 키: 누른 시각, 마지막으로 짧게 누른 시각, 길게 눌러 이미 검색창을 열었는가
        self._wa_gap_last = None                                                         # 작업 영역이 모니터보다 줄어 있던 정도 (바뀔 때만 widget.log 에 남겨요)
        self.search_pop, self._search_token, self.key_hooked = None, None, False       # 윈도우 키로 뜨는 검색창, 키 가로채기 켜짐 여부
        self.calc_sci, self.calc_deg = False, True                       # 계산기 마지막 모드(공학용 여부, 각도 단위)
        self._memo_token = self._calc_token = None
        self.todo_from_dock = False
        self._was_open = set()
        self._pending = None
        self._clock_key = None
        self._uncov_t0 = None
        self._toast = ""
        self.items = []
        self.by_id, self.extras, self.run_order, self._sig = {}, {}, [], None
        loaded = S.load()
        self.data = loaded if loaded is not None else S.seed(main.cfg, find_shortcut)
        if loaded is None:
            S.save(self.data)
        self.memo_items = todo_store.load(S.MEMO_FILE)
        self.view = DockView(self)
        self.tip, self.preview, self.dl, self.drawer = TipLabel(self), PreviewPanel(self), DownloadStrip(self), DrawerPanel(self)
        self.status = StatusBar(self, on_mute=lambda: self.main.vol.toggle_mute(), on_volume=lambda p: self.main.vol.set_percent(p),
                               on_open_volume=self.toggle_volume, on_open_music=self.toggle_music, on_tray=self.open_tray, on_battery=self.toggle_battery)   # 상태 막대 (날씨·배터리·소리·트레이)
        self.thumbs = ThumbLoader()
        self._snap_t = 0.0
        self.thumbs.ready.connect(self.on_thumb)
        self.vis_anim = anim.Anim(parent=self)
        self.vis_anim.valueChanged.connect(self._set_vis)
        self.vis_anim.finished.connect(self._vis_done)
        self.drawer_anim = anim.Anim(parent=self)
        self.drawer_anim.valueChanged.connect(self._set_drawer_t)
        self.hover_t = QTimer(self, singleShot=True)
        self.hover_t.timeout.connect(self._hover_fire)
        self.leave_t = QTimer(self, singleShot=True, interval=140)
        self.leave_t.timeout.connect(self._leave_fire)
        self.timers = []
        for ms, fn in ((100, self.poll), (1000, self.regroup), (250, self.state), (2000, self.taskbar_tick)):
            t = QTimer(self, interval=ms)
            t.timeout.connect(fn)
            t.start()
            self.timers.append(t)
        self.apply_config()
        self.regroup()
        self.view.set_now(__import__("datetime").datetime.now())
        self.set_visible(True)

    # ───────────── 설정·크기·자리 ─────────────
    @property
    def fps(self):
        return anim.FPS

    def conf(self):
        c = dict(DEFAULT_CONFIG["dock"])
        c.update(self.main.cfg.get("dock") or {})
        if c.get("hide_mode") not in ("fullscreen", "always", "never"):
            c["hide_mode"] = "fullscreen"
        if c["hide_mode"] == "fullscreen" and c.get("autohide"):          # 예전 설정(autohide)을 그대로 따라요
            c["hide_mode"] = "always"
        if c.get("drawer_handle") not in ("show", "hover", "off"):
            c["drawer_handle"] = "show"
        for k, ok, dflt in (("v_anchor", ("bottom", "top", "center"), "bottom"), ("h_anchor", ("center", "left", "right"), "center"),
                            ("drawer_dir", ("auto", "up", "down"), "auto"), ("search_pos", ("dock", "center", "top"), "dock"),
                            ("status_h", ("right", "left"), "right"), ("status_v", ("bottom", "top"), "bottom")):
            if c.get(k) not in ok:
                c[k] = dflt
        return c

    def want_flip(self):
        """독을 뒤집어 쓸까 (화면 위쪽에 있으면 아이콘은 아래로 커지고 서랍·팝업도 아래로 열려요). 설정 drawer_dir 로 고정할 수도 있어요."""
        c = self.conf()
        d = c["drawer_dir"]
        if d != "auto":
            return d == "down"
        if self._mv is not None and self._mv.get("kind") == "dock":
            return self._mv.get("flip", False)
        return c["v_anchor"] == "top" or (c["v_anchor"] == "center" and float(c.get("bottom_gap", 0)) < 0)

    def rest_rect(self):
        """독이 다 올라왔을 때의 창 자리 (설정의 아래 여백·가로 옮김 반영)."""
        scr, v, c = self.screen_rect(), self.view, self.conf()
        w, h = v.width(), v.height()
        if self._mv is not None and self._mv.get("kind") == "dock" and self._mv.get("pos") is not None:           # 끌어서 옮기는 중
            return QRect(self._mv["pos"].x(), self._mv["pos"].y(), w, h)
        pad, off, gap = round(DV.SH * self.ue), int(c.get("offset_x", 0)), float(c.get("bottom_gap", 12))
        ha, va = c["h_anchor"], c["v_anchor"]
        if ha == "left":
            x = scr.left() - pad + off
        elif ha == "right":
            x = scr.right() + 1 - w + pad - off
        else:
            x = scr.left() + (scr.width() - w) // 2 + off
        if va == "top":                                                          # 판 윗변이 화면 위에서 gap 만큼
            y = scr.top() + round(gap) - round(DV.BOT * self.ue)
        elif va == "center":                                                     # 판 가운데가 화면 세로 가운데에서 gap 만큼 아래
            y = scr.top() + (scr.height() - h) // 2 + round(gap)
        else:                                                                    # 판 아랫변이 화면 아래에서 gap 만큼
            y = scr.bottom() + 1 - h + round(DV.BOT * self.ue - gap)
        return QRect(x, y, w, h)

    def screen_rect(self):
        scr = self.main.geo.screen
        g = scr.geometry()
        if not self.tb_hidden:
            return scr.availableGeometry()
        a = scr.availableGeometry()
        if g.left() <= a.left() and a.bottom() < g.bottom() and a.height() > g.height() // 2:
            return QRect(g.left(), g.top(), g.width(), a.bottom() + 1 - g.top())      # 작업 영역이 아직 줄어 있으면(검은 띠) 독은 그 띠 위에 놓아요
        return g                                                                       # 작업 표시줄이 없으면 화면 맨 아래까지

    def apply_taskbar(self, restore_if_off=False):
        """설정 dock.hide_taskbar(기본 켜짐)에 맞춰 윈도우 작업 표시줄을 숨기거나 되돌려요. 숨겼다면 True.
        숨기는 것은 독이 켜져 있는 동안만이에요. 독을 끄거나 위젯을 끝내면 shutdown 에서 되돌려요."""
        want = bool(self.conf().get("hide_taskbar", True)) and W.IS_WIN
        wins = W.taskbar_windows() if want else []
        if want and wins:
            was_off = W.wa_disabled()
            n = W.set_taskbar_visible(False)
            if n:
                self.note(f"작업 표시줄 숨김 ({n}개)")
            if W.wa_disabled() and not was_off:
                self.note("작업 표시줄이 계속 다시 떠서 숨기기를 잠시 멈춤 (깜빡임 방지, 90초 뒤 한 번 더 시도해요)")
            elif was_off and not W.wa_disabled():
                self.note("작업 표시줄 숨기기를 다시 시도함")
            gap = W.work_area_gap()
            if gap != self._wa_gap_last:                                     # 하단 검은 띠의 원인을 나중에 알 수 있게 작업 영역이 바뀔 때마다 남겨요
                self._wa_gap_last = gap
                self.note("작업 영역 확인: " + ("읽지 못함" if gap < 0 else ("모니터 전체를 씀 (띠 없음)" if gap == 0 else f"모니터보다 {gap}px 작음 (하단·상단에 빈 띠가 보일 수 있음)")))
            hidden = True
        else:
            hidden = False
            if self.tb_hidden or restore_if_off:
                n = W.set_taskbar_visible(True)
                if n:
                    self.note(f"작업 표시줄 되돌림 ({n}개)")
        if hidden != self.tb_hidden:
            self.tb_hidden = hidden
            self.relayout()
        return hidden

    def taskbar_tick(self):
        """탐색기가 다시 시작되거나 윈도우가 작업 표시줄을 다시 띄우면 2초 안에 다시 숨겨요."""
        if self.tb_hidden or self.conf().get("hide_taskbar", True):
            self.apply_taskbar()

    def apply_keyhook(self):
        """'win_search' 가 켜져 있으면 윈도우 키를 가로채서 시작 메뉴는 막고, 한 번 누르면 독을 올리고 길게(또는 두 번) 누르면 검색창을 띄워요 (Win+E 같은 조합은 그대로)."""
        c = self.conf()
        win, bt = bool(c.get("win_search", True)), bool(c.get("widget_key", True))
        want = win or bt
        if want:
            W.set_key_options(win, bt)
        if want and not self.key_hooked:
            self.key_hooked = bool(W.install_key_hook(self._win_key, self._bt_tap))
            self.note(f"키 가로채기(윈도우 키 {'켬' if win else '끔'}, ` 키 {'켬' if bt else '끔'}): " + ("켜짐" if self.key_hooked else "켜지 못함 (윈도우가 아니거나 훅 실패)"))
        elif not want and self.key_hooked:
            W.remove_key_hook()
            self.key_hooked = False
            self.note("키 가로채기: 원래대로 되돌림")

    LONG_PRESS_MS = 600                 # 기본값 (설정 win_hold_ms · bt_hold_ms 가 우선)

    def _bt_tap(self, down):
        """` 키: 0.6초 넘게 누르고 있으면 위젯 열기·닫기, 짧게 누르면 그냥 ` 글자가 입력돼요 (훅 안에서 불리므로 화면 쪽 일로 넘겨요)."""
        QTimer.singleShot(0, self.bt_down if down else self.bt_up)

    def _long_timer(self, name, slot):
        t = getattr(self, name, None)
        if t is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(slot)
            setattr(self, name, t)
        return t

    def bt_down(self):
        self._long_timer("_bt_timer", self._bt_long).start(int(self.conf().get("bt_hold_ms", self.LONG_PRESS_MS)))

    def _bt_long(self):
        self.note("` 키 길게 누름: 위젯 열기·닫기")
        self.main.toggle_by_key()

    def bt_up(self):
        t = self._bt_timer
        if t is not None and t.isActive():                 # 길게 누르기 시간이 되기 전에 뗐으면 짧게 누른 것: 막았던 ` 글자를 대신 입력
            t.stop()
            W.type_backtick()

    def _win_key(self, state):
        """윈도우 키 (훅 안에서 불려서 화면 쪽 일로 넘겨요). state: down(누름) · cancel(누른 채 다른 키가 눌림 = 조합) · tap(다른 키 없이 뗌) · up(조합 뒤에 뗌).
        tap 한 번이면 독이 나오고, 길게 누르거나 두 번 누르면 독 검색창이에요 (설정 win_open). 다른 키와 함께 누르면(Win+E 등) 아무 일 없고, 시작 메뉴는 늘 막혀요."""
        QTimer.singleShot(0, lambda: self._win_apply(state))

    def win_modes(self):
        """(길게 누르기로 검색창, 두 번 누르기로 검색창) 을 쓰는가."""
        m = self.conf().get("win_open", "both")
        return m in ("hold", "both"), m in ("double", "both")

    def _win_apply(self, state):
        c = self.conf()
        now = time.monotonic()
        W.note_user_event()                                    # 윈도우 키 때문에 작업 표시줄이 잠깐 떠도 '계속 다시 뜸'으로 세지 않아요
        hold_ok, dbl_ok = self.win_modes()
        hold_ms = int(c.get("win_hold_ms", self.LONG_PRESS_MS))
        t = self._long_timer("_win_timer", self._win_long)
        if state == "down":
            self._win_long_done = False
            self._win_down_t = now
            if hold_ok:
                t.start(hold_ms)
            return
        t.stop()
        if state != "tap":                                     # 조합(Win+E 등: cancel, 그 뒤에 떼면 up)이나 그 밖: 아무 일 없고 두 번 누르기도 처음부터 다시
            self._win_tap_t = 0.0
            return
        if self._win_long_done:                                # 길게 눌러 검색창을 이미 연 뒤에 뗀 것
            self._win_long_done = False
            self._win_tap_t = 0.0
            return
        tap_max = min(0.5, hold_ms / 1000.0) if hold_ok else 0.5
        if now - self._win_down_t > tap_max:                   # 오래 눌렀지만 길게 누르기가 꺼져 있음: 짧게 누른 것으로 치지 않아요
            self._win_tap_t = 0.0
            return
        gap = max(0.15, float(c.get("win_double_ms", 400)) / 1000.0)
        if dbl_ok and self._win_tap_t and now - self._win_tap_t <= gap:
            self._win_tap_t = 0.0
            self.note("윈도우 키 두 번 누름: 독 검색창")
            self.open_search()
        else:
            self._win_tap_t = now
            self.note("윈도우 키 한 번 누름: 독 나타내기")
            self.reveal()

    def reveal(self, extra=3.0):
        """독을 올려서 마우스가 가까이 없어도 (숨김 시간 + extra)초 동안 그대로 둬요. 위젯 판이 열려 있으면 올리지 않아요."""
        if self.main.shown:
            return
        self.set_visible(True)
        self.last_near = time.monotonic() + float(extra)

    def _win_long(self):
        self._win_long_done = True
        self._win_tap_t = 0.0
        self.note("윈도우 키 길게 누름: 독 검색창")
        self.open_search()

    @safe
    def open_search(self):
        if self.search_pop is not None:                    # 이미 떠 있으면 닫기(토글)
            self.search_pop.close_now()
            return
        self.close_editors()
        self.set_visible(True)
        v = self.view
        anchor = self.rest_rect()                                  # 독이 다 올라왔을 때의 자리
        if self.flip:                                              # 독이 위쪽이면 판 아랫변까지만 (그 아래로 검색창이 열려요)
            anchor = QRect(anchor.left(), anchor.top(), anchor.width(), round(v.pill_y() + (M.IC + 2 * M.PAD) * self.ue))
        token = object()
        self._search_token = token
        self.last_near = time.monotonic()
        c = self.conf()
        self.search_pop = SearchPopup(self, anchor, self.search_find, self.search_launch, on_closed=lambda: self._editor_closed("search", token),
                                      mode=c["search_pos"], dx=int(c.get("search_dx", 0)), dy=int(c.get("search_dy", 0)))

    # 시작 메뉴에 바로가기가 없는 윈도우 기본 프로그램: (이름, 실행 대상, 영어 이름·줄임말)
    SYSTEM_APPS = (
        ("메모장", "notepad.exe", ("notepad", "memo", "text")),
        ("제어판", "control.exe", ("control panel", "control", "panel")),
        ("설정", "ms-settings:", ("settings", "setting", "config")),
        ("계산기", "calc.exe", ("calculator", "calc")),
        ("그림판", "mspaint.exe", ("paint", "mspaint", "draw")),
        ("작업 관리자", "taskmgr.exe", ("task manager", "taskmgr", "task")),
        ("파일 탐색기", "explorer.exe", ("explorer", "file", "folder")),
        ("명령 프롬프트", "cmd.exe", ("command prompt", "cmd", "console", "terminal")),
        ("레지스트리 편집기", "regedit.exe", ("registry", "regedit")),
        ("장치 관리자", "devmgmt.msc", ("device manager", "devmgmt", "device")),
        ("디스크 관리", "diskmgmt.msc", ("disk management", "diskmgmt", "disk")),
        ("서비스", "services.msc", ("services", "service")),
        ("시스템 정보", "msinfo32.exe", ("system information", "msinfo", "info")),
        ("리소스 모니터", "resmon.exe", ("resource monitor", "resmon", "resource")),
        ("캡처 도구", "snippingtool.exe", ("snipping tool", "snip", "capture", "screenshot")),
        ("문자표", "charmap.exe", ("character map", "charmap", "char")),
        ("화상 키보드", "osk.exe", ("on-screen keyboard", "osk", "keyboard")),
        ("돋보기", "magnify.exe", ("magnifier", "magnify", "zoom")),
        ("원격 데스크톱 연결", "mstsc.exe", ("remote desktop", "mstsc", "remote")),
        ("Windows 정보", "winver.exe", ("winver", "version", "about windows")),
    )

    @classmethod
    def search_find(cls, q):
        """시작 메뉴·바탕화면 바로가기 + 윈도우 기본 프로그램(메모장·제어판 등)을 이름·영어 이름의 앞부분으로 찾아요. 'me' → memo → 메모장 처럼 앞부분만 쳐도 떠요."""
        from common import search_shortcuts
        ql = q.strip().lower()
        if not ql:
            return []
        hits = [(n, p, 0 if n.lower().startswith(ql) else 1) for n, p in search_shortcuts(q, limit=100000)]
        have = {n.lower() for n, _p, _r in hits}
        for name, target, aliases in cls.SYSTEM_APPS:
            if name.lower() in have:                              # 같은 이름의 바로가기가 이미 있으면 그걸 써요
                continue
            if name.lower().startswith(ql) or any(a.startswith(ql) for a in aliases):
                hits.append((name, target, 0))
            elif ql in name.lower() or any(ql in a for a in aliases):
                hits.append((name, target, 1))
        hits.sort(key=lambda h: (h[2], len(h[0]), h[0].lower()))     # 앞부분이 맞는 것 먼저, 그다음 짧은 이름 순
        return [(n, p) for n, p, _r in hits[:8]]

    def search_launch(self, path):
        self.note(f"검색창에서 실행: {path}")
        W.shell_launch(path)

    def apply_config(self):
        """설정(크기·겹침 수 등)이나 모니터·배율이 바뀌었을 때."""
        c = self.conf()
        self.dpr = max(1.0, float(self.main.geo.screen.devicePixelRatio()))
        self.u_base = float(self.main.geo.scale) * float(c["size_pct"]) / 100.0       # 위젯 배율 × 크기(%): 배율 133% 에서 아이콘 한 칸 = 54 × 1.33 px
        try:
            self.max_pct = float(c.get("max_pct", 70))
        except (TypeError, ValueError):
            self.max_pct = 70.0
        self.view.tab_mode = c["drawer_handle"]
        self.view.clock_pct = int(c.get("clock_pct", 130))
        self.view.shadow_pct = int(c.get("icon_shadow", 45))
        self._sync_flip()
        self.apply_taskbar(restore_if_off=True)
        self.apply_keyhook()
        self.bank.clear()
        self.relayout()
        self.view.update()

    def _sync_flip(self):
        f = self.want_flip()
        if f != self.flip or f != self.view.flip:
            self.flip = f
            self.view.flip = f
            self.view._mask_key = None
            self.view.update_mask()
            self.view.update()

    def relayout(self):
        self._sync_flip()
        v = self.view
        k = M.fit_scale(M.max_width(v.n_pinned, v.n_run, self.u_base), self.screen_rect().width(), max_pct=self.max_pct)
        ue = self.u_base * k
        if abs(ue - self.ue) > 1e-4:
            self.ue = ue
            v.set_unit(ue)
        w, h = v.window_size()
        if (v.width(), v.height()) != (w, h):
            v.resize(w, h)
        self.place()

    def place(self):
        v = self.view
        h = v.height()
        shift = round(self.drawer_t * self.SHIFT * self.ue)
        rest = self.rest_rect()
        x = rest.left()
        sgn = -1 if self.flip else 1                                         # 숨을 때 밀려나는 쪽: 위쪽 독은 위로, 아래쪽 독은 아래로
        y = rest.top() - shift + sgn * round((1.0 - self.vis) * h * 0.85)
        v.move(x, y)
        self.place_status()

    def status_rest_xy(self):
        """상태 막대 창의 왼쪽 위 (독이 다 올라와 있을 때의 자리). 설정 status_h·status_v 모서리 기준, status_right·status_bottom 은 그 모서리에서 떨어진 거리(-1 은 자동)."""
        st, c = self.status, self.conf()
        scr, ue = self.screen_rect(), self.ue
        hmode, vmode = c["status_h"], c["status_v"]
        mh = int(c.get("status_right", -1))
        if mh < 0:                                                      # 자동: 오른쪽이면 위젯(오른쪽에 붙였을 때)의 오른쪽 끝에 맞춰요
            mh = round(14 * ue)
            try:
                g = self.main.geo
                if hmode == "right" and getattr(g, "side", "right") == "right":
                    import layout_store as LS
                    gw = LS.COLS * g.cw + (LS.COLS - 1) * g.g
                    sg = g.screen.geometry()
                    mh = max(0, sg.right() + 1 - (sg.left() + g.x0 + gw))
            except Exception:                                          # noqa: BLE001
                pass
        mv = int(c.get("status_bottom", -1))
        rest = self.rest_rect()
        if mv < 0 and vmode == "bottom" and c["v_anchor"] == "bottom":   # 자동: 독이 아래쪽이면 독 판의 세로 가운데에 맞춰요
            pl = self.view.pill_rect()
            top = round(rest.top() + pl.top() + pl.height() / 2.0 - st.ch / 2.0)
        else:
            m = round(14 * ue) if mv < 0 else mv
            top = scr.bottom() + 1 - m - st.ch if vmode == "bottom" else scr.top() + m
        x = (scr.right() + 1 - mh - st.cw - st.sh) if hmode == "right" else (scr.left() + mh - st.sh)
        return x, top - st.sh

    def status_rest_rect(self):
        """상태 막대가 자리 잡는 곳의 화면 좌표 사각형 (알림이 이 막대 위에 떠요). 상태 막대를 끄면 None."""
        if not self.conf().get("status_bar", True):
            return None
        st = self.status
        c = self.conf()
        st.set_spacing(c.get("status_gap", 2), c.get("status_pad", 8))
        if abs(st.ue_last - self.ue) > 1e-4:
            st.ue_last = self.ue
            st.relayout()
        x, y = self.status_rest_xy()
        return QRect(x + st.sh, y + st.sh, st.cw, st.ch)

    def place_status(self):
        """상태 막대: 독과 따로 자리를 정해요 (자리 계산은 status_rest_xy). 독과 함께 올라오고 내려가지만 '독이 내려가도 보이기'를 켜면 늘 떠 있어요 (설정 dock.status_bar 가 꺼져 있거나 배터리 팝업이 떠 있으면 숨김)."""
        st = self.status
        c = self.conf()
        always = bool(c.get("status_always", False))
        on = bool(c.get("status_bar", True)) and (self.vis > 0.001 or always) and not self._bt_hover_on()
        if not on:
            if st.isVisible():
                st.hide()
            return
        ue = self.ue
        st.set_spacing(c.get("status_gap", 2), c.get("status_pad", 8))
        st.set_tray(bool(c.get("status_tray", True)))
        if abs(st.ue_last - ue) > 1e-4:
            st.ue_last = ue
            st.relayout()
        vmode = c["status_v"]
        if self._mv is not None and self._mv.get("kind") == "status" and self._mv.get("pos") is not None:
            x, y0 = self._mv["pos"].x(), self._mv["pos"].y()
            st.move(x, y0)
            st.setWindowOpacity(1.0)
            if not st.isVisible():
                st.show()
                st.raise_()
            return
        x, y = self.status_rest_xy()
        if not always:
            y += (1 if vmode == "bottom" else -1) * round((1.0 - self.vis) * (st.height() + 14 * ue))
        st.move(x, y)
        st.setWindowOpacity(1.0 if always else min(1.0, self.vis))
        if not st.isVisible():
            st.show()
            st.raise_()

    def _bt_hover_on(self):
        h = getattr(self.main, "hovers", {}).get("bt")
        return bool(h is not None and h.on)

    def _weather_now(self):
        """위젯이 이미 받아 둔 현재 날씨 (기온, 상태). 아직 못 받았으면 None."""
        try:
            places = self.main.cfg.get("places") or []
            if not places:
                return None
            k = self.main.place_key(min(self.main.place_idx, len(places) - 1))[0]
            d = self.main.wloader.cached(k)
            if d and d.get("temp") is not None:
                return (int(d["temp"]), d.get("cond"))
        except Exception:                                        # noqa: BLE001
            pass
        return None

    def update_status(self):
        """장치 배터리 중 가장 낮은 값과 소리 상태를 상태 막대에 알려줘요."""
        levels = [d.get("battery") for d in (self.main.bt_devices or []) if isinstance(d.get("battery"), (int, float))]
        pct, muted = self.main.vstate
        self.status.set_state(int(min(levels)) if levels else None, int(pct), muted)
        self.status.set_weather(self._weather_now())
        if self.vol_pop is not None:
            self.vol_pop.set_state(pct, muted)
            self.vol_pop.set_apps(list(getattr(self.main, "apps_vol", []) or []))
            if time.monotonic() - getattr(self, "_appvol_t", 0.0) > 3.0:             # 떠 있는 동안 3초마다 앱별 음량을 다시 읽어요
                self._appvol_t = time.monotonic()
                self.main.appvol.refresh()
        if self.music_pop is not None:
            self.music_pop.set_info(self.main.minfo, self.main.thumb)
        self.place_status()

    def _tile_global(self, name):
        return self.view.global_rect(self.view.tile_rect(name))

    def _icon_anchor(self, key):
        """아이콘이 확대되기 전 자리에서 위로 조금 올린 화면 사각형 (이름표·미리보기를 띄울 기준)."""
        v = self.view
        Lb = v.layout_base()
        x0, ue = v.origin_x(Lb), self.ue
        for i, it in enumerate(v.items):
            if it["key"] == key:
                x, s = Lb["icons"][i]
                r = QRectF(x0 + x, v.pill_y() + M.PAD * ue, s, s).adjusted(0, 0, 0, 30 * ue) if self.flip else QRectF(x0 + x, v.pill_y() + M.PAD * ue, s, s).adjusted(0, -30 * ue, 0, 0)
                return v.global_rect(r)
        return v.global_rect(v.icon_rect(key))

    # ───────────── 보이기·숨기기 ─────────────
    def set_visible(self, want, ms=None):
        if want == self.vis_target and (self.vis_anim.isRunning() or (want and self.vis >= 1.0) or (not want and self.vis <= 0.0)):
            return
        self.vis_target = bool(want)
        self.vis_anim.stop()
        self.vis_anim.setStartValue(self.vis)
        self.vis_anim.setEndValue(1.0 if want else 0.0)
        self.vis_anim.setDuration(ms if ms is not None else int(self.conf().get("show_ms", 260) if want else self.conf().get("hide_ms", 200)))
        self.vis_anim.setEasingCurve(QEasingCurve(QEasingCurve.OutCubic if want else QEasingCurve.InCubic))
        if want:
            if not self.view.isVisible():
                self.view.show()
            self.view.raise_()
        else:
            self.close_editors()
            self.close_popups(force_drawer=True)
        self.vis_anim.start()

    def _set_vis(self, v):
        self.vis = float(v)
        self.place()

    def _vis_done(self):
        if not self.vis_target and self.vis <= 0.001:
            self.view.hide()
            if not self.conf().get("status_always", False):
                self.status.hide()

    def _set_drawer_t(self, v):
        self.drawer_t = float(v)
        self.place()

    def _in_wake(self, pos):
        """독을 부르는 영역: 독이 있는 가장자리(아래·위)의 가는 띠, 가운데 배치면 독이 있던 자리 위."""
        sg = self.main.geo.screen.geometry()
        c = self.conf()
        w = max(100, int(c.get("wake_w", 900)))
        h = max(2, int(c.get("wake_h", 12)))
        rr = self.rest_rect()
        cx = rr.center().x()
        va = c["v_anchor"]
        if va == "top":
            return QRect(cx - w // 2, sg.top(), w, h).contains(pos)
        if va == "center":
            ue = self.ue
            return QRect(rr.left(), rr.top() + round(self.view.pill_y()), rr.width(), round((M.IC + 2 * M.PAD) * ue)).contains(pos)
        return QRect(cx - w // 2, sg.bottom() + 1 - h, w, h).contains(pos)

    def note(self, text):
        """독이 올라오거나 내려간 이유, 앞 창 판정이 바뀐 일을 widget.log 에 한 줄 남겨요 (나중에 원인을 찾을 수 있게). 많이 쌓이지 않게 300줄까지만."""
        if self._notes < 300:
            self._notes += 1
            print("독:", text)

    def _near(self, pos):
        """마우스가 독·팝업 위에 있거나, 독을 쓰는 중인가 (그동안은 자동으로 숨지 않아요)."""
        if self.drag or self.ext or self.in_menu or self.memo_pop or self.calc_pop or self.clock_pop or self.vol_pop or self.music_pop or self._mv is not None:
            return True
        if self.todo_from_dock and self.main.todo_pop is not None:
            return True
        v = self.view
        if v.isVisible() and QRect(v.geometry()).contains(pos):
            m = v.mask()
            if m.isEmpty() or m.contains(v.mapFromGlobal(pos)):
                return True
        return any(p.isVisible() and p.rect_global().contains(pos) for p in (self.tip, self.preview, self.dl, self.drawer))

    @safe
    def poll(self):
        now = time.monotonic()
        pos = QCursor.pos()
        self.update_status()
        near = self._near(pos) or self.search_pop is not None          # 검색창이 떠 있는 동안은 독이 내려가지 않아요
        if near:
            self.last_near = now
        c = self.conf()
        mode = c["hide_mode"]
        can_hide = mode == "always" or (mode == "fullscreen" and self.covering)
        want = self.vis_target
        why = ""
        if not can_hide:
            want = True
            why = ("숨김 방식이 '항상 보임'이라서" if mode == "never" else "자동 숨김이 꺼져 있고 앞 창이 화면을 꽉 채우지 않아서")
        elif self.main.shown:
            want = False                                       # 위젯 판이 열려 있는 동안은 내려가 있어요
            why = "위젯 판이 열려서"
        elif self.vis_target:
            if not near and now - self.last_near >= float(c["hide_sec"]):
                want = False
                why = ("앞 창이 화면을 꽉 채웠고 " if mode == "fullscreen" else "자동 숨김이 켜져 있고 ") + f"마우스가 {float(c['hide_sec']):g}초 넘게 독 밖에 있어서"
        elif self._in_wake(pos):
            if self.wake_since is None:
                self.wake_since = now
            need = float(c.get("wake_ms", 120)) / 1000.0
            if self.covering:                                  # 전체 화면 프로그램이 앞에 있을 때는 가장자리를 스치는 정도로는 올라오지 않아요 (제목 표시줄을 잡으러 가는 길 등)
                need = max(need, 0.35)
            if QGuiApplication.mouseButtons() != Qt.NoButton:   # 창을 끌거나 버튼을 누른 채 지나갈 때는 더 오래 머물러야 올라와요
                need = max(need, 0.8)
            if now - self.wake_since >= need:
                want, self.last_near = True, now
                why = "마우스가 독이 있는 가장자리에 머물러서"
        else:
            self.wake_since = None
        if want != self.vis_target:
            self.wake_since = None
            self.note(("올라옴: " if want else "내려감: ") + why)
            self.set_visible(want)
        if not near and not self.drag and self.view.press is None and self.view.hover is not None and self.vis_target:
            self.view._set_hover(None)
        pv = self.preview
        if pv.on and not self.drag and self.view.press is None and not self.in_menu:      # 마우스가 아이콘·미리보기 어느 쪽에도 없으면 미리보기를 거둬요 (떠난 신호를 놓쳐도 남지 않게)
            v = self.view
            on_dock = v.isVisible() and QRect(v.geometry()).contains(pos)
            if not on_dock and not pv.rect_global().contains(pos):
                self.last_pv_out = getattr(self, "last_pv_out", None) or now
                if now - self.last_pv_out > 0.25:
                    pv.disappear(80)
                    self.last_pv_out = None
            else:
                self.last_pv_out = None

    @safe
    def state(self):
        """앞에 있는 창이 화면을 꽉 채웠는지 (그러면 독은 내려갈 수 있는 상태)."""
        dock_hwnd = int(self.view.winId())                 # 독이 내려가 숨어 있어도 '독이 있는 모니터'를 알아야 다른 모니터 창을 걸러내요
        now = time.monotonic()
        if self.conf().get("preview_minimized", True) and now - self._snap_t >= 2.5:      # 앞 창의 모습을 가끔 기억해 둬요 (최소화된 뒤 미리보기용)
            self._snap_t = now
            fi = W.fg_info(dock_hwnd, with_exe=False)
            if fi.get("hwnd") and not fi.get("mine") and not fi.get("shell"):
                self.thumbs.snap(fi["hwnd"])
        if self._tray_hold:                                # 트레이 열기: Win+B 로 작업 표시줄·숨겨진 아이콘 창이 앞에 오는 동안 앞 창 판정을 그대로 둬요 (독이 같이 올라오지 않게)
            if now < self._tray_hold or (now < self._tray_hold + 20.0 and W.find_tray_flyout() is not None):
                return
            self._tray_hold = 0.0
        cov = W.fg_covering(dock_hwnd, tiled=bool(self.conf().get("hide_tiled", True)))
        if cov is None:
            return                                         # 앞 창을 못 읽은 순간에는 판정을 바꾸지 않아요 (독이 괜히 올라오지 않게)
        if cov:
            self._uncov_t0 = None
        elif self.covering:                                # 꽉 채운 창에서 다른 창으로 넘어가는 동안의 잠깐을 '내려오지 않음'으로 보고 독이 올라오지 않게 기다려요
            if self._uncov_t0 is None:
                self._uncov_t0 = now
            if now - self._uncov_t0 < max(0.0, float(self.conf().get("uncover_ms", 1000))) / 1000.0:
                return
            self._uncov_t0 = None
        if cov != self.covering:
            self.covering = cov
            self.note(f"앞 창 판정이 '{'화면을 꽉 채움' if cov else '화면을 꽉 채우지 않음'}'으로 바뀜 ({W.describe_fg(W.fg_info(dock_hwnd))})")
            if cov:
                self.last_near = time.monotonic() - 999.0     # 마우스가 독 위에 있지 않으면 바로 내려가요

    def tick(self, now):
        """위젯의 1초 타이머에서 불러요: 시계 칸은 분이 바뀔 때만 다시 그려요."""
        key = (now.day, now.hour, now.minute)
        if key != self._clock_key:
            self._clock_key = key
            self.view.set_now(now)

    # ───────────── 열린 창 읽기·묶기 ─────────────
    @safe
    def regroup(self, force=False):
        """열린 창을 다시 읽어 독 항목에 묶어요. force=True 면 묶음이 같아도 독을 다시 그려요 (고정·제거 직후)."""
        wins = W.list_windows()
        entries = self.data.apps + self.data.drawer
        targets = {e["id"]: W.target_of(e) for e in entries}
        by_id, extras_list = M.group_windows(entries, wins, targets)
        extras = {}
        for ex in extras_list:
            if M.exe_name(ex["exe"]) not in W.IGNORE_EXES:
                extras["x:" + ex["exe"]] = ex
        running = [e["id"] for e in self.data.drawer if by_id.get(e["id"])] + list(extras)
        self.run_order = [k for k in self.run_order if k in running] + [k for k in running if k not in self.run_order]
        sig = (tuple((k, tuple(w["hwnd"] for w in v)) for k, v in sorted(by_id.items())),
               tuple((k, tuple(w["hwnd"] for w in v["windows"])) for k, v in sorted(extras.items())),
               tuple(self.run_order), tuple(w["minimized"] for w in wins))
        self.by_id, self.extras = by_id, extras
        if self.conf().get("preview_minimized", True) and not force:
            self.thumbs.snap_round([w["hwnd"] for w in wins if not w["minimized"]])      # 열려 있는 창을 돌아가며 기억해 둬요 (나중에 최소화돼도 마지막 모습을 보여줘요)
        if force or sig != self._sig:
            self._sig = sig
            self.push()
        if self.preview.on:
            self.refresh_preview()

    def _wins_of(self, key):
        if key in self.by_id:
            return self.by_id[key]
        ex = self.extras.get(key)
        return ex["windows"] if ex else []

    def _item_for(self, key):
        e = self.data.find(key)
        if e is not None:
            return {"key": key, "name": e["name"], "path": e["path"], "n": len(self.by_id.get(key, [])), "dim": False, "entry": e}
        ex = self.extras.get(key)
        if ex is not None:
            return {"key": key, "name": M.default_name(ex["exe"]), "path": ex["exe"], "n": len(ex["windows"]), "dim": False, "entry": None}
        return None

    def _placeholder(self, e):
        return {"key": e["id"], "name": e["name"], "path": e["path"], "n": 0, "dim": True, "entry": e}

    def build_items(self):
        skip = self.drag["id"] if self.drag else None
        pinned = [self._item_for(e["id"]) for e in self.data.apps if e["id"] != skip]
        pinned = [it for it in pinned if it]
        if self.drag and self.drag["slot"] is not None:
            pinned.insert(min(self.drag["slot"], len(pinned)), self._placeholder(self.drag["entry"]))
        elif self.ext and self.ext["slot"] is not None:
            for j, e in enumerate(self.ext["entries"]):
                pinned.insert(min(self.ext["slot"] + j, len(pinned)), self._placeholder(e))
        run = [self._item_for(k) for k in self.run_order if k != skip]
        return pinned + [it for it in run if it], len(pinned)

    def push(self):
        self.items, n_pinned = self.build_items()
        self.view.set_items(self.items, n_pinned)
        self.relayout()

    def _lookup(self, key):
        return next((it for it in self.items if it["key"] == key), None)

    def on_thumb(self, hwnd, img):
        if self.preview.on and not img.isNull():
            self.preview.set_thumb(hwnd, QPixmap.fromImage(img))

    # ───────────── 마우스를 올렸을 때 (이름표·미리보기·다운로드·서랍) ─────────────
    def view_pressed(self):
        """독을 누를 때마다: 떠 있던 메모·계산기·할 일 팝업은 닫아요 (독 창은 포커스를 받지 않아서 저절로 안 닫혀요)."""
        self._was_open = set()
        if self.memo_pop is not None:
            self._was_open.add("memo")
        if self.calc_pop is not None:
            self._was_open.add("calc")
        if self.clock_pop is not None:
            self._was_open.add("clock")
        if self.todo_from_dock and self.main.todo_pop is not None:
            self._was_open.add("todo")
        self.close_editors()

    def close_editors(self):
        pop, self.memo_pop, self._memo_token = self.memo_pop, None, None
        if pop is not None:
            pop.close_now()
        pop, self.calc_pop, self._calc_token = self.calc_pop, None, None
        if pop is not None:
            pop.close_now()
        pop, self.clock_pop, self._clock_token = self.clock_pop, None, None
        if pop is not None:
            pop.close_now()
        pop, self.search_pop, self._search_token = self.search_pop, None, None
        if pop is not None:
            pop.close_now()
        pop, self.vol_pop = self.vol_pop, None
        if pop is not None:
            pop.close_now()
        pop, self.music_pop = self.music_pop, None
        if pop is not None:
            pop.close_now()
        if self.todo_from_dock and self.main.todo_pop is not None:
            self.main.todo_pop.close_now()

    def dock_enter(self):
        self.leave_t.stop()
        self.last_near = time.monotonic()

    def dock_leave(self):
        if not self.drag:
            self.leave_t.start()

    def popup_enter(self, _pop):
        self.leave_t.stop()
        self.last_near = time.monotonic()

    def popup_leave(self, _pop):
        if not self.drag:
            self.leave_t.start()

    @safe
    def _leave_fire(self):
        if self.drag or self.view.press is not None or self.in_menu:
            return
        if self._near(QCursor.pos()):
            return
        if self.view.hover is not None:
            self.view._set_hover(None)
        self.close_popups()

    def close_popups(self, force_drawer=False):
        self.hover_t.stop()
        self.leave_t.stop()
        self._pending = None
        self.thumbs.gen += 1
        for p in (self.tip, self.preview, self.dl):
            if p.on:
                p.disappear(80)
        if self.drawer_open and (force_drawer or not self.drawer_pinned) and not self.drag:
            self.close_drawer()

    def _schedule(self, what, ms):
        self._pending = what
        self.hover_t.start(max(0, int(ms)))

    @safe
    def _hover_fire(self):
        what, self._pending = self._pending, None
        h = self.view.hover
        if not what or h is None or self.drag:
            return
        if what[0] == "preview" and h == ("icon", what[1]):
            it = self._lookup(what[1])
            if it and self._wins_of(it["key"]):
                self._show_preview(it)
        elif what[0] == "dl" and h == ("tile", "dl"):
            self._show_dl()

    @safe
    def hover_changed(self, old, new):
        self.hover_t.stop()
        self._pending = None
        if self.drag:
            return
        if new is not None:
            self.leave_t.stop()
        kind = new[0] if new else None
        ms = int(self.conf()["preview_ms"])
        if kind == "icon":
            it = self._lookup(new[1])
            if it is None:
                return
            if self.dl.on:
                self.dl.disappear(60)
            wins = self._wins_of(it["key"])
            if self.preview.on and wins:                         # 이미 미리보기가 떠 있으면 바로 옆 아이콘 것으로 바꿔요
                self._show_preview(it)
            else:
                if self.preview.on:
                    self.preview.disappear(60)
                self._show_tip(it)
                if wins:
                    self._schedule(("preview", it["key"]), ms)
        elif kind == "tile" and new[1] == "dl":
            self.tip.disappear(40)
            if self.preview.on:
                self.preview.disappear(60)
            if self.dl.on:
                self._show_dl()
            else:
                self._schedule(("dl", None), ms)
        elif kind == "tab":
            for p in (self.tip, self.preview, self.dl):
                if p.on:
                    p.disappear(60)
            self.open_drawer()
        elif new is None:
            self.leave_t.start()
        else:
            for p in (self.tip, self.preview, self.dl):
                if p.on:
                    p.disappear(60)

    def _show_tip(self, it):
        self.tip.show_text(it["name"], self._icon_anchor(it["key"]), 6)

    def _show_preview(self, it):
        wins = self._wins_of(it["key"])
        if not wins:
            return
        self.tip.disappear(40)
        if self.drawer_open and not self.drawer_pinned and not self.drag:       # 서랍이 열려 있으면 미리보기가 서랍을 덮어 서랍 프로그램을 못 누르니, 서랍은 접어요 (고정해 둔 서랍은 그대로)
            self.close_drawer()
        self.preview.show_windows(it["key"], it["name"], it["path"], wins, self._icon_anchor(it["key"]))
        self.thumbs.load([w["hwnd"] for w in wins if not w["minimized"] or self.conf().get("preview_minimized", True)])

    def refresh_preview(self):
        """미리보기가 떠 있는 동안 창이 늘거나 줄거나 제목이 바뀌면 고쳐 그려요."""
        key = self.preview.key
        wins = self._wins_of(key) if key else []
        if not wins:
            self.preview.disappear(80)
            return
        old = [w["hwnd"] for w in self.preview.wins]
        if old == [w["hwnd"] for w in wins]:
            self.preview.wins = list(wins)
            self.preview.update()
        else:
            it = self._lookup(key)
            if it:
                self._show_preview(it)

    def _show_dl(self):
        files = W.recent_files(W.downloads_dir(), int(self.conf()["downloads"]))
        self.dl.show_files(files, self._tile_global("dl"))

    def toast(self, text, ms=1700):
        v = self.view
        anchor = v.global_rect(v.pill_rect())
        self._toast = text
        self.tip.show_text(text, anchor, 10)
        QTimer.singleShot(ms, lambda: self.tip.disappear(120) if self._toast == text else None)

    # ───────────── 서랍 ─────────────
    def open_drawer(self):
        if self.drawer_open:
            return
        self.drawer_open = True
        self.drawer_anim.stop()
        self.drawer_anim.setStartValue(self.drawer_t)
        self.drawer_anim.setEndValue(1.0)
        self.drawer_anim.setDuration(170)
        self.drawer_anim.setEasingCurve(QEasingCurve(QEasingCurve.OutCubic))
        self.drawer_anim.start()
        self.show_drawer_panel()

    def show_drawer_panel(self):
        ue, v = self.ue, self.view
        rest = self.rest_rect()
        dock_top = rest.top() + round(v.pill_y())                     # 독 판의 윗변 (독이 다 올라왔을 때)
        h_u = DrawerPanel.height_u(len(self.data.drawer))             # 서랍 높이 (단위: 글줄이 없어서 아이콘 + 위아래 여백)
        if self.flip:                                                 # 독이 위쪽에 있으면 서랍은 판 아래로 열려요
            top = dock_top + round((M.IC + 2 * M.PAD) * ue) + round((17 + 8) * ue)
        else:
            top = dock_top - round((17 + 8 + h_u) * ue)              # 손잡이(17) + 간격(8) + 서랍 높이 만큼 위
        self.drawer.show_entries(self.data.drawer, rest.center().x(), top, add=self.add_drawer_program)

    def close_drawer(self):
        self.drawer_open = False
        self.drawer.disappear(100)
        self.drawer_anim.stop()
        self.drawer_anim.setStartValue(self.drawer_t)
        self.drawer_anim.setEndValue(0.0)
        self.drawer_anim.setDuration(150)
        self.drawer_anim.setEasingCurve(QEasingCurve(QEasingCurve.OutCubic))
        self.drawer_anim.start()

    def toggle_drawer_pin(self):
        self.drawer_pinned = not self.drawer_pinned
        if self.drawer_pinned:
            self.open_drawer()
        elif not self._near(QCursor.pos()):
            self.close_drawer()

    # ───────────── 클릭 ─────────────
    @safe
    def clicked(self, hit, button):
        kind, name = hit
        self.close_popups()
        if kind == "icon":
            it = self._lookup(name)
            if it is None:
                return
            if button == "middle":
                self.launch_item(it, background=True)
            else:
                self.click_item(it)
        elif kind == "tile" and button == "left":
            {"dl": self.open_downloads, "memo": self.toggle_memo, "calc": self.toggle_calc, "clock": self.toggle_clock}[name]()
        elif kind == "tab" and button == "left":
            self.toggle_drawer_pin()

    def click_item(self, it):
        act, hwnd = M.click_action(self._wins_of(it["key"]), W.foreground_hwnd())
        if act == "launch":
            self.launch_item(it)
        elif act == "activate":
            W.activate(hwnd)

    def launch_item(self, it, background=False):
        e = it.get("entry")
        path, args = (e["path"], e.get("args", "")) if e else (it["path"], "")
        if not W.shell_launch(path, args, background=background):
            self.toast(f"실행하지 못했어요: {it['name']}")
        QTimer.singleShot(1500, self.regroup)

    def launch_entry(self, e):
        if not W.shell_launch(e["path"], e.get("args", "")):
            self.toast(f"실행하지 못했어요: {e['name']}")
        QTimer.singleShot(1500, self.regroup)
        self.close_popups()

    def open_downloads(self):
        open_target(W.downloads_dir())

    def open_download(self, path):
        self.dl.disappear(60)
        open_target(path)

    def toggle_clock(self):
        """시계 칸을 누르면 작은 달력이 떠요 (위젯 판은 열리지 않아요). 이미 떠 있던 것을 다시 누르면 닫혀요."""
        if "clock" in self._was_open:
            return
        token = object()
        self._clock_token = token
        self.clock_pop = ClockPopup(self, self._tile_global("clock"), on_closed=lambda: self._editor_closed("clock", token))

    def open_clock_todo(self):
        if "todo" in self._was_open:
            return
        self.todo_from_dock = True
        self.main.open_todo_at(self._tile_global("clock").toRect(), False, above=True)

    def _popup_side(self, anchor):
        """독 타일에서 열리는 창이 아래로 갈지 위로 갈지 ('below' / 'above'). 서랍·계산기와 같은 규칙이에요."""
        try:
            d = self.conf().get("drawer_dir", "auto")
        except Exception:                                            # noqa: BLE001
            d = "auto"
        if d == "down":
            return "below"
        if d == "up":
            return "above"
        scr = self.screen_rect()
        return "below" if anchor.center().y() < scr.top() + scr.height() / 2.0 else "above"

    def toggle_memo(self):
        if "memo" in self._was_open:
            return
        token = object()
        self._memo_token = token
        tabs = [{"title": "메모", "items": self.memo_items, "on_change": self._memo_changed, "timed": False, "bullet": "dot"},
                {"title": "할 일", "items": self.main.todo_items, "on_change": self.main.todo_changed, "timed": True, "bullet": "circle"}]
        self.memo_pop = TodoPopup(self.main, self._tile_global("memo").toRect(), self.memo_items, self._memo_changed, False,
                                  on_closed=lambda: self._editor_closed("memo", token), title="메모", timed=False, bullet="dot",
                                  place=self._popup_side(self._tile_global("memo")), tabs=tabs, tab=getattr(self, "_memo_tab", 0),
                                  on_tab=lambda i: setattr(self, "_memo_tab", i))

    def _memo_changed(self):
        todo_store.save(self.memo_items, S.MEMO_FILE)

    def toggle_calc(self):
        if "calc" in self._was_open:
            return
        token = object()
        self._calc_token = token
        self.calc_pop = CalcPopup(self, self._tile_global("calc"), on_closed=lambda: self._editor_closed("calc", token))

    # ───────────── 독·상태 막대 끌어 옮기기 ─────────────
    def move_begin(self, gp, kind="dock"):
        if self.drag or self.ext or self._mv is not None:
            return False
        self.close_popups(force_drawer=True)
        self.close_editors()
        if kind == "dock":
            rr = self.rest_rect()
            self._mv = {"kind": "dock", "g0": QPoint(int(gp.x()), int(gp.y())), "x0": rr.x(), "y0": rr.y(), "pos": QPoint(rr.x(), rr.y()), "flip": self.flip}
        else:
            st = self.status
            self._mv = {"kind": "status", "g0": QPoint(int(gp.x()), int(gp.y())), "x0": st.x(), "y0": st.y(), "pos": QPoint(st.x(), st.y())}
        self.last_near = time.monotonic()
        return True

    def move_to(self, gp):
        mv = self._mv
        if mv is None:
            return
        scr, ue = self.screen_rect(), self.ue
        dx, dy = int(gp.x()) - mv["g0"].x(), int(gp.y()) - mv["g0"].y()
        x, y = mv["x0"] + dx, mv["y0"] + dy
        if mv["kind"] == "status":
            st = self.status
            x = max(scr.left() - st.sh, min(scr.right() + 1 - st.cw - st.sh, x))
            y = max(scr.top() - st.sh, min(scr.bottom() + 1 - st.ch - st.sh, y))
            mv["pos"] = QPoint(x, y)
            self.place_status()
            return
        v = self.view
        pad = round(DV.SH * ue)
        pill_h = round((M.IC + 2 * M.PAD) * ue)
        x = max(scr.left() - pad, min(scr.right() + 1 - v.width() + pad, x))
        ptop = max(scr.top(), min(scr.bottom() + 1 - pill_h, y + round(v.pill_y())))
        if self.conf()["drawer_dir"] == "auto":
            f = (ptop + pill_h / 2.0) < (scr.top() + scr.height() / 2.0)
            if f != mv.get("flip"):
                mv["flip"] = f
                self._sync_flip()
        y = ptop - round(v.pill_y())
        mv["pos"] = QPoint(x, y)
        self.place()

    def move_end(self):
        """끌기를 마치면 놓은 자리를 설정(기준 모서리와 떨어진 거리)으로 저장해요."""
        mv, self._mv = self._mv, None
        if mv is None or mv.get("pos") is None:
            return
        scr, ue = self.screen_rect(), self.ue
        cfg = dict(self.main.cfg)
        d = dict(cfg.get("dock") or {})
        mid_x, mid_y = scr.left() + scr.width() / 2.0, scr.top() + scr.height() / 2.0
        if mv["kind"] == "dock":
            v = self.view
            pill_h = round((M.IC + 2 * M.PAD) * ue)
            ptop = mv["pos"].y() + round(v.pill_y())
            cx = mv["pos"].x() + v.width() / 2.0
            off = int(round(cx - mid_x))
            d.update(h_anchor="center", offset_x=0 if abs(off) < 12 else off)
            if ptop + pill_h / 2.0 < mid_y:
                d.update(v_anchor="top", bottom_gap=max(0, int(ptop - scr.top())))
            else:
                d.update(v_anchor="bottom", bottom_gap=max(0, int(scr.bottom() + 1 - (ptop + pill_h))))
            self.note(f"독을 끌어 옮김: 기준 {d['v_anchor']}, 거리 {d['bottom_gap']}px, 가로 {d['offset_x']}px")
        else:
            st = self.status
            l, t = mv["pos"].x() + st.sh, mv["pos"].y() + st.sh
            if l + st.cw / 2.0 > mid_x:
                d.update(status_h="right", status_right=max(0, int(scr.right() + 1 - (l + st.cw))))
            else:
                d.update(status_h="left", status_right=max(0, int(l - scr.left())))
            if t + st.ch / 2.0 > mid_y:
                d.update(status_v="bottom", status_bottom=max(0, int(scr.bottom() + 1 - (t + st.ch))))
            else:
                d.update(status_v="top", status_bottom=max(0, int(t - scr.top())))
            self.note(f"상태 막대를 끌어 옮김: {d['status_h']} {d['status_right']}px, {d['status_v']} {d['status_bottom']}px")
        cfg["dock"] = d
        QTimer.singleShot(0, lambda: self.main.apply_config(cfg))

    def toggle_chime(self):
        """정시 알림(상태 막대 위로 들어오는 알림) 켜기·끄기."""
        cfg = dict(self.main.cfg)
        ch = dict(cfg.get("chime") or {})
        ch["on"] = not bool(ch.get("on", True))
        cfg["chime"] = ch
        QTimer.singleShot(0, lambda: self.main.apply_config(cfg))
        self.toast("정시 알림 켜짐" if ch["on"] else "정시 알림 꺼짐")

    # ───────────── 옵션창에서 독·서랍 프로그램 목록 바꾸기 ─────────────
    @safe
    def set_programs(self, apps, drawer):
        """옵션창의 '독 프로그램' 목록을 그대로 독에 반영해요. 바뀐 것이 없으면 아무것도 하지 않아요."""
        new = M.DockData(apps, drawer)
        if new.to_json() == self.data.to_json():
            return False
        old_ids = {e["id"] for e in self.data.apps + self.data.drawer}
        self.data = new
        for k in old_ids - {e["id"] for e in new.apps + new.drawer}:
            self.bank.forget(k)
        self._changed()
        return True

    # ───────────── 서랍에 프로그램 추가 (+) ─────────────
    def add_drawer_program(self):
        QTimer.singleShot(0, self._pick_program)

    def _pick_program(self):
        from PySide6.QtWidgets import QFileDialog
        start = os.path.join(os.environ.get("ProgramData", ""), "Microsoft", "Windows", "Start Menu", "Programs")
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        self.in_menu = True
        try:
            paths, _f = QFileDialog.getOpenFileNames(None, "서랍에 넣을 프로그램 고르기", start, "프로그램·바로가기 (*.exe *.lnk *.bat *.cmd *.url);;모든 파일 (*.*)")
        finally:
            self.in_menu = False
            self.last_near = time.monotonic()
        added = 0
        for e in self._entries_of(paths or []):
            if self.data.where(e["id"]) is None and self.data.add(e, None, drawer=True):
                added += 1
        if added:
            self._changed()
            self.toast(f"서랍에 {added}개 추가됨")

    # ───────────── 상태 막대: 음악 / 트레이 ─────────────
    def _status_anchor(self):
        st = self.status
        return QRect(st.x() + st.sh, st.y() + st.sh, st.cw, st.ch)

    @safe
    def toggle_music(self):
        """상태 막대 소리 칸을 왼쪽 클릭: 음악 조절 창 (떠 있으면 닫아요)."""
        if self.music_pop is not None:
            self.music_pop.close_now()
            return
        self.close_editors()
        pop = MusicPopup(self, self._status_anchor(), on_closed=lambda: self._music_closed(pop))
        self.music_pop = pop
        pop.set_info(self.main.minfo, self.main.thumb)
        self.last_near = time.monotonic()

    def _music_closed(self, pop):
        if self.music_pop is pop:
            self.music_pop = None

    @safe
    def toggle_battery(self):
        """상태 막대의 배터리 칸을 누르면 배터리 위젯(오른쪽 아래 팝업)을 상태 막대 옆에 띄워요. 떠 있으면 닫아요."""
        hv = getattr(self.main, "hovers", {}).get("bt")
        if hv is None:
            return
        if hv.on:
            hv.disappear()
            return
        self.close_editors()
        hv.appear_at(self._status_anchor(), grace=4.0)
        self.last_near = time.monotonic()

    @safe
    def open_tray(self):
        """윈도우의 '숨겨진 아이콘' 창을 열어요 (Win+B 로 알림 영역에 가서 Enter). 작업 표시줄이 앞으로 오지 않으면 Enter 는 보내지 않아요."""
        if not W.IS_WIN:
            self.toast("트레이는 윈도우에서만 열려요")
            return
        now = time.monotonic()
        if now - self._tray_t < 1.0:
            return
        self._tray_t = now
        self._tray_hold = now + 3.0                                     # 독이 같이 올라오지 않게 앞 창 판정을 잠시 멈춰요 (숨겨진 아이콘 창이 닫힐 때까지)
        self.close_editors()
        W.note_user_event(10.0)                                          # Win+B 로 작업 표시줄이 잠깐 뜨는 것은 '계속 다시 뜸'으로 세지 않아요
        W.send_win_b()
        QTimer.singleShot(380, self._tray_enter)

    def _tray_enter(self):
        if W.find_tray_flyout():                                         # 윈도우 11 은 Win+B 만으로 열릴 때도 있어요: 이미 열렸으면 Enter 를 보내지 않아요 (아이콘이 눌리지 않게)
            self.note("트레이 열기: 숨겨진 아이콘 창이 이미 열려 있음")
            self._tray_place(0)
            return
        cls = W.foreground_class()
        if cls.lower() in ("shell_traywnd", "shell_secondarytraywnd"):
            W.press_enter()
            self.note("트레이 열기: 알림 영역으로 이동해 Enter 보냄")
        else:
            self.note(f"트레이 열기: 작업 표시줄이 앞으로 오지 않아 Enter 를 보내지 않음 (앞 창 종류 {cls or '읽지 못함'})")
        QTimer.singleShot(15, lambda: self._tray_place(1))               # 창이 뜨는 즉시 옮기려고 아주 짧은 간격으로 살펴요 (원래 자리에서 보였다가 올라가는 움직임을 줄이려고)

    def _tray_target(self, fl):
        """숨겨진 아이콘 창 fl=(hwnd, 사각형) 이 놓일 왼쪽 위 자리 (윈도우 화면 좌표). 상태 막대가 없으면 None. 상태 막대의 ^ 단추 바로 위(막대가 위쪽이면 아래)에 조금 띄워서 놓아요."""
        st = self.status
        if not st.isVisible() or not st.tray or len(st.tws) < 4:
            return None
        scr = self.main.geo.screen
        g, dpr = scr.geometry(), float(scr.devicePixelRatio() or 1.0)
        mon = W.dock_monitor_rect(int(self.view.winId())) or (round(g.left() * dpr), round(g.top() * dpr), round((g.right() + 1) * dpr), round((g.bottom() + 1) * dpr))

        def nat(x, y):                                                   # Qt 화면 좌표(논리 px) → 윈도우 실제 화면 좌표(px)
            return mon[0] + (x - g.left()) * dpr, mon[1] + (y - g.top()) * dpr
        bar = st.rect_global()
        bl, bt = nat(bar.left(), bar.top())
        br, bb = nat(bar.right() + 1, bar.bottom() + 1)
        c3 = st.mapToGlobal(st.tile(3).center().toPoint())
        cx, _cy = nat(c3.x(), c3.y())
        return M.flyout_pos(fl[1], (bl, bt, br, bb), round(10 * self.ue * dpr), mon, center_x=cx)

    def _tray_place(self, n, seen=False):
        """숨겨진 아이콘 창이 보이면 상태 막대의 ^ 단추 위로 옮겨요. 아직 안 보이면 잠깐씩 기다려 다시 봐요 (열리는 데 걸리는 시간이 달라서). 끝내 안 열리면 그때 알려요."""
        try:
            fl = W.find_tray_flyout()
            if fl is None:
                if seen:
                    return                                                 # 열렸다가 닫힘: 할 일 없음
                if n < 100:                                                # 15ms 간격 × 100 = 최대 1.5초 기다려요
                    QTimer.singleShot(15, lambda: self._tray_place(n + 1))
                else:
                    self.note("트레이 열기: 숨겨진 아이콘 창이 열리지 않음")
                    self.toast("트레이를 열지 못했어요")
                return
            pos = self._tray_target(fl)
            if pos is None:
                if not seen:
                    self.note("트레이 열기: 상태 막대가 없어 창을 옮기지 않음")
                return
            x, y = pos
            if (fl[1][0], fl[1][1]) != (x, y):
                ok = W.move_window(fl[0], x, y)
                self.note(f"트레이 창 옮김: {fl[1][0]},{fl[1][1]} → {x},{y} ({'성공' if ok else '윈도우가 거부함'})")
                QTimer.singleShot(40, lambda: self._tray_settle(0))          # 창이 열리는 움직임이 끝난 뒤에 제자리로 돌아가 있으면 다시 옮겨요
        except Exception:                                                    # noqa: BLE001
            self.note("트레이 창 옮기기 중 오류")
            traceback.print_exc()

    def _tray_settle(self, k):
        """옮긴 뒤 윈도우가 창을 원래 자리로 되돌리는지 잠시 지켜보다가, 되돌렸으면 다시 옮겨요 (처음엔 촘촘히, 나중엔 느슨하게)."""
        try:
            fl = W.find_tray_flyout()
            if fl is None:
                return
            pos = self._tray_target(fl)
            if pos is not None and (fl[1][0], fl[1][1]) != pos:
                W.move_window(fl[0], pos[0], pos[1])
            if k < 20:
                QTimer.singleShot(40 if k < 10 else 150, lambda: self._tray_settle(k + 1))
        except Exception:                                                    # noqa: BLE001
            traceback.print_exc()

    @safe
    def toggle_volume(self):
        """상태 막대의 소리 칸을 오른쪽 클릭: 마스터 볼륨 창을 열고, 떠 있으면 닫아요."""
        if self.vol_pop is not None:
            self.vol_pop.close_now()
            return
        self.close_editors()
        pct, muted = self.main.vstate
        anchor = self._status_anchor()
        pop = VolumePopup(self, anchor, pct, muted, on_volume=lambda p: self.main.vol.set_percent(p),
                          on_mute=lambda: self.main.vol.toggle_mute(), on_closed=lambda: self._vol_closed(pop),
                          on_app=lambda n, p: media.set_app_volume(n, p), apps=list(getattr(self.main, "apps_vol", []) or []))
        self.vol_pop = pop
        self._appvol_t = time.monotonic()
        self.main.appvol.refresh()                                                   # 앱별 음량은 백그라운드로 읽어서 곧 채워져요
        self.last_near = time.monotonic()

    def _vol_closed(self, pop):
        if self.vol_pop is pop:
            self.vol_pop = None

    def _editor_closed(self, which, token):
        if which == "memo" and token is self._memo_token:
            self.memo_pop, self._memo_token = None, None
        elif which == "calc" and token is self._calc_token:
            self.calc_pop, self._calc_token = None, None
        elif which == "clock" and token is self._clock_token:
            self.clock_pop, self._clock_token = None, None
        elif which == "search" and token is self._search_token:
            self.search_pop, self._search_token = None, None

    def preview_pick(self, hwnd):
        W.activate(hwnd)
        self.preview.disappear(60)

    def preview_close(self, hwnd):
        W.close_window(hwnd)
        QTimer.singleShot(450, self.regroup)

    # ───────────── 오른쪽 클릭 메뉴 ─────────────
    def _run_menu(self, acts, gpos):
        from controller import LeftOnlyMenu
        m = LeftOnlyMenu()
        UI.style_menu(m)
        for a in acts:
            if a is None:
                m.addSeparator()
            else:
                m.addAction(a[0], a[1])
        self.in_menu = True                                         # 위젯의 menu_open 은 건드리지 않아요 (그걸 켜면 독 메뉴를 띄울 때 오른쪽 위젯까지 같이 떠요)
        try:
            m.exec(QPoint(int(gpos.x()), int(gpos.y())))
        finally:
            self.in_menu = False
            self.last_near = time.monotonic()

    @safe
    def context(self, hit, gpos):
        self.close_popups()
        kind = hit[0] if hit else None
        acts = []
        if kind == "icon":
            it = self._lookup(hit[1])
            if it is None:
                return
            wins = self._wins_of(it["key"])
            e = it.get("entry")
            acts.append(("새 창 열기", lambda: self.launch_item(it)))
            if wins:
                acts.append(("창 모두 닫기", lambda: self.close_all(wins)))
            acts.append(None)
            if e is not None and self.data.where(e["id"]) == "dock":
                acts.append(("독에서 제거", lambda: self.remove_entry(e["id"])))
            else:
                acts.append(("독에 고정", lambda: self.pin_item(it)))
            acts.append(None)
            acts.append(("독 설정", lambda: self.main.open_settings("독 기본")))
        elif kind == "tile" and hit[1] == "dl":
            acts.append(("다운로드 폴더 열기", self.open_downloads))
        elif kind == "tile" and hit[1] == "clock":
            acts.append(("달력 열기", self.toggle_clock))
            acts.append(("할 일 열기", self.open_clock_todo))
            on = bool((self.main.cfg.get("chime") or {}).get("on", True))
            acts.append(("정시 알림 끄기" if on else "정시 알림 켜기", self.toggle_chime))
        else:
            pass
        if kind != "icon":
            acts.append(None)
            acts.append(("독 설정", lambda: self.main.open_settings("독 기본")))
            acts.append(("위젯 켜기" if not self.main.widget_on() else "위젯 끄기", self.main.toggle_widget))
            acts.append(("독 끄기", self.turn_off))
        self._run_menu(acts, gpos)

    @safe
    def status_context(self, gpos):
        """상태 막대 오른쪽 클릭 메뉴 (독·위젯과 따로): 상태 막대 설정."""
        self.close_popups()
        self._run_menu([("상태 막대 설정", lambda: self.main.open_settings("상태 막대"))], gpos)

    def drawer_context(self, e, gpos):
        acts = [("열기", lambda: self.launch_entry(e)), ("독으로 옮기기", lambda: self.drawer_to_dock(e["id"])), None,
                ("목록에서 제거", lambda: self.remove_entry(e["id"]))]
        self._run_menu(acts, gpos)

    def close_all(self, wins):
        for w in wins:
            W.close_window(w["hwnd"])
        QTimer.singleShot(450, self.regroup)

    def turn_off(self):
        cfg = dict(self.main.cfg)
        cfg["dock"] = dict(cfg.get("dock") or {}, on=False)
        QTimer.singleShot(0, lambda: self.main.apply_config(cfg))

    def _changed(self):
        S.save(self.data)
        self.main.backup_soon()
        self.regroup(force=True)                              # 고정·제거로 '열려 있는 것' 묶음이 바뀌니 바로 다시 읽어요
        if self.drawer.on:
            self.show_drawer_panel()

    def remove_entry(self, key):
        if self.data.remove(key):
            self.bank.forget(key)
            self._changed()
            self.toast("독에서 제거됨")

    def pin_item(self, it):
        e = it.get("entry")
        if e is not None:
            ok = self.data.move(e["id"], len(self.data.apps))
        else:
            ok = self.data.add({"name": it["name"], "path": it["path"]}, len(self.data.apps))
        if ok:
            self._changed()
        else:
            self.toast("더 이상 넣을 수 없어요")

    def drawer_to_dock(self, key):
        if self.data.move(key, len(self.data.apps)):
            self._changed()

    # ───────────── 끌기 (순서 바꾸기·서랍·제거) ─────────────
    def drag_begin(self, key, gp):
        e = self.data.find(key)
        if e is None:
            return False
        return self.drag_begin_entry(e, self.data.where(key) or "dock", gp)

    def drag_begin_entry(self, e, src, gp):
        if self.drag:
            return False
        self.close_popups()
        px = max(16, round(M.IC * self.ue * 1.2 * self.dpr))
        self.ghost = DragGhost(self.bank.big(e["id"], e["name"], e["path"], px), M.IC * self.ue)
        self.drag = {"id": e["id"], "entry": e, "src": src, "slot": None, "over_drawer": False, "removing": False}
        self.drag_move(gp)
        return True

    def _slot_at(self, gx):
        """x(화면 좌표)에서 놓으면 들어갈 독 안의 자리 번호 (끌고 있는 칸·끌어다 놓는 칸의 빈자리는 세지 않아요)."""
        v = self.view
        Lb = v.layout_base()
        x0 = v.origin_x(Lb)
        lx = v.mapFromGlobal(QPoint(int(gx), 0)).x()
        xs = []
        for i, it in enumerate(v.items[:v.n_pinned]):
            if it.get("dim"):
                continue
            x, s = Lb["icons"][i]
            xs.append(x0 + x + s / 2)
        return M.drop_index(xs, lx)

    @safe
    def drag_move(self, gp):
        d = self.drag
        if not d:
            return
        p = gp.toPoint() if hasattr(gp, "toPoint") else gp
        self.ghost.place(p)
        v, ue = self.view, self.ue
        zone = QRect(v.geometry()).adjusted(-round(30 * ue), -round(30 * ue), round(30 * ue), 0)
        tab = v.global_rect(v.tab_rect()).toRect().adjusted(-round(8 * ue), -round(4 * ue), round(8 * ue), round(6 * ue))
        over_panel = self.drawer.isVisible() and self.drawer.rect_global().contains(p)
        over = tab.contains(p) or over_panel
        if over and not self.drawer_open:
            self.open_drawer()
        d["over_drawer"] = over
        d["removing"] = not zone.contains(p) and not over
        self.ghost.set_removing(d["removing"])
        reorder = d["src"] == "drawer" and over_panel                   # 서랍 안의 프로그램을 서랍 위에서 끌면: 순서 바꾸기 (다른 칸이 비켜 줘요)
        if reorder:
            self.drawer.drag_hold(d["id"], p.x())
        else:
            self.drawer.drag_release()
        if self.drawer.drag_over != (over and not reorder):
            self.drawer.drag_over = over and not reorder
            self.drawer.update()
            if over and not reorder:
                self.tip.show_text("여기에 놓으면 서랍에 들어가요", self.drawer.rect_global(), 8)
            else:
                self.tip.disappear(60)
        slot = self._slot_at(p.x()) if zone.contains(p) and not over else None
        if slot != d["slot"]:
            d["slot"] = slot
            self.push()

    @safe
    def drag_end(self, gp):
        d, self.drag = self.drag, None
        g, self.ghost = self.ghost, None
        if g is not None:
            g.hide()
            g.deleteLater()
        self.drawer.drag_over = False
        at = self.drawer.dslot                                          # 서랍 안에서 놓을 자리 (빈칸을 없애기 전에 읽어 둬요)
        if not (d and d["over_drawer"] and d["src"] == "drawer" and at is not None):
            self.drawer.drag_release()
        self.last_near = time.monotonic()
        if not d:
            return
        e, changed = d["entry"], False
        if d["over_drawer"]:
            if d["src"] == "drawer" and at is not None:
                gx = gp.x() if hasattr(gp, "x") else gp
                self.drawer.drag_release(gx)                            # 놓은 자리에서 칸으로 미끄러져 들어가요
                changed = self.data.to_drawer(e["id"], at)
            else:
                changed = self.data.to_drawer(e["id"])
        elif d["removing"]:
            changed = self.data.remove(e["id"])
            if changed:
                self.bank.forget(e["id"])
                self.toast("독에서 제거됨")
        elif d["slot"] is not None:
            changed = self.data.move(e["id"], d["slot"])
        if changed:
            self._changed()
        else:
            self.push()
        if self.drawer.on:
            self.show_drawer_panel()
        if not self.drawer_pinned and self.drawer_open and not self._near(QCursor.pos()):
            self.close_drawer()

    # ───────────── 바탕화면 바로가기를 끌어다 놓기 ─────────────
    @staticmethod
    def _droppable(p):
        return bool(p) and (os.path.isdir(p) or p.lower().endswith(DROP_EXT))

    def accepts_paths(self, paths):
        return any(self._droppable(p) for p in paths)

    def _entries_of(self, paths):
        out = []
        for p in paths:
            if self._droppable(p):
                e = M.clean_entry({"name": M.default_name(p), "path": p})
                if e and e["id"] not in [x["id"] for x in out]:
                    out.append(e)
        return out

    @safe
    def ext_drag(self, paths, gp):
        ents = [e for e in self._entries_of(paths) if self.data.where(e["id"]) != "dock"]
        if not ents:
            return
        slot = self._slot_at(gp.x() if hasattr(gp, "x") else gp)
        ids = [e["id"] for e in ents]
        if self.ext is None or self.ext["slot"] != slot or self.ext["ids"] != ids:
            self.ext = {"entries": ents, "ids": ids, "slot": slot}
            self.push()

    def ext_drag_leave(self):
        if self.ext is not None:
            self.ext = None
            self.push()

    @safe
    def ext_drop(self, paths, gp):
        slot = self.ext["slot"] if self.ext else len(self.data.apps)
        self.ext = None
        added = 0
        for e in self._entries_of(paths):
            if self.data.add(e, slot + added):
                added += 1
        if added:
            self._changed()
            self.toast("독에 추가됨")
        else:
            self.push()

    # ───────────── 끝내기 ─────────────
    def shutdown(self):
        for t in self.timers + [self.hover_t, self.leave_t]:
            t.stop()
        for t in (self._bt_timer, self._win_timer):
            if t is not None:
                t.stop()
        if self.key_hooked:                                # 윈도우 키는 원래 동작(시작 메뉴)으로 되돌려요
            W.remove_key_hook()
            self.key_hooked = False
        if self.tb_hidden:                                 # 끝낼 때는 항상 작업 표시줄을 되돌려요
            self.tb_hidden = False
            n = W.set_taskbar_visible(True)
            self.note(f"작업 표시줄 되돌림 ({n}개, 독 끝냄)")
        self.vis_anim.stop()
        self.drawer_anim.stop()
        self.thumbs.gen += 1
        self.close_editors()
        if self.ghost is not None:
            self.ghost.hide()
            self.ghost.deleteLater()
            self.ghost = None
        for w in (self.tip, self.preview, self.dl, self.drawer, self.status, self.view):
            w.hide()
            w.deleteLater()
