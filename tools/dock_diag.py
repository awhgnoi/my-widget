"""독이 윈도우에서 맞게 동작하는지 확인하는 진단: 열린 창 목록, 앞에 있는 창이 화면을 꽉 채웠는지, 독에 넣은 프로그램과 열린 창이 어떻게 짝지어지는지,
창 미리보기 사진이 읽히는지, 다운로드 폴더를 보여 줘요. 창을 옮기거나 닫거나 실행하지 않고 읽기만 해요.
창 제목이 그대로 나오니, 결과를 복사해서 보내기 전에 개인 정보(메일 제목 등)가 있으면 지워 주세요."""
import os
import sys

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
    print(f"{mark} {os.path.basename(w['exe']) or '(경로 읽기 실패)':<24} {w['cls'][:28]:<28} {'최소화' if w['minimized'] else '      '}  {cut(w['title'])}")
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
        print(f"      실행 파일: {os.path.basename(exe) or '(찾지 못함)'}   인수: {cut(args, 40) or '(없음)'}   앱 창 방식: {M.is_app_kind(e, (exe, args))}")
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
