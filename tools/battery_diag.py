"""배터리가 들쭉날쭉 읽힐 때 원인을 찾는 진단: 30초 동안 3번, 각 기기가 어디서 읽히는지(윈도우 / 로지 수신기 / 에어팟 신호) 그대로 보여 줘요.
개인 정보(기기 이름·배터리 값)만 나오고 비밀번호나 주소는 나오지 않아요."""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ("core", "services", "views", "ui"):
    sys.path.insert(0, os.path.join(ROOT, "app", d))

import bluetooth                      # noqa: E402
import logi_battery                   # noqa: E402

print("배터리 진단 (결과를 전부 복사해서 보내 주세요)")
print("에어팟은 케이스 뚜껑을 연 채로, 키보드·마우스는 아무 키나 한 번 누르고 시작하세요.\n")
try:
    import airpods
    airpods.WATCHER.start(-85, 60)
    print("에어팟 신호 듣기:", airpods.WATCHER.status)
except Exception as exc:              # noqa: BLE001
    airpods = None
    print("에어팟 신호 듣기를 못 켰어요:", exc)

for rnd in range(1, 4):
    print(f"\n===== {rnd}번째 읽기 =====")
    try:
        win = bluetooth.fetch_battery(None)
        print("[윈도우가 배터리를 알려 주는 기기]", [(d["name"], d["battery"]) for d in win] or "없음")
    except Exception as exc:          # noqa: BLE001
        print("[윈도우 배터리] 실패:", exc)
    try:
        print("[윈도우에 등록된 기기 이름]", bluetooth.fetch_paired() or "없음")
    except Exception as exc:          # noqa: BLE001
        print("[등록된 기기] 실패:", exc)
    lines = []
    try:
        found = logi_battery.read_all(log=lines.append)
        print("[로지 수신기]", [(d["name"], d["battery"], d.get("feature")) for d in found] or "읽힌 기기 없음")
    except Exception as exc:          # noqa: BLE001
        found = []
        print("[로지 수신기] 실패:", exc)
    for ln in lines:
        print("   ", ln)
    if airpods is not None:
        r = airpods.WATCHER.latest(600)
        print("[에어팟 신호]", r if r else "아직 못 받음", "/ 상태:", airpods.WATCHER.status)
    if rnd < 3:
        time.sleep(12)
print("\n끝")
