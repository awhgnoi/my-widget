"""독 목록(dock.json)과 메모(memo.json) 저장·불러오기. 개인 자료라 GitHub·zip에는 넣지 않아요.
dock.json 이 없거나 깨졌으면 설정의 프로그램 목록(+ 시작 메뉴에서 찾은 유튜브 뮤직·캘린더 바로가기)으로 처음 목록을 만들어요."""
import json
import os

import dock_model as M
from paths import ROOT

DOCK_FILE = ROOT / "dock.json"
MEMO_FILE = ROOT / "memo.json"

MUSIC_KEYS = ["youtube music", "유튜브 뮤직"]
CAL_KEYS = ["카카오 캘린더", "톡캘린더", "kakao calendar", "kakaotalk calendar", "talk calendar"]
CAL_MATCH = ["캘린더", "calendar"]


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def load(path=None):
    """저장된 목록 → DockData. 파일이 없거나 읽을 수 없으면 None (처음 목록을 만들어야 한다는 뜻)."""
    data = _read(path or DOCK_FILE)
    if data is None:
        return None
    return M.DockData.from_json(data)


def save(data, path=None):
    path = str(path or DOCK_FILE)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data.to_json(), f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def seed(cfg, find_shortcut):
    """처음 목록: 설정의 프로그램 목록 → 유튜브 뮤직 → 캘린더 바로가기 (찾은 것만). 크롬 앱 창을 이름으로 구분하도록 match 도 같이 넣어요."""
    apps = []
    for a in cfg.get("apps") or []:
        if isinstance(a, dict) and a.get("path"):
            apps.append({"name": a.get("name") or "", "path": a["path"]})
    ap = cfg.get("app_paths") or {}
    for key, kws, match in (("music", MUSIC_KEYS, MUSIC_KEYS), ("calendar", CAL_KEYS, CAL_MATCH)):
        try:
            p = (ap.get(key) or "").strip() or find_shortcut(kws)
        except Exception:                                   # noqa: BLE001
            p = ""
        if p and os.path.exists(p):
            apps.append({"name": os.path.splitext(os.path.basename(p))[0], "path": p, "match": list(match)})
    return M.DockData(apps)
