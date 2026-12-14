"""전체 관리: 데이터 읽기, 창 보이기/숨기기, 트레이, 설정창 열기."""
import copy
import threading
import time
import traceback
from datetime import datetime
from urllib.parse import quote

from PySide6.QtCore import QObject, QPoint, QRect, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

import backup
import errlog
import geo as GEO
import guard
import layout_store as LS
import media
import ui_style as UI
import weather
import widget_settings as WS
from hover_popup import HoverPopup, SPOTS
from appconfig import migrate, load_config, save_config
from common import (DEFAULT_PLACE, BatteryLoader, EventStore, WeatherLoader, make_font, open_app, open_target)
from chime import ChimePopup
from todo_alert import TodoAlertPopup
from airpods_popup import AirPodsPopup, ApBridge
import airpods
from editor import EditOverlay
from geometry import compute_geo
from setwindow import SET_LABEL, SetWindow
from theme import T
from views import (AppsView, BluetoothView, CalendarView, Card, ClockView, EventsView, MusicView, TodoView, VolumeView,
                   WeatherView)
import todo_store
from todo_popup import TodoPopup


class AppVolPoller(QObject):
    """앱별 볼륨 목록을 백그라운드로 읽어요. 읽는 중에는 새로 시작하지 않아요 (오래 걸려도 스레드가 쌓이지 않게)."""
    done = Signal(object)
    busy = False

    def refresh(self):
        if self.busy:
            return False
        self.busy = True
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        try:
            self.done.emit(media.list_app_sessions())
        finally:
            self.busy = False


class LeftOnlyMenu(QMenu):
    """왼쪽 버튼으로만 항목이 실행되는 메뉴."""

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            e.ignore()
            return
        super().mouseReleaseEvent(e)


class Controller(QObject):
    geocoded = Signal(str, float, float)          # (주소 글, 위도, 경도) — 백그라운드 주소 검색 결과
    # 값이 바뀌어도 창을 다시 만들 필요가 없는 설정: 쓸 때마다 읽거나(시간·간격·경로 등), after_config 가 따로 반영해요.
    # 이 목록에 없는 설정이 바뀌면 (모양·배치·장소·프로그램 목록 등) 예전처럼 창을 새로 만들어요.
    LIVE_KEYS = frozenset({"auto_update", "update_repo", "update_branch", "update_hours", "backup_keep",
                           "calendar_refresh_min", "weather_refresh_min", "resize_anim_ms", "fade_in_ms", "fade_out_ms",
                           "hide_delay_sec", "trigger_height", "page_on_show", "suppress", "app_paths", "weather_url",
                           "fetch_media", "show_bar", "widget_on", "bar_gap", "bar_shift", "chime", "airpods", "dock", "weather_model", "weather_kma_key"})

    def __init__(self, cfg, holidays):
        super().__init__()
        self.cfg, self.holidays = cfg, holidays
        self._applied = copy.deepcopy(cfg)            # 지금 화면에 반영된 설정 (바뀐 항목만 골라 반영하려고 비교해요)
        LS.set_grid(cfg.get("grid_cols", 4), cfg.get("grid_rows", 11))
        self.layouts = LS.load_layouts()
        self.views = {k: [] for k in LS.IDS}
        self.windows = {}
        self.shown = None
        self.pinned = None
        self.editor = None
        self.settings = None
        self.wdialogs = {}
        self.menu_open = False
        self.last_active = 0.0
        self.place_idx = 0
        self.wfail = set()
        self.geo_tried = set()
        self.sup = (0.0, False)
        self.last_err_note = 0.0
        T.refresh(cfg["theme"], cfg["accent"])
        self.store = EventStore()
        self.wloader = WeatherLoader()
        self.wloader.done.connect(self.on_weather)
        self.wloader.failed.connect(self.on_weather_fail)
        self.bt = BatteryLoader()
        self.bt.use_logi = cfg["bluetooth"].get("logi", True)
        self.bt.done.connect(self.on_bt)
        self.bt_devices = None
        self.vol = media.VolumeController()
        self.vstate = (-1, False)
        self.todo_items = todo_store.load()
        try:                                              # 켤 때 한 번: 날짜 없는 옛 항목은 오늘로, 지난 일은 완료로, 보관 일수를 넘긴 것은 삭제, 날짜·시간 순 정렬
            _n = datetime.now()
            todo_store.tidy(self.todo_items, _n, int((cfg.get("todo") or {}).get("keep_days", 3)))
            todo_store.sort_items(self.todo_items, todo_store.today_str(_n))
            todo_store.save(self.todo_items)
        except Exception as exc:                          # noqa: BLE001
            print("할 일 정리 실패:", exc)
        self.todo_pop = None
        self.dock = None                                # 화면 아래 가운데 독 (sync_dock 이 만들어요)
        self.vol.state.connect(self.on_volume)
        self.mvol = media.AppVolume()               # 유튜브 뮤직(키워드에 맞는 앱) 전용 볼륨
        self.mvol_state = (-1, 0)
        self.mvol.state.connect(self.on_music_volume)
        self.appvol = AppVolPoller()
        self.appvol.done.connect(self.on_appvol)
        self.apps_vol = []
        self.media = media.MediaPoller()
        self.minfo, self.thumb = {}, None
        self.media.info.connect(self.on_media)
        self.geocoded.connect(self.on_geocoded)
        self.geo = compute_geo(cfg, self.used_rows())
        self.place_idx = self.default_place()
        self.todo_alert = TodoAlertPopup()             # 할 일 시간 알림 (시계 알림 자리에 내려와 진동)
        self.chime = ChimePopup()                     # 정시 알림 (오른쪽 아래에서 올라와요)
        self.ap_popup = AirPodsPopup()                # 에어팟 팝업 (뚜껑을 열거나 연결되면 배터리를 보여 줘요)
        self.ap_bridge = ApBridge()
        self.ap_bridge.seen.connect(self.show_airpods)
        airpods.WATCHER.on_event = self.ap_bridge.seen.emit
        self.sync_airpods()
        _n = datetime.now()
        self._chime_key = (_n.day, _n.hour, _n.minute)        # 마지막으로 알림 여부를 살핀 '분'
        self.build_windows()
        self.tray = self.make_tray()
        self.sync_dock()
        from updater import AutoUpdater
        self.updater = AutoUpdater(self)
        for ms, fn in ((1000, self.tick), (80, self.poll), (3000, self.poll_appvol)):
            t = QTimer(self, interval=ms)
            t.timeout.connect(fn)
            t.start()
        self.cal_timer = QTimer(self, interval=int(cfg["calendar_refresh_min"]) * 60000)
        self.cal_timer.timeout.connect(self.store.refresh)
        self.cal_timer.start()
        self.w_timer = QTimer(self, interval=int(cfg["weather_refresh_min"]) * 60000)
        self.w_timer.timeout.connect(self.refresh_weather)
        self.w_timer.start()
        self.b_timer = QTimer(self, interval=int(cfg["bluetooth"]["refresh_min"]) * 60000)
        self.b_timer.timeout.connect(self.bt.refresh)
        self.b_timer.start()
        self.bk_timer = QTimer(self, interval=20000, singleShot=True)       # 설정을 바꾼 뒤 백업은 마지막 변경 20초 뒤에 한 번만
        self.bk_timer.timeout.connect(self.backup_now)
        QApplication.instance().aboutToQuit.connect(self.flush_backup)
        QApplication.instance().aboutToQuit.connect(self.stop_dock)
        self.store.changed.connect(self.update_all)
        self.refresh_all()
        self.autogeocode()
        self.backup_now()
        if cfg["fetch_media"]:
            self.media.start()
            self.vol.start()

    # ───────────── 세트(간편/전체) ─────────────
    def enabled_sets(self):
        return [n for n in ("simple", "full") if self.cfg["sets"].get(n)]

    def home(self):
        sets = self.enabled_sets()
        if not sets:
            return None
        return self.cfg["home_set"] if self.cfg["home_set"] in sets else sets[0]

    def other_set(self, name):
        """name 말고 켜져 있는 다른 세트 (둘 다 켜져 있을 때만). 없으면 None."""
        sets = self.enabled_sets()
        if len(sets) < 2 or name not in sets:
            return None
        return [n for n in sets if n != name][0]

    # ───────────── 구성 ─────────────
    def default_place(self):
        i = self.cfg.get("profiles", {}).get(self.geo.key, {}).get("default_place", 0)
        return i if 0 <= i < len(self.cfg["places"]) else 0

    def used_rows(self, cfg=None):
        """처음 보이는 세트(홈 세트)의 첫 페이지 박스들이 쓰는 격자 줄 범위와, 모든 페이지를 합친 범위: (첫 페이지 위, 끝 다음, 전체 위, 끝 다음). 없으면 None.
        세로 가운데 배치는 첫 페이지를 가운데에 두고, 더 긴 다른 페이지가 화면 밖으로 나가지 않게만 맞춰요."""
        try:
            cfg = cfg or self.cfg
            sets = [n for n in ("simple", "full") if cfg["sets"].get(n)]
            home = cfg["home_set"] if cfg.get("home_set") in sets else (sets[0] if sets else None)
            pages = self.layouts[home] if home else None
            allbb = LS.bbox(pages) if pages else None
            if not allbb:
                return None
            first = LS.bbox(pages[:1]) or allbb
            return (first[1], first[3], allbb[1], allbb[3])
        except Exception:                                  # noqa: BLE001
            return None

    def build_windows(self):
        was = self.shown
        for w in self.windows.values():
            w.hide()
            w.deleteLater()
        for h in getattr(self, "hovers", {}).values():
            h.hide()
            h.deleteLater()
        self.views = {k: [] for k in LS.IDS}
        self.geo = compute_geo(self.cfg, self.used_rows())
        self.windows = {n: SetWindow(self, n) for n in self.enabled_sets()}
        self.hovers = {k: HoverPopup(self, k, self.cfg.get("hover", {}).get(k, {})) for k in SPOTS
                       if self.cfg.get("hover", {}).get(k, {}).get("on", True)}
        self._hz = (None, 0.0)
        self.shown = None
        self.sync_bar()
        self.update_weather()
        self.update_all()
        if was in self.windows and (self.keep_open() or self.pinned == was):     # 설정을 바꿔도 열려 있던 위젯은 그대로 보여요
            self.windows[was].appear("first")
            self.shown = was
            self.last_active = time.monotonic() + 1.0

    def opts(self, kind):
        return WS.effective(self.cfg, kind)

    def refresh_opts(self, kind=None):
        for k in ([kind] if kind else LS.IDS):
            o = self.opts(k)
            for v in self.views.get(k, []):
                v.apply_opts(o)

    def place_names(self):
        return [p["name"] for p in self.cfg["places"]]

    def place_subs(self):
        return [((p.get("query") or "").split() or [""])[-1] for p in self.cfg["places"]]

    def music_keywords(self):
        raw = str(self.opts("music").get("app_keywords") or "")
        keys = [k.strip() for k in raw.replace("\n", ",").split(",") if k.strip()]
        return keys or ["chrome"]

    def music_scope(self):
        return self.opts("music").get("volume_scope", "app")

    def make_card(self, wid, parent):
        cfg, s = self.cfg, self.geo.scale
        if wid == "clock":
            v = ClockView(self.holidays, self.store)
        elif wid == "weather":
            v = WeatherView(self.place_names(), self.place_subs())
            v.on_tab = self.set_place
        elif wid == "calendar":
            v = CalendarView(self.holidays, self.store)
        elif wid == "events":
            v = EventsView(self.store, self.holidays)
        elif wid == "music":
            v = MusicView()
            self.hook_music(v)
            if self.minfo:
                v.set_info({**self.minfo, **({"thumb": self.thumb} if self.thumb else {})})
        elif wid == "volume":
            v = VolumeView()
            self.hook_volume(v)
        elif wid == "bt":
            v = BluetoothView(cfg["bluetooth"].get("hide", []))
            v.on_setup = lambda: open_target("ms-settings:bluetooth")
            if self.bt_devices is not None:
                v.set_devices(self.bt_devices, self.bt.logi_status)
        elif wid == "todo":
            v = TodoView(self.todo_items)
            v.on_open = lambda name, vv=v: self.open_todo(vv, name == "add")
            v.on_toggle = self.todo_toggle
        else:
            v = AppsView(cfg["apps"])
            v.on_reorder = self.reorder_apps                # 위젯 안에서 끌어서 순서를 바꾸면 설정에도 저장
        v.k = s
        v.apply_opts(self.opts(wid))
        self.views[wid].append(v)
        card = Card(wid, v, cfg["background_opacity"], s)
        card.setParent(parent)
        return card

    def todo_tidy(self, now, force=False):
        """날짜 정리 (분마다·시작할 때): 지난 날짜의 할 일은 완료로, 보관 일수(설정 todo.keep_days, 기본 3일)를 넘기면 삭제해요.
        입력 중에는 목록 번호가 바뀌지 않게 건너뛰어요."""
        if not force and (self.todo_pop is not None or getattr(getattr(self, "dock", None), "memo_pop", None) is not None):
            return False
        keep = int((self.cfg.get("todo") or {}).get("keep_days", 3))
        today = todo_store.today_str(now)
        ch = todo_store.tidy(self.todo_items, now, keep)
        if force and todo_store.sort_items(self.todo_items, today):
            ch = True
        if ch:
            self.todo_changed()
        return ch

    def todo_changed(self):
        """할 일이 바뀌면 저장하고 떠 있는 모든 카드에 반영해요."""
        todo_store.save(self.todo_items)
        for v in self.views.get("todo", []):
            try:
                v.set_items(self.todo_items)
            except RuntimeError:
                pass

    def todo_toggle(self, i):
        if 0 <= i < len(self.todo_items):
            self.todo_items[i]["done"] = not self.todo_items[i]["done"]
            self.todo_changed()

    def open_todo(self, view, add=False):
        """할 일 카드를 누르면 그 자리에서 커지는 팝업으로 열어요."""
        if self.todo_pop is not None:
            return
        card = view.parent()
        while card is not None and not isinstance(card, Card):
            card = card.parent()
        if card is None:
            return
        rect = QRect(card.mapToGlobal(QPoint(0, 0)), card.size())
        self.open_todo_at(rect, add)

    def open_todo_at(self, rect, add=False, above=False):
        """할 일 팝업을 주어진 화면 자리(rect)에서 커지게 열어요 (above=True 면 그 자리 위쪽에 떠요: 독의 시계 칸용)."""
        if self.todo_pop is not None:
            return
        self.todo_pop = TodoPopup(self, QRect(rect), self.todo_items, self.todo_changed, add, on_closed=self._todo_closed,
                                  place="above" if above else "center")

    def _todo_closed(self):
        self.todo_pop = None

    def hook_volume(self, v):
        v.on_set, v.on_mute = self.vol.set_percent, self.vol.toggle_mute
        v.on_app = lambda n, pct: media.set_app_volume(n, pct)
        v.pct, v.muted = self.vstate
        v.apps = self.apps_vol

    def music_cmd(self, name, arg=None):
        """음악 화면의 이전·다음·셔플·반복 명령. 재생 정보를 읽는 중이면 윈도우 미디어 세션에 직접 보내고, 아니면 미디어 키로 대신해요."""
        if name == "local_repeat":
            self.media.local_repeat = bool(arg)
            self.minfo["local_repeat"] = bool(arg)
            for v in self.views["music"]:
                v.info["local_repeat"] = bool(arg)
                v.update()
        elif self.cfg.get("fetch_media", True):
            self.media.command(name, arg)
        elif name in ("next", "prev"):
            media.send_media_key(media.VK_MEDIA_NEXT if name == "next" else media.VK_MEDIA_PREV)

    def hook_music(self, v):
        v.on_cmd = self.music_cmd
        v.on_launch = self.launch_music
        if self.music_scope() == "system":
            v.on_volume = self.vol.set_percent
            v.set_volume(self.vstate[0], self.vstate[0] >= 0)
        else:
            v.on_volume = lambda pct: self.mvol.set(self.music_keywords(), pct)
            v.set_volume(self.mvol_state[0], self.mvol_state[0] >= 0)

    # ───────────── 데이터 ─────────────
    def refresh_all(self):
        self.store.refresh()
        self.refresh_weather()
        if self.cfg["bluetooth"]["fetch"]:
            self.bt.refresh()

    @staticmethod
    def _pkey(p):
        lat, lon = p.get("lat"), p.get("lon")
        if lat is None or lon is None:
            lat, lon = DEFAULT_PLACE
        return f"{lat},{lon}", lat, lon

    def place_key(self, i):
        return self._pkey(self.cfg["places"][i])

    def refresh_weather(self):
        weather.configure(self.cfg.get("weather_model", ""), self.cfg.get("weather_kma_key", ""))
        for i in range(len(self.cfg["places"])):
            k, lat, lon = self.place_key(i)
            self.wloader.refresh(k, lat, lon)

    def set_place(self, i):
        self.place_idx = i
        self.update_weather()

    def on_weather(self, key, data):
        self.wfail.discard(key)
        self.update_weather()

    def on_weather_fail(self, key):
        self.wfail.add(key)
        self.update_weather()

    def update_weather(self):
        if not self.cfg["places"]:
            return
        i = min(self.place_idx, len(self.cfg["places"]) - 1)
        k = self.place_key(i)[0]
        data = self.wloader.cached(k)
        note = ""
        pl = self.cfg["places"][i]
        if pl.get("lat") is None or pl.get("lon") is None:
            note = "좌표 미설정 · 서울 시청 기준 (설정 > 날씨 장소)"
        if k in self.wfail:
            last = (data or {}).get("fetched", "")[-5:]
            note = "연결 실패" + (f" · 마지막 갱신 {last}" if last else "")
        for v in self.views.get("weather", []):
            v.set_place(i, data, note)

    # --- 장소 좌표 자동 설정 (주소는 있는데 좌표가 없는 장소) ---
    def autogeocode(self):
        todo = []
        for p in self.cfg["places"]:
            q = (p.get("query") or "").strip()
            if q and (p.get("lat") is None or p.get("lon") is None) and q not in self.geo_tried:
                todo.append(q)
                self.geo_tried.add(q)
        if not todo:
            return

        def work():
            for q in todo:
                try:
                    res = GEO.search(q)
                except Exception as exc:                  # noqa: BLE001
                    print("주소로 위치 찾기 실패:", q, exc)
                    continue
                if res:
                    self.geocoded.emit(q, float(res[0]["lat"]), float(res[0]["lon"]))
        threading.Thread(target=work, daemon=True).start()

    def on_geocoded(self, q, lat, lon):
        changed = False
        for p in self.cfg["places"]:
            if (p.get("query") or "").strip() == q and (p.get("lat") is None or p.get("lon") is None):
                p["lat"], p["lon"] = round(lat, 5), round(lon, 5)
                changed = True
        if changed:
            save_config(self.cfg)
            self.refresh_weather()
            self.update_weather()

    def on_bt(self, devices):
        self.bt_devices = devices
        for v in self.views["bt"]:
            v.set_devices(devices, self.bt.logi_status)

    def on_volume(self, pct, muted):
        self.vstate = (pct, muted)
        for v in self.views["volume"]:
            v.set_state(pct, muted)
        if self.music_scope() == "system":
            for v in self.views["music"]:
                v.set_volume(pct, pct >= 0)

    def on_music_volume(self, pct, n):
        self.mvol_state = (pct, n)
        if self.music_scope() == "app":
            for v in self.views["music"]:
                v.set_volume(pct, pct >= 0)

    def on_appvol(self, apps):
        self.apps_vol = apps
        for v in self.views["volume"]:
            v.set_apps(apps)

    def poll_appvol(self):
        if any(v.isVisible() and v.wants_apps() for v in self.views["volume"]):
            self.appvol.refresh()
        if self.music_scope() == "app" and any(v.isVisible() and v.opt("show_volume", True) for v in self.views["music"]):
            self.mvol.read(self.music_keywords())

    def launch_music(self):
        """음악 위젯에서 재생을 눌렀는데 재생 정보가 없을 때: 유튜브 뮤직을 열고, 재생 정보가 잡히면(최대 25초) 재생 키를 한 번 보내요."""
        self.music_autoplay = time.monotonic() + 25.0
        open_app(self.cfg["app_paths"]["music"], ["youtube music", "유튜브 뮤직", "youtube"], "https://music.youtube.com")

    def on_media(self, info):
        if getattr(self, "music_autoplay", 0.0):
            if time.monotonic() > self.music_autoplay:
                self.music_autoplay = 0.0
            elif info.get("title"):
                self.music_autoplay = 0.0
                if not info.get("playing"):
                    media.send_media_key(media.VK_MEDIA_PLAY_PAUSE)
                    info = {**info, "playing": True}
        self.minfo.update({k: x for k, x in info.items() if k != "thumb"})
        if "thumb" in info:
            self.thumb = info["thumb"]
        for v in self.views["music"]:
            v.set_info(info)

    def update_all(self):
        for w in list(self.windows.values()) + list(getattr(self, "hovers", {}).values()):
            for c in w.findChildren(QWidget):
                c.update()

    def tick(self):
        now = datetime.now()
        for v in self.views["clock"]:
            v.set_now(now)
        if self.dock is not None:
            self.dock.tick(now)
        key = (now.day, now.hour, now.minute)
        if key != self._chime_key:                                              # 분이 바뀔 때마다 한 번: 정각이거나 정해 둔 시간이면 알림
            self._chime_key = key
            ch = self.cfg.get("chime", {})
            hhmm = f"{now.hour:02d}:{now.minute:02d}"
            if now.minute == 0 and ch.get("on", True):
                self.show_chime(now, title="정시 알림")
            elif ch.get("times_on", True) and hhmm in (ch.get("times") or []):
                self.show_chime(now, title="시간 알림")
        if key != getattr(self, "_todo_key", None):                              # 분이 바뀔 때마다 한 번: 시간이 된 할 일 알림
            self._todo_key = key
            self.todo_tidy(now)
            due = todo_store.due(self.todo_items, now)
            if due:
                todo_store.save(self.todo_items)                                  # '알림 보냄' 표시를 저장 (다시 켜도 또 울리지 않게)
                self.show_todo_alert(due, now)
        if errlog.PENDING and time.monotonic() - self.last_err_note > 60:      # 실행 중 생긴 오류는 트레이 알림으로 알려요
            last = errlog.PENDING[-1]
            errlog.PENDING.clear()
            self.last_err_note = time.monotonic()
            self.notify("오류가 생겼어요", f"{last}\n자세한 내용은 widget.log 에 있어요 (설정 > 상태 점검).")

    def sync_airpods(self):
        """설정에 맞게 에어팟 신호 듣기를 켜거나 꺼요."""
        ap = self.cfg.get("airpods", {})
        if ap.get("on", True):
            airpods.WATCHER.start(int(ap.get("min_rssi", -70)), float(ap.get("cooldown_sec", 60)))
            airpods.WATCHER.min_rssi, airpods.WATCHER.cooldown = int(ap.get("min_rssi", -70)), float(ap.get("cooldown_sec", 60))
        else:
            airpods.WATCHER.stop()

    def airpods_name(self):
        """윈도우에 등록된 에어팟 이름 (예: '종화의 AirPods Pro'). 못 찾으면 'AirPods'."""
        names = [d["name"] for d in (self.bt_devices or []) if "airpods" in d["name"].lower()]
        return min(names, key=len) if names else "AirPods"

    def notice_anchor(self):
        """알림이 자리 잡을 기준: 독의 상태 막대 자리 (화면 좌표 사각형). 독을 안 쓰거나 상태 막대를 끄면 None (그러면 화면 오른쪽 아래에 떠요)."""
        try:
            d = self.dock
            return d.status_rest_rect() if d is not None else None
        except Exception as exc:                              # noqa: BLE001
            print("알림 기준 자리 읽기 실패:", exc)
            return None

    def show_airpods(self, reading, conf=None):
        """에어팟 팝업을 띄워요. conf(설정 묶음)를 주면 저장된 설정 대신 그 값을 써요 (설정창 '미리 보기')."""
        ap = {**self.cfg.get("airpods", {}), **(conf or {})}
        ch = self.cfg.get("chime", {})                                   # 색·투명도·사라지는 시간은 시간 알림과 같게 써요
        try:
            self.ap_popup.show_reading(reading, self.airpods_name(), self.geo.screen, self.geo.scale, float(ap.get("hold_sec", 6.0)),
                                       int(ch.get("anim_ms", 350)), int(ch.get("size_pct", 100)),
                                       ch.get("bg_color", ""), ch.get("text_color", ""), int(ch.get("bg_opacity", 94)),
                                       int(ch.get("fade_ms", 600)), bool(ap.get("anim", True)), ap.get("spin", "once"),
                                       anchor=self.notice_anchor(), shake=bool(ch.get("shake", True)))
        except Exception as exc:                              # noqa: BLE001
            print("에어팟 팝업 표시 실패:", exc)

    def show_todo_alert(self, items, now=None):
        """시간이 된 할 일을 알림 자리(상태 막대 위)에 띄워요 (여러 개면 첫 번째 + '외 n건')."""
        ch = self.cfg.get("chime", {})
        try:
            self.todo_alert.show_todo(now or datetime.now(), items[0]["text"].split("\n")[0], len(items), self.geo.screen, self.geo.scale,
                                      float(ch.get("hold_sec", 5.0)), int(ch.get("anim_ms", 350)), self.chime_h24(ch),
                                      int(ch.get("size_pct", 100)),
                                      bg=ch.get("bg_color", ""), fg=ch.get("text_color", ""), opacity=int(ch.get("bg_opacity", 94)),
                                      fade_ms=int(ch.get("fade_ms", 600)), anchor=self.notice_anchor(), shake=bool(ch.get("shake", True)))
        except Exception as exc:                              # noqa: BLE001
            print("할 일 알림 표시 실패:", exc)

    def chime_h24(self, ch=None):
        """알림 시간을 24시간으로 보일까: 설정 time_fmt (ampm 기본 / h24 / follow=위젯 시계 설정)."""
        f = (ch if ch is not None else self.cfg.get("chime", {})).get("time_fmt", "ampm")
        return bool(self.cfg.get("clock_24h", False)) if f == "follow" else f == "h24"

    def show_chime(self, now=None, hold=None, anim=None, size=None, conf=None, title="정시 알림"):
        """알림을 띄워요. hold·anim·size 나 conf(설정 묶음)를 주면 저장된 설정 대신 그 값을 써요 (설정창 '미리 보기')."""
        ch = {**self.cfg.get("chime", {}), **(conf or {})}
        try:
            hold = float(ch.get("hold_sec", 5.0)) if hold is None else float(hold)
            anim = int(ch.get("anim_ms", 350)) if anim is None else int(anim)
            size = int(ch.get("size_pct", 100)) if size is None else int(size)
            self.chime.show_at(now or datetime.now(), self.geo.screen, self.geo.scale, hold, anim, self.chime_h24(ch), size,
                               title, ch.get("bg_color", ""), ch.get("text_color", ""), int(ch.get("bg_opacity", 94)),
                               int(ch.get("fade_ms", 600)), anchor=self.notice_anchor(), shake=bool(ch.get("shake", True)))
        except Exception as exc:                              # noqa: BLE001
            print("정시 알림 표시 실패:", exc)

    def notify(self, title, text):
        try:
            self.tray.showMessage(title, text, QSystemTrayIcon.Warning, 8000)
        except Exception:                                     # noqa: BLE001
            print("알림 표시 실패:", title, text)

    def backup_now(self):
        self.bk_timer.stop()
        try:
            backup.make_backup(int(self.cfg.get("backup_keep", 10)))
        except Exception as exc:                              # noqa: BLE001
            print("백업 실패:", exc)

    def backup_soon(self):
        """설정을 바꿀 때마다 백업하면 한 번 만지는 동안 백업이 여러 개 생겨 옛 백업이 밀려나요. 마지막 변경 20초 뒤에 한 번만 만들어요."""
        self.bk_timer.start()

    def flush_backup(self):
        """기다리던 백업이 있으면 지금 만들어요 (설정창을 닫거나 프로그램을 끌 때)."""
        if self.bk_timer.isActive():
            self.backup_now()

    # ───────────── 클릭 ─────────────
    def card_clicked(self, kind):
        if kind == "weather" and self.cfg["places"]:
            p = self.cfg["places"][min(self.place_idx, len(self.cfg["places"]) - 1)]
            url = str(p.get("url") or "").strip() or str(self.cfg["weather_url"])         # 장소마다 따로 정한 주소가 먼저예요
            open_target(url.replace("{query}", quote(p.get("query") or p["name"])))
        elif kind == "music":
            open_app(self.cfg["app_paths"]["music"], ["youtube music", "유튜브 뮤직", "youtube"], "https://music.youtube.com")
        elif kind in ("clock", "calendar", "events"):
            open_app(self.cfg["app_paths"]["calendar"], ["카카오", "kakao", "톡캘린더", "캘린더"], "https://calendar.kakao.com")

    # ───────────── 마우스 인식 띠 ─────────────
    def bar_gap(self):
        """화면 가장자리에서 흰색 막대까지 띄운 거리(px). 설정 > 위치·크기에서 바꿔요 (기본 10)."""
        try:
            return max(0, min(200, int(self.cfg.get("bar_gap", 10))))
        except (TypeError, ValueError):
            return 10

    def bar_shift(self):
        try:
            return max(-2000, min(2000, int(self.cfg.get("bar_shift", 0))))
        except (TypeError, ValueError):
            return 0

    def bar_height(self):
        """막대 두께(px)."""
        return max(3, round(4 * self.geo.scale))

    def card_span(self, win):
        """박스 묶음의 세로 범위 (화면 좌표): (위, 높이)."""
        top = win.win_rect.y() + win.oy
        return top, max(1, win.win_rect.height() - win.oy - win.pad - win.foot - win.mb)

    def sync_bar(self):
        """화면 가장자리(위젯을 붙인 쪽, 오른쪽/왼쪽)에 세로 흰색 안내 막대를 둬요. 위젯 세로 중심에 맞추고 길이는 위젯 높이의 2/3예요 (설정에서 끌 수 있어요)."""
        from topbar import TopBar
        home = self.home()
        if not self.cfg.get("show_bar", True) or not self.widget_on() or home not in self.windows:
            if getattr(self, "bar", None):
                self.bar.anim.stop()
                self.bar.want, self.bar._a = False, 0.0
                self.bar.hide()
            return
        if getattr(self, "bar", None) is None:
            self.bar = TopBar()
        win = self.windows[home]
        sg = self.geo.screen.geometry()
        top, h = self.card_span(win)
        rows = self.used_rows()                                   # 첫 페이지가 쓰는 줄 기준으로 막대를 맞춰요 (다른 페이지가 더 길어도 막대가 첫 페이지 가운데에 와요)
        if rows:
            pitch = self.geo.rh + self.geo.g
            top, h = sg.top() + self.geo.y0 + rows[0] * pitch, (rows[1] - rows[0]) * pitch - self.geo.g
        bl = round(h * 2 / 3)
        th = self.bar_height()
        x = sg.left() + self.bar_gap() if self.geo.side == "left" else sg.right() + 1 - self.bar_gap() - th
        self.bar.place(x, round(top + h / 2 - bl / 2 + self.bar_shift()), th, bl)
        self.bar_follow()

    def bar_follow(self):
        """위젯이 나타나 있으면 흰색 막대는 페이드 아웃, 위젯이 없으면 페이드 인."""
        bar = getattr(self, "bar", None)
        if bar is None or not self.cfg.get("show_bar", True) or not self.widget_on():
            return
        bar.fade(self.shown is None and not self.editor)

    def trigger_rect(self, name):
        """화면 옆 가장자리 세로 띠 (위젯 붙인 쪽). 위젯 묶음의 세로 범위만큼만 반응해요."""
        w = self.windows[name]
        g = max(int(self.cfg["trigger_height"]), (self.bar_gap() + self.bar_height()) if self.cfg.get("show_bar", True) else 0)
        sg = self.geo.screen.geometry()
        top, h = self.card_span(w)
        x = sg.left() if self.geo.side == "left" else sg.right() + 1 - g
        return QRect(x, top, g, h)

    def hot_regions(self, name):
        """마우스 인식 범위: 지금 페이지의 그룹들(+ 방금 넘긴 페이지의 그룹) + 띠와 가장 가까운 그룹을 잇는 통로."""
        w = self.windows[name]
        rs = w.hot_rects(w.page)
        for pg in w.trail:
            rs = rs + w.hot_rects(pg)
        rs = [r.adjusted(-4, -4, 4, 4) for r in rs]
        tr = self.trigger_rect(name)
        left = self.geo.side == "left"
        best = None
        for r in rs:
            gap = (r.left() - tr.right()) if left else (tr.left() - r.right())
            if best is None or gap < best[0]:
                best = (gap, r)
        out = list(rs)
        if best and best[0] > 0:
            r = best[1]
            if left:
                out.append(QRect(tr.right(), r.y(), r.left() - tr.right(), r.height()))
            else:
                out.append(QRect(r.right(), r.y(), tr.left() - r.right(), r.height()))
        return out, rs

    def keep_open(self):
        """설정창·위젯 설정창·메뉴가 열려 있는 동안에는 위젯이 내려가지 않아요."""
        pop = QApplication.activePopupWidget()
        if pop is not None and pop is getattr(self, "_tray_menu", None):
            pop = None                                    # 트레이 메뉴가 떠 있다고 위젯까지 띄우지 않아요
        return bool(self.settings or self.wdialogs or self.menu_open or pop is not None or self.todo_pop is not None)   # 프로그램 '+n' 메뉴 같은 팝업도 포함

    def suppressed(self, now):
        """작업 중 오작동 방지: 위젯을 띄우면 안 되는 상황인가 (0.25초 동안은 이전 판정을 써요)."""
        if now - self.sup[0] < 0.25:
            return self.sup[1]
        try:
            why = guard.blocked(self.cfg.get("suppress"))
        except Exception as exc:                              # noqa: BLE001
            print("오작동 방지 확인 실패:", exc)
            why = ""
        self.sup = (now, bool(why))
        return self.sup[1]

    def widget_on(self):
        """오른쪽 위젯이 켜져 있는가 (설정 '위젯 켜기', 독 우클릭 메뉴). 꺼져 있으면 위젯·흰 막대·모서리 팝업이 나타나지 않아요."""
        return bool(self.cfg.get("widget_on", True))

    def toggle_widget(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["widget_on"] = not self.widget_on()
        QTimer.singleShot(0, lambda: self.apply_config(cfg))

    def _widget_off_tick(self):
        """위젯이 꺼져 있는 동안: 떠 있는 것을 모두 내려요."""
        if self.shown in self.windows:
            self.windows[self.shown].disappear()
        self.shown = None
        self.pinned = None
        for h in getattr(self, "hovers", {}).values():
            h.disappear()
        bar = getattr(self, "bar", None)
        if bar is not None and bar.isVisible():
            bar.anim.stop()
            bar.want, bar._a = False, 0.0
            bar.hide()

    def poll(self):
        if not self.widget_on() and not self.editor:
            self._widget_off_tick()
            return
        self.bar_follow()
        if self.editor:
            return
        pos = QCursor.pos()
        now = time.monotonic()
        self.poll_hover(pos, now)
        cur, home = self.shown, self.home()
        want = None
        if cur in self.windows and self.trigger_rect(cur).contains(pos):
            want = cur                                         # 보이는 위젯의 옆 띠에 있으면 그대로
        elif home and self.trigger_rect(home).contains(pos) and not self.in_hover_zone(pos) and not self.suppressed(now):
            want = home
        if want is None and self.pinned in self.windows:
            want = self.pinned
        if want is None and self.keep_open():
            want = cur if cur in self.windows else home
        if want is None and cur in self.windows:
            allr, _cur = self.hot_regions(cur)
            w = self.windows[cur]
            if any(r.contains(pos) for r in allr):
                want = cur
                if w.trail and any(r.contains(pos) for r in w.hot_rects(w.page)):
                    w.trail = set()           # 지금 페이지의 그룹에 들어왔으면 거쳐 온 페이지 범위는 버려요
                    w.layout_cards()
        if want:
            self.last_active = now
        elif cur and now - self.last_active < self.cfg["hide_delay_sec"]:
            want = cur                         # 그룹 사이 빈틈을 지나는 동안 잠깐 기다려요
        if want != cur:
            if cur in self.windows:
                self.windows[cur].disappear()
            if want:
                T.refresh(self.cfg["theme"], self.cfg["accent"])
                self.windows[want].appear(self.cfg["page_on_show"])
            self.shown = want

    def in_hover_zone(self, pos):
        """마우스가 팝업을 띄우는 자리(위 가운데·오른쪽 아래 모서리)에 있나. 그 자리에서는 본 위젯이 따로 나타나지 않아요."""
        return any(h.zone().contains(pos) for h in getattr(self, "hovers", {}).values())

    def poll_hover(self, pos, now):
        """화면 위쪽 가운데에 마우스를 올리면 시계, 오른쪽 아래 모서리에 올리면 배터리 팝업을 띄워요."""
        hv = getattr(self, "hovers", None)
        if not hv:
            return
        dwell = max(0, int(self.cfg.get("hover", {}).get("dwell_ms", 120))) / 1000.0
        delay = float(self.cfg.get("hide_delay_sec", 0.6))
        main_open = self.shown is not None or self.editor is not None
        in_zone = next((k for k, h in hv.items() if h.zone().contains(pos)), None)
        if in_zone != self._hz[0]:
            self._hz = (in_zone, now)                                            # 올린 곳이 바뀐 시각부터 기다려요
        for k, h in hv.items():
            if main_open:
                h.disappear()
                continue
            inside = h.zone().contains(pos) or h.box_rect().adjusted(-8, -8, 8, 8).contains(pos)
            if h.on:
                if inside or self.menu_open:
                    h._last = now
                elif now - getattr(h, "_last", now) > delay:
                    h.disappear()
            elif in_zone == k and now - self._hz[1] >= dwell and not self.suppressed(now):
                h._last = now
                T.refresh(self.cfg["theme"], self.cfg["accent"])
                h.appear()

    def switch_to(self, name):
        """설정 창에서: 보여 줄 세트를 바꿔요 (숨겨져 있으면 바로 나타나요)."""
        if name not in self.windows:
            return
        if self.shown == name:
            return
        self.switch_set(name)
        self.pinned = name if self.pinned else None

    def switch_set(self, name):
        """간편 ↔ 전체 바꾸기 (창 아래 알약 버튼, 오른쪽 클릭 메뉴, 트레이)."""
        if name not in self.windows or name == self.shown:
            return
        old = self.shown
        if old in self.windows:
            self.windows[old].disappear()
        T.refresh(self.cfg["theme"], self.cfg["accent"])
        self.windows[name].appear(self.cfg["page_on_show"])
        if self.pinned == old:
            self.pinned = name
        self.shown = name
        self.last_active = time.monotonic() + 1.2              # 새 창으로 마우스를 옮길 시간을 줘요

    # ───────────── 배치 편집 / 저장 ─────────────
    def start_edit(self, name):
        if self.editor:
            return
        for w in list(self.windows.values()) + list(self.hovers.values()):
            w.hide()
            if hasattr(w, "on"):
                w.on = False
        self.shown = None
        T.refresh(self.cfg["theme"], self.cfg["accent"])
        self.editor = EditOverlay(self, name)
        self.editor.show()
        self.editor.activateWindow()

    def edit_closed(self):
        self.editor = None

    def save_layouts(self, sets):
        self.layouts = {n: sets[n] for n in ("simple", "full")}
        LS.save_layouts(self.layouts)
        self.backup_now()
        QTimer.singleShot(0, self.build_windows)

    # ───────────── 메뉴 / 트레이 ─────────────
    def window_menu(self, win, gpos, kind=None):
        m = QMenu()
        UI.style_menu(m)
        acts = {}
        if kind == "apps":                                           # 프로그램 목록 위젯: 맨 위에서 바로 파일 추가
            acts[m.addAction("프로그램 추가…")] = ("add_app",)
            names_on = bool(self.opts("apps").get("names", True))
            acts[m.addAction("이름 숨기기" if names_on else "이름 보이기")] = ("names", not names_on)
            m.addSeparator()
        if kind in WS.SCHEMA:
            acts[m.addAction(f"{LS.NAMES[kind]} 설정")] = ("widget", kind)
            if kind == "weather" and len(self.cfg["places"]) > 1:
                sub = m.addMenu("장소 바꾸기")
                UI.style_menu(sub)
                for i, p in enumerate(self.cfg["places"]):
                    a = sub.addAction(p["name"])
                    a.setCheckable(True)
                    a.setChecked(i == self.place_idx)
                    acts[a] = ("place", i)
            m.addSeparator()
        acts[m.addAction("자동으로 숨기기" if self.pinned else "항상 보이기")] = ("pin", win.name)
        acts[m.addAction("위젯 끄기")] = ("widget_off",)
        m.addSeparator()
        acts[m.addAction("전체 설정")] = ("settings",)
        acts[m.addAction("위치 설정")] = ("edit", "full")
        acts[m.addAction("종료")] = ("quit",)
        m.addSeparator()
        up = m.addAction("업데이트 받기 (새 버전 있음)" if self.updater.available else "업데이트 받기")
        acts[up] = ("update",)                                         # 항상 눌러 볼 수 있어요 (누르면 바로 받아서 다시 시작)
        self.updater.refresh_available()                              # 다음에 열 때를 위해 조용히 다시 확인
        self.menu_open = True
        try:
            a = m.exec(gpos)
        finally:
            self.menu_open = False
        self.last_active = time.monotonic()
        k = acts.get(a)
        if not k:
            return
        if k[0] == "widget":
            self.open_widget_settings(k[1])
        elif k[0] == "place":
            self.set_place(k[1])
        elif k[0] == "add_app":
            self.add_app_files()
        elif k[0] == "names":
            self.set_widget_opt("apps", "names", k[1])
        elif k[0] == "switch":
            self.switch_set(k[1])
        elif k[0] == "edit":
            self.start_edit(k[1])
        elif k[0] == "pin":
            self.pinned = None if self.pinned else k[1]
        elif k[0] == "settings":
            self.open_settings()
        elif k[0] == "widget_off":
            self.toggle_widget()
        elif k[0] == "refresh":
            self.refresh_all()
        elif k[0] == "quit":
            QApplication.quit()
        elif k[0] == "update":
            self.check_update_now()

    def set_widget_opt(self, kind, key, value):
        """위젯별 설정 값 하나를 바로 바꿔요 (우클릭 메뉴의 '이름 숨기기' 같은 빠른 설정)."""
        self.cfg.setdefault("widgets", {}).setdefault(kind, {})[key] = value
        self.apply_widget_settings()

    def reorder_apps(self, src, dst, origin=None):
        """프로그램 위젯에서 끌어서 순서를 바꾸면 설정에 저장하고, 다른 프로그램 위젯에도 같은 순서를 반영해요."""
        apps = list(self.cfg["apps"])
        if not (0 <= src < len(apps) and 0 <= dst < len(apps)) or src == dst:
            return
        apps.insert(dst, apps.pop(src))
        self.cfg["apps"] = apps
        self._applied["apps"] = copy.deepcopy(apps)               # 창을 다시 만들 변경이 아니라서 '반영된 설정'도 같이 고쳐 둬요
        save_config(self.cfg)
        self.backup_soon()
        for v in self.views["apps"]:
            if v is not origin:
                v.reorder(src, dst, notify=False)

    def add_app_files(self):
        """프로그램 목록 위젯에서 우클릭 > 프로그램 추가: 설정의 '시작 메뉴에서 추가'와 같은 창을 맨 앞에 띄워요 (이미 있는 것은 나오지 않음)."""
        import copy
        from settings_apps import ShortcutPicker
        self.menu_open = True                                  # 창이 떠 있는 동안 위젯이 내려가지 않게
        try:
            dlg = ShortcutPicker(None, [a.get("path", "") for a in self.cfg["apps"]])
            dlg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
            ok = dlg.exec()
            picked = list(dlg.picked) if ok else []
        finally:
            self.menu_open = False
            self.last_active = time.monotonic()
        if not picked:
            return 0
        cfg = copy.deepcopy(self.cfg)
        for name, path in picked:
            cfg["apps"].append({"name": name, "path": path})
        self.apply_config(cfg)
        return len(picked)

    def make_tray(self):
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(T.accent))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(6, 6, 52, 52, 14, 14)
        p.setPen(QColor("white"))
        p.setFont(make_font(30, True))
        p.drawText(pm.rect(), Qt.AlignCenter, "W")
        p.end()
        tray = QSystemTrayIcon(QIcon(pm))
        tray.setToolTip("오른쪽 위젯")
        m = LeftOnlyMenu()
        UI.style_menu(m)
        m.addAction("항상 보이기 / 해제", lambda: self.toggle_pin("full"))
        m.addAction("전체 설정", self.open_settings)
        m.addAction("위치 설정", lambda: self.start_edit("full"))
        m.addAction("지금 새로고침", self.refresh_all)
        m.addAction("업데이트 확인", self.check_update_now)
        self._dock_action = m.addAction("독 끄기", self.toggle_dock)
        m.addSeparator()
        m.addAction("종료", QApplication.quit)
        def _on_tray(r):
            if r == QSystemTrayIcon.DoubleClick:
                self.open_settings()
            elif r == QSystemTrayIcon.Context:
                # 우클릭 뗄 때 메뉴 항목이 눌리지 않도록 커서에서 조금 떨어뜨려 연다
                pos = QCursor.pos()
                h = m.sizeHint().height()
                m.popup(QPoint(pos.x() + 6, pos.y() - h - 6))
                m.activateWindow()
                self._tray_t0 = time.monotonic()
                self._tray_watch.start()
        def _watch():
            """메뉴 바깥(다른 창·바탕화면 포함)을 누르면 메뉴를 닫아요."""
            if not m.isVisible():
                self._tray_watch.stop()
            elif time.monotonic() - self._tray_t0 > 0.4 and QGuiApplication.mouseButtons() != Qt.NoButton \
                    and not m.frameGeometry().contains(QCursor.pos()):
                m.hide()
                self._tray_watch.stop()
        self._tray_watch = QTimer(self)
        self._tray_watch.setInterval(60)
        self._tray_watch.timeout.connect(_watch)
        tray.activated.connect(_on_tray)
        self._tray_menu = m
        tray.show()
        return tray

    def sync_dock(self):
        """설정의 '독 켜기'에 맞춰 독을 만들거나 없애고, 켜져 있으면 크기·모니터 변경을 반영해요. 독이 문제를 일으켜도 위젯은 계속 돌아가요."""
        on = bool((self.cfg.get("dock") or {}).get("on", True))
        try:
            if on and self.dock is None:
                from dock_ctl import DockController
                self.dock = DockController(self)
            elif not on and self.dock is not None:
                self.stop_dock()
            elif self.dock is not None:
                self.dock.apply_config()
        except Exception:                                  # noqa: BLE001
            print("독을 시작하지 못했어요 (독 없이 위젯만 계속 돌아가요):")
            traceback.print_exc()
            self.dock = None
        act = getattr(self, "_dock_action", None)
        if act is not None:
            act.setText("독 끄기" if self.dock is not None else "독 켜기")

    def stop_dock(self):
        dock, self.dock = self.dock, None
        if dock is not None:
            try:
                dock.shutdown()
            except Exception:                              # noqa: BLE001
                traceback.print_exc()

    def toggle_dock(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["dock"] = dict(cfg.get("dock") or {}, on=self.dock is None)
        self.apply_config(cfg)

    def check_update_now(self):
        c = self.cfg
        if not str(c.get("update_repo") or "").strip():
            self.notify("업데이트", "설정 > 일반 > 자동 업데이트에서 저장소 주소를 먼저 적어 주세요.")
            return
        if not self.updater.run(True):
            self.notify("업데이트", "이미 확인하는 중이에요.")
            return
        self.updater.finished.connect(self._update_msg, Qt.SingleShotConnection)      # 확인을 시작했을 때만 연결해요 (연달아 눌러도 안 쌓여요)

    def _update_msg(self, res):
        if res.get("status") != "updated":
            self.notify("업데이트", res.get("msg", ""))

    def toggle_by_key(self):
        """` 키: 위젯(오른쪽 위젯 판)이 떠 있으면 닫고, 없으면 기본 세트를 고정해서 열어요."""
        if self.editor:
            return
        home = self.home()
        if home is None:
            return
        if self.shown is not None or self.pinned:
            self.pinned = None
            self.last_active = 0.0                  # 마우스가 위젯 밖이면 바로 닫혀요
        else:
            self.pinned = home

    def toggle_pin(self, name):
        if not self.widget_on():
            self.notify("위젯", "위젯이 꺼져 있어요 (독 우클릭 > 위젯 켜기, 또는 설정 > 나타남·숨김).")
            return
        if name not in self.windows:
            self.notify("위젯", f"{SET_LABEL[name]} 위젯이 꺼져 있어요 (설정 > 일반).")
            return
        self.pinned = None if self.pinned == name else name

    # ───────────── 설정창 ─────────────
    def open_settings(self, page=None):
        """전체 설정창. page 를 주면(예: "독 기본", "상태 막대") 그 쪽 화면으로 열어요."""
        from settings_dialog import SettingsDialog
        if self.settings:
            if page:
                self.settings.select_page(page)
            self.settings.raise_()
            self.settings.activateWindow()
            return
        dlg = self.settings = SettingsDialog(self)
        dlg.finished.connect(lambda *_: self._settings_closed(dlg))
        if page:
            dlg.select_page(page)
        dlg.show()

    def _settings_closed(self, dlg=None):
        self.settings = None
        self.last_active = time.monotonic()
        self.flush_backup()
        if dlg is not None:
            dlg.deleteLater()           # 설정창의 버튼들이 창을 붙잡고 있어서(서로 물려 있어서) 닫아도 메모리에 남아요. 직접 지워요

    def open_widget_settings(self, kind):
        if kind not in WS.SCHEMA:
            return
        d = self.wdialogs.get(kind)
        if d:
            d.raise_()
            d.activateWindow()
            return
        d = WS.WidgetSettingsDialog(self, kind)
        self.wdialogs[kind] = d
        d.finished.connect(lambda *_, k=kind: self._wdialog_closed(k))
        d.show()

    def _wdialog_closed(self, kind):
        d = self.wdialogs.pop(kind, None)
        self.last_active = time.monotonic()
        if d is not None:
            d.deleteLater()             # 닫은 설정창은 메모리에서 지워요 (설정창과 같은 이유)

    def apply_widget_settings(self):
        """위젯별 설정을 저장하고 바로 반영해요."""
        save_config(self.cfg)
        self.backup_soon()
        self.b_timer.setInterval(int(self.cfg["bluetooth"]["refresh_min"]) * 60000)
        self.bt.use_logi = self.cfg["bluetooth"].get("logi", True)
        self.sync_airpods()
        self.refresh_opts()
        for v in self.views["music"]:
            self.hook_music(v)
        if self.cfg["bluetooth"] != self._applied.get("bluetooth") and self.cfg["bluetooth"].get("fetch"):
            self.bt.refresh()                                     # 블루투스 설정을 바꿨을 때만 다시 읽어요 (다른 위젯 설정을 저장할 때는 읽지 않아요)
        self._applied = copy.deepcopy(self.cfg)
        self.update_all()

    def apply_config(self, cfg, force=False):
        """전체 설정을 저장하고 반영해요. 지금 반영된 것과 같으면 아무것도 하지 않고 False 를 돌려줘요.
        바뀐 항목만 골라 반영해서, 창을 다시 만들거나 날씨·블루투스를 다시 읽는 일은 꼭 필요할 때만 해요."""
        new = migrate(cfg)
        old = self._applied
        if new == old and not force:
            return False
        self.cfg = new
        save_config(self.cfg)
        self._applied = copy.deepcopy(self.cfg)
        self.after_config(None if force else old)               # force: 불러오기처럼 배치까지 바뀌었을 수 있을 때 전부 새로 반영해요
        return True

    def reload_settings(self):
        """디스크의 설정·배치·캘린더를 다시 읽어 반영해요 (백업 되돌리기·가져오기 뒤). 전부 새로 읽어요."""
        self.cfg = load_config()
        self._applied = copy.deepcopy(self.cfg)
        LS.set_grid(self.cfg.get("grid_cols", 4), self.cfg.get("grid_rows", 11))
        self.layouts = LS.load_layouts()
        self.store.reload_colors()
        self.after_config(None)

    def calendars_changed(self):
        """캘린더 목록·주소·색이 바뀌었을 때: 색을 다시 읽고 화면을 고친 뒤 일정을 새로 받아요."""
        self.store.reload_colors()
        self.update_all()
        self.store.refresh(queue=True)
        self.backup_soon()

    def after_config(self, old=None):
        """바뀐 설정을 반영해요. old(지난번 반영한 설정)가 있으면 바뀐 항목만, 없으면(불러오기·되돌리기) 전부 새로 해요."""
        cfg = self.cfg
        diff = None if old is None else {k for k in set(cfg) | set(old) if cfg.get(k) != old.get(k)}
        self.backup_soon()
        T.refresh(cfg["theme"], cfg["accent"])
        self.store.reload_colors()
        for t, key in ((self.cal_timer, "calendar_refresh_min"), (self.w_timer, "weather_refresh_min")):
            t.setInterval(int(cfg[key]) * 60000)
        self.b_timer.setInterval(int(cfg["bluetooth"]["refresh_min"]) * 60000)
        self.bt.use_logi = cfg["bluetooth"].get("logi", True)
        self.sync_airpods()
        import anim
        anim.setup(cfg.get("anim_fps", 120))
        if getattr(self, "updater", None):
            self.updater.reschedule()
        old_grid = (LS.COLS, LS.ROWS)
        LS.set_grid(cfg.get("grid_cols", 4), cfg.get("grid_rows", 11))
        if (LS.COLS, LS.ROWS) != old_grid:                 # 격자 칸 수가 바뀌면 박스를 새 격자에 맞춰 저장해요
            self.layouts = {k: LS.normalize(LS.fit_pages(v)) for k, v in self.layouts.items()}
            LS.save_layouts(self.layouts)
        self.geo = compute_geo(cfg, self.used_rows(cfg))
        self.place_idx = min(self.place_idx, max(0, len(cfg["places"]) - 1))
        if self.pinned not in self.enabled_sets():
            self.pinned = None
        if diff is None or diff - self.LIVE_KEYS:
            self.build_windows()                           # 모양·배치·장소·프로그램 목록 등이 바뀌었으면 창을 새로 만들어요
        else:
            self.sync_bar()                                # 안내 막대의 위치·표시만 바뀐 경우
        self.sync_dock()
        self.refresh_changed(old, diff)

    def refresh_changed(self, old, diff):
        """설정을 바꾼 뒤 필요한 자료만 다시 받아요. (설정창에서 값을 하나 바꿀 때마다 날씨·블루투스를 다시 읽지 않게)
        old 가 없으면(불러오기·되돌리기) 전부 새로 받아요."""
        cfg = self.cfg
        if old is None:
            self.refresh_all()
            self.autogeocode()
            return
        if "weather_model" in diff or "weather_kma_key" in diff:                       # 날씨 기준이 바뀌면 다시 받아요
            self.refresh_weather()
        if "places" in diff:
            before = {self._pkey(p)[0] for p in old.get("places", [])}
            for i in range(len(cfg["places"])):
                k, lat, lon = self.place_key(i)
                if k not in before:                                        # 새로 생겼거나 좌표가 바뀐 장소만 (같은 좌표는 한 번만)
                    before.add(k)
                    self.wloader.refresh(k, lat, lon)
            self.update_weather()
            self.autogeocode()
        if "bluetooth" in diff and cfg["bluetooth"].get("fetch"):
            self.bt.refresh()
