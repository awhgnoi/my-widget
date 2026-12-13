"""작업 중 오작동 방지 (Qt 없이 단독으로 동작, 윈도우 전용).

- 전체 화면 프로그램(영상·게임·발표)이 앞에 있으면 위젯이 마우스에 반응하지 않게 해요.
- 지정한 프로그램(실행 파일 이름)이 앞에 있어도 반응하지 않게 해요.
- 지정한 키(Ctrl/Shift/Alt)를 누르고 있을 때만 나타나게 할 수도 있어요.
윈도우가 아니면 모두 '해당 없음'으로 처리해요. 윈도우에서 실제로 맞게 동작하는지는 확인 불가예요.
"""
import sys

SHELL_CLASSES = {"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd"}   # 바탕화면·작업 표시줄은 전체 화면으로 보지 않아요
KEYS = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12}
KEY_LABEL = {"none": "누르지 않아도 됨", "ctrl": "Ctrl 키를 누른 채로", "shift": "Shift 키를 누른 채로", "alt": "Alt 키를 누른 채로"}


def _api():
    import ctypes
    from ctypes import wintypes
    return ctypes, wintypes, ctypes.windll.user32, ctypes.windll.kernel32


def foreground():
    """앞에 있는 창 정보 {'exe', 'cls', 'rect', 'monitor', 'covers'} — 못 읽으면 None.
    covers = 창이 그 모니터 전체를 덮고 있는가 (바탕화면·작업 표시줄은 제외)."""
    if sys.platform != "win32":
        return None
    try:
        ctypes, wintypes, user32, kernel32 = _api()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, buf, 256)
        cls = buf.value
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        handle = kernel32.OpenProcess(0x1000, False, pid.value)       # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            try:
                size = wintypes.DWORD(520)
                name = ctypes.create_unicode_buffer(520)
                if kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
                    exe = name.value.rsplit("\\", 1)[-1].lower()
            finally:
                kernel32.CloseHandle(handle)

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
        hmon = user32.MonitorFromRect(ctypes.byref(rect), 2)          # 2 = 가장 가까운 모니터
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        covers = False
        framed = False
        if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            m = mi.rcMonitor
            covers = (rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom
                      and cls.lower() not in SHELL_CLASSES)
            if covers:                                                # 제목 줄이 있는 '최대화한 창'은 영상·게임 같은 진짜 전체 화면이 아니에요 (독이 작업 표시줄을 숨기면 최대화한 창도 화면을 꽉 채워요)
                style = user32.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF
                framed = bool(user32.IsZoomed(hwnd)) and bool(style & 0xC00000)
        return {"exe": exe, "cls": cls, "rect": (rect.left, rect.top, rect.right, rect.bottom), "monitor": hmon, "covers": covers, "framed": framed}
    except Exception:
        return None


def cursor_monitor():
    """마우스가 있는 모니터(핸들). 못 읽으면 None."""
    if sys.platform != "win32":
        return None
    try:
        ctypes, wintypes, user32, _k = _api()
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        return user32.MonitorFromPoint(pt, 2)
    except Exception:
        return None


def key_down(name):
    if sys.platform != "win32" or name not in KEYS:
        return False
    try:
        _c, _w, user32, _k = _api()
        return bool(user32.GetAsyncKeyState(KEYS[name]) & 0x8000)
    except Exception:
        return False


def _exe_match(exe, wanted):
    exe = (exe or "").lower()
    for w in wanted:
        w = str(w).strip().lower()
        if not w:
            continue
        if exe == w or exe == w + ".exe":
            return w
    return ""


def blocked(rule):
    """위젯을 띄우면 안 되는 이유(글자)를 돌려줘요. 띄워도 되면 빈 글자.
    rule = {'fullscreen': bool, 'maximized': bool(최대화한 창도 전체 화면으로 볼지), 'apps': [exe…], 'require_key': 'none'|'ctrl'|'shift'|'alt'}"""
    rule = rule or {}
    need = rule.get("require_key", "none")
    if need in KEYS and sys.platform == "win32" and not key_down(need):
        return f"{need.capitalize()} 키를 누르고 있어야 해요"
    wanted = [a for a in (rule.get("apps") or []) if str(a).strip()]
    if not (rule.get("fullscreen") or wanted):
        return ""
    fg = foreground()
    if not fg:
        return ""
    hit = _exe_match(fg["exe"], wanted)
    if hit:
        return f"{fg['exe']} 이(가) 앞에 있어요"
    if rule.get("fullscreen") and fg["covers"] and (rule.get("maximized") or not fg.get("framed")):
        here = cursor_monitor()
        if here is None or here == fg["monitor"]:                    # 마우스가 있는 모니터에서 전체 화면일 때만
            return f"전체 화면 프로그램({fg['exe'] or fg['cls']})이 앞에 있어요"
    return ""


def describe():
    """상태 점검용 설명 (윈도우가 아니면 None)."""
    if sys.platform != "win32":
        return None
    fg = foreground()
    if not fg:
        return "앞에 있는 창 정보를 읽지 못했어요"
    return (f"앞 창: {fg['exe'] or '(알 수 없음)'} · 클래스 {fg['cls']} · 화면을 덮음 {'예' if fg['covers'] else '아니오'} · 제목 줄 있는 최대화 창 {'예' if fg.get('framed') else '아니오'}")
