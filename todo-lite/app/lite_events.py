"""일정 저장소 (경량판): calendars.json 의 iCal 주소에서 일정을 받아 와서(백그라운드) 날짜별로 알려 줘요.
받은 일정은 events_cache.json 에 두어서, 인터넷이 안 될 때나 다시 켠 직후에도 바로 보여요. 주소는 calendars.json 에만 있어요."""
import threading
from datetime import date, datetime, timedelta

from PySide6.QtCore import QObject, Signal

import calendar_sync


class LiteEvents(QObject):
    fetched = Signal(object)              # 받기 성공 (일정 목록)
    failed = Signal(str)                  # 받기 실패 (이유, 주소는 가려져 있어요)
    changed = Signal()                    # 일정이 바뀌었으니 다시 그리세요

    def __init__(self):
        super().__init__()
        self.events = []
        self._memo = {}
        self._cmap = {}
        self._busy = False
        self._lock = threading.Lock()
        self.last_ok = None
        self.error = ""
        self.fetched.connect(self._on_fetched)
        self.failed.connect(self._on_failed)
        self.reload()
        self.set_events(calendar_sync.load_cache())

    @staticmethod
    def decode(raw):
        out = []
        for e in raw or []:
            try:
                if e["all_day"]:
                    s, en = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
                else:
                    s, en = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
                out.append(dict(e, s=s, e=en))
            except Exception:                                   # noqa: BLE001
                continue
        return out

    def reload(self):
        """calendars.json 을 다시 읽어요 (켜진 캘린더가 있는지, 색)."""
        cals = calendar_sync.load_calendars()
        self.has = bool(cals)
        self._cmap = {c.get("name", ""): (c.get("color") or calendar_sync.PALETTE[i % len(calendar_sync.PALETTE)]) for i, c in enumerate(cals)}
        self._memo = {}

    def set_events(self, raw):
        self.events = self.decode(raw)
        self._memo = {}
        self.changed.emit()

    def color_of(self, ev):
        return self._cmap.get(ev.get("calendar", "")) or ev.get("color") or "#60a5fa"

    def refresh(self):
        """일정을 백그라운드로 새로 받아요 (이미 받는 중이면 건너뛰어요)."""
        self.reload()
        if not self.has:
            self.set_events([])
            return False
        with self._lock:
            if self._busy:
                return False
            self._busy = True
        threading.Thread(target=self._work, daemon=True).start()
        return True

    def _work(self):
        try:
            events = calendar_sync.fetch_all()
            self.fetched.emit(events)
        except Exception as exc:                                # noqa: BLE001
            self.failed.emit(calendar_sync._scrub(exc))
        finally:
            with self._lock:
                self._busy = False

    def _on_fetched(self, raw):
        self.error, self.last_ok = "", datetime.now()
        self.set_events(raw)

    def _on_failed(self, msg):
        self.error = msg or "불러오지 못했어요"
        print("일정 불러오기 실패:", self.error)
        self.changed.emit()

    def events_on(self, d):
        """그 날짜의 일정: [{title, time("HH:MM" 또는 ""), color, all_day}] (종일 일정이 먼저, 그다음 시간순)."""
        if d in self._memo:
            return self._memo[d]
        out = []
        for ev in self.events:
            s, e = ev["s"], ev["e"]
            sd = s.date() if isinstance(s, datetime) else s
            ed = e.date() if isinstance(e, datetime) else e
            if not (sd <= d <= ed):
                continue
            tm = ""
            if not ev["all_day"] and isinstance(s, datetime) and s.date() == d:
                tm = f"{s.hour:02d}:{s.minute:02d}"
            out.append({"title": ev["title"], "time": tm, "color": self.color_of(ev), "all_day": bool(ev["all_day"])})
        out.sort(key=lambda x: (not x["all_day"], x["time"]))
        if len(self._memo) > 120:
            self._memo.clear()
        self._memo[d] = out
        return out

    def between(self, a, b):
        """a~b 날짜 사이에 일정이 있는 날짜들 {date: [색, ...]} (달력 점용)."""
        out = {}
        d = a
        while d <= b:
            evs = self.events_on(d)
            if evs:
                out[d] = [x["color"] for x in evs]
            d += timedelta(days=1)
        return out
