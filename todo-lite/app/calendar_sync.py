"""톡캘린더(iCal 주소)에서 일정을 가져와요. Qt 없이 단독으로 동작."""
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

import icalendar
import recurring_ical_events

from paths import ROOT as BASE
CALENDARS_FILE = BASE / "calendars.json"     # iCal 주소가 들어 있어서 GitHub에 올리지 않아요
CACHE_FILE = BASE / "events_cache.json"
PALETTE = ["#60a5fa", "#34d399", "#fbbf24", "#f472b6", "#a78bfa"]
PAST_DAYS, FUTURE_DAYS = 7, 200
MAX_BYTES = 20 * 1024 * 1024      # 캘린더 파일 하나의 최대 크기 (이보다 크면 잘못된 주소로 보고 받지 않아요)


def load_calendars(include_disabled=False):
    """calendars.json 의 캘린더 목록. 'enabled': false 로 꺼 둔 것은 기본적으로 빼요."""
    try:
        with open(CALENDARS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return [c for c in data if c.get("url") and (include_disabled or c.get("enabled", True))]
    except Exception:
        return []


def _write_json(path, data, **kw):
    """임시 파일에 먼저 쓰고 바꿔치기해요 (쓰는 도중 꺼져도 파일이 반쯤 잘리지 않게)."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, **kw)
        os.replace(tmp, path)
    except OSError:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, **kw)
    finally:
        try:
            os.remove(tmp)                       # 실패했을 때 남은 임시 파일 정리 (성공하면 이미 없음)
        except OSError:
            pass


def save_calendars(cals):
    """calendars.json 을 저장해요. 내용이 그대로면 다시 쓰지 않고 False, 바뀌어서 썼으면 True 를 돌려줘요."""
    text = json.dumps(cals, ensure_ascii=False, indent=2)
    try:
        if CALENDARS_FILE.read_text(encoding="utf-8") == text:
            return False
    except (OSError, ValueError):
        pass
    _write_json(CALENDARS_FILE, cals, indent=2)
    return True


def _to_local_naive(dt):
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def parse_ics(text, name="", color=None, today=None):
    """iCal 글을 읽어서 일정 목록(딕셔너리)으로 바꿔요. 반복 일정도 풀어 줘요."""
    today = today or date.today()
    start, end = today - timedelta(days=PAST_DAYS), today + timedelta(days=FUTURE_DAYS)
    cal = icalendar.Calendar.from_ical(text)
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        try:
            s = ev.get("DTSTART").dt
            e = ev.get("DTEND").dt if ev.get("DTEND") else None
            title = str(ev.get("SUMMARY", "")).strip() or "(제목 없음)"
            if isinstance(s, datetime):
                s = _to_local_naive(s)
                e = _to_local_naive(e) if isinstance(e, datetime) else s
                out.append({"title": title, "calendar": name, "color": color, "all_day": False,
                            "start": s.isoformat(), "end": e.isoformat()})
            else:
                last = (e - timedelta(days=1)) if isinstance(e, date) and e > s else s   # 종일 일정은 끝 날짜가 미포함
                out.append({"title": title, "calendar": name, "color": color, "all_day": True,
                            "start": s.isoformat(), "end": last.isoformat()})
        except Exception as exc:                 # 이상한 일정 하나 때문에 캘린더 전체가 빠지지 않게 그 일정만 건너뛰어요
            print("일정 하나를 읽지 못해 건너뛰었어요:", name, exc)
    return out


_URL_RE = re.compile(r"(?:https?|webcal)://[^\s'\"<>]+", re.I)


def _scrub(msg, url=""):
    """오류 글에 섞인 캘린더 주소를 가려요 (비밀이 들어 있는 주소가 로그에 남지 않게)."""
    msg = _URL_RE.sub("(주소)", str(msg))
    url = str(url or "")
    parts = [url]
    try:
        sp = urllib.parse.urlsplit(url)
        parts += [sp.path + ("?" + sp.query if sp.query else ""), sp.path, sp.query]
    except ValueError:
        pass
    for part in sorted({p for p in parts if len(p) >= 8}, key=len, reverse=True):   # 너무 짧은 조각은 건드리지 않아요
        msg = msg.replace(part, "(주소)")
    return msg


def _download(url, timeout=15):
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("캘린더 파일이 너무 커요 (20MB 초과)")
    return data


def fetch_all(cals=None):
    cals = cals if cals is not None else load_calendars()
    events, ok, fresh, failed = [], 0, set(), []
    for i, c in enumerate(cals):
        name = c.get("name", "")
        try:
            text = _download(c["url"])
            events += parse_ics(text, name, c.get("color") or PALETTE[i % len(PALETTE)])
            ok += 1
            fresh.add(name)
        except Exception as exc:
            print("캘린더 불러오기 실패:", name, _scrub(exc, c.get("url")))     # 오류 글에 주소가 섞여도 로그에는 남기지 않아요
            failed.append(name)
    if cals and ok == 0:
        raise RuntimeError("모든 캘린더를 불러오지 못했어요")
    if failed:                                  # 일부만 실패했으면 그 캘린더는 지난번에 받은 일정을 그대로 둬요 (잠깐 안 된다고 일정이 사라져 보이지 않게)
        stale = {n for n in failed if n not in fresh}
        events += [e for e in load_cache() if e.get("calendar") in stale]
    _write_json(CACHE_FILE, events)
    return events


def load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []
