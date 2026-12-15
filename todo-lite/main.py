"""할 일 · 알림 (경량판, Windows 개인용)

- 트레이 아이콘을 누르면 할 일 목록이 열려요 (Ctrl+Alt+T 도 같아요). 오른쪽 클릭 메뉴에서 설정을 바꿔요.
- 할 일에 날짜·시간을 정해 두면 그 시간에 알림이 떠요. 매 정시에는 시각 알림이 떠요.
"""
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

import errlog  # noqa: E402
from common import BASE  # noqa: E402


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    from single import start_single
    single = start_single()                                   # 이미 떠 있으면 거기에 알리고 나는 끝내요
    if single is None:
        sys.exit(0)
    log = errlog.setup(BASE / "widget.log")
    try:
        import anim
        anim.setup(60)
        from lite_ctl import LiteController
        ctl = LiteController(app)
        single.again.connect(lambda: ctl.open_todo())          # 한 번 더 켜면 할 일 목록이 열려요
    except Exception as exc:                                  # noqa: BLE001
        log.error("시작 실패\n" + traceback.format_exc())
        QMessageBox.critical(None, "시작하지 못했어요", f"{type(exc).__name__}: {exc}\n\n자세한 내용은 아래 파일에 기록했어요:\n{BASE / 'widget.log'}")
        sys.exit(1)
    code = app.exec()
    single.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
