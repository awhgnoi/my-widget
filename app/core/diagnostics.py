"""상태 점검: 각 기능이 지금 제대로 되는지 항목별로 확인해서 보여줘요.
윈도우에서만 되는 기능은 이 프로그램이 윈도우에서 돌 때만 확인할 수 있어서, 그 밖에서는 '확인 불가'로 나와요."""
import platform
import sys
from datetime import datetime

OK, WARN, FAIL, NA = "ok", "warn", "fail", "na"
LABEL = {OK: "정상", WARN: "주의", FAIL: "실패", NA: "확인 불가"}


def _row(name, state, detail=""):
    return {"name": name, "state": state, "detail": detail}


def _guard(name, fn):
    try:
        return fn()
    except Exception as exc:
        return [_row(name, FAIL, f"점검 중 오류: {exc}")]


def _env(ctl):
    import PySide6
    from PySide6.QtWidgets import QApplication
    rows = [_row("프로그램 환경", OK, f"Python {platform.python_version()} · PySide6 {PySide6.__version__} · {platform.system()} {platform.release()}")]
    geo = ctl.geo
    rows.append(_row("화면", OK, f"{geo.key} · 배율 {geo.scale:.2f} · 모니터 {len(QApplication.screens())}개 (사용 중: {QApplication.screens().index(geo.screen) if geo.screen in QApplication.screens() else '?'}번)"))
    return rows


def _volume(ctl):
    if sys.platform != "win32":
        return [_row("시스템 볼륨(pycaw)", NA, "윈도우에서만 확인 가능")]
    pct, muted = ctl.vstate
    if pct >= 0:
        return [_row("시스템 볼륨(pycaw)", OK, f"현재 {pct}%" + (" · 음소거" if muted else ""))]
    return [_row("시스템 볼륨(pycaw)", FAIL, "값을 읽지 못했어요. pycaw 설치/오디오 장치를 확인하세요 (widget.log 참고)")]


def _music(ctl):
    if sys.platform != "win32":
        return [_row("음악 정보(winrt)", NA, "윈도우에서만 확인 가능")]
    info = ctl.minfo or {}
    rows = []
    if info.get("error"):
        rows.append(_row("음악 정보(winrt)", FAIL, info["error"]))
    elif info.get("title"):
        rows.append(_row("음악 정보(winrt)", OK, f"재생 정보 읽는 중: {info['title']}" + (f" · 출처 {info['source']}" if info.get("source") else "")))
    else:
        rows.append(_row("음악 정보(winrt)", WARN, "지금 재생 중인 미디어가 없어요 (음악을 재생하면 다시 점검하세요)"))
    if info.get("title"):
        if info.get("pos") is not None and info.get("dur"):
            rows.append(_row("재생 위치(물결 재생바)", OK, f"{info['pos']:.0f}초 / {info['dur']:.0f}초"))
        else:
            rows.append(_row("재생 위치(물결 재생바)", NA, "윈도우가 재생 위치를 알려주지 않아요 → 재생바에 시간이 표시되지 않아요"))
    return rows


def _music_volume(ctl):
    if sys.platform != "win32":
        return [_row("유튜브 뮤직 전용 볼륨", NA, "윈도우에서만 확인 가능")]
    import media
    keys = ctl.music_keywords()
    rows = []
    try:
        found = media.match_sessions(keys)
        names = ", ".join(sorted({(n or d or "?") for _s, n, d in found}))
        if found:
            state = OK if len(found) == 1 else WARN
            note = "" if len(found) == 1 else " · 세션이 여러 개라 모두 같이 조절돼요"
            rows.append(_row("유튜브 뮤직 전용 볼륨", state,
                             f"키워드 {keys} 에 맞는 세션 {len(found)}개: {names}{note}. 같은 프로그램의 다른 소리(예: 크롬 다른 탭)와 구분되는지는 확인 불가"))
        else:
            rows.append(_row("유튜브 뮤직 전용 볼륨", FAIL, f"키워드 {keys} 에 맞는 소리 세션이 없어요 (음악을 재생 중인지 확인하세요)"))
        allv = media.describe_sessions()
        rows.append(_row("지금 보이는 소리 세션", OK if allv else WARN, " / ".join(f"{n}{'(' + d + ')' if d else ''} {p}%" for n, d, p in allv) or "없음"))
    except Exception as exc:
        rows.append(_row("유튜브 뮤직 전용 볼륨", FAIL, f"세션을 읽지 못했어요: {exc}"))
    return rows


def _suppress(ctl):
    s = ctl.cfg.get("suppress", {})
    rules = []
    if s.get("fullscreen"):
        rules.append("전체 화면이면 띄우지 않음")
    if s.get("apps"):
        rules.append("띄우지 않을 프로그램: " + ", ".join(s["apps"]))
    if s.get("require_key", "none") != "none":
        rules.append(f"{s['require_key']} 키를 누른 채로만 나타남")
    if sys.platform != "win32":
        return [_row("작업 중 오작동 방지", NA, "윈도우에서만 확인 가능")]
    import guard
    why = guard.blocked(s)
    txt = " · ".join(rules) or "켜진 규칙 없음"
    txt += f" · {guard.describe()} (점검 중에는 이 설정창이 앞 창이에요. 다른 프로그램은 '5초 뒤 앞 창 확인'으로 보세요)"
    if why:
        txt += f" · 지금 판정: 위젯이 막혀요 ({why})"
    return [_row("작업 중 오작동 방지", WARN if why else OK, txt)]


def _bluetooth(ctl):
    rows = []
    if not ctl.cfg["bluetooth"].get("fetch", True):
        return [_row("블루투스", NA, "설정에서 꺼져 있어요")]
    devs = ctl.bt_devices
    if devs is None:
        rows.append(_row("블루투스 기기", WARN if sys.platform == "win32" else NA, "아직 읽지 못했어요" if sys.platform == "win32" else "윈도우에서만 확인 가능"))
    else:
        with_b = [d for d in devs if d.get("battery") is not None]
        rows.append(_row("블루투스 기기", OK if devs else WARN, f"{len(devs)}개 (배터리 값 있음 {len(with_b)}개): " + ", ".join(
            f"{d['name']} {d['battery']}%" if d.get("battery") is not None else f"{d['name']}(배터리 정보 없음)" for d in devs)))
    if ctl.cfg["bluetooth"].get("logi", True):
        try:
            import hid          # noqa: F401
            rows.append(_row("로지텍 직접 읽기(hidapi)", OK if ctl.bt.logi_status else WARN, ctl.bt.logi_status or "hidapi 는 있어요. 아직 읽은 결과가 없어요"))
        except Exception as exc:
            rows.append(_row("로지텍 직접 읽기(hidapi)", FAIL if sys.platform == "win32" else NA, f"hidapi 를 불러오지 못했어요: {exc}"))
    return rows


def _weather(ctl):
    rows = []
    for i, pl in enumerate(ctl.cfg["places"]):
        k, lat, lon = ctl.place_key(i)
        data = ctl.wloader.cached(k)
        coords = pl.get("lat") is not None and pl.get("lon") is not None
        if k in ctl.wfail:
            state, txt = FAIL, "연결 실패 (인터넷/Open-Meteo 확인)"
        elif data:
            state, txt = OK, f"마지막 갱신 {data.get('fetched', '?')} · 현재 {data.get('temp')}°"
        else:
            state, txt = WARN, "아직 받지 못했어요"
        if not coords:
            state = WARN if state == OK else state
            txt += " · 좌표 미설정(서울 시청 기준) → 날씨 장소 탭에서 주소/지도 링크로 설정"
        rows.append(_row(f"날씨 · {pl['name']}", state, txt + (f" · ({lat:.4f}, {lon:.4f})" if coords else "")))
    rows.append(_row("날씨 데이터 출처", NA, "Open-Meteo 사용. 네이버 날씨에는 확인된 공식 API가 없어 값은 네이버와 다를 수 있어요 (박스를 누르면 네이버 날씨가 열려요)"))
    return rows


def _calendar(ctl):
    import calendar_sync
    cals = calendar_sync.load_calendars()
    st = ctl.store
    if not cals:
        return [_row("캘린더", WARN, "연결된 캘린더가 없어요 (캘린더 탭에서 iCal 주소 추가)")]
    state = FAIL if st.error else OK if st.loaded else WARN
    txt = f"캘린더 {len(cals)}개 · 일정 {len(st.events)}건 · " + (f"마지막 성공 {st.last_ok:%m-%d %H:%M}" if st.last_ok else "아직 성공한 갱신 없음")
    if st.error:
        txt += " · 마지막 갱신 실패"
    return [_row("캘린더", state, txt)]


def _icons(ctl):
    from common import resolve_icon
    apps = ctl.cfg.get("apps", [])
    if not apps:
        return [_row("프로그램 아이콘", NA, "등록된 프로그램이 없어요")]
    missing = [a["name"] for a in apps if resolve_icon(a) is None]
    if missing:
        return [_row("프로그램 아이콘", WARN, f"{len(apps) - len(missing)}/{len(apps)}개 찾음. 못 찾은 것: {', '.join(missing)} (글자 아이콘으로 표시돼요). 크롬 앱 아이콘 자동 인식은 윈도우에서만 확인 가능")]
    return [_row("프로그램 아이콘", OK, f"{len(apps)}개 모두 찾았어요")]


def _files(ctl):
    import backup
    from common import BASE
    n = len(backup.list_backups())
    rows = [_row("설정 백업", OK if n else WARN, f"백업 {n}개 (backups 폴더)")]
    log = BASE / "widget.log"
    if log.exists():
        try:
            tail = log.read_text(encoding="utf-8", errors="ignore").splitlines()[-12:]
        except OSError:
            tail = []
        bad = [t for t in tail if "Traceback" in t or "Error" in t or "실패" in t]
        rows.append(_row("실행 기록(widget.log)", WARN if bad else OK, (f"최근 기록에 오류/실패가 있어요:\n" + "\n".join(tail)) if bad else f"{log}"))
    else:
        rows.append(_row("실행 기록(widget.log)", NA, "아직 기록 파일이 없어요"))
    return rows


def run_checks(ctl):
    rows = []
    for name, fn in (("환경", _env), ("볼륨", _volume), ("음악", _music), ("유튜브 뮤직 볼륨", _music_volume),
                     ("작업 중 오작동 방지", _suppress), ("블루투스", _bluetooth), ("날씨", _weather), ("캘린더", _calendar), ("아이콘", _icons), ("파일", _files)):
        rows += _guard(name, lambda fn=fn: fn(ctl))
    return rows


def as_text(rows):
    lines = [f"위젯 상태 점검 · {datetime.now():%Y-%m-%d %H:%M:%S}"]
    for r in rows:
        lines.append(f"[{LABEL[r['state']]}] {r['name']}: {r['detail']}")
    return "\n".join(lines)
