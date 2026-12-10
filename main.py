"""오른쪽 위젯 v3 (Windows 데스크톱 위젯, 개인용)

- 화면 맨 위의 띠(위젯 폭만큼)에 마우스를 대면 나타나고, 벗어나면 사라져요. 아래쪽 띠는 없어요.
- 위젯 세트는 하나예요. 박스 배치는 '위치 설정'에서 바꿔요.
- 박스는 격자(기본 가로 4 x 세로 11, 설정에서 바꿀 수 있어요)에 놓이고, 마우스 휠로 페이지를 넘겨요.
- 위젯 위에서 오른쪽 클릭 → 그 위젯의 설정. 전체 설정은 트레이 아이콘 / 오른쪽 클릭 메뉴에서 열어요.
"""
import sys
import traceback

from PySide6.QtWidgets import QApplication, QMessageBox

import errlog
from common import BASE, load_json


def main():
    log = errlog.setup(BASE / "widget.log")
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    try:
        from appconfig import load_config
        from controller import Controller
        cfg = load_config()
        holidays = load_json("holidays.json", {})
        import anim
        anim.setup(cfg.get("anim_fps", 120))
        ctl = Controller(cfg, holidays)
    except Exception as exc:                                  # noqa: BLE001
        log.error("시작 실패\n" + traceback.format_exc())
        QMessageBox.critical(
            None, "위젯을 시작하지 못했어요",
            f"{type(exc).__name__}: {exc}\n\n자세한 내용은 아래 파일에 기록했어요:\n{BASE / 'widget.log'}\n\n"
            "설정 때문에 생긴 문제라면 backups 폴더의 가장 최근 백업 파일(config.json 등)을 이 폴더로 복사해 보세요.")
        sys.exit(1)
    if "--show" in sys.argv:
        ctl.pinned = "full"
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
