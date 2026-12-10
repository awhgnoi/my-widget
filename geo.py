"""장소 → 좌표 변환 (Qt 없이 단독으로 동작).

- 네이버 지도 링크/좌표 글/주소 글에서 위도·경도를 뽑아요.
- 네이버 날씨에는 확인된 공식 API가 없어서, 날씨 값은 Open-Meteo 에서 받고 '위치'만 여기서 정해요.
- 네이버 지도 주소의 c=x,y 형식은 문서로 확인하지 못했어요. 그래서 계산한 뒤 한국 범위 안인지 꼭 확인하고,
  범위 밖이면 '확인 불가'로 처리해요.
"""
import json
import math
import re
import time
import urllib.parse
import urllib.request

R = 6378137.0                                   # 웹 메르카토르(EPSG:3857) 지구 반지름(m)
UA = "TopRightWidget/2 (personal desktop widget)"
_last_call = [0.0]


def in_korea(lat, lon):
    return 33.0 <= lat <= 38.9 and 124.0 <= lon <= 132.0


def mercator_to_latlon(x, y):
    lon = math.degrees(x / R)
    lat = math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2)
    return lat, lon


def latlon_to_mercator(lat, lon):
    x = math.radians(lon) * R
    y = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * R
    return x, y


def _pair_ok(a, b):
    """(a, b) 가 (위도, 경도) 또는 (경도, 위도) 중 한국 안에 있으면 (위도, 경도), 아니면 None."""
    if in_korea(a, b):
        return a, b
    if in_korea(b, a):
        return b, a
    return None


NUM = r"-?\d+(?:\.\d+)?"


def parse_map_text(text):
    """글/주소(URL)에서 (위도, 경도) 를 찾아요. 못 찾거나 한국 밖이면 None.
    지원: '37.48, 127.03' / ?lat=&lng= / ?x=&y= / @위도,경도 / ?c=메르카토르x,y,… (네이버 지도, 형식 미확인) / 카카오 link/map/이름,위도,경도"""
    if not text:
        return None
    t = urllib.parse.unquote(text.strip())
    # 1) 이름 있는 좌표 매개변수
    q = urllib.parse.parse_qs(urllib.parse.urlparse(t).query) if "?" in t else {}
    flat = {k.lower(): v[0] for k, v in q.items() if v}
    for ka, kb in (("lat", "lng"), ("lat", "lon"), ("latitude", "longitude"), ("y", "x")):
        if ka in flat and kb in flat:
            try:
                r = _pair_ok(float(flat[ka]), float(flat[kb]))
                if r:
                    return r
            except ValueError:
                pass
    # 2) 네이버 지도 c=x,y,줌,…  (x,y 가 메르카토르 미터이면 변환, 아니면 그대로 위도·경도로 시험)
    c = flat.get("c") or flat.get("center")
    if c:
        nums = re.findall(NUM, c)
        if len(nums) >= 2:
            a, b = float(nums[0]), float(nums[1])
            if abs(a) > 1000 and abs(b) > 1000:
                lat, lon = mercator_to_latlon(a, b)
                if in_korea(lat, lon):
                    return lat, lon
            r = _pair_ok(a, b)
            if r:
                return r
    # 3) @위도,경도
    m = re.search(rf"@({NUM}),({NUM})", t)
    if m:
        r = _pair_ok(float(m.group(1)), float(m.group(2)))
        if r:
            return r
    # 4) 카카오맵 link/map/이름,위도,경도
    m = re.search(rf"link/(?:map|to)/[^/]*?,({NUM}),({NUM})", t)
    if m:
        r = _pair_ok(float(m.group(1)), float(m.group(2)))
        if r:
            return r
    # 5) 글 안의 '숫자, 숫자' 한 쌍 (좌표만 적은 경우)
    m = re.fullmatch(rf"\s*\(?\s*({NUM})\s*[,\s/]\s*({NUM})\s*\)?\s*", t)
    if m:
        return _pair_ok(float(m.group(1)), float(m.group(2)))
    return None


def looks_like_link(text):
    t = (text or "").strip().lower()
    return t.startswith(("http://", "https://")) or "naver.me" in t or "map.naver.com" in t


def resolve_link(url, timeout=8):
    """짧은 링크(naver.me 등)를 따라가서 최종 주소를 돌려줘요. 실패하면 원래 주소."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.geturl()
    except Exception:
        return url


def from_text(text):
    """좌표 글/지도 링크 → (위도, 경도) 또는 None. 짧은 링크는 따라가 봐요(인터넷 필요)."""
    r = parse_map_text(text)
    if r or not looks_like_link(text):
        return r
    final = resolve_link(text.strip())
    return parse_map_text(final) if final != text.strip() else None


# ───────────────────────── 주소 검색 ─────────────────────────
def _throttle():
    wait = 1.1 - (time.monotonic() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.monotonic()


def _nominatim(query, limit=5, timeout=8):
    _throttle()
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": query, "format": "jsonv2", "countrycodes": "kr", "accept-language": "ko", "limit": limit})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    out = []
    for d in data:
        try:
            lat, lon = float(d["lat"]), float(d["lon"])
        except (KeyError, ValueError):
            continue
        if in_korea(lat, lon):
            out.append({"name": d.get("display_name", query), "lat": lat, "lon": lon})
    return out


def _open_meteo(query, timeout=8):
    url = "https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": query, "count": 5, "language": "ko", "countryCode": "KR"})
    with urllib.request.urlopen(url, timeout=timeout) as r:
        res = json.load(r).get("results") or []
    return [{"name": f"{x.get('name', '')} {x.get('admin1', '')} {x.get('admin2', '')}".strip(),
             "lat": x["latitude"], "lon": x["longitude"]} for x in res if in_korea(x["latitude"], x["longitude"])]


def search(query):
    """주소/지명 글 → 후보 [{name, lat, lon}]. 뒤쪽 낱말을 하나씩 빼면서 찾아봐요. 실패하면 빈 목록(예외는 마지막에 올려요)."""
    q = (query or "").strip()
    if not q:
        return []
    err = None
    words = q.split()
    tries = [" ".join(words[:n]) for n in range(len(words), 0, -1)]
    for fn in (_nominatim, _open_meteo):
        for cand in tries[:4]:
            try:
                res = fn(cand)
                if res:
                    return res
            except Exception as exc:                     # 네트워크 오류 등 — 다른 방법으로 계속
                err = exc
                break
    if err:
        raise err
    return []
