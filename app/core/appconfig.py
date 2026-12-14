"""설정 기본값과 불러오기·저장 (Qt 없이 단독으로 동작)."""
import copy
import math

from common import load_json, save_json

VERSION = 7

DEFAULT_CONFIG = {
    "version": VERSION,
    "monitor": -1,                 # -1 = 주 모니터, 0/1/2… = 모니터 번호
    "home_set": "full",            # 위젯 세트는 하나로 합쳤어요 (예전 설정과의 호환용으로 남겨 둔 값)
    "sets": {"simple": False, "full": True},
    "page_on_show": "first",       # first = 나타날 때 항상 1페이지부터 / remember = 마지막에 보던 페이지
    "trigger_height": 24,          # 마우스 인식 띠의 두께(px)
    "hide_delay_sec": 0.2,         # 인식 범위를 벗어난 뒤 사라질 때까지 (그룹 사이 빈틈을 지나갈 시간)
    "panel_background": True,      # 박스 묶음 뒤의 둥근 우윳빛 배경
    "shadow": True,                # 뒤쪽 부드러운 그림자
    "fade_in_ms": 160,
    "fade_out_ms": 320,
    "background_opacity": 0.72,    # 박스 하나하나의 배경 불투명도
    "same_scale": True,            # 모든 모니터에 같은 배율
    "scale_pct": 100,              # 위 값이 켜져 있을 때 배율(%)
    "bar_gap": 10,                 # 흰색 바와 화면 가장자리 사이 거리(px)
    "bar_shift": 0,                # 흰색 바를 위젯 세로 중심에서 아래로(+)/위로(-) 옮기는 거리(px)
    "widget_on": True,             # 오른쪽 위젯 켜기/끄기 (끄면 위젯·흰색 막대·모서리 배터리 팝업이 모두 나타나지 않아요. 독은 따로예요)
    "show_bar": True,              # 위젯을 여는 자리(화면 옆 가장자리)에 항상 보이는 흰색 세로 바
    "auto_update": True,           # 켜면 아래 저장소에 새 버전이 올라올 때 자동으로 고쳐요
    "update_repo": "awhgnoi/my-widget",             # 깃허브 저장소 "아이디/저장소이름" (공개 저장소만)
    "update_branch": "main",
    "update_hours": 6,             # 새 버전을 확인하는 간격(시간)
    "grid_cols": 4,                # 격자 가로 칸 수 (3~6)
    "grid_rows": 11,               # 격자 세로 칸 수 (6~16)
    "anim_fps": 120,               # 애니메이션 갱신 횟수(초당). 높을수록 부드럽지만 컴퓨터가 조금 더 일해요 (30~144)
    "resize_anim_ms": 220,         # 위치 설정에서 크기를 바꿀 때 늘어나는 시간(ms, 0=바로)
    "clock_24h": False,
    "theme": "auto",               # auto = 윈도우 설정 따라가기 / light / dark
    "accent": "auto",              # auto = 기본 파랑(라이트·다크 같은 색) / windows = 윈도우 강조 색 / #rrggbb
    "calendar_refresh_min": 15,
    "weather_refresh_min": 30,
    "weather_url": "https://weather.naver.com/",
    "weather_model": "",                       # Open-Meteo 예보 모델 ("" = 자동, ecmwf_ifs025, jma_seamless, icon_seamless, gfs_seamless, ukmo_seamless)
    "weather_kma_key": "",                     # 기상청 초단기실황용 인증키(공공데이터포털). 넣으면 '현재' 기온·습도·바람을 기상청 관측값으로 써요. 내보내기·GitHub 에는 넣지 않아요
    "places": [
        {"name": "회사", "query": "서울 서초구 양재동", "lat": None, "lon": None},
        {"name": "집", "query": "서울 동대문구 휘경동", "lat": None, "lon": None},
    ],
    # 해상도별 설정 (키 = "가로x세로"). scale "auto" = 화면의 긴 쪽 / 1920 (세로 모니터도 같은 크기로 보이게). side = right/left (위젯을 붙일 쪽). valign = center(박스가 쓰는 줄을 화면 세로 가운데에) / top(위 여백 margin_top 만큼 띄워 위에 붙임) / bottom(아래 여백 margin_top 만큼 띄워 아래에 붙임)
    "profiles": {
        "1920x1080": {"margin_right": 20, "margin_top": 40, "scale": "auto", "default_place": 0, "valign": "center"},
        "2560x1440": {"margin_right": 20, "margin_top": 40, "scale": "auto", "default_place": 1, "valign": "center"},
    },
    "app_paths": {"music": "", "calendar": ""},   # 크롬 앱 바로가기(.lnk) 경로. 비우면 웹 주소를 열어요
    "apps": [
        {"name": "크롬", "path": r"C:\Program Files\Google\Chrome\Application\chrome.exe"},
        {"name": "탐색기", "path": "explorer.exe"},
        {"name": "메모장", "path": "notepad.exe"},
    ],
    "bluetooth": {"fetch": True, "refresh_min": 5, "logi": True, "hide": []},   # hide = 목록에서 숨길 기기 이름(일부)
    "fetch_media": True,
    "widgets": {},                 # 위젯별 상세 설정 (위젯 위에서 오른쪽 클릭 → 이 위젯 설정)
    "suppress": {"fullscreen": True, "maximized": False, "apps": [], "require_key": "none"},   # 작업 중 오작동 방지
    "backup_keep": 10,
    "airpods": {"on": True, "anim": True, "spin": "once", "hold_sec": 6.0, "min_rssi": -70, "cooldown_sec": 60},   # 에어팟 팝업: 켜기, 머무는 시간, 신호 세기 기준(클수록 가까워야 함), 다시 띄우기까지 최소 간격(초)
    "hover": {"bt": {"on": True, "w": 2, "h": 3}, "dwell_ms": 120, "corner_px": 14},   # 마우스를 올리면 나타나는 팝업: 오른쪽 아래 모서리=배터리 (w,h 는 칸 수)
    "dock": {"on": True, "size_pct": 100, "max_pct": 70, "hide_taskbar": True, "win_search": True, "widget_key": True, "status_bar": True, "autohide": False, "hide_sec": 3.0, "preview_ms": 150, "downloads": 6,
             "hide_mode": "fullscreen", "wake_ms": 120, "wake_w": 900, "wake_h": 12, "show_ms": 260, "hide_ms": 200,
             "bottom_gap": 12, "offset_x": 0, "drawer_handle": "show", "preview_minimized": True,
             "status_gap": 2, "status_pad": 8, "status_right": -1, "status_bottom": -1,
             "v_anchor": "bottom", "h_anchor": "center", "drawer_dir": "auto", "drag_move": True, "clock_pct": 130, "icon_shadow": 45,
             "win_hold_ms": 600, "win_double_ms": 400, "win_open": "both", "bt_hold_ms": 600, "music_marquee": True, "music_marquee_speed": "normal", "search_pos": "dock", "search_dx": 0, "search_dy": 0,
             "status_h": "right", "status_v": "bottom", "status_always": False, "status_tray": True, "hide_tiled": True, "uncover_ms": 1000},   # 독(화면 아래 가운데 앱 막대). hide_mode: fullscreen=앞 창이 화면을 꽉 채우면 내려감 / always=항상 자동 숨김 / never=항상 보임. wake_ms·wake_w·wake_h=화면 아래에서 독을 부르는 데 머무는 시간(ms)·가로(px)·세로(px), show_ms·hide_ms=올라오고 내려가는 시간(ms), bottom_gap=기준 가장자리에서 떨어진 거리(px, 음수 가능), v_anchor=bottom/top/center, h_anchor=center/left/right, offset_x=가로 옮김(px), drawer_dir=auto/up/down(서랍·팝업이 열리는 방향), drag_move=독 판을 끌어 옮기기, clock_pct=시계 글자 크기(%), icon_shadow=아이콘 그림자 세기(0~100), win_hold_ms·bt_hold_ms=윈도우 키·` 키 길게 누르는 시간(ms), win_double_ms=윈도우 키를 두 번 누르는 간격(ms), win_open=검색창 여는 방법 hold/double/both, music_marquee·music_marquee_speed=음악 창의 긴 제목 흐르기·속도(slow/normal/fast), search_pos=dock/center/top·search_dx·search_dy=검색창 위치, status_h·status_v=상태 막대 기준 모서리, status_always=독이 내려가도 상태 막대는 보이기, status_tray=트레이 단추, hide_tiled=창을 나란히 붙여 화면을 채우면 숨김, uncover_ms=꽉 채운 창에서 다른 창으로 넘어갈 때 독이 올라오기까지 기다리는 시간(ms), drawer_handle: show/hover/off, preview_minimized=최소화 창도 마지막 모습으로 미리보기, status_gap·status_pad=상태 막대 칸 사이·바깥 여백, status_right·status_bottom=상태 막대의 화면 오른쪽·아래 여백(px, -1=자동으로 위젯 오른쪽 끝·독 높이에 맞춤). 그 밖: 켜기, 크기(%), 화면 가로에서 차지할 수 있는 최대 비율(%), 독이 켜진 동안 윈도우 작업 표시줄 숨기기(끝낼 때 되돌려요), 윈도우 키 단독 입력으로 시작 메뉴 대신 독 쓰기(한 번=독 나타남, 길게·두 번=검색창), ` 키로 위젯 열기·닫기, 오른쪽 아래 상태 막대(배터리·소리), 항상 자동으로 숨기기, 숨기까지 걸리는 시간(초), 미리보기가 뜨기까지(ms), 다운로드 최근 파일 개수
    "todo": {"keep_days": 3},         # 할 일: 지난 날짜의 일은 완료(취소선)로 바뀌어 keep_days 일 남아 있다가 지워져요 (오늘·미래의 일은 그대로). 메모는 건드리지 않아요
    "chime": {"on": True, "hold_sec": 5.0, "anim_ms": 350, "size_pct": 100, "shake": True,
                "times_on": True, "times": [], "bg_color": "", "text_color": "", "bg_opacity": 94, "fade_ms": 600, "time_fmt": "ampm"},   # 알림(정시·할 일·에어팟 공통): 시간 표시 time_fmt = ampm(오전/오후 12시간) / h24(24시간) / follow(위젯 시계 설정을 따름), 켜기, 머무는 시간(초), 들어오는 시간(ms), 크기(%), 들어온 뒤 떨리기, 사라지는 시간(ms). 자리는 늘 상태 막대 위 오른쪽 맞춤
}


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def migrate(cfg):
    """예전 버전 설정을 새 버전에 맞게 고쳐요."""
    if cfg.get("version", 0) < VERSION:
        if cfg.get("version", 0) < 4:
            cfg["fade_in_ms"], cfg["fade_out_ms"] = DEFAULT_CONFIG["fade_in_ms"], DEFAULT_CONFIG["fade_out_ms"]
        if cfg.get("version", 0) < 3:
            cfg["background_opacity"] = DEFAULT_CONFIG["background_opacity"]
        if cfg.get("version", 0) < 7:
            cfg["auto_update"] = True                                  # 업데이트는 항상 받아요
        cfg["version"] = VERSION
    if str(cfg.get("weather_url", "")).startswith("https://search.naver.com/search.naver"):
        cfg["weather_url"] = DEFAULT_CONFIG["weather_url"]                   # 예전 기본 주소는 새 주소로
    cfg.pop("blur_background", None)                                      # 배경 블러는 없앴어요
    cfg.pop("blur_strength", None)
    for sect, keys in (("chime", ("place", "exit")), ("airpods", ("place",)), ("dock", ("stack_max",)), ("hover", ("clock",))):
        if isinstance(cfg.get(sect), dict):                               # 4.4.0 에서 없앤 설정 (알림 위치·사라지는 방식, 창 겹침 개수, 화면 위 시계 팝업)
            for k in keys:
                cfg[sect].pop(k, None)
    cfg["home_set"] = "full"                                              # 간편/전체를 하나(full)로 합쳤어요
    cfg["sets"] = {"simple": False, "full": True}
    return cfg


# 숫자 설정의 허용 범위 (설정창이 받는 범위와 같아요). 손으로 고쳤거나 다른 곳에서 가져온 파일에 터무니없는 값이 있어도
# 타이머·애니메이션에서 프로그램이 멈추지 않게 이 범위 안으로 맞춰요. 범위 안의 값은 그대로 둬요. (backup_keep 0 = 오래된 백업을 지우지 않음)
RANGES = {
    "trigger_height": (2, 200), "hide_delay_sec": (0, 10), "fade_in_ms": (0, 5000), "fade_out_ms": (0, 5000),
    "background_opacity": (0.1, 1.0), "scale_pct": (50, 300), "bar_gap": (0, 200), "bar_shift": (-2000, 2000),
    "update_hours": (1, 168), "grid_cols": (3, 6), "grid_rows": (6, 16), "anim_fps": (30, 144), "resize_anim_ms": (0, 1000),
    "calendar_refresh_min": (1, 1440), "weather_refresh_min": (1, 1440), "backup_keep": (0, 1000),
    "bluetooth.refresh_min": (1, 1440),
    "airpods.hold_sec": (1.0, 60.0), "airpods.min_rssi": (-120, 0), "airpods.cooldown_sec": (0, 3600),
    "chime.hold_sec": (0.5, 60.0), "chime.anim_ms": (0, 5000), "chime.size_pct": (50, 250), "chime.bg_opacity": (10, 100),
    "chime.fade_ms": (100, 5000),
    "hover.dwell_ms": (0, 1500), "hover.corner_px": (4, 60),
    "dock.size_pct": (50, 200), "dock.max_pct": (30, 100), "dock.hide_sec": (0.5, 30.0), "dock.preview_ms": (0, 2000), "dock.downloads": (1, 12),
    "dock.uncover_ms": (0, 5000), "dock.wake_ms": (0, 1500), "dock.wake_w": (100, 3000), "dock.wake_h": (2, 80), "dock.show_ms": (0, 1500), "dock.hide_ms": (0, 1500),
    "dock.bottom_gap": (-600, 6000), "dock.offset_x": (-6000, 6000), "dock.clock_pct": (60, 250), "dock.icon_shadow": (0, 100),
    "dock.win_hold_ms": (150, 3000), "dock.win_double_ms": (150, 1000), "dock.bt_hold_ms": (150, 3000), "dock.search_dx": (-6000, 6000), "dock.search_dy": (-6000, 6000), "dock.status_gap": (0, 40), "dock.status_pad": (0, 30), "dock.status_right": (-1, 6000), "dock.status_bottom": (-1, 6000),
    "hover.bt.w": (1, 6), "hover.bt.h": (1, 6),
}


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _clamp_numbers(cfg):
    """RANGES 에 적힌 숫자들을 허용 범위 안으로 맞춰요."""
    for path, (lo, hi) in RANGES.items():
        keys = path.split(".")
        d = cfg
        for k in keys[:-1]:
            d = d.get(k) if isinstance(d, dict) else None
        if not isinstance(d, dict) or keys[-1] not in d:
            continue
        v = d[keys[-1]]
        d[keys[-1]] = max(lo, min(hi, v)) if _is_num(v) else lo if isinstance(v, float) else v


def _fix_profiles(cfg):
    """해상도별 설정(profiles) 안의 값이 이상하면(글자가 들어간 여백 등) 그 값만 빼서 기본값을 쓰게 해요."""
    profs = cfg.get("profiles")
    for key in list(profs):
        prof = profs[key]
        if not isinstance(prof, dict):
            del profs[key]
            continue
        if prof.get("valign") not in (None, "top", "center", "bottom"):
            del prof["valign"]
        for name in ("margin_right", "margin_top"):
            if name in prof:
                if _is_num(prof[name]):
                    prof[name] = max(0, min(2000, prof[name]))
                else:
                    del prof[name]
        if "default_place" in prof and not (_is_num(prof["default_place"]) and prof["default_place"] >= 0):
            prof["default_place"] = 0
        if "scale" in prof and prof["scale"] != "auto" and not (_is_num(prof["scale"]) and prof["scale"] > 0):
            prof["scale"] = "auto"
        if prof.get("side") not in (None, "right", "left"):
            del prof["side"]


def _fix_nested(default, v):
    """묶음(dict) 안쪽 값도 기본값과 종류가 다르면(숫자 칸에 글자 등) 기본값으로 되돌려요. 기본값에 없는 이름은 그대로 둬요."""
    if not isinstance(default, dict) or not isinstance(v, dict):
        return v
    return {k: (_fix_nested(default[k], x) if _same_kind(default[k], x) else copy.deepcopy(default[k])) if k in default else x
            for k, x in v.items()}


def _same_kind(default, v):
    """값의 종류(글자·숫자·켜기끄기·목록·묶음)가 기본값과 같은가 (손으로 고쳐 이상해진 설정을 걸러내요)."""
    if isinstance(default, bool):
        return isinstance(v, bool)
    if isinstance(default, (int, float)):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if isinstance(default, str):
        return isinstance(v, str)
    if isinstance(default, list):
        return isinstance(v, list)
    if isinstance(default, dict):
        return isinstance(v, dict)
    return True


def from_raw(raw):
    """저장된(또는 가져온) 설정 -> 기본값과 합치고 새 버전에 맞게 고쳐요.
    기본값에도 version 이 들어 있어서, 저장된 설정에 version 이 없으면(= 예전 버전) 0 으로 봐야 옛 값 정리가 돌아가요."""
    raw = raw if isinstance(raw, dict) else {}
    raw = {k: v for k, v in raw.items() if k not in DEFAULT_CONFIG or k == "version" or _same_kind(DEFAULT_CONFIG[k], v)}
    cfg = deep_merge(DEFAULT_CONFIG, raw)
    for key, default in DEFAULT_CONFIG.items():                        # 묶음 안쪽 값의 종류도 걸러요
        if isinstance(default, dict) and key != "profiles":
            cfg[key] = _fix_nested(default, cfg[key])
    for key in ("places", "apps"):                                     # 목록 안에 이상한 항목이 있으면 그것만 빼요
        cfg[key] = [x for x in cfg[key] if isinstance(x, dict)]
    cfg["places"] = [x for x in cfg["places"] if isinstance(x.get("name"), str)]
    try:
        cfg["version"] = int(raw.get("version", 0)) if raw else VERSION     # 설정 파일이 아예 없으면 새로 설치한 것
    except (TypeError, ValueError):
        cfg["version"] = 0
    cfg = migrate(cfg)
    _fix_profiles(cfg)
    _clamp_numbers(cfg)
    return cfg


def load_config():
    return from_raw(load_json("config.json", {}))


def save_config(cfg):
    save_json("config.json", cfg)
