"""할 일 목록 저장. todo.json 한 파일에 [{"text": 글, "done": 완료}] 로 보관해요 (개인 자료라 GitHub·zip에는 넣지 않아요)."""
import json
import os

from paths import ROOT

TODO_FILE = ROOT / "todo.json"


def valid_time(t):
    try:
        h, m = str(t).split(":")
        return len(str(t)) == 5 and 0 <= int(h) <= 23 and 0 <= int(m) <= 59
    except (ValueError, TypeError):
        return False


def due(items, now):
    """지금 알려야 할 항목들: 시간이 지금(시:분)과 같고, 완료하지 않았고, 오늘 아직 안 알린 것. 알린 것으로 표시도 해요."""
    hhmm, today = f"{now.hour:02d}:{now.minute:02d}", f"{now.year:04d}-{now.month:02d}-{now.day:02d}"
    out = []
    for it in items:
        if it.get("time") == hhmm and not it.get("done") and it.get("alerted") != today:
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
