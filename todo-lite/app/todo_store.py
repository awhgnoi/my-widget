"""할 일 목록 저장. todo.json 한 파일에 [{"text": 글, "done": 완료, "time": "HH:MM"(선택), "date": "YYYY-MM-DD"}] 로 보관해요 (개인 자료라 GitHub·zip에는 넣지 않아요).
날짜별 규칙: 오늘부터 미래의 일은 그대로 두고, 지난 일은 '완료(취소선)'로 바뀌어 며칠(기본 3일) 남아 있다가 저절로 지워져요."""
import json
import os
from datetime import date as _date, datetime, timedelta

from paths import ROOT

TODO_FILE = ROOT / "todo.json"
KEEP_DAYS = 3                                 # 지난 일을 남겨 두는 날 수 (설정 todo.keep_days)


def today_str(now=None):
    n = now or datetime.now()
    return f"{n.year:04d}-{n.month:02d}-{n.day:02d}"


def valid_date(d):
    try:
        y, m, dd = str(d).split("-")
        _date(int(y), int(m), int(dd))
        return len(str(d)) == 10
    except (ValueError, TypeError):
        return False


def parse_date(d):
    y, m, dd = str(d).split("-")
    return _date(int(y), int(m), int(dd))


def shift_date(d, days):
    """"YYYY-MM-DD" 에 days 일을 더한 날짜 글자."""
    nd = parse_date(d) + timedelta(days=int(days))
    return f"{nd.year:04d}-{nd.month:02d}-{nd.day:02d}"


def valid_time(t):
    try:
        h, m = str(t).split(":")
        return len(str(t)) == 5 and 0 <= int(h) <= 23 and 0 <= int(m) <= 59
    except (ValueError, TypeError):
        return False


def sort_key(it, today):
    return (it.get("date") or today, it.get("time") or "")


def sort_items(items, today):
    """날짜 → 시간 순으로 (제자리에서, 같은 날·시간은 넣은 순서 그대로). 순서가 바뀌었으면 True."""
    before = [id(x) for x in items]
    items.sort(key=lambda it: sort_key(it, today))
    return before != [id(x) for x in items]


def tidy(items, now=None, keep_days=None):
    """날이 지난 정리 (제자리에서): 날짜가 없는 옛 항목은 오늘로, 지난 항목은 완료로, keep_days 일을 넘긴 항목은 삭제. 바뀐 것이 있으면 True.
    정렬은 하지 않아요 (입력 중에 번호가 바뀌지 않게). 정렬은 sort_items 로 따로 해요."""
    today = today_str(now)
    keep = KEEP_DAYS if keep_days is None else max(0, int(keep_days))
    t0 = parse_date(today)
    changed = False
    for it in list(items):
        d = it.get("date")
        if not valid_date(d):
            it["date"] = today
            changed = True
            continue
        age = (t0 - parse_date(d)).days
        if age > keep:
            items.remove(it)
            changed = True
        elif age >= 1 and not it.get("done"):
            it["done"] = True
            changed = True
    return changed


def due(items, now, grace=0):
    """지금 알려야 할 항목들: 오늘 날짜이고, 시간이 지금(시:분)이거나 grace 분 안쪽으로 지났고, 완료하지 않았고, 아직 안 알린 것. 알린 것으로 표시도 해요.
    grace > 0 이면 절전·잠금 등으로 그 분을 놓쳤어도 늦게나마 알려요."""
    nowm, today = now.hour * 60 + now.minute, today_str(now)
    out = []
    for it in items:
        t = it.get("time")
        if not t or it.get("done") or it.get("date", today) != today or it.get("alerted") == today:
            continue
        late = nowm - (int(t[:2]) * 60 + int(t[3:5]))
        if 0 <= late <= max(0, int(grace)):
            it["alerted"] = today
            out.append(it)
    return out


def load(path=None):
    try:
        with open(path or TODO_FILE, encoding="utf-8") as f:
            data = json.load(f)
        items = data.get("items", []) if isinstance(data, dict) else []
        out = []
        for it in items:
            if not (isinstance(it, dict) and str(it.get("text", "")).strip()):
                continue
            d = {"text": str(it.get("text", "")), "done": bool(it.get("done"))}
            if valid_date(it.get("date")):
                d["date"] = it["date"]                       # 날짜 "YYYY-MM-DD" (없으면 tidy 가 오늘로 채워요)
            if valid_time(it.get("time")):
                d["time"] = it["time"]                       # 알림 시간 "HH:MM"
                if isinstance(it.get("alerted"), str):
                    d["alerted"] = it["alerted"]            # 마지막으로 알린 날짜 "YYYY-MM-DD"
            out.append(d)
        return out
    except (OSError, ValueError):
        return []


def save(items, path=None):
    path = path or TODO_FILE
    tmp = str(path) + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return True
    except OSError:
        return False
