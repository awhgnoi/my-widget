"""날씨 데이터 가져오기 (Qt 없이 단독으로 동작). 기본은 Open-Meteo(API 키 불필요).
선택 1) 예보 모델: models 값을 바꿔 다른 기상 모델을 써요.
선택 2) 기상청 초단기실황: 공공데이터포털(data.go.kr)에서 받은 인증키를 넣으면 '현재' 기온·습도·바람·비/눈 여부를 기상청 관측값으로 바꿔요 (네이버 날씨와 같은 기상청 기준). 나머지(예보·시간별)는 Open-Meteo 그대로예요."""
import json
import math
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

OPTIONS = {"model": "", "kma_key": ""}                  # 설정에서 정해요 (configure)
MODELS = (("", "자동 (Open-Meteo 추천)"), ("ecmwf_ifs025", "ECMWF (유럽)"), ("jma_seamless", "일본 기상청 JMA"),
          ("icon_seamless", "DWD ICON (독일)"), ("gfs_seamless", "NOAA GFS (미국)"), ("ukmo_seamless", "영국 기상청 UKMO"))


def configure(model="", kma_key=""):
    ok = {m for m, _n in MODELS}
    OPTIONS["model"] = model if model in ok else ""
    OPTIONS["kma_key"] = (kma_key or "").strip()


def latlon_to_grid(lat, lon):
    """위도·경도 → 기상청 격자 (nx, ny). 기상청이 공개한 람베르트 정각원추 변환식이에요."""
    re_, grid, slat1, slat2, olon, olat, xo, yo = 6371.00877, 5.0, 30.0, 60.0, 126.0, 38.0, 43, 136
    d2r = math.pi / 180.0
    re = re_ / grid
    s1, s2, lo, la = slat1 * d2r, slat2 * d2r, olon * d2r, olat * d2r
    sn = math.tan(math.pi * 0.25 + s2 * 0.5) / math.tan(math.pi * 0.25 + s1 * 0.5)
    sn = math.log(math.cos(s1) / math.cos(s2)) / math.log(sn)
    sf = math.tan(math.pi * 0.25 + s1 * 0.5)
    sf = math.pow(sf, sn) * math.cos(s1) / sn
    ro = math.tan(math.pi * 0.25 + la * 0.5)
    ro = re * sf / math.pow(ro, sn)
    ra = math.tan(math.pi * 0.25 + lat * d2r * 0.5)
    ra = re * sf / math.pow(ra, sn)
    theta = lon * d2r - lo
    if theta > math.pi:
        theta -= 2.0 * math.pi
    if theta < -math.pi:
        theta += 2.0 * math.pi
    theta *= sn
    return int(math.floor(ra * math.sin(theta) + xo + 0.5)), int(math.floor(ro - ra * math.cos(theta) + yo + 0.5))


def kma_current(lat, lon, key, timeout=8, now=None):
    """기상청 초단기실황(getUltraSrtNcst). 성공하면 {"temp","humidity","wind","pty"} (기온 ℃, 습도 %, 바람 m/s, 강수형태 코드). 실패하면 예외."""
    nx, ny = latlon_to_grid(lat, lon)
    t = (now or datetime.now(timezone(timedelta(hours=9)))) - timedelta(minutes=40)       # 실황은 매시 정각 자료가 40분쯤 뒤에 확실히 올라와요
    k = urllib.parse.quote(urllib.parse.unquote(key), safe="")                            # 인증키를 '인코딩/디코딩' 어느 쪽으로 붙여 넣어도 되게
    url = ("http://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst?serviceKey=" + k +
           f"&pageNo=1&numOfRows=20&dataType=JSON&base_date={t:%Y%m%d}&base_time={t:%H}00&nx={nx}&ny={ny}")
    with urllib.request.urlopen(url, timeout=timeout) as r:
        body = json.load(r)
    resp = body["response"]
    if str(resp["header"].get("resultCode")) != "00":
        raise RuntimeError("기상청 응답: " + str(resp["header"].get("resultMsg")))
    vals = {it["category"]: it["obsrValue"] for it in resp["body"]["items"]["item"]}
    if "T1H" not in vals:
        raise RuntimeError("기상청 응답에 기온이 없어요")
    out = {"temp": float(vals["T1H"]), "pty": int(float(vals.get("PTY", 0)))}
    if "REH" in vals:
        out["humidity"] = float(vals["REH"])
    if "WSD" in vals:
        out["wind"] = float(vals["WSD"])
    return out


def _kma_cond(pty, fallback):
    if pty in (1, 2, 5, 6):
        return "rain"
    if pty in (3, 7):
        return "snow"
    return "cloudy" if fallback in ("rain", "snow") else fallback           # 기상청이 '비·눈 없음'이면 비·눈 표시는 걷어요


def wmo_to_cond(code):
    if code is None:
        return "cloudy"
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly"
    if code in (3, 45, 48):
        return "cloudy"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or 85 <= code <= 86:
        return "snow"
    if code >= 95:
        return "thunder"
    return "cloudy"


def _get(lat, lon, current, timeout):
    query = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon,
        "current": current,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "hourly": "temperature_2m,weather_code,precipitation_probability",
        "timezone": "auto", "forecast_days": 8, "forecast_hours": 24,
    })
    if OPTIONS["model"]:
        query += "&models=" + urllib.parse.quote(OPTIONS["model"])
    with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?" + query, timeout=timeout) as r:
        return json.load(r)


def fetch_open_meteo(lat, lon, timeout=8):
    """체감·습도·바람은 있으면 같이 받고, 이 항목 때문에 실패하면 기본 항목만으로 다시 받아요."""
    try:
        d = _get(lat, lon, "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m", timeout)
    except Exception:
        d = _get(lat, lon, "temperature_2m,weather_code", timeout)
    daily = d["daily"]
    days = []
    for i, ds in enumerate(daily["time"]):
        if daily["temperature_2m_max"][i] is None or daily["temperature_2m_min"][i] is None:
            continue                                   # 값이 비어 있는 날은 건너뛰어요
        days.append({
            "date": ds,
            "high": round(daily["temperature_2m_max"][i]),
            "low": round(daily["temperature_2m_min"][i]),
            "pop": daily["precipitation_probability_max"][i] or 0,
            "cond": wmo_to_cond(daily["weather_code"][i]),
        })
    hourly = []
    h = d.get("hourly") or {}
    for i, t in enumerate(h.get("time", [])):
        if h["temperature_2m"][i] is None:
            continue
        hourly.append({
            "hour": int(t[11:13]),
            "temp": round(h["temperature_2m"][i]),
            "cond": wmo_to_cond(h["weather_code"][i]),
            "pop": (h.get("precipitation_probability") or [0] * len(h["time"]))[i] or 0,
        })
    cur = d["current"]
    out = {"hourly": hourly, "temp": round(cur["temperature_2m"]), "cond": wmo_to_cond(cur["weather_code"]), "days": days}
    for key, name, rnd in (("feels", "apparent_temperature", True), ("humidity", "relative_humidity_2m", True),
                           ("wind", "wind_speed_10m", False)):
        if cur.get(name) is not None:
            out[key] = round(cur[name]) if rnd else round(cur[name] / 3.6, 1)     # 바람은 km/h -> m/s
    key = OPTIONS["kma_key"]
    if key:                                                     # 기상청 실황이 있으면 '현재' 값만 바꿔요 (실패해도 Open-Meteo 값은 그대로)
        try:
            k = kma_current(lat, lon, key, timeout)
            was = out["temp"]
            out["temp"] = round(k["temp"])
            if "feels" in out:
                out["feels"] = round(out["feels"] + (out["temp"] - was))
            if "humidity" in k:
                out["humidity"] = round(k["humidity"])
            if "wind" in k:
                out["wind"] = round(k["wind"], 1)
            out["cond"] = _kma_cond(k["pty"], out["cond"])
            out["src"] = "kma"
        except Exception as exc:                                # noqa: BLE001
            print("기상청 실황 불러오기 실패:", exc)
    return out
