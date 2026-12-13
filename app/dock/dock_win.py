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

SHELL_CLASSES = {"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd", "windows.ui.core.corewindow",
                 "applicationframeinputsinkwindow", "xamlexplorerhostislandwindow", "multitaskingviewframe", "tooltips_class32"}
IGNORE_EXES = {"applicationframehost.exe", "textinputhost.exe", "searchhost.exe", "startmenuexperiencehost.exe",
               "shellexperiencehost.exe", "lockapp.exe"}
GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, GW_OWNER = -20, 0x80, 0x40000, 4
SW_RESTORE, SW_SHOWMINNOACTIVE = 9, 7
SW_HIDE, SW_SHOWNA = 0, 8
TASKBAR_CLASSES = ("shell_traywnd", "shell_secondarytraywnd")      # 주 모니터·다른 모니터의 작업 표시줄 창 종류
WM_CLOSE = 0x0010
PW_RENDERFULLCONTENT = 2
DWMWA_CLOAKED = 14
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
        u = self.user32 = c.WinDLL("user32", use_last_error=True)
        k = self.kernel32 = c.WinDLL("kernel32", use_last_error=True)
        g = self.gdi32 = c.WinDLL("gdi32", use_last_error=True)
        self.dwm = c.WinDLL("dwmapi", use_last_error=True)
        self.shell32 = c.WinDLL("shell32", use_last_error=True)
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
        u.PrintWindow.argtypes, u.PrintWindow.restype = [V, V, UI], B
        u.GetDC.argtypes, u.GetDC.restype = [V], V
        u.ReleaseDC.argtypes, u.ReleaseDC.restype = [V, V], I
        u.keybd_event.argtypes, u.keybd_event.restype = [wt.BYTE, wt.BYTE, wt.DWORD, c.c_size_t], None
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


def fg_covering(dock_hwnd=0):
    """앞에 있는 창이 독이 있는 모니터를 꽉 채웠는가 (최대화 또는 전체 화면). 바탕화면·작업 표시줄·이 위젯 자신은 제외해요."""
    if not IS_WIN:
        return False
    return covering_from(fg_info(dock_hwnd, with_exe=False), dock_hwnd)


def describe_fg(info):
    """fg_info 결과를 한 줄 글로 (widget.log·진단 출력용)."""
    if not info:
        return "앞 창 정보를 읽지 못함"
    r, m = info["rect"], info["monitor"]
    mon = f"{m[0]},{m[1]}~{m[2]},{m[3]}" if m else "읽지 못함"
    why = [n for n, on in (("이 위젯 자신의 창", info["mine"]), ("바탕화면·작업 표시줄 같은 셸 창", info["shell"]),
                           ("독과 다른 모니터", not info["same_monitor"])) if on]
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


def set_taskbar_visible(visible):
    """작업 표시줄을 보이게(True)/안 보이게(False) 해요. 바뀐 창의 개수를 돌려줘요.
    보일 때는 'SW_SHOWNA'(앞으로 나서지 않고 보이기)를 써서 지금 쓰던 창의 입력을 뺏지 않아요.
    숨길 때는 프로그램이 갑자기 꺼져도 되돌리도록 종료 때 한 번 더 보이게 하는 장치를 달아요."""
    if not IS_WIN:
        return 0
    try:
        a = _api()
        changed = 0
        for h in taskbar_windows():
            shown = bool(a.user32.IsWindowVisible(h))
            if visible and not shown:
                a.user32.ShowWindow(h, SW_SHOWNA)
                changed += 1
            elif not visible and shown:
                a.user32.ShowWindow(h, SW_HIDE)
                changed += 1
        if not visible and not _tb_atexit:
            _tb_atexit.append(True)
            atexit.register(set_taskbar_visible, True)
        return changed
    except Exception as exc:                                # noqa: BLE001
        _report("작업 표시줄 숨기기", exc)
        return 0


def capture(hwnd, max_w=360):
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
