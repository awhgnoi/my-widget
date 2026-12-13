"""작업 표시줄 되돌리기 (위젯이 갑자기 꺼져서 작업 표시줄이 안 보일 때 실행해요).
이 도구는 작업 표시줄을 다시 보이게만 해요. 다른 것은 건드리지 않아요."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app", "dock"))
import dock_win as W            # noqa: E402

print("윈도우 여부:", W.IS_WIN)
wins = W.taskbar_windows()
print("작업 표시줄 창:", len(wins), "개")
n = W.set_taskbar_visible(True)
print("다시 보이게 한 창:", n, "개")
if not W.IS_WIN:
    print("윈도우가 아니라서 아무것도 하지 않았어요.")
elif not wins:
    print("작업 표시줄 창을 찾지 못했어요. 그래도 안 보이면 Ctrl+Shift+Esc → 작업 관리자 → '윈도우 탐색기' 우클릭 → 다시 시작을 해 주세요.")
