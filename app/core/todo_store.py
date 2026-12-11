"""할 일 목록 저장. todo.json 한 파일에 [{"text": 글, "done": 완료}] 로 보관해요 (개인 자료라 GitHub·zip에는 넣지 않아요)."""
import json
import os

from paths import ROOT

TODO_FILE = ROOT / "todo.json"


def load(path=None):
    try:
        with open(path or TODO_FILE, encoding="utf-8") as f:
            data = json.load(f)
        items = data.get("items", []) if isinstance(data, dict) else []
        return [{"text": str(it.get("text", "")), "done": bool(it.get("done"))}
                for it in items if isinstance(it, dict) and str(it.get("text", "")).strip()]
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
