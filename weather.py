"""날씨 데이터 가져오기 (Qt 없이 단독으로 동작). 지금은 Open-Meteo(API 키 불필요)를 써요."""
import json
import urllib.parse
import urllib.request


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
    return out
