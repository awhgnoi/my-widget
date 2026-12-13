"""독이 윈도우에 직접 묻고 시키는 일 (열린 창 목록, 앞으로 가져오기, 닫기, 창 사진, 프로그램 실행, 다운로드 폴더).
윈도우가 아니면 모두 '해당 없음'(빈 목록·False)으로 처리해요. 호출 하나하나는 실패해도 독이 멈추지 않게 try 로 감싸 있어요.
이 파일의 윈도우 호출은 리눅스 시험 환경에서는 실제로 돌려 볼 수 없어서, 윈도우에서 맞게 동작하는지는 '확인 불가'예요 (tools\\dock_diag.bat 로 확인해요)."""
import atexit
import ntpath
import os
import shutil
import sys
import time

IS_WIN = sys.platform == "win32"

TRANSIENT_CLASSES = {"xamlexplorerhostislandwindow", "multitaskingviewframe", "windows.ui.core.corewindow",
                     "applicationframeinputsinkwindow", "tooltips_class32", "foregroundstaging", "taskswitcherwnd", "taskswitcheroverlaywnd"}   # 창 전환·시작 메뉴처럼 잠깐 앞에 오는 시스템 창
SHELL_CLASSES = {"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd", "windows.ui.core.corewindow",
                 "applicationframeinputsinkwindow", "xamlexplorerhostislandwindow", "multitaskingviewframe", "tooltips_class32"}
IGNORE_EXES = {"applicationframehost.exe", "textinputhost.exe", "searchhost.exe", "startmenuexperiencehost.exe",
               "shellexperiencehost.exe", "lockapp.exe"}
GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, GW_OWNER = -20, 0x80, 0x40000, 4
SW_RESTORE, SW_SHOWMINNOACTIVE = 9, 7
SW_HIDE, SW_SHOWNA = 0, 8
SPI_SETWORKAREA, SPIF_SENDCHANGE, MONITOR_NEAREST = 0x002F, 0x0002, 2
TASKBAR_CLASSES = ("shell_traywnd", "shell_secondarytraywnd")      # 주 모니터·다른 모니터의 작업 표시줄 창 종류
WM_CLOSE = 0x0010
PW_RENDERFULLCONTENT = 2
DWMWA_CLOAKED = 14
WH_KEYBOARD_LL, HC_ACTION = 13, 0
VK_BACKTICK = 0xC0                                         # ` (~) 키
VK_LWIN, VK_RWIN, VK_MASK = 0x5B, 0x5C, 0xE8              # VK_MASK: 어느 키에도 배정되지 않은 값. 윈도우 키 사이에 끼워 넣으면 시작 메뉴가 안 열려요
KEYEVENTF_KEYUP = 0x0002
KEY_TAG = 0x5EA2C4                                         # 이 프로그램이 직접 넣은 키 신호의 표시 (다시 읽지 않으려고)
PARTIAL_EXT = (".crdownload", ".part", ".tmp", ".download", ".opdownload", ".partial")

_api_cache = []
_exe_cache = {}                       # pid → (실행 파일 경로, 읽은 시각)


class _Api:
    """윈도우 함수들을 한 번만 불러와서 인수·반환 형식을 정해 둬요 (64비트에서 핸들이 잘리지 않게)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as wt
        self.ct, self.wt = ctypes, wt
        c = ctypes
        V = c.c_void_p
        self.WNDENUMPROC = c.WINFUNCTYPE(wt.BOOL, V, V)

        class RECT(c.Structure):
            _fields_ = [("left", c.c_long), ("top", c.c_long), ("right", c.c_long), ("bottom", c.c_long)]

        class MONITORINFO(c.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wt.DWORD)]

        class BITMAPINFOHEADER(c.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", c.c_long), ("biHeight", c.c_long), ("biPlanes", wt.WORD), ("biBitCount", wt.WORD),
                        ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", c.c_long), ("biYPelsPerMeter", c.c_long),
                        ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]

        class BITMAPINFO(c.Structure):
            _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]

        self.RECT, self.MONITORINFO, self.BITMAPINFOHEADER, self.BITMAPINFO = RECT, MONITORINFO, BITMAPINFOHEADER, BITMAPINFO

        class APPBARDATA(c.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("hWnd", c.c_void_p), ("uCallbackMessage", c.c_uint), ("uEdge", c.c_uint),
                        ("rc", RECT), ("lParam", c.c_ssize_t)]

        self.APPBARDATA = APPBARDATA
        u = self.user32 = c.WinDLL("user32", use_last_error=True)
        k = self.kernel32 = c.WinDLL("kernel32", use_last_error=True)
        g = self.gdi32 = c.WinDLL("gdi32", use_last_error=True)
        self.dwm = c.WinDLL("dwmapi", use_last_error=True)
        self.shell32 = c.WinDLL("shell32", use_last_error=True)
        self.shell32.SHAppBarMessage.argtypes, self.shell32.SHAppBarMessage.restype = [wt.DWORD, c.POINTER(APPBARDATA)], c.c_size_t
        B, I, UI = wt.BOOL, c.c_int, c.c_uint
        u.EnumWindows.argtypes, u.EnumWindows.restype = [self.WNDENUMPROC, V], B
        for name in ("IsWindowVisible", "IsIconic", "IsZoomed", "IsWindow", "SetForegroundWindow", "BringWindowToTop"):
            fn = getattr(u, name)
            fn.argtypes, fn.restype = [V], B
        u.GetWindowLongW.argtypes, u.GetWindowLongW.restype = [V, I], c.c_long
        u.GetWindow.argtypes, u.GetWindow.restype = [V, UI], V
        u.GetWindowTextLengthW.argtypes, u.GetWindowTextLengthW.restype = [V], I
        u.GetWindowTextW.argtypes, u.GetWindowTextW.restype = [V, wt.LPWSTR, I], I
        u.GetClassNameW.argtypes, u.GetClassNameW.restype = [V, wt.LPWSTR, I], I
        u.GetWindowThreadProcessId.argtypes, u.GetWindowThreadProcessId.restype = [V, c.POINTER(wt.DWORD)], wt.DWORD
        u.GetForegroundWindow.argtypes, u.GetForegroundWindow.restype = [], V
        u.GetWindowRect.argtypes, u.GetWindowRect.restype = [V, c.POINTER(RECT)], B
        u.ShowWindow.argtypes, u.ShowWindow.restype = [V, I], B
        u.PostMessageW.argtypes, u.PostMessageW.restype = [V, UI, c.c_size_t, c.c_ssize_t], B
        u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [V, wt.DWORD], V
        u.GetMonitorInfoW.argtypes, u.GetMonitorInfoW.restype = [V, c.POINTER(MONITORINFO)], B
        u.SetWindowPos.argtypes, u.SetWindowPos.restype = [V, V, I, I, I, I, UI], B
        u.SystemParametersInfoW.argtypes, u.SystemParametersInfoW.restype = [UI, UI, c.POINTER(RECT), UI], B
        u.PrintWindow.argtypes, u.PrintWindow.restype = [V, V, UI], B
        u.GetDC.argtypes, u.GetDC.restype = [V], V
        u.ReleaseDC.argtypes, u.ReleaseDC.restype = [V, V], I
        u.keybd_event.argtypes, u.keybd_event.restype = [wt.BYTE, wt.BYTE, wt.DWORD, c.c_size_t], None
        self.HOOKPROC = c.WINFUNCTYPE(c.c_ssize_t, I, c.c_size_t, c.c_ssize_t)

        class KBDLLHOOKSTRUCT(c.Structure):
            _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", c.c_size_t)]

        self.KBDLLHOOKSTRUCT = KBDLLHOOKSTRUCT
        u.SetWindowsHookExW.argtypes, u.SetWindowsHookExW.restype = [I, self.HOOKPROC, V, wt.DWORD], V
        u.UnhookWindowsHookEx.argtypes, u.UnhookWindowsHookEx.restype = [V], B
        u.CallNextHookEx.argtypes, u.CallNextHookEx.restype = [V, I, c.c_size_t, c.c_ssize_t], c.c_ssize_t
        k.GetModuleHandleW.argtypes, k.GetModuleHandleW.restype = [wt.LPCWSTR], V
        k.OpenProcess.argtypes, k.OpenProcess.restype = [wt.DWORD, B, wt.DWORD], V
        k.QueryFullProcessImageNameW.argtypes, k.QueryFullProcessImageNameW.restype = [V, wt.DWORD, wt.LPWSTR, c.POINTER(wt.DWORD)], B
        k.CloseHandle.argtypes, k.CloseHandle.restype = [V], B
        g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [V], V
        g.CreateCompatibleBitmap.argtypes, g.CreateCompatibleBitmap.restype = [V, I, I], V
        g.SelectObject.argtypes, g.SelectObject.restype = [V, V], V
        g.DeleteObject.argtypes, g.DeleteObject.restype = [V], B
        g.DeleteDC.argtypes, g.DeleteDC.restype = [V], B
        g.GetDIBits.argtypes, g.GetDIBits.restype = [V, V, UI, UI, V, c.POINTER(BITMAPINFO), UI], I
        self.dwm.DwmGetWindowAttribute.argtypes, self.dwm.DwmGetWindowAttribute.restype = [V, wt.DWORD, V, wt.DWORD], c.c_long
        self.shell32.ShellExecuteW.argtypes, self.shell32.ShellExecuteW.restype = [V, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, I], V


def _api():
    if not _api_cache:
        _api_cache.append(_Api())
    return _api_cache[0]


def _text(fn, hwnd, n):
    import ctypes
    buf = ctypes.create_unicode_buffer(n)
    fn(hwnd, buf, n)
    return buf.value


def _exe_of_pid(a, pid):
    now = time.monotonic()
    hit = _exe_cache.get(pid)
    if hit and now - hit[1] < 60:
        return hit[0]
    exe = ""
    h = a.kernel32.OpenProcess(0x1000, False, pid)         # PROCESS_QUERY_LIMITED_INFORMATION
    if h:
        try:
            size = a.wt.DWORD(1040)
            buf = a.ct.create_unicode_buffer(1040)
            if a.kernel32.QueryFullProcessImageNameW(h, 0, buf, a.ct.byref(size)):
                exe = buf.value.lower()
        finally:
            a.kernel32.CloseHandle(h)
    if len(_exe_cache) > 400:
        _exe_cache.clear()
    _exe_cache[pid] = (exe, now)
    return exe


def _is_app_window(a, hwnd):
    """작업 전환(Alt+Tab)에 나오는 보통 창인가."""
    if not a.user32.IsWindowVisible(hwnd):
        return False
    ex = a.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if ex & WS_EX_TOOLWINDOW and not ex & WS_EX_APPWINDOW:
        return False
    if a.user32.GetWindow(hwnd, GW_OWNER) and not ex & WS_EX_APPWINDOW:
        return False
    cloaked = a.wt.DWORD(0)                                 # 다른 가상 데스크톱·숨겨진 스토어 앱 창은 '가려진' 것으로 나와요
    if a.dwm.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, a.ct.byref(cloaked), 4) == 0 and cloaked.value:
        return False
    return True


def list_windows():
    """열려 있는 창들 (앞에 있는 것부터): [{'hwnd','title','exe'(소문자 전체 경로),'cls','minimized','z'}]. 윈도우가 아니면 []."""
    if not IS_WIN:
        return []
    try:
        a = _api()
        mine = os.getpid()
        out = []

        def cb(hwnd, _lp):
            try:
                if not hwnd or not _is_app_window(a, hwnd):
                    return True
                n = a.user32.GetWindowTextLengthW(hwnd)
                if n <= 0:
                    return True
                cls = _text(a.user32.GetClassNameW, hwnd, 256)
                if cls.lower() in SHELL_CLASSES:
                    return True
                pid = a.wt.DWORD(0)
                a.user32.GetWindowThreadProcessId(hwnd, a.ct.byref(pid))
                if pid.value == mine:                       # 이 위젯 자신의 창(설정창 등)은 제외
                    return True
                title = _text(a.user32.GetWindowTextW, hwnd, n + 1)
                out.append({"hwnd": int(hwnd), "title": title, "exe": _exe_of_pid(a, pid.value), "cls": cls,
                            "minimized": bool(a.user32.IsIconic(hwnd)), "z": len(out)})
            except Exception:                               # noqa: BLE001  (창 하나가 이상해도 나머지는 계속)
                pass
            return True
        proc = a.WNDENUMPROC(cb)
        a.user32.EnumWindows(proc, 0)
        return out
    except Exception as exc:                                # noqa: BLE001
        print("열린 창 목록 읽기 실패:", exc)
        return []


def foreground_hwnd():
    if not IS_WIN:
        return 0
    try:
        return int(_api().user32.GetForegroundWindow() or 0)
    except Exception:                                       # noqa: BLE001
        return 0


_err_seen = set()


def _report(where, exc):
    """같은 오류는 한 번만 widget.log 에 남겨요 (조용히 삼켜서 원인을 못 찾는 일이 없게)."""
    key = (where, type(exc).__name__, str(exc)[:80])
    if key not in _err_seen and len(_err_seen) < 20:
        _err_seen.add(key)
        print(f"독: {where} 읽기 오류:", exc)


def fg_info(dock_hwnd=0, with_exe=True):
    """앞에 있는 창이 어떤 창인지 (판정·기록·진단용). 창 제목은 담지 않아요. 못 읽으면 {}.
    {'hwnd','cls','exe','zoomed','rect'(왼쪽,위,오른쪽,아래),'monitor'(같은 모양 또는 None),'same_monitor'(독과 같은 모니터),
     'mine'(이 위젯 자신의 창),'shell'(바탕화면·작업 표시줄 같은 셸 창)}"""
    if not IS_WIN:
        return {}
    try:
        a = _api()
        fg = a.user32.GetForegroundWindow()
        if not fg:
            return {}
        pid = a.wt.DWORD(0)
        a.user32.GetWindowThreadProcessId(fg, a.ct.byref(pid))
        cls = _text(a.user32.GetClassNameW, fg, 256)
        mon = a.user32.MonitorFromWindow(fg, 2)
        rect = a.RECT()
        a.user32.GetWindowRect(fg, a.ct.byref(rect))
        mrect = None
        mi = a.MONITORINFO()
        mi.cbSize = a.ct.sizeof(a.MONITORINFO)
        if mon and a.user32.GetMonitorInfoW(mon, a.ct.byref(mi)):
            m = mi.rcMonitor
            mrect = (m.left, m.top, m.right, m.bottom)
        return {"hwnd": int(fg), "cls": cls, "exe": _exe_of_pid(a, pid.value) if with_exe else "",
                "zoomed": bool(a.user32.IsZoomed(fg)), "rect": (rect.left, rect.top, rect.right, rect.bottom), "monitor": mrect,
                "same_monitor": (not dock_hwnd) or a.user32.MonitorFromWindow(dock_hwnd, 2) == mon,
                "mine": pid.value == os.getpid(), "shell": cls.lower() in SHELL_CLASSES}
    except Exception as exc:                                # noqa: BLE001
        _report("앞 창 정보", exc)
        return {}


def covering_from(info, dock_hwnd=0):
    """fg_info 결과로 '앞 창이 독이 있는 모니터를 꽉 채웠는가'를 정해요 (최대화이거나, 창이 모니터 전체를 덮을 때).
    이 위젯 자신의 창·바탕화면·작업 표시줄·다른 모니터의 창은 제외해요."""
    if not info or (dock_hwnd and info["hwnd"] == int(dock_hwnd)) or info["mine"] or info["shell"] or not info["same_monitor"]:
        return False
    if info["zoomed"]:
        return True
    r, m = info["rect"], info["monitor"]
    return bool(m) and r[0] <= m[0] and r[1] <= m[1] and r[2] >= m[2] and r[3] >= m[3]


def fg_covering(dock_hwnd=0, tiled=True):
    """앞에 있는 창이 독이 있는 모니터를 꽉 채웠는가 (최대화 또는 전체 화면). 바탕화면·작업 표시줄·이 위젯 자신은 제외해요. 윈도우에서 앞 창을 못 읽으면 None."""
    if not IS_WIN:
        return False
    info = fg_info(dock_hwnd, with_exe=False)
    if not info:
        return None                                         # 못 읽음 (호출하는 쪽이 지난 판정을 그대로 둘 수 있게)
    if str(info.get("cls", "")).lower() in TRANSIENT_CLASSES:
        return None                                         # 창 전환 중 잠깐 앞에 오는 시스템 창: 지난 판정을 그대로 둬요
    if covering_from(info, dock_hwnd):
        return True
    if info.get("mine"):
        return False
    if not info.get("same_monitor"):
        # 앞 창이 다른 모니터에 있어요 (다른 모니터 창을 누르거나 창을 그쪽으로 끄는 중). 이때도 독이 있는 모니터는
        # 앞 창이 아니라 '그 모니터에 보이는 창들'로 따로 판정해요. 그러지 않으면 전체 화면 창이 그대로 있는데도 독이 올라와요.
        return monitor_covered(dock_monitor_rect(dock_hwnd), tiled)
    if info.get("shell") or not info.get("monitor"):
        return False
    if not tiled:
        return False
    return tiled_covering(info["hwnd"], info["monitor"])               # 창 둘 이상을 좌우·상하로 붙여 화면을 채운 경우


def dock_monitor_rect(dock_hwnd):
    """독 창이 있는 모니터의 (왼,위,오른,아래). 못 읽으면 None."""
    if not IS_WIN or not dock_hwnd:
        return None
    try:
        info = _monitor_of(_api(), dock_hwnd)
        return info[1] if info else None
    except Exception as exc:                                # noqa: BLE001
        _report("독 모니터", exc)
        return None


def rect_covers(r, mon, slack=2):
    """창 사각형 r 이 모니터 mon 을 (slack px 이내로) 모두 덮는가."""
    return r[0] <= mon[0] + slack and r[1] <= mon[1] + slack and r[2] >= mon[2] - slack and r[3] >= mon[3] - slack


def covered_verdict(wins, mon, tiled=True, min_frac=0.97):
    """모니터 mon 위의 보이는 보통 창들 wins = [(사각형, 최대화 여부)] 이 모니터를 덮었는가.
    하나라도 최대화돼 있거나 모니터 전체를 덮으면 True, 아니면 (tiled 일 때) 창 둘 이상이 합쳐서 min_frac 이상 덮으면 True."""
    if not wins or not mon:
        return False
    if any(z or rect_covers(r, mon) for r, z in wins):
        return True
    return bool(tiled) and len(wins) >= 2 and tile_cover_fraction([r for r, _z in wins], mon) >= min_frac


def monitor_covered(mon, tiled=True):
    """그 모니터에 지금 보이는 창(최소화·가려진 창·셸 창·이 위젯 자신 제외)이 화면을 덮고 있는가. 앞 창이 어느 모니터에 있든 상관없이 모니터마다 따로 봐요."""
    if not IS_WIN or not mon:
        return False
    try:
        a = _api()
        wins = []

        def cb(hwnd, _lp):
            try:
                if not hwnd or not _is_app_window(a, hwnd) or a.user32.IsIconic(hwnd):
                    return True
                if _text(a.user32.GetClassNameW, hwnd, 256).lower() in SHELL_CLASSES:
                    return True
                pid = a.wt.DWORD(0)
                a.user32.GetWindowThreadProcessId(hwnd, a.ct.byref(pid))
                if pid.value == os.getpid():
                    return True
                rc = a.RECT()
                a.user32.GetWindowRect(hwnd, a.ct.byref(rc))
                cx, cy = (rc.left + rc.right) // 2, (rc.top + rc.bottom) // 2
                if mon[0] <= cx < mon[2] and mon[1] <= cy < mon[3]:
                    wins.append(((rc.left, rc.top, rc.right, rc.bottom), bool(a.user32.IsZoomed(hwnd))))
            except Exception:                                    # noqa: BLE001
                pass
            return True
        a.user32.EnumWindows(a.WNDENUMPROC(cb), None)
        return covered_verdict(wins, mon, tiled)
    except Exception as exc:                                     # noqa: BLE001
        _report("모니터 덮임 판정", exc)
        return False


def tile_union_covers(rects, mon, bottom_slack=56, tol=14, grid=(24, 14), min_frac=0.97):
    """창 사각형들(왼,위,오른,아래)이 모니터(왼,위,오른,아래)를 거의 빈틈 없이 덮는가 (격자 점의 min_frac 이상이 어느 창 안이면 덮은 것).
    아래쪽 bottom_slack 은 작업 표시줄 자리라 봐줘요. 창 사이의 좁은 틈·보이지 않는 창 테두리 때문에 판정이 빗나가지 않게 약간 넉넉히 잡아요."""
    return tile_cover_fraction(rects, mon, bottom_slack, tol, grid) >= min_frac


def tile_cover_fraction(rects, mon, bottom_slack=56, tol=14, grid=(24, 14)):
    """덮인 격자 점의 비율 (0~1)."""
    if not rects or not mon:
        return 0.0
    l, t, r, b = mon
    b2 = b - bottom_slack
    gx, gy = grid
    inflated = [(x0 - tol, y0 - tol, x1 + tol, y1 + tol) for x0, y0, x1, y1 in rects]
    hit = 0
    for i in range(gx):
        px = l + 4 + (r - l - 8) * i / (gx - 1)
        for j in range(gy):
            py = t + 4 + (b2 - t - 8) * j / (gy - 1)
            if any(x0 <= px <= x1 and y0 <= py <= y1 for x0, y0, x1, y1 in inflated):
                hit += 1
    return hit / float(gx * gy)


_last_tile_note = None


def tiled_covering(fg_hwnd, mon):
    """보이는 보통 창들(최소화 제외, 앞 창 포함)이 이 모니터를 함께 덮고 있는가. 창이 2개 이상일 때만 의미가 있어요."""
    try:
        a = _api()
        rects = []

        def cb(hwnd, _lp):
            try:
                if not hwnd or not _is_app_window(a, hwnd) or a.user32.IsIconic(hwnd):
                    return True
                cls = _text(a.user32.GetClassNameW, hwnd, 256)
                if cls.lower() in SHELL_CLASSES:
                    return True
                pid = a.wt.DWORD(0)
                a.user32.GetWindowThreadProcessId(hwnd, a.ct.byref(pid))
                if pid.value == os.getpid():
                    return True
                rc = a.RECT()
                a.user32.GetWindowRect(hwnd, a.ct.byref(rc))
                cx, cy = (rc.left + rc.right) // 2, (rc.top + rc.bottom) // 2
                if not (mon[0] <= cx < mon[2] and mon[1] <= cy < mon[3]):
                    return True                                  # 다른 모니터의 창
                rects.append((rc.left, rc.top, rc.right, rc.bottom))
                if int(hwnd) == int(fg_hwnd):
                    nonlocal_fg.append(1)
            except Exception:                                    # noqa: BLE001
                pass
            return True
        nonlocal_fg = []
        proc = a.WNDENUMPROC(cb)
        a.user32.EnumWindows(proc, 0)
        if len(rects) < 2 or not nonlocal_fg:
            return False
        frac = tile_cover_fraction(rects, mon)
        global _last_tile_note
        note = (len(rects), round(frac, 2))
        if note != _last_tile_note:                              # 판정이 바뀔 만한 값일 때만 widget.log 에 남겨요 (붙인 창 판정을 나중에 확인할 수 있게)
            _last_tile_note = note
            print(f"독: 보이는 창 {len(rects)}개가 모니터를 덮은 비율 {frac:.0%} (97% 이상이면 '화면을 채움')")
        return frac >= 0.97
    except Exception as exc:                                     # noqa: BLE001
        _report("붙인 창 판정", exc)
        return False


def describe_fg(info):
    """fg_info 결과를 한 줄 글로 (widget.log·진단 출력용)."""
    if not info:
        return "앞 창 정보를 읽지 못함"
    r, m = info["rect"], info["monitor"]
    mon = f"{m[0]},{m[1]}~{m[2]},{m[3]}" if m else "읽지 못함"
    why = [n for n, on in (("이 위젯 자신의 창", info["mine"]), ("바탕화면·작업 표시줄 같은 셸 창", info["shell"]),
                           ("독과 다른 모니터 (독이 있는 모니터는 그 모니터의 창들로 따로 판정)", not info["same_monitor"])) if on]
    return (f"{ntpath.basename(info['exe']) or '(실행 파일 이름 없음)'} / 창 종류 {info['cls']} / 최대화 {'예' if info['zoomed'] else '아니오'}"
            f" / 창 {r[0]},{r[1]}~{r[2]},{r[3]} / 모니터 {mon}" + (" / 판정에서 제외: " + ", ".join(why) if why else ""))


def activate(hwnd):
    """그 창을 앞으로 가져와요 (최소화돼 있으면 되살려요). 성공하면 True."""
    if not IS_WIN or not hwnd:
        return False
    try:
        a = _api()
        if not a.user32.IsWindow(hwnd):
            return False
        if a.user32.IsIconic(hwnd):
            a.user32.ShowWindow(hwnd, SW_RESTORE)
        ok = bool(a.user32.SetForegroundWindow(hwnd))
        if not ok:                                          # 윈도우가 막으면 Alt 키를 한 번 눌렀다 뗀 것처럼 해서 허락을 받아요
            a.user32.keybd_event(0x12, 0, 0, 0)
            a.user32.keybd_event(0x12, 0, 2, 0)
            ok = bool(a.user32.SetForegroundWindow(hwnd))
        a.user32.BringWindowToTop(hwnd)
        return ok
    except Exception as exc:                                # noqa: BLE001
        print("창 앞으로 가져오기 실패:", exc)
        return False


def minimize(hwnd):
    if not IS_WIN or not hwnd:
        return False
    try:
        return bool(_api().user32.ShowWindow(hwnd, 6))      # SW_MINIMIZE
    except Exception:                                       # noqa: BLE001
        return False


def close_window(hwnd):
    """창에 '닫아 주세요'(WM_CLOSE)를 보내요. 저장 확인 창이 뜨는 프로그램은 그대로 물어봐요."""
    if not IS_WIN or not hwnd:
        return False
    try:
        return bool(_api().user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))
    except Exception:                                       # noqa: BLE001
        return False


# ───────────── 작업 표시줄 숨기기·되돌리기 ─────────────
_tb_atexit = []
_wa_saved = {}                                  # 모니터 → 원래 작업 영역 (left, top, right, bottom)
_wa_off = False                                 # True 면 작업 표시줄과 싸우지 않음 (작업 표시줄이 계속 다시 뜰 때)
_wa_off_at = 0.0                                # _wa_off 가 켜진 시각 (monotonic)
_hide_log = []                                  # 작업 표시줄을 다시 숨긴 시각들 (monotonic)
_grace_until = 0.0                              # 이 시각 전에 다시 숨긴 것은 '반복'으로 세지 않음 (트레이·윈도우 키로 잠깐 뜬 경우)
WA_LOOP_N, WA_LOOP_SEC = 3, 12.0                # 이 시간 안에 이만큼 다시 숨겼으면 '다시 뜨는 반복'으로 봄
WA_RETRY_SEC = 90.0                             # 반복 때문에 멈춘 뒤 이 시간이 지나면 한 번 더 숨겨 봐요 (일시적인 일이었을 수 있어서)
GRACE_SEC = 8.0
_ab_set_at = 0.0                                # 자동 숨기기를 마지막으로 켠 시각 (너무 자주 다시 켜지 않으려고)


def wa_disabled():
    """작업 표시줄이 계속 다시 떠서 숨기기를 멈춘 상태면 True (2초마다 다시 떠서 깜빡이는 반복을 끊으려고)."""
    return _wa_off


def note_user_event(sec=GRACE_SEC):
    """사용자가 트레이를 열거나 윈도우 키를 눌러서 작업 표시줄이 잠깐 뜨는 일이 있다는 표시. 그 직후에 다시 숨긴 것은 '계속 다시 뜸'으로 세지 않아요
    (예전에는 ^ 를 세 번 누르거나 윈도우 키를 세 번 누르면 '반복'으로 오해해서 숨기기를 멈추고 하단에 검은 띠가 남았어요)."""
    global _grace_until
    _grace_until = max(_grace_until, time.monotonic() + float(sec))


def work_area_gap():
    """작업 표시줄이 있는 모니터마다 (모니터 크기 - 작업 영역) 을 구해 가장 큰 값(px)을 돌려줘요. 0 이면 하단·상단에 빈 띠가 없어요. 못 읽으면 -1."""
    if not IS_WIN:
        return -1
    try:
        a = _api()
        worst, seen, any_ok = 0, set(), False
        for h in taskbar_windows():
            info = _monitor_of(a, h)
            if info is None or info[0] in seen:
                continue
            seen.add(info[0])
            any_ok = True
            _mon, full, work = info
            worst = max(worst, (full[2] - full[0]) - (work[2] - work[0]), (full[3] - full[1]) - (work[3] - work[1]))
        return worst if any_ok else -1
    except Exception as exc:                                # noqa: BLE001
        _report("작업 영역 확인", exc)
        return -1


def taskbar_windows():
    """작업 표시줄 창들의 핸들 (주 모니터 + 다른 모니터). 윈도우가 아니거나 못 찾으면 []."""
    if not IS_WIN:
        return []
    try:
        a = _api()
        found = []

        def cb(hwnd, _lp):
            try:
                if _text(a.user32.GetClassNameW, hwnd, 64).lower() in TASKBAR_CLASSES:
                    found.append(hwnd)
            except Exception:                               # noqa: BLE001
                pass
            return True
        a.user32.EnumWindows(a.WNDENUMPROC(cb), None)
        return found
    except Exception as exc:                                # noqa: BLE001
        _report("작업 표시줄 찾기", exc)
        return []


def _monitor_of(a, hwnd):
    """그 창이 있는 모니터의 (모니터 핸들, 전체 사각형, 작업 영역 사각형). 못 읽으면 None."""
    mon = a.user32.MonitorFromWindow(hwnd, MONITOR_NEAREST)
    if not mon:
        return None
    mi = a.MONITORINFO()
    mi.cbSize = a.ct.sizeof(mi)
    if not a.user32.GetMonitorInfoW(mon, a.ct.byref(mi)):
        return None
    m, w = mi.rcMonitor, mi.rcWork
    return mon, (m.left, m.top, m.right, m.bottom), (w.left, w.top, w.right, w.bottom)


def _set_work_area(a, rect):
    r = a.RECT()
    r.left, r.top, r.right, r.bottom = rect
    return bool(a.user32.SystemParametersInfoW(SPI_SETWORKAREA, 0, a.ct.byref(r), SPIF_SENDCHANGE))


def expand_work_area():
    """숨긴 작업 표시줄 자리까지 창이 쓰도록 각 모니터의 '작업 영역'(최대화한 창이 차지하는 범위)을 모니터 전체로 넓혀요.
    원래 작업 영역은 기억해 두었다가 restore_work_area 에서 되돌려요. 이 설정은 파일에 저장되지 않아서,
    위젯이 갑자기 꺼져도 윈도우를 다시 시작하거나 작업 표시줄이 다시 뜰 때 원래대로 돌아와요. 바꾼 모니터 수를 돌려줘요."""
    if not IS_WIN:
        return 0
    try:
        a = _api()
        changed = 0
        seen = set()
        for h in taskbar_windows():
            info = _monitor_of(a, h)
            if info is None or info[0] in seen:
                continue
            seen.add(info[0])
            mon, full, work = info
            if work == full:
                continue
            _wa_saved.setdefault(mon, work)
            if _set_work_area(a, full):
                changed += 1
        return changed
    except Exception as exc:                                # noqa: BLE001
        _report("작업 영역 넓히기", exc)
        return 0


def restore_work_area():
    """expand_work_area 로 넓힌 작업 영역을 원래대로 돌려요. 되돌린 모니터 수를 돌려줘요."""
    if not IS_WIN or not _wa_saved:
        return 0
    try:
        a = _api()
        changed = 0
        for mon, rect in list(_wa_saved.items()):
            if _set_work_area(a, rect):
                changed += 1
            _wa_saved.pop(mon, None)
        return changed
    except Exception as exc:                                # noqa: BLE001
        _report("작업 영역 되돌리기", exc)
        return 0


ABM_GETSTATE, ABM_SETSTATE, ABS_AUTOHIDE = 4, 10, 1
_ab_orig = [None]                               # 위젯이 바꾸기 전 작업 표시줄 상태 (None 이면 바꾸지 않은 것)


def _main_tray(a):
    for h in taskbar_windows():
        if _text(a.user32.GetClassNameW, h, 64).lower() == "shell_traywnd":
            return h
    return None


def taskbar_autohide(on):
    """작업 표시줄의 '자동으로 숨기기'를 켜거나(True) 원래대로 돌려요(False). 이 상태에서는 윈도우가 스스로 작업 영역을
    화면 전체로 두기 때문에 최대화한 창 아래의 검은 띠가 없어져요. 성공하면 True (윈도우가 아니거나 실패하면 False)."""
    global _ab_set_at
    if not IS_WIN:
        return False
    try:
        a = _api()
        h = _main_tray(a)
        if not h:
            return False
        d = a.APPBARDATA()
        d.cbSize = a.ct.sizeof(d)
        d.hWnd = h
        if on:
            st = int(a.shell32.SHAppBarMessage(ABM_GETSTATE, a.ct.byref(d)))
            if _ab_orig[0] is None:
                _ab_orig[0] = st
            if not st & ABS_AUTOHIDE:
                now = time.monotonic()
                if _ab_set_at and now - _ab_set_at < 30.0:       # 방금 켰는데 아직 반영이 안 된 것일 수 있어요: 너무 자주 다시 켜지 않아요
                    return True
                _ab_set_at = now
                d.lParam = st | ABS_AUTOHIDE
                a.shell32.SHAppBarMessage(ABM_SETSTATE, a.ct.byref(d))
            return True
        if _ab_orig[0] is None:
            return False
        st, _ab_orig[0] = _ab_orig[0], None
        _ab_set_at = 0.0                                     # 되돌렸으니 다음에 다시 켜는 것은 '반복'이 아니라 새 요청이에요
        d.lParam = st
        a.shell32.SHAppBarMessage(ABM_SETSTATE, a.ct.byref(d))
        return True
    except Exception as exc:                                # noqa: BLE001
        _report("작업 표시줄 자동 숨기기", exc)
        return False


def set_taskbar_visible(visible):
    """작업 표시줄을 보이게(True)/안 보이게(False) 해요. 바뀐 창의 개수를 돌려줘요.
    숨길 때는 그 자리도 창이 쓸 수 있게 작업 영역을 넓히고, 보이게 할 때는 작업 영역을 원래대로 돌려요.
    보일 때는 'SW_SHOWNA'(앞으로 나서지 않고 보이기)를 써서 지금 쓰던 창의 입력을 뺏지 않아요.
    숨길 때는 프로그램이 갑자기 꺼져도 되돌리도록 종료 때 한 번 더 보이게 하는 장치를 달아요."""
    if not IS_WIN:
        return 0
    try:
        a = _api()
        global _wa_off, _wa_off_at
        now = time.monotonic()
        if not visible and _wa_off and now - _wa_off_at >= WA_RETRY_SEC:
            _wa_off, _wa_off_at = False, 0.0                # 멈춘 지 한참 지났어요: 일시적인 일이었을 수 있으니 한 번 더 숨겨 봐요
            del _hide_log[:]
        changed = 0
        for h in taskbar_windows():
            shown = bool(a.user32.IsWindowVisible(h))
            if visible and not shown:
                a.user32.ShowWindow(h, SW_SHOWNA)
                changed += 1
            elif not visible and shown and not _wa_off:     # 계속 다시 떠서 멈춘 동안에는 다시 숨기지 않아요 (깜빡임 방지)
                a.user32.ShowWindow(h, SW_HIDE)
                changed += 1
        if visible:
            _wa_off, _wa_off_at = False, 0.0
            del _hide_log[:]
            taskbar_autohide(False)
            restore_work_area()
        else:
            auto = False
            if not _wa_off:
                auto = taskbar_autohide(True)
                if changed and now >= _grace_until:         # 트레이·윈도우 키 때문에 잠깐 뜬 것은 세지 않아요
                    _hide_log.append(now)
                    _hide_log[:] = [t for t in _hide_log if now - t <= WA_LOOP_SEC]
                    if len(_hide_log) >= WA_LOOP_N:
                        _wa_off, _wa_off_at = True, now     # 숨길 때마다 다시 뜬다 → 더 싸우지 않고 멈춰요
                        if not auto:                        # 자동 숨기기를 못 켰다면 하단에 띠가 남지 않도록 작업 표시줄을 보이게 되돌려요
                            restore_work_area()
                            for h in taskbar_windows():
                                if not a.user32.IsWindowVisible(h):
                                    a.user32.ShowWindow(h, SW_SHOWNA)
                        # 자동 숨기기가 켜져 있다면 그대로 둬요: 그 상태에서는 윈도우가 작업 영역을 화면 전체로 두기 때문에 띠가 생기지 않아요
            if not _wa_off:
                expand_work_area()                          # 작업 영역이 줄어 있으면 (자동 숨기기 여부와 상관없이) 2초 점검 때마다 모니터 전체로 넓혀요
            if not _tb_atexit:
                _tb_atexit.append(True)
                atexit.register(set_taskbar_visible, True)
        return changed
    except Exception as exc:                                # noqa: BLE001
        _report("작업 표시줄 숨기기", exc)
        return 0


def capture(hwnd, max_w=480):
    """창의 모습을 QImage 로 (최소화된 창·읽기 실패는 None). 백그라운드 스레드에서 불러도 돼요."""
    if not IS_WIN or not hwnd:
        return None
    a = _api()
    ct = a.ct
    try:
        if not a.user32.IsWindow(hwnd) or a.user32.IsIconic(hwnd):
            return None
        rect = a.RECT()
        if not a.user32.GetWindowRect(hwnd, ct.byref(rect)):
            return None
        w, h = rect.right - rect.left, rect.bottom - rect.top
        if w < 8 or h < 8 or w * h > 16_000_000:
            return None
    except Exception:                                       # noqa: BLE001
        return None
    screen_dc = mem = bmp = old = None
    try:
        screen_dc = a.user32.GetDC(None)
        mem = a.gdi32.CreateCompatibleDC(screen_dc)
        bmp = a.gdi32.CreateCompatibleBitmap(screen_dc, w, h)
        if not (screen_dc and mem and bmp):
            return None
        old = a.gdi32.SelectObject(mem, bmp)
        if not a.user32.PrintWindow(hwnd, mem, PW_RENDERFULLCONTENT):
            return None
        a.gdi32.SelectObject(mem, old)                      # 비트맵을 읽으려면 DC 에서 빼 둬야 해요
        old = None
        bi = a.BITMAPINFO()
        bi.bmiHeader.biSize = ct.sizeof(a.BITMAPINFOHEADER)
        bi.bmiHeader.biWidth, bi.bmiHeader.biHeight = w, -h  # 위에서 아래로
        bi.bmiHeader.biPlanes, bi.bmiHeader.biBitCount, bi.bmiHeader.biCompression = 1, 32, 0
        buf = (ct.c_ubyte * (w * h * 4))()
        if not a.gdi32.GetDIBits(screen_dc, bmp, 0, h, buf, ct.byref(bi), 0):
            return None
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage
        raw = bytes(buf)                                    # 복사본을 변수에 잡아 둬서 QImage 가 읽는 동안 사라지지 않게 해요
        img = QImage(raw, w, h, w * 4, QImage.Format_RGB32).copy()
        if img.width() > max_w:
            img = img.scaledToWidth(max_w, Qt.SmoothTransformation)
        return None if img.isNull() else img
    except Exception as exc:                                # noqa: BLE001
        print("창 사진 읽기 실패:", exc)
        return None
    finally:
        try:
            if old and mem:
                a.gdi32.SelectObject(mem, old)
            if bmp:
                a.gdi32.DeleteObject(bmp)
            if mem:
                a.gdi32.DeleteDC(mem)
            if screen_dc:
                a.user32.ReleaseDC(None, screen_dc)
        except Exception:                                   # noqa: BLE001
            pass


def shell_launch(path, args="", background=False):
    """프로그램·바로가기·주소를 실행해요. background=True 면 '최소화된 채로, 앞으로 나오지 않게' 요청해요 (프로그램이 따라 주면 뒤에서만 열려요)."""
    if not path:
        return False
    if IS_WIN:
        try:
            a = _api()
            r = a.shell32.ShellExecuteW(None, "open", str(path), (str(args) or None), None, SW_SHOWMINNOACTIVE if background else 1)
            return int(r or 0) > 32
        except Exception as exc:                            # noqa: BLE001
            print("실행 실패:", path, exc)
            return False
    try:
        import subprocess
        subprocess.Popen([str(path)] + (str(args).split() if args else []))
        return True
    except Exception:                                       # noqa: BLE001
        return False


def downloads_dir():
    if IS_WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                v = os.path.expandvars(winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
            if os.path.isdir(v):
                return v
        except Exception:                                   # noqa: BLE001
            pass
    return os.path.join(os.path.expanduser("~"), "Downloads")


def recent_files(folder, n=6):
    """폴더의 최근 파일 n 개 (받는 중인 파일·숨김·임시 파일 제외): [{'name','path','mtime'}] 최근 것부터."""
    found = []
    try:
        with os.scandir(folder) as it:
            for e in it:
                try:
                    low = e.name.lower()
                    if e.name.startswith((".", "~$")) or low == "desktop.ini" or low.endswith(PARTIAL_EXT) or not e.is_file():
                        continue
                    found.append((e.stat().st_mtime, e.name, e.path))
                except OSError:
                    continue
    except OSError:
        return []
    found.sort(reverse=True)
    return [{"name": nm, "path": pth, "mtime": mt} for mt, nm, pth in found[:max(0, int(n))]]


_TARGETS = {}


def target_of(entry):
    """독 항목이 실제로 실행하는 프로그램: (실행 파일 경로(소문자), 실행 인수). 바로가기(.lnk)는 안을 읽어요. 못 찾으면 ('', 인수)."""
    key = (entry["path"], entry.get("args", ""))
    hit = _TARGETS.get(key)
    if hit is not None:
        return hit
    path, args = entry["path"], entry.get("args", "")
    low = path.lower()
    exe = ""
    try:
        if low.endswith(".lnk"):
            from common import read_lnk_fields
            from PySide6.QtCore import QFileInfo
            exe = QFileInfo(path).symLinkTarget() or ""
            args = args or read_lnk_fields(path).get("args", "")
        elif low.endswith((".exe", ".com")) or ("." not in os.path.basename(path) and not low.startswith(("http", "ms-"))):
            exe = path if os.path.isabs(path) and os.path.exists(path) else (shutil.which(path) or "")
    except Exception:                                       # noqa: BLE001
        exe = ""
    res = (exe.replace("/", "\\").lower() if IS_WIN else exe.lower(), args)
    if len(_TARGETS) > 200:
        _TARGETS.clear()
    _TARGETS[key] = res
    return res


def forget_targets():
    _TARGETS.clear()


# ───────────────────────── 큰 아이콘 읽기 (독 아이콘을 또렷하게) ─────────────────────────
def extract_icon(path, index, px):
    """프로그램·아이콘 파일 안의 아이콘을 px 크기로 직접 읽어요 (최대 256). 윈도우가 아니거나 실패하면 None.
    보통 파일 아이콘 호출은 32~48 크기만 주는데, 이쪽은 파일에 들어 있는 큰 그림(256)을 그대로 꺼내서 독에서 키워도 덜 흐려져요."""
    if not IS_WIN or not path:
        return None
    a = _api()
    ct, wt = a.ct, a.wt
    u, g = a.user32, a.gdi32
    h = None
    try:
        class ICONINFO(ct.Structure):
            _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD), ("hbmMask", ct.c_void_p), ("hbmColor", ct.c_void_p)]

        class BITMAP(ct.Structure):
            _fields_ = [("bmType", ct.c_long), ("bmWidth", ct.c_long), ("bmHeight", ct.c_long), ("bmWidthBytes", ct.c_long),
                        ("bmPlanes", wt.WORD), ("bmBitsPixel", wt.WORD), ("bmBits", ct.c_void_p)]

        px = max(16, min(256, int(px)))
        u.PrivateExtractIconsW.argtypes = [wt.LPCWSTR, ct.c_int, ct.c_int, ct.c_int, ct.POINTER(ct.c_void_p), ct.POINTER(ct.c_uint), ct.c_uint, ct.c_uint]
        u.PrivateExtractIconsW.restype = ct.c_uint
        u.GetIconInfo.argtypes, u.GetIconInfo.restype = [ct.c_void_p, ct.POINTER(ICONINFO)], wt.BOOL
        u.DestroyIcon.argtypes, u.DestroyIcon.restype = [ct.c_void_p], wt.BOOL
        g.GetObjectW.argtypes, g.GetObjectW.restype = [ct.c_void_p, ct.c_int, ct.c_void_p], ct.c_int
        hs, ids = (ct.c_void_p * 1)(), (ct.c_uint * 1)()
        n = u.PrivateExtractIconsW(path, int(index), px, px, hs, ids, 1, 0)
        if n in (0, 0xFFFFFFFF) or not hs[0]:
            return None
        h = hs[0]
        ii = ICONINFO()
        if not u.GetIconInfo(h, ct.byref(ii)) or not ii.hbmColor:
            return None
        bm = BITMAP()
        g.GetObjectW(ii.hbmColor, ct.sizeof(bm), ct.byref(bm))
        w, hh = int(bm.bmWidth), int(bm.bmHeight)
        if w < 8 or hh < 8 or w > 512 or hh > 512:
            return None
        dc = u.GetDC(None)
        try:
            def dib(bitmap):
                bi = a.BITMAPINFO()
                bi.bmiHeader.biSize = ct.sizeof(a.BITMAPINFOHEADER)
                bi.bmiHeader.biWidth, bi.bmiHeader.biHeight = w, -hh
                bi.bmiHeader.biPlanes, bi.bmiHeader.biBitCount, bi.bmiHeader.biCompression = 1, 32, 0
                buf = (ct.c_ubyte * (w * hh * 4))()
                if not g.GetDIBits(dc, bitmap, 0, hh, buf, ct.byref(bi), 0):
                    return None
                return bytearray(buf)
            col = dib(ii.hbmColor)
            if col is None:
                return None
            if not any(col[3::4]):                          # 투명도 정보가 없는 옛날 아이콘: 마스크 그림으로 투명한 곳을 정해요
                mask = dib(ii.hbmMask) if ii.hbmMask else None
                for i in range(0, w * hh * 4, 4):
                    col[i + 3] = 0 if (mask is not None and mask[i] > 127) else 255
        finally:
            u.ReleaseDC(None, dc)
        from PySide6.QtGui import QImage
        raw = bytes(col)
        img = QImage(raw, w, hh, w * 4, QImage.Format_ARGB32).copy()
        return None if img.isNull() else img
    except Exception as exc:                                # noqa: BLE001
        _report("큰 아이콘 읽기", exc)
        return None
    finally:
        try:
            if h:
                u.DestroyIcon(h)
        except Exception:                                   # noqa: BLE001
            pass


# ───────────────────────── 윈도우 키 (시작 메뉴 대신 독 검색) ─────────────────────────
class WinTap:
    """윈도우 키 판단 부분 (윈도우 호출 없음, 그래서 시험할 수 있어요). Win+E · Win+D · Win+L 처럼 다른 키와 함께 누른 경우는 건드리지 않아요.
    feed() 가 돌려주는 값: "down"(윈도우 키를 누름) · "cancel"(누르고 있는 동안 다른 키가 눌림 = 조합) · "tap"(다른 키 없이 뗌) · "up"(조합 뒤에 뗌) · None."""

    def __init__(self):
        self.win, self.clean = False, False

    def feed(self, vk, down):
        if vk in (VK_LWIN, VK_RWIN):
            if down:
                if not self.win:
                    self.win, self.clean = True, True
                    return "down"
                return None
            if self.win:
                self.win = False
                was, self.clean = self.clean, False
                return "tap" if was else "up"
            return None
        if down and self.win and self.clean:
            self.clean = False
            return "cancel"
        return None


class KeyWatch(WinTap):
    """WinTap 에 ` 키 판단을 더한 것. feed2(vk, down, use_bt) → (동작, 막기).
    동작: "win_down" · "win_cancel" · "win_tap" · "win_up" (윈도우 키) / "bt_down" · "bt_up" (` 키) / None.
    ` 는 Shift·Ctrl·Alt·윈도우 키와 함께 누르면 건드리지 않아요 (Shift+` = ~ 는 그대로 입력돼요). 막기=True 면 그 키 입력은 다른 프로그램에 가지 않아요."""
    MODS = (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, VK_LWIN, VK_RWIN)

    def __init__(self):
        super().__init__()
        self.mods, self.bt_eat = set(), False

    def feed2(self, vk, down, use_bt=True):
        r = self.feed(vk, down)
        held = set(self.mods)
        if vk in self.MODS:
            (self.mods.add if down else self.mods.discard)(vk)
        if vk == VK_BACKTICK and use_bt:
            if down:
                if self.bt_eat:
                    return None, True                      # 계속 누르고 있는 동안의 반복 입력은 한 번만 동작
                if held:
                    return ("win_" + r if r else None), False      # 윈도우 키를 누른 채 ` 를 누르면 조합이라 길게 누르기를 취소
                self.bt_eat = True
                return "bt_down", True
            if self.bt_eat:
                self.bt_eat = False
                return "bt_up", True
            return None, False
        return ("win_" + r if r else None), False


_hook = {}                                                  # 훅 핸들과 콜백 (파이썬이 지워 버리지 않게 붙잡아 둬요)


_opts = {"win": True, "bt": True}


def set_key_options(win=True, backtick=True):
    """훅이 켜진 채로 두 기능(윈도우 키 → 검색창, ` 키 → 위젯 열기·닫기)을 따로 켜고 끄는 값."""
    _opts["win"], _opts["bt"] = bool(win), bool(backtick)


def type_backtick():
    """짧게 눌러서 가로챈 ` 키를, 원래 입력되어야 했던 글자로 대신 눌러 줘요 (훅이 이 입력은 무시해요)."""
    if not IS_WIN:
        return False
    try:
        u = _api().user32
        u.keybd_event(0, 0x29, 0x0008, KEY_TAG)                     # KEYEVENTF_SCANCODE · ` 키의 스캔 코드
        u.keybd_event(0, 0x29, 0x0008 | KEYEVENTF_KEYUP, KEY_TAG)
        return True
    except Exception as exc:                                # noqa: BLE001
        _report("` 키 되살리기", exc)
        return False


def install_key_hook(on_win, on_backtick=None):                 # on_win("down"|"cancel"|"tap"|"up"), on_backtick(True)=눌림, on_backtick(False)=뗌
    """윈도우 키: 시작 메뉴는 열리지 않게 하고 on_win(상태)만 불러요 (길게 누르는지는 부르는 쪽이 재요). ` 키 단독 입력은 on_backtick() 을 부르고 그 키는 막아요. 성공하면 True.
    키를 기록하지 않고, 윈도우 키·` 키 여부와 '다른 키가 눌렸는지'만 봐요. 콜백은 빨리 끝나야 해요 (오래 걸리면 윈도우가 훅을 건너뛰어요)."""
    if not IS_WIN or _hook:
        return bool(_hook)
    try:
        a = _api()
        u, tap = a.user32, KeyWatch()

        def proc(n, wparam, lparam):
            try:
                if n == HC_ACTION:
                    k = a.ct.cast(lparam, a.ct.POINTER(a.KBDLLHOOKSTRUCT)).contents
                    if k.dwExtraInfo != KEY_TAG:
                        down = wparam in (0x100, 0x104)
                        if down or wparam in (0x101, 0x105):
                            act, eat = tap.feed2(int(k.vkCode), down, _opts["bt"] and on_backtick is not None)
                            if act and act.startswith("win_") and _opts["win"]:
                                if act == "win_tap":
                                    u.keybd_event(VK_MASK, 0, 0, KEY_TAG)
                                    u.keybd_event(VK_MASK, 0, KEYEVENTF_KEYUP, KEY_TAG)
                                on_win(act[4:])                                   # "down" · "cancel"(다른 키가 눌림) · "tap"(다른 키 없이 뗌) · "up"(조합 뒤에 뗌)
                            elif act in ("bt_down", "bt_up"):
                                on_backtick(act == "bt_down")
                            if eat:
                                return 1
            except Exception as exc:                        # noqa: BLE001
                _report("윈도우 키 훅", exc)
            return u.CallNextHookEx(None, n, wparam, lparam)

        cb = a.HOOKPROC(proc)
        h = u.SetWindowsHookExW(WH_KEYBOARD_LL, cb, a.kernel32.GetModuleHandleW(None), 0)
        if not h:
            return False
        _hook.update(h=h, cb=cb)
        atexit.register(remove_key_hook)
        return True
    except Exception as exc:                                # noqa: BLE001
        _report("윈도우 키 훅 설치", exc)
        return False


def remove_key_hook():
    if not _hook:
        return
    h = _hook.pop("h", None)
    _hook.clear()
    try:
        if h and IS_WIN:
            _api().user32.UnhookWindowsHookEx(h)
    except Exception as exc:                                # noqa: BLE001
        _report("윈도우 키 훅 해제", exc)


# ───────────────────────── 트레이(숨겨진 아이콘) 열기 ─────────────────────────
def foreground_class():
    """앞 창의 창 종류 이름 (못 읽으면 빈 글자)."""
    if not IS_WIN:
        return ""
    try:
        a = _api()
        fg = a.user32.GetForegroundWindow()
        return _text(a.user32.GetClassNameW, fg, 256) if fg else ""
    except Exception as exc:                                # noqa: BLE001
        _report("앞 창 종류", exc)
        return ""


def _tap_keys(vks):
    u = _api().user32
    for vk in vks:
        u.keybd_event(vk, 0, 0, KEY_TAG)
    for vk in reversed(vks):
        u.keybd_event(vk, 0, KEYEVENTF_KEYUP, KEY_TAG)


def send_win_b():
    """Win+B (알림 영역으로 이동). 이 위젯의 키 가로채기는 이 입력을 무시해요."""
    if not IS_WIN:
        return False
    try:
        _tap_keys([VK_LWIN, 0x42])
        return True
    except Exception as exc:                                # noqa: BLE001
        _report("Win+B", exc)
        return False


def press_enter():
    if not IS_WIN:
        return False
    try:
        _tap_keys([0x0D])
        return True
    except Exception as exc:                                # noqa: BLE001
        _report("Enter", exc)
        return False


TRAY_FLYOUT_CLASSES = ("toplevelwindowforoverflowxamlisland", "notifyiconoverflowwindow")      # 윈도우 11 · 윈도우 10 의 '숨겨진 아이콘' 창
SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0004, 0x0010


def find_tray_flyout():
    """지금 열려 있는 '숨겨진 아이콘' 창의 (hwnd, (왼,위,오른,아래)). 닫혀 있거나 못 찾으면 None. 화면에 보이는 것만 찾아요 (가려진·크기 없는 창 제외)."""
    if not IS_WIN:
        return None
    try:
        a = _api()
        found = []

        def cb(hwnd, _lp):
            try:
                if _text(a.user32.GetClassNameW, hwnd, 128).lower() not in TRAY_FLYOUT_CLASSES or not a.user32.IsWindowVisible(hwnd):
                    return True
                cloaked = a.wt.DWORD(0)
                if a.dwm.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, a.ct.byref(cloaked), 4) == 0 and cloaked.value:
                    return True
                rc = a.RECT()
                a.user32.GetWindowRect(hwnd, a.ct.byref(rc))
                if rc.right - rc.left >= 24 and rc.bottom - rc.top >= 24:
                    found.append((int(hwnd), (rc.left, rc.top, rc.right, rc.bottom)))
            except Exception:                               # noqa: BLE001
                pass
            return True
        a.user32.EnumWindows(a.WNDENUMPROC(cb), None)
        return found[0] if found else None
    except Exception as exc:                                # noqa: BLE001
        _report("숨겨진 아이콘 창 찾기", exc)
        return None


def move_window(hwnd, x, y):
    """창의 왼쪽 위를 (x, y) 로 옮겨요 (크기·앞뒤 순서·활성 상태는 그대로). 성공하면 True."""
    if not IS_WIN or not hwnd:
        return False
    try:
        return bool(_api().user32.SetWindowPos(hwnd, None, int(x), int(y), 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE))
    except Exception as exc:                                # noqa: BLE001
        _report("창 옮기기", exc)
        return False
