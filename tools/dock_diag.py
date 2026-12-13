"""독이 윈도우에서 맞게 동작하는지 확인하는 진단: 열린 창 목록, 앞에 있는 창이 화면을 꽉 채웠는지, 독에 넣은 프로그램과 열린 창이 어떻게 짝지어지는지,
창 미리보기 사진이 읽히는지, 다운로드 폴더를 보여 줘요. 창을 옮기거나 닫거나 실행하지 않고 읽기만 해요.
창 제목이 그대로 나오니, 결과를 복사해서 보내기 전에 개인 정보(메일 제목 등)가 있으면 지워 주세요.
'작업 표시줄 점검' 구간은 숨길 수 있는 창이 몇 개이고 지금 보이는지 읽어요.
'앞 창 점검' 구간은 실행하고 5초 안에 점검할 창(예: 독이 안 내려가던 창)을 눌러 앞으로 가져오면, 그 창이 독의 '꽉 채운 창' 조건에 맞는지 보여 줘요.
맨 끝의 (실험) 구간은 브라우저 창이 스스로 밝히는 앱 식별 정보를 읽어 보는 시험이에요(읽기만 해요)."""
import faulthandler
import os
import sys
import time

faulthandler.enable()      # 윈도우 내부 호출이 갑자기 죽으면 어디서 죽었는지 글로 남겨요

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("core", "services", "views", "ui", "dock"):
    sys.path.insert(0, os.path.join(ROOT, "app", d))
os.chdir(ROOT)

import dock_model as M            # noqa: E402
import dock_store as S            # noqa: E402
import dock_win as W              # noqa: E402


def cut(text, n=44):
    text = str(text or "").replace("\n", " ")
    return text if len(text) <= n else text[:n - 1] + "…"


print("독 진단 (결과를 전부 복사해서 보내 주세요)")
print("창 제목이 그대로 나와요. 개인 정보가 보이면 지우고 보내 주세요.\n")
print("윈도우 여부:", W.IS_WIN)

wins = W.list_windows()
fg = W.foreground_hwnd()
print(f"\n===== 열린 창 {len(wins)}개 (앞에 있는 것부터) =====")
for w in wins:
    mark = "★" if w["hwnd"] == fg else " "
    kind = ""
    if M.exe_name(w["exe"]) in M.BROWSERS:
        kind = "   ← 일반 브라우저 창" if M.is_browser_title(w["title"]) else "   ← 앱 창으로 봄"
    print(f"{mark} {os.path.basename(w['exe']) or '(경로 읽기 실패)':<24} {w['cls'][:28]:<28} {'최소화' if w['minimized'] else '      '}  {cut(w['title'])}{kind}")
print("★ = 지금 앞에 있는 창 (이 진단을 실행한 검은 창이 보통 맨 앞이에요)")
print("앞에 있는 창이 화면을 꽉 채웠는가(독이 내려갈 조건):", W.fg_covering(0))

data = S.load()
if data is None:
    print("\ndock.json 이 아직 없어요 (위젯을 한 번 켜면 만들어져요).")
    data = M.DockData()
entries = data.apps + data.drawer
targets = {e["id"]: W.target_of(e) for e in entries}
by_id, extras = M.group_windows(entries, wins, targets)
print(f"\n===== 독 {len(data.apps)}개 + 서랍 {len(data.drawer)}개: 프로그램 ↔ 열린 창 짝짓기 =====")
for where, lst in (("독", data.apps), ("서랍", data.drawer)):
    for e in lst:
        exe, args = targets[e["id"]]
        mine = by_id.get(e["id"], [])
        print(f"[{where}] {cut(e['name'], 20)}  창 {len(mine)}개")
        real = M.real_exe(exe)
        shown = (os.path.basename(exe) or "(찾지 못함)") + (f" → {os.path.basename(real)} 로 짝지음" if real != exe.lower() else "")
        print(f"      실행 파일: {shown}   인수: {cut(args, 40) or '(없음)'}   앱 창 방식: {M.is_app_kind(e, (exe, args))}")
        if e.get("match"):
            print("      창 제목 키워드:", e["match"])
        for w in mine:
            print("      └", cut(w["title"], 50))
print(f"\n고정하지 않았지만 열려 있는 프로그램 {len(extras)}개 (독 오른쪽에 따로 보여요):")
for ex in extras:
    ignored = "  (독에서 무시하는 시스템 창)" if M.exe_name(ex["exe"]) in W.IGNORE_EXES else ""
    print(f"  {os.path.basename(ex['exe'])}: 창 {len(ex['windows'])}개{ignored}")
chrome_unmatched = [w for ex in extras for w in ex["windows"] if M.exe_name(w["exe"]) in M.BROWSERS]
if chrome_unmatched:
    print("\n※ 브라우저 창 중 어느 독 아이콘과도 짝지어지지 않은 것 (앱 창이면 dock.json 의 match 에 제목 키워드를 적어 주세요):")
    for w in chrome_unmatched:
        print("  ", cut(w["title"], 60))

print("\n===== 창 미리보기 사진 읽기 (처음 3개) =====")
for w in wins[:3]:
    img = W.capture(w["hwnd"])
    if img is None:
        print(f"  {cut(w['title'], 30)}: 읽지 못함 ({'최소화됨' if w['minimized'] else '실패'})")
        continue
    small = img.scaled(8, 8)
    total = sum(small.pixelColor(x, y).lightness() for x in range(8) for y in range(8)) / 64
    print(f"  {cut(w['title'], 30)}: {img.width()}x{img.height()}, 평균 밝기 {total:.0f}/255" + ("  ← 너무 어두우면 이 프로그램은 사진이 까맣게 나와요" if total < 6 else ""))

folder = W.downloads_dir()
files = W.recent_files(folder, 6)
print(f"\n===== 다운로드 폴더: {folder} =====")
for f in files:
    print("  ", cut(f["name"], 50))
if not files:
    print("   (최근 파일 없음)")


# ───────────── 앞 창 점검: 독이 '내려가야 하는 창'을 알아보는지 ─────────────
# 위의 "앞에 있는 창이 화면을 꽉 채웠는가"는 이 검은 창이 맨 앞일 때의 값이라 항상 아니오예요. 최대화한 창이 앞에 있을 때의 값을 직접 읽어 봐요 (읽기만 해요).
print("\n===== 앞 창 점검 (독이 내려가는 조건을 실제 창으로 확인) =====", flush=True)
print("지금부터 5초 안에, 점검할 창(예: 독이 안 내려가던 Claude 창)을 마우스로 눌러서 맨 앞으로 가져와 주세요.", flush=True)
for n in range(5, 0, -1):
    print(f"  {n}…", end="", flush=True)
    time.sleep(1)
print(flush=True)
info = W.fg_info(0)
print("앞 창:", W.describe_fg(info))
if info:
    r, m = info["rect"], info["monitor"]
    covers = bool(m) and r[0] <= m[0] and r[1] <= m[1] and r[2] >= m[2] and r[3] >= m[3]
    print("  최대화 상태:", "예" if info["zoomed"] else "아니오")
    print("  창이 모니터 전체(작업 표시줄 자리까지)를 덮음:", "예" if covers else "아니오")
print("독이 쓰는 판정(fg_covering):", W.fg_covering(0), "  (※ 독과 같은 모니터인지는 이 진단에서 확인할 수 없어요)")


# ───────────── 작업 표시줄 점검: 독이 숨길 수 있는 창이 몇 개이고 지금 보이는지 ─────────────
print("\n===== 작업 표시줄 점검 (읽기만 해요) =====", flush=True)
tbs = W.taskbar_windows()
print("작업 표시줄 창:", len(tbs), "개 (주 모니터 + 다른 모니터)")
if W.IS_WIN:
    for h in tbs:
        a = W._api()
        print(f"  창 종류 {W._text(a.user32.GetClassNameW, h, 64)} / 지금 {'보임' if a.user32.IsWindowVisible(h) else '숨겨짐'}")
        info = W._monitor_of(a, h)
        if info:
            _mon, full, work = info
            print(f"    모니터 전체 {full} / 창이 쓸 수 있는 영역(작업 영역) {work} / 아래로 비어 있는 높이 {full[3] - work[3]}px")
print("(위젯 설정 dock.hide_taskbar 가 켜져 있으면 독이 켜진 동안 이 창들을 숨기고, 끌 때 되돌려요.)")

# ───────────── (실험) 브라우저 창의 앱 식별 정보 ─────────────
# 크롬 앱 창은 제목이 아니라 '앱 ID'로 정확히 구분할 수 있는지 알아보는 읽기 전용 실험이에요. 위젯 본체에는 아직 넣지 않았어요.
print("\n===== (실험) 브라우저 창의 앱 식별 정보 (읽기만 해요) =====", flush=True)
import re


def window_props(hwnd):
    """창에 붙은 AppUserModelID 와 '다시 실행 명령'을 읽어요. 못 읽으면 ('', '')."""
    import ctypes
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    class PKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", ctypes.c_uint32)]

    class PVU(ctypes.Union):
        _fields_ = [("ptr", ctypes.c_void_p), ("raw", ctypes.c_ubyte * 16)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_uint16), ("r1", ctypes.c_uint16), ("r2", ctypes.c_uint16), ("r3", ctypes.c_uint16), ("u", PVU)]

    def guid(text):
        u = uuid.UUID(text)
        g = GUID()
        g.Data1, g.Data2, g.Data3 = u.time_low, u.time_mid, u.time_hi_version
        for i, b in enumerate(u.bytes[8:]):
            g.Data4[i] = b
        return g

    shell32 = ctypes.WinDLL("shell32")
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitialize.argtypes, ole32.CoInitialize.restype = [ctypes.c_void_p], ctypes.c_long
    ole32.PropVariantClear.argtypes, ole32.PropVariantClear.restype = [ctypes.POINTER(PROPVARIANT)], ctypes.c_long
    shell32.SHGetPropertyStoreForWindow.argtypes = [ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
    ole32.CoInitialize(None)
    iid = guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")        # IPropertyStore
    store = ctypes.c_void_p()
    if shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(iid), ctypes.byref(store)) != 0 or not store.value:
        return "", ""
    obj = ctypes.cast(store.value, ctypes.POINTER(ctypes.c_void_p))
    vt = ctypes.cast(obj[0], ctypes.POINTER(ctypes.c_void_p))
    get_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PKEY), ctypes.POINTER(PROPVARIANT))(vt[5])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])
    out = []
    try:
        for pid in (5, 2):                                       # 5 = AppUserModel.ID, 2 = AppUserModel.RelaunchCommand
            pk = PKEY()
            pk.fmtid, pk.pid = guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), pid
            pv = PROPVARIANT()
            text = ""
            if get_value(store, ctypes.byref(pk), ctypes.byref(pv)) == 0 and pv.vt == 31 and pv.u.ptr:   # 31 = 글자(VT_LPWSTR)
                text = ctypes.wstring_at(pv.u.ptr)
            ole32.PropVariantClear(ctypes.byref(pv))
            out.append(text)
    finally:
        release(store)
    return out[0], out[1]


try:
    ids = []
    for e in entries:
        exe, args = targets[e["id"]]
        m = re.search(r"--app-id=([a-z]{32})", args or "")
        if m:
            ids.append((e["name"], m.group(1)))
    print("독·서랍 항목이 가진 앱 ID (인수의 --app-id):")
    for name, aid in ids:
        print(f"  {cut(name, 16):<18} {aid}")
    if not ids:
        print("  (없음)")
    shown = 0
    for w in wins:
        if M.exe_name(w["exe"]) not in M.BROWSERS or shown >= 8:
            continue
        shown += 1
        print(f"  [{cut(w['title'], 22)}]", flush=True)
        try:
            aumid, relaunch = window_props(w["hwnd"])
        except Exception as exc:                                 # noqa: BLE001
            print("      읽기 실패:", exc)
            continue
        print("      앱 식별자(AppUserModelID):", cut(aumid, 110) or "(없음)")
        print("      다시 실행 명령:", cut(relaunch, 150) or "(없음)")
    if not shown:
        print("  (열려 있는 브라우저 창 없음)")
except Exception as exc:                                         # noqa: BLE001
    print("  읽기 실패:", exc)
