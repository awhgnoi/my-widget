"""설정창 같은 창이 맨 앞에 떠서 다른 작업을 가리지 않게 해요.
창을 누르고 있을 때만 맨 앞(항상 위)에 두고, 다른 곳을 누르면 일반 창으로 내려 보내요."""
import sys

from PySide6.QtCore import QEvent, QTimer

HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_FLAGS = 0x0001 | 0x0002 | 0x0010            # 크기·위치 그대로, 활성화는 건드리지 않음


def set_topmost(win, on):
    """윈도우에서만 동작해요. 다른 환경에서는 아무 일도 하지 않고 False를 돌려줘요."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        ctypes.windll.user32.SetWindowPos(int(win.winId()), HWND_TOPMOST if on else HWND_NOTOPMOST, 0, 0, 0, 0, SWP_FLAGS)
        return True
    except Exception:                              # noqa: BLE001
        return False


class BackWhenInactive:
    """QDialog 앞에 섞어 쓰는 도우미: 다른 곳을 누르면 이 창을 뒤로 보내요."""

    def _zorder_init(self):
        self._z_front = None
        self._z_hook = set_topmost                  # 시험에서 바꿔 끼울 수 있게

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, lambda: self._z_set(True))

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.ActivationChange:
            # 설정창 안의 다른 창(색 고르기 등)이 활성이면 그대로 둬요
            QTimer.singleShot(0, self._z_check)

    def _z_check(self):
        from PySide6.QtWidgets import QApplication
        active = QApplication.activeWindow()
        mine = self.isActiveWindow() or (active is not None and (active is self or active.parent() is self or self.isAncestorOf(active)))
        self._z_set(bool(mine))

    def _z_set(self, front):
        if getattr(self, "_z_front", None) == front:
            return
        self._z_front = front
        self._z_hook(self, front)
