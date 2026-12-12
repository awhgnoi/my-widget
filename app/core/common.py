"""공통 도구: 설정 읽기/쓰기, 글꼴, 일정 저장소, 날씨·블루투스 불러오기."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import date, datetime, timedelta

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QFont

import bluetooth
import calendar_sync
import weather

from paths import ROOT as BASE
WEEKDAY_KO = ["월", "화", "수", "목", "금", "토", "일"]
FONT_FAMILIES = ["Malgun Gothic", "맑은 고딕", "Noto Sans CJK KR", "Noto Sans CJK SC"]
DEFAULT_PLACE = (37.5665, 126.978)     # 좌표를 아직 못 정했을 때 쓰는 서울 시청 (실제 회사·집 좌표 아님)


def load_json(name, default):
    try:
        with open(BASE / name, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(default, dict) and isinstance(data, dict):
            merged = dict(default)
            merged.update(data)
            return merged
        return data
    except Exception:
        return default


def save_json(name, data):
    """임시 파일에 먼저 쓰고 바꿔치기해요 (쓰는 도중 꺼져도 설정 파일이 반쯤 잘리지 않게)."""
    path = BASE / name
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except OSError:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    finally:
        try:
            os.remove(tmp)                       # 실패했을 때 남은 임시 파일 정리 (성공하면 이미 없음)
        except OSError:
            pass


def open_target(target):
    """파일·바로가기·주소를 열어요. '프로그램 경로 --옵션' 처럼 옵션이 붙은 명령도 돼요. 성공하면 True."""
    try:
        t = str(target).strip()
        if t.startswith(("http://", "https://")):
            webbrowser.open(t)
        elif os.path.exists(t) or " " not in t.replace('"', "") and "--" not in t:
            if hasattr(os, "startfile"):
                os.startfile(t)
            else:
                subprocess.Popen([t])
        else:
            import shlex
            subprocess.Popen(shlex.split(t, posix=False))
        return True
    except Exception as exc:
        print("열기 실패:", target, exc)
        return False


_SHORTCUT_CACHE = {}
_LNK = {"t": 0.0, "items": None}
_LNK_TTL = 30.0                     # 시작 메뉴 목록을 다시 훑기 전까지 기억해 두는 시간(초)


def _shortcut_roots():
    roots = []
    for env in ("APPDATA", "PROGRAMDATA"):
        if os.environ.get(env):
            roots.append(os.path.join(os.environ[env], "Microsoft", "Windows", "Start Menu", "Programs"))
    home = os.path.expanduser("~")
    return roots + [os.path.join(home, "Desktop"), os.path.join(home, "OneDrive", "Desktop"),
                    os.path.join(home, "바탕 화면"), os.path.join(home, "OneDrive", "바탕 화면")]


def _lnk_index():
    """시작 메뉴·바탕화면의 바로가기 목록 [(이름, 경로)] (훑은 순서). 30초 동안은 폴더를 다시 훑지 않고 기억해 둔 목록을 써요
    (검색창에 글자를 칠 때마다 폴더 전체를 훑지 않게)."""
    now = time.monotonic()
    if _LNK["items"] is not None and now - _LNK["t"] < _LNK_TTL:
        return _LNK["items"]
    items = []
    for root in _shortcut_roots():
        for dirpath, _dirs, files in os.walk(root):
            for f in files:
                if f.lower().endswith(".lnk"):
                    items.append((f[:-4], os.path.join(dirpath, f)))
    _LNK["items"], _LNK["t"] = items, now
    return items


def find_shortcut(keywords):
    """시작 메뉴·바탕화면에서 이름에 keywords 중 하나가 들어간 바로가기(.lnk)를 찾아요 (크롬 앱은 보통 여기에 생겨요)."""
    key = tuple(keywords)
    hit = _SHORTCUT_CACHE.get(key)
    if hit and os.path.exists(hit):
        return hit
    low = [k.lower() for k in keywords]
    for _name, path in _lnk_index():
        fn = os.path.basename(path).lower()
        if any(k in fn for k in low):
            _SHORTCUT_CACHE[key] = path               # 찾은 것만 기억해요 (못 찾은 것은 나중에 설치할 수도 있어서 다시 찾아봐요)
            return path
    return ""


def search_shortcuts(query, limit=40):
    """시작 메뉴·바탕화면 바로가기 중 이름에 query 가 들어간 것. [(이름, 경로)] 이름순 (프로그램 추가 화면의 검색용)"""
    q = (query or "").strip().lower()
    out, seen = [], set()
    for name, path in _lnk_index():
        low = name.lower()
        if (not q or q in low) and low not in seen:
            seen.add(low)
            out.append((name, path))
    out.sort(key=lambda v: v[0].lower())
    return out[:limit]


IMAGE_EXT = (".ico", ".png", ".jpg", ".jpeg", ".bmp", ".svg")


def read_lnk_fields(path):
    """바로가기(.lnk) 파일 안에 적힌 값을 읽어요 (MS-SHLLINK 형식): {"icon": 아이콘 파일, "index": 아이콘 번호, "args": 실행 인수}.
    크롬 앱(.ico·--app-id=…)도 여기서 찾아요. 읽을 수 없으면 빈 값."""
    out = {"icon": "", "index": 0, "args": ""}
    try:
        with open(path, "rb") as f:
            d = f.read(1 << 16)
        if len(d) < 76 or int.from_bytes(d[0:4], "little") != 0x4C:
            return out
        flags = int.from_bytes(d[0x14:0x18], "little")
        out["index"] = int.from_bytes(d[0x38:0x3C], "little", signed=True)
        pos = 76
        if flags & 1:                                   # 대상 ID 목록
            pos += 2 + int.from_bytes(d[pos:pos + 2], "little")
        if flags & 2:                                   # 링크 정보
            pos += int.from_bytes(d[pos:pos + 4], "little")
        unicode_ = bool(flags & 0x80)
        for bit, key in ((0x04, "name"), (0x08, "rel"), (0x10, "cwd"), (0x20, "args"), (0x40, "icon")):
            if not flags & bit:
                continue
            n = int.from_bytes(d[pos:pos + 2], "little")
            pos += 2
            if unicode_:
                val, pos = d[pos:pos + 2 * n].decode("utf-16-le", "ignore"), pos + 2 * n
            else:
                val, pos = d[pos:pos + n].decode("mbcs" if sys.platform == "win32" else "latin-1", "ignore"), pos + n
            if key == "icon":
                out["icon"] = os.path.expandvars(val)
            elif key == "args":
                out["args"] = val
        return out
    except Exception:
        return {"icon": "", "index": 0, "args": ""}


def read_lnk_icon(path):
    """바로가기(.lnk) 파일 안에 적힌 아이콘 위치를 읽어요. (경로, 번호)"""
    f = read_lnk_fields(path)
    return f["icon"], f["index"]


def _locate(cand):
    p = (cand or "").strip().strip('"')
    if not p:
        return ""
    if os.path.exists(p):
        return p
    return shutil.which(p) or ""


def _icon_of(path):
    from PySide6.QtCore import QFileInfo
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QFileIconProvider
    low = path.lower()
    if low.endswith(IMAGE_EXT):
        ic = QIcon(path)
        return None if ic.isNull() else ic
    prov = QFileIconProvider()
    if low.endswith(".lnk"):
        loc, _idx = read_lnk_icon(path)                 # 바로가기에 지정된 자기 아이콘(크롬 앱 등)을 먼저
        loc = _locate(loc)
        if loc:
            ic = QIcon(loc) if loc.lower().endswith(IMAGE_EXT) else prov.icon(QFileInfo(loc))
            if not ic.isNull():
                return ic
        tgt = QFileInfo(path).symLinkTarget()           # 없으면 대상 프로그램의 아이콘 (화살표 표시 없이)
        if tgt and os.path.exists(tgt):
            ic = prov.icon(QFileInfo(tgt))
            if not ic.isNull():
                return ic
        return None
    ic = prov.icon(QFileInfo(path))
    return None if ic.isNull() else ic


_ICON_CACHE = {}


def resolve_icon(entry):
    """프로그램 항목 {name, path, icon} 의 아이콘(QIcon)을 자동으로 찾아요: 지정 아이콘 → 대상 파일 → 시작 메뉴 바로가기. 못 찾으면 None."""
    key = (entry.get("name"), entry.get("path"), entry.get("icon"))
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    ic = None
    for cand in (entry.get("icon"), entry.get("path")):
        found = _locate(cand)
        if found:
            ic = _icon_of(found)
            if ic is not None:
                break
    if ic is None and entry.get("name"):
        sc = find_shortcut([entry["name"]])
        if sc:
            ic = _icon_of(sc)
    _ICON_CACHE[key] = ic
    return ic


def find_chrome():
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe")):
        if os.path.exists(p):
            return p
    return ""


def open_app(path, keywords, url):
    """1) 설정한 경로 2) 시작 메뉴에서 찾은 크롬 앱 바로가기 3) 크롬 '앱 창' 모드(--app=주소) 4) 일반 브라우저 순서로 열어요."""
    p = (path or "").strip() or find_shortcut(keywords)
    if p and open_target(p):
        return True
    chrome = find_chrome()
    if chrome:
        try:
            subprocess.Popen([chrome, f"--app={url}"])
            return True
        except Exception as exc:
            print("크롬 앱 창 열기 실패:", exc)
    return open_target(url)


def make_font(size, bold=False):
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def fmt_time(dt, hour24):
    if hour24:
        return f"{dt.hour:02d}:{dt.minute:02d}"
    return f"{'오전' if dt.hour < 12 else '오후'} {dt.hour % 12 or 12}:{dt.minute:02d}"




class EventStore(QObject):
    """톡캘린더에서 받아 온 일정을 들고 있어요. 백그라운드로 새로 받아요."""
    fetched = Signal(object)
    changed = Signal()
    failed = Signal()
    again = Signal()                      # 받는 도중에 다시 받아 달라는 요청이 있었을 때 (끝난 뒤 메인 스레드에서 한 번 더 받아요)

    def __init__(self):
        super().__init__()
        self.events = []
        self.loaded = False
        self.error = False
        self.last_ok = None
        self._cmap = {}
        self._has = False                 # 켜져 있는 캘린더가 하나라도 있는지 (그릴 때마다 파일을 읽지 않게 기억해 둬요)
        self._busy = False                # 지금 일정을 받는 중인지 (겹쳐서 또 받지 않게)
        self._queued = False              # 받는 도중에 '다시 받기' 요청이 들어왔는지
        self._flag_lock = threading.Lock()    # 위 두 값은 받는 스레드와 화면 쪽이 같이 만지므로 잠그고 바꿔요
        self._memo = {}                   # 날짜별·구간별 계산 결과 (일정이 바뀌면 비워요)
        self.reload_colors()
        self.fetched.connect(self.set_events)
        self.failed.connect(self._on_failed)
        self.again.connect(self.refresh)
        self.set_events(calendar_sync.load_cache(), cached=True)

    @staticmethod
    def _decode(raw):
        out = []
        for e in raw:
            try:
                if e["all_day"]:
                    s, en = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
                else:
                    s, en = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
                out.append(dict(e, s=s, e=en))
            except Exception:
                continue
        return out

    def set_events(self, raw, cached=False):
        self.events = self._decode(raw)
        self._memo = {}
        if not cached:
            self.error, self.last_ok = False, datetime.now()
        if raw or not cached:
            self.loaded = True
        self.changed.emit()

    def has_calendars(self):
        return self._has

    def reload_colors(self):
        """설정(calendars.json)을 다시 읽어요: 캘린더 색(이미 받은 일정에도 바로 적용)과 '켜진 캘린더가 있는지'를 갱신해요."""
        cals = calendar_sync.load_calendars()
        self._has = bool(cals)
        self._cmap = {}
        for i, c in enumerate(cals):
            self._cmap[c.get("name", "")] = c.get("color") or calendar_sync.PALETTE[i % len(calendar_sync.PALETTE)]
        self._memo = {}

    def _remember(self, key, value):
        if len(self._memo) > 96:                  # 너무 많이 쌓이지 않게 가끔 비워요
            self._memo.clear()
        self._memo[key] = value
        return value

    def color_of(self, ev):
        return self._cmap.get(ev.get("calendar", "")) or ev.get("color") or "#60a5fa"

    def is_holiday_event(self, ev, holidays):
        return ev.get("calendar") == "공휴일" or (ev["all_day"] and holidays.get(ev["s"].isoformat()) == ev["title"])

    def items_from(self, start, holidays, until=None, include_holidays=True):
        """start 날짜부터 일정과 휴일을 날짜순으로. [{date, title, time, color, holiday, all_day, ev}]
        같은 조건으로 다시 부르면 계산해 둔 결과를 써요 (일정이 바뀌기 전까지). 목록은 복사해서 돌려줘요."""
        key = ("items", start, until, include_holidays, id(holidays), len(holidays))
        hit = self._memo.get(key)
        if hit is None:
            hit = self._remember(key, self._items_from(start, holidays, until, include_holidays))
        return list(hit)

    def _items_from(self, start, holidays, until, include_holidays):
        out, seen = [], set()
        for ev in self.events:
            hol = self.is_holiday_event(ev, holidays)
            if hol and not include_holidays:
                continue
            if ev["all_day"]:
                d0, d1, tm = ev["s"], ev["e"], None
            else:
                d0 = ev["s"].date()
                d1 = (ev["e"] - timedelta(seconds=1)).date() if ev["e"] > ev["s"] else d0
                tm = f"{ev['s']:%H:%M}"
            if d1 < start:
                continue
            day = max(d0, start)
            if until and day > until:
                continue
            if hol:
                seen.add((day, ev["title"]))
            out.append({"date": day, "title": ev["title"], "time": tm if day == d0 else None,
                        "color": self.color_of(ev), "holiday": hol, "all_day": ev["all_day"], "ev": ev})
        if include_holidays:
            for key, name in holidays.items():
                try:
                    d = date.fromisoformat(key)
                except ValueError:
                    continue
                if d >= start and (not until or d <= until) and (d, name) not in seen:
                    out.append({"date": d, "title": name, "time": None, "color": None, "holiday": True,
                                "all_day": True, "ev": None})
        out.sort(key=lambda v: (v["date"], not v["all_day"], v["time"] or "", v["title"]))
        return out

    def refresh(self, queue=False):
        """백그라운드로 일정을 새로 받아요. 이미 받는 중이면 겹쳐서 또 받지 않아요 (queue=True 면 끝난 뒤에 한 번 더 받아요).
        받기 시작했으면 True."""
        self.reload_colors()
        with self._flag_lock:
            if self._busy:
                self._queued = self._queued or bool(queue)
                return False
            if not self._has:
                return False
            self._busy = True
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        try:
            self.fetched.emit(calendar_sync.fetch_all())
        except Exception as exc:
            print("일정 새로고침 실패:", exc)
            self.failed.emit()
        finally:
            with self._flag_lock:
                again, self._queued = self._queued, False
                self._busy = False
            if again:
                self.again.emit()

    def _on_failed(self):
        self.error = True
        self.changed.emit()

    def events_on(self, d):
        """그날의 일정들 (종일 먼저, 시간순). 달력이 날짜마다 부르므로 계산 결과를 기억해 두고, 목록은 복사해서 돌려줘요."""
        key = ("on", d)
        hit = self._memo.get(key)
        if hit is None:
            hit = self._remember(key, self._events_on(d))
        return list(hit)

    def _events_on(self, d):
        out = []
        for ev in self.events:
            if ev["all_day"]:
                if ev["s"] <= d <= ev["e"]:
                    out.append(ev)
            else:
                last = (ev["e"] - timedelta(seconds=1)).date() if ev["e"] > ev["s"] else ev["s"].date()
                if ev["s"].date() <= d <= last:
                    out.append(ev)
        out.sort(key=lambda ev: (not ev["all_day"], ev["s"] if not ev["all_day"] else datetime.min))
        return out

    def next_event(self, now):
        """(일정, 상태) 상태: allday | ongoing | upcoming. 없으면 None."""
        best = None
        today = now.date()
        for ev in self.events:
            if ev["all_day"]:
                if ev["e"] < today:
                    continue
                key = datetime.combine(max(ev["s"], today), datetime.min.time())
                state = "allday"
            else:
                if ev["e"] < now and not (ev["s"] >= now):
                    continue
                if ev["s"] <= now <= ev["e"]:
                    key, state = now, "ongoing"
                elif ev["s"] > now:
                    key, state = ev["s"], "upcoming"
                else:
                    continue
            if best is None or key < best[0]:
                best = (key, ev, state)
        return (best[1], best[2]) if best else None




class WeatherLoader(QObject):
    """장소별 날씨를 백그라운드에서 가져와요. 실패하면 마지막 값을 두고 실패를 알려요."""
    done = Signal(str, object)      # (장소 키, 데이터)
    failed = Signal(str)
    CACHE = "weather_cache.json"

    def __init__(self):
        super().__init__()
        self.cache = load_json(self.CACHE, {})
        self.busy = set()
        self._lock = threading.Lock()                # 여러 장소를 동시에 받아도 캐시 파일이 엉키지 않게

    def cached(self, key):
        return self.cache.get(key)

    def refresh(self, key, lat, lon):
        with self._lock:
            if key in self.busy:
                return
            self.busy.add(key)
        threading.Thread(target=self._run, args=(key, lat, lon), daemon=True).start()

    def _run(self, key, lat, lon):
        try:
            data = weather.fetch_open_meteo(lat, lon)
            data["fetched"] = datetime.now().isoformat(timespec="minutes")
            with self._lock:
                self.cache[key] = data
                try:
                    save_json(self.CACHE, self.cache)
                except Exception:
                    pass
            self.done.emit(key, data)
        except Exception as exc:
            print("날씨 불러오기 실패:", exc)
            self.failed.emit(key)
        finally:
            with self._lock:
                self.busy.discard(key)


class BatteryLoader(QObject):
    """블루투스 배터리를 백그라운드로 읽어요 (PowerShell 이라 몇 초 걸릴 수 있어요)."""
    done = Signal(object)

    def __init__(self):
        super().__init__()
        self.busy = False
        self.use_logi = True
        self.logi_status = ""
        self.memo = {}                                     # 기기 이름 -> (마지막으로 읽은 배터리, 시각): 읽기가 가끔 실패해도 목록에서 사라지지 않게

    def refresh(self):
        """블루투스 배터리를 새로 읽어요. 읽는 중이면 겹쳐서 또 읽지 않아요 (PowerShell 이 두 번 동시에 돌지 않게)."""
        if self.busy:
            return False
        self.busy = True                                   # 스레드가 시작되기 전에 먼저 표시해야 연달아 불러도 한 번만 시작돼요
        threading.Thread(target=self._run, daemon=True).start()
        return True

    KEEP_VALUE_SEC = 6 * 3600                              # 값을 못 읽은 기기에 마지막 값을 보여 주는 최대 시간
    KEEP_GONE_SEC = 20 * 60                                # 목록에서 아예 빠진 기기를 잠깐 더 보여 주는 시간

    def with_memory(self, devices, now=None):
        """이번에 못 읽은 값은 마지막으로 읽은 값으로 채우고, 이번 목록에서 빠진 기기도 잠시(20분) 그대로 둬요. 읽기가 들쭉날쭉해도 깜빡이지 않게요."""
        now = time.monotonic() if now is None else now
        out = [dict(d) for d in devices]
        seen = set()
        for d in out:
            key = d["name"].lower()
            seen.add(key)
            if d.get("battery") is not None:
                self.memo[key] = (d["battery"], now, d["name"])
            elif key in self.memo and now - self.memo[key][1] <= self.KEEP_VALUE_SEC:
                d["battery"] = self.memo[key][0]
        for key, (lv, t, name) in list(self.memo.items()):
            if key in seen:
                continue
            if now - t <= self.KEEP_GONE_SEC:
                out.append({"name": name, "battery": lv})
            elif now - t > self.KEEP_VALUE_SEC:
                del self.memo[key]
        return out

    def _run(self):
        self.logi_status = ""
        try:
            devices = [dict(d) for d in bluetooth.fetch_battery(None)]       # 윈도우가 배터리를 알려 주는 기기
            for n in bluetooth.fetch_paired():                                 # 윈도우에 등록된 기기 이름 (배터리 없을 수 있음)
                if not any(n.lower() in d["name"].lower() or d["name"].lower() in n.lower() for d in devices):
                    devices.append({"name": n, "battery": None})
            if self.use_logi:                      # 로지 수신기(Bolt 등)에 연결된 기기는 HID++ 로 직접 읽어요
                import logi_battery
                lines = []
                found = logi_battery.read_all(log=lines.append)
                self.logi_status = logi_battery.summarize(lines, found)
                for d in found:                    # 이름이 비슷한 기존 항목(예: 'MX Keys S')은 값만 채워요
                    hit = next((x for x in devices if x["name"].lower() in d["name"].lower() or d["name"].lower() in x["name"].lower()), None)
                    if hit is not None:
                        hit["battery"], hit["name"] = d["battery"], d["name"]
                    else:
                        devices.append({"name": d["name"], "battery": d["battery"]})
            try:                                   # 에어팟: 윈도우가 배터리를 안 알려 줘도 블루투스 신호에서 읽은 값을 채워요
                import airpods
                r = airpods.WATCHER.latest(600)
                if r:
                    pods = [v for v in (r["left"], r["right"]) if v >= 0]
                    hit = next((x for x in devices if "airpods" in x["name"].lower()), None)
                    if hit is not None and pods:
                        hit["battery"] = min(pods)
                    if r["case"] >= 0 and hit is not None:
                        devices.append({"name": hit["name"] + " 케이스", "battery": r["case"]})
            except Exception as exc:               # noqa: BLE001
                print("에어팟 값 합치기 실패:", exc)
            self.done.emit(self.with_memory(devices))
        except Exception as exc:
            print("블루투스 배터리 읽기 실패:", exc)
        finally:
            self.busy = False
