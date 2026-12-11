"""박스 배치(격자·페이지) 저장과 계산. 화면(Qt) 없이 단독으로 동작해서 따로 시험할 수 있어요.

격자: 가로 COLS(4)칸 x 세로 ROWS(11)칸 (칸 130x80px = 황금비율 약 1.6:1, 칸 사이 10px 기준).
배치: 세트(간편/전체)마다 페이지 목록, 페이지마다 {박스이름: {c, r, w, h}} (c,r는 0부터).
한 페이지에는 같은 박스를 한 번만 넣을 수 있고, 다른 페이지에는 또 넣을 수 있어요.
"""
import copy
import json
import os
from pathlib import Path

from paths import ROOT as BASE
LAYOUT_FILE = BASE / "layout.json"
COLS, ROWS, MAXP = 4, 11, 5
CELL_W, CELL_H, GAP = 130, 80, 10          # FHD 기준 (화면 배율을 곱해서 써요)
IDS = ["clock", "weather", "calendar", "events", "music", "volume", "bt", "todo", "apps"]
NAMES = {"clock": "시계", "weather": "날씨", "calendar": "달력", "events": "이달 일정",
         "music": "유튜브 뮤직", "volume": "볼륨", "bt": "배터리", "todo": "할 일", "apps": "프로그램 버튼"}
FIXED = set()                                # 크기가 고정인 박스 (없음: 시계도 크기를 바꿀 수 있어요)
MIN_W, MIN_H = 2, 2                         # 가장 작은 크기 (2*2부터)
MIN_SIZE = {"bt": (2, 1)}                   # 배터리만 한 줄(원형 게이지)까지 줄일 수 있어요


def set_grid(cols, rows):
    """격자 칸 수를 바꿔요 (가로 3~6, 세로 6~16). 설정에서 정한 값을 시작할 때와 설정을 적용할 때 불러요."""
    global COLS, ROWS
    try:
        COLS = max(3, min(6, int(cols)))
        ROWS = max(6, min(16, int(rows)))
    except (TypeError, ValueError):
        COLS, ROWS = 4, 11


def preset_sizes(wid):
    """지금 격자에 들어가는 기본 크기들."""
    return [(w, h) for (w, h) in PRESETS[wid] if w <= COLS and h <= ROWS] or [min_size(wid)]


def fit_pages(pages):
    """격자 칸 수가 바뀌었을 때 박스를 격자 안으로 줄이고 옮겨요. 숫자가 아닌 배치는 그대로 돌려줘요."""
    if not isinstance(pages, list):
        return pages
    out = []
    for pg in pages:
        if not isinstance(pg, dict):
            return pages
        new = {}
        for k, b in pg.items():
            if not (isinstance(b, dict) and all(_is_int(b.get(x)) for x in "crwh")):
                return pages
            w, h = max(1, min(b["w"], COLS)), max(1, min(b["h"], ROWS))
            new[k] = {"c": max(0, min(b["c"], COLS - w)), "r": max(0, min(b["r"], ROWS - h)), "w": w, "h": h}
        out.append(new)
    return out


def min_size(wid):
    return MIN_SIZE.get(wid, (MIN_W, MIN_H))

PRESETS = {"clock": [(2, 2), (4, 2)],
           "weather": [(2, 2), (2, 3), (4, 2), (4, 3), (4, 4)],
           "calendar": [(2, 2), (2, 3), (4, 3)],
           "events": [(2, 2), (2, 3), (4, 3)],
           "music": [(2, 4), (4, 3)],
           "volume": [(2, 2), (2, 3)],
           "bt": [(2, 1), (3, 1), (2, 2), (2, 3)],
           "todo": [(2, 2), (2, 3), (4, 3)],
           "apps": [(2, 2), (4, 2)]}
DEFAULT_SIZE = {"clock": (2, 2), "weather": (2, 3), "calendar": (2, 3), "events": (2, 2),
                "music": (4, 3), "volume": (2, 2), "bt": (2, 2), "todo": (2, 3), "apps": (4, 2)}


def _r(c, r, w, h):
    return {"c": c, "r": r, "w": w, "h": h}


def default_layouts():
    return {
        "full": [
            {"calendar": _r(0, 0, 2, 3), "events": _r(0, 3, 2, 2), "clock": _r(2, 0, 2, 2), "weather": _r(2, 2, 2, 3),
             "apps": _r(0, 5, 4, 2), "bt": _r(0, 7, 2, 2), "volume": _r(2, 7, 2, 2)},
            {"music": _r(0, 0, 4, 3), "bt": _r(0, 3, 2, 2), "volume": _r(2, 3, 2, 2), "todo": _r(0, 5, 2, 3)},
        ],
        "simple": [
            {"calendar": _r(0, 0, 2, 3), "events": _r(0, 3, 2, 2), "clock": _r(2, 0, 2, 2), "weather": _r(2, 2, 2, 3)},
            {"music": _r(0, 0, 4, 3), "bt": _r(0, 3, 2, 2), "volume": _r(2, 3, 2, 2)},
        ],
    }


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def valid_pages(pages):
    if not isinstance(pages, list) or not 1 <= len(pages) <= MAXP:
        return False
    for page in pages:
        if not isinstance(page, dict):
            return False
        for k, b in page.items():
            if k not in IDS or not isinstance(b, dict):
                return False
            if not all(_is_int(b.get(x)) for x in "crwh"):          # 숫자가 아니거나 소수·글자면 못 쓰는 배치로 봐요
                return False
            c, r, w, h = (b[x] for x in "crwh")
            if not (w >= 1 and h >= 1 and c >= 0 and r >= 0 and c + w <= COLS and r + h <= ROWS):
                return False
    return True


def fix_overlaps(page, low=()):
    """겹친 박스를 정리해요. 위쪽(왼쪽)부터 자리를 지키고(low 에 든 박스는 맨 나중), 겹친 박스는 같은 크기의 빈자리로 옮겨요.
    빈자리가 없으면 줄일 수 있는 만큼 줄여서 넣고, 그래도 없으면 뺍니다."""
    low = set(low)
    order = sorted((k for k in page if k not in low), key=lambda k: (page[k]["r"], page[k]["c"])) + \
        sorted((k for k in page if k in low), key=lambda k: (page[k]["r"], page[k]["c"]))
    solid = {}
    for wid in order:
        b = page[wid]
        if not any(hit(b, o) for o in solid.values()):
            solid[wid] = dict(b)
            continue
        mw, mh = min_size(wid)
        spot = None
        for w in range(b["w"], min(mw, b["w"]) - 1, -1):
            for h in range(b["h"], min(mh, b["h"]) - 1, -1):
                spot = find_free(solid, set(), wid, w, h, 0)
                if spot:
                    break
            if spot:
                break
        if spot is not None:
            solid[wid] = spot
    return {k: solid[k] for k in page if k in solid}


def normalize(pages):
    """2*2보다 작은 예전 박스는 2*2 이상으로 키워요 (겹치면 아래로 밀어요). 겹쳐 있는 배치는 정리해요."""
    out = []
    pages = fit_pages(pages)                          # 격자 칸 수가 기본(4x11)과 다르면 먼저 격자 안으로 맞춰요
    for page in pages:
        cur = copy.deepcopy(page)
        for wid in sorted(page, key=lambda k: (page[k]["r"], page[k]["c"])):
            b = cur[wid]
            mw, mh = min_size(wid)
            w, h = max(mw, b["w"]), max(mh, b["h"])
            if (w, h) == (b["w"], b["h"]):
                continue
            c = min(b["c"], COLS - w)
            res = resolve(cur, set(), wid, {"c": c, "r": b["r"], "w": w, "h": h})
            if res is not None:
                cur = res
        out.append(fix_overlaps(cur))
    _spill(pages, out)
    return out if valid_pages(out) else pages


def _spill(pages, out):
    """자리가 없어 빠진 박스(격자를 줄였을 때 등)는 다른 페이지의 빈자리나 새 페이지로 옮겨서 없어지지 않게 해요."""
    for pi, page in enumerate(pages):
        for wid, b in page.items():
            if wid in out[pi]:
                continue
            mw, mh = min_size(wid)
            w0, h0 = min(b["w"], COLS), min(b["h"], ROWS)
            placed = False
            for pj in range(len(out)):
                if wid in out[pj]:
                    continue
                for w in range(w0, min(mw, w0) - 1, -1):
                    for h in range(h0, min(mh, h0) - 1, -1):
                        spot = find_free(out[pj], set(), wid, w, h, 0)
                        if spot is not None:
                            out[pj][wid] = spot
                            placed = True
                            break
                    if placed:
                        break
                if placed:
                    break
            if not placed and len(out) < MAXP:
                out.append({wid: _r(0, 0, w0, h0)})


def load_layouts(path=None):
    path = path or LAYOUT_FILE
    out = default_layouts()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for name in ("simple", "full"):
            pages = data.get(name)
            if valid_pages(pages):
                out[name] = pages
            elif isinstance(pages, list):                 # 예전 6열 배치(왼쪽 2열 비어 있음)는 2칸 당겨서 가져와요
                try:
                    moved = [{k: dict(b, c=b["c"] - 2) for k, b in pg.items()} for pg in pages]
                    if COLS == 4 and valid_pages(moved):
                        out[name] = moved
                    else:                                  # 격자 칸 수를 바꾼 경우: 격자 안으로 맞춰서 가져와요
                        fitted = fit_pages(pages)
                        if valid_pages(fitted):
                            out[name] = fitted
                except Exception:
                    pass
    except Exception:
        pass
    try:
        return {k: normalize(v) for k, v in out.items()}
    except Exception as exc:                          # 배치 파일이 이상해도 위젯은 켜져야 해요
        print("배치 정리 실패, 기본 배치를 써요:", exc)
        return default_layouts()


def save_layouts(layouts, path=None):
    path = Path(path or LAYOUT_FILE)
    tmp = path.with_name(path.name + ".tmp")           # 임시 파일에 먼저 쓰고 바꿔치기 (쓰는 도중 꺼져도 안 잘리게)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(layouts, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except OSError:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(layouts, f, ensure_ascii=False, indent=1)
    finally:
        try:
            os.remove(tmp)                       # 실패했을 때 남은 임시 파일 정리 (성공하면 이미 없음)
        except OSError:
            pass


def hit(a, b):
    return a["c"] < b["c"] + b["w"] and a["c"] + a["w"] > b["c"] and a["r"] < b["r"] + b["h"] and a["r"] + a["h"] > b["r"]


def resolve(page, temp, wid, rect):
    """wid 를 rect 에 놓고, 겹치는 박스를 아래로 밀어요. 칸이 모자라면 None."""
    if rect["c"] < 0 or rect["r"] < 0 or rect["c"] + rect["w"] > COLS or rect["r"] + rect["h"] > ROWS:
        return None
    n = copy.deepcopy(page)
    n[wid] = dict(rect)
    settled = [wid]
    others = sorted((k for k in n if k != wid and k not in temp), key=lambda k: (n[k]["r"], n[k]["c"]))
    for k in others:
        for _ in range(80):
            moved = False
            for s in settled:
                if hit(n[k], n[s]):
                    n[k]["r"] = n[s]["r"] + n[s]["h"]
                    moved = True
            if not moved:
                break
        if n[k]["r"] + n[k]["h"] > ROWS:
            return None
        settled.append(k)
    return n


def find_free(page, temp, wid, w, h, prefer_cmin=None):
    """w*h 가 들어갈 첫 빈자리 {c,r,w,h}. 기존 박스들이 있는 가로 범위 안(오른쪽 우선)부터 찾아요. 없으면 None."""
    if prefer_cmin is None:
        bb = bbox([page])
        prefer_cmin = bb[0] if bb else COLS - w
    cols = list(range(COLS - w, -1, -1))
    for group in ([c for c in cols if c >= prefer_cmin], [c for c in cols if c < prefer_cmin]):
        for r in range(ROWS - h + 1):
            for c in group:
                t = _r(c, r, w, h)
                if not any(k != wid and k not in temp and hit(page[k], t) for k in page):
                    return t
    return None


def groups(page):
    """서로 붙어 있는(칸 기준 이웃한) 박스끼리 한 묶음. [(박스 이름 목록, (c0, r0, c1, r1))]"""
    ids = list(page)
    parent = {k: k for k in ids}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    for i, a in enumerate(ids):
        ea = {"c": page[a]["c"] - 1, "r": page[a]["r"] - 1, "w": page[a]["w"] + 2, "h": page[a]["h"] + 2}
        for b in ids[i + 1:]:
            if hit(ea, page[b]):
                parent[find(a)] = find(b)
    out = {}
    for k in ids:
        out.setdefault(find(k), []).append(k)
    res = []
    for members in out.values():
        bb = bbox([{k: page[k] for k in members}])
        res.append((members, bb))
    return res


def bbox(pages):
    """모든 페이지의 박스를 감싸는 칸 범위 (c0, r0, c1, r1) — c1, r1 은 끝 다음 칸. 박스가 없으면 None."""
    c0 = r0 = 10 ** 6
    c1 = r1 = -1
    for page in pages:
        for b in page.values():
            c0, r0 = min(c0, b["c"]), min(r0, b["r"])
            c1, r1 = max(c1, b["c"] + b["w"]), max(r1, b["r"] + b["h"])
    return None if c1 < 0 else (c0, r0, c1, r1)
