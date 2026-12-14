"""설정창 같은 창: 열릴 때 맨 앞(항상 위)에 나타나고, 창 밖 다른 곳(다른 창·위젯·바탕화면 등)을 누르면 저절로 닫혀요.
색 고르기·파일 고르기 같은 안쪽 창이 떠 있는 동안에는 닫히지 않아요."""
import sys
import time

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication, QColorDialog, QDialog, QFileDialog, QInputDialog, QMessageBox

HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_FLAGS = 0x0001 | 0x0002 | 0x0010            # 크기·위치 그대로, 활성화는 건드리지 않음
CLOSE_AFTER_SEC = 0.25                           # 창 밖을 누른 뒤 이 시간이 지나도 계속 비활성이면 닫아요 (잠깐의 포커스 변화는 무시)
IGNORE_FIRST_SEC = 0.6                           # 열린 직후의 포커스 변화는 무시해요
BUSY = [0]                                       # 안쪽 대화상자(파일·색·메시지)가 열려 있는 수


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


def left_down():
    """마우스 왼쪽 버튼이 지금 눌려 있는가 (어느 창 위에서든). 윈도우는 시스템에 직접 물어봐요."""
    if sys.platform == "win32":
        try:
            import ctypes
            return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
        except Exception:                          # noqa: BLE001
            pass
    return bool(QGuiApplication.mouseButtons() & Qt.LeftButton)


def _guard(cls, names):
    """대화상자를 띄우는 함수들을 감싸서, 떠 있는 동안 BUSY 를 올려요 (그동안 설정창은 닫히지 않아요)."""
    for name in names:
        fn = getattr(cls, name, None)
        if fn is None or getattr(fn, "_busy_wrapped", False):
            continue

        def make(f):
            def wrapped(*a, **k):
                BUSY[0] += 1
                try:
                    return f(*a, **k)
                finally:
                    BUSY[0] -= 1
            wrapped._busy_wrapped = True
            return staticmethod(wrapped)
        setattr(cls, name, make(fn))


_guard(QFileDialog, ("getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory"))
_guard(QMessageBox, ("question", "information", "warning", "critical"))
_guard(QColorDialog, ("getColor",))
_guard(QInputDialog, ("getText", "getInt", "getDouble", "getItem", "getMultiLineText"))


class BackWhenInactive:
    """QDialog 앞에 섞어 쓰는 도우미: 창 밖을 누르면 이 창을 닫아요 (이름은 예전 그대로예요)."""

    def _zorder_init(self):
        self._z_front = None
        self._z_hook = set_topmost                  # 시험에서 바꿔 끼울 수 있게
        self._z_shown = 0.0
        self._z_seen = False                        # 한 번이라도 활성이었던 적이 있는가
        self._z_pending = False
        self._z_was_down = True                     # 눌린 채로 시작했다면 그 클릭은 무시해요
        self._z_poll_on = sys.platform == "win32"    # 윈도우에서만 마우스 버튼을 직접 지켜봐요 (다른 환경은 포커스 변화로만)
        self._z_poll = QTimer(self)
        self._z_poll.setInterval(60)
        self._z_poll.timeout.connect(self._z_click_check)
        self._z_down = left_down                    # 시험에서 바꿔 끼울 수 있게
        self._z_cursor = QCursor.pos

    def _z_click_check(self):
        """창이 활성이 되지 못해도(윈도우가 포커스를 안 줄 때) 창 밖을 누르면 닫히도록, 마우스 왼쪽 버튼을 직접 지켜봐요."""
        now = time.monotonic()
        if self.isVisible() and getattr(self, "_z_front", None) and now - getattr(self, "_z_bump", 0.0) > 0.4:
            self._z_bump = now
            self._z_hook(self, True)                    # 독·위젯·상태창이 나중에 '항상 위'로 올라와도 설정창이 그 뒤로 가지 않게, 이 창을 맨 앞 층의 맨 위로 다시 올려요
        down = self._z_down()
        edge = down and not self._z_was_down
        self._z_was_down = down
        if not edge or not self.isVisible() or self._z_blocked():
            return
        if self.frameGeometry().contains(self._z_cursor()):
            return
        self.reject()

    def showEvent(self, e):
        super().showEvent(e)
        self._z_shown = time.monotonic()
        self._z_was_down = True
        if self._z_poll_on:
            self._z_poll.start()
        QTimer.singleShot(0, lambda: self._z_set(True))

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.ActivationChange:
            if self.isActiveWindow():
                self._z_seen = True
            QTimer.singleShot(0, self._z_check)

    def _z_mine(self):
        active = QApplication.activeWindow()
        return self.isActiveWindow() or (active is not None and (active is self or self.isAncestorOf(active) or active.parent() is self))

    def _z_blocked(self):
        """지금은 닫으면 안 되는 상황인가 (안쪽 창, 메뉴, 모달 창, 열린 직후)."""
        if BUSY[0] > 0 or QGuiApplication.modalWindow() is not None or QApplication.activePopupWidget() is not None:
            return True
        if any(d.isVisible() for d in self.findChildren(QDialog)):
            return True
        if getattr(getattr(self, "ctl", None), "menu_open", False):
            return True
        return time.monotonic() - self._z_shown < IGNORE_FIRST_SEC

    def _z_check(self):
        if not self.isVisible():
            return
        if self._z_mine():
            self._z_set(True)
            return
        self._z_set(False)
        if self._z_seen and not self._z_pending:
            self._z_pending = True
            QTimer.singleShot(int(CLOSE_AFTER_SEC * 1000), self._z_close)

    def hideEvent(self, e):
        self._z_poll.stop()
        super().hideEvent(e)

    def _z_close(self):
        self._z_pending = False
        if not self.isVisible() or self._z_mine() or self._z_blocked():
            return
        self.reject()

    def _z_set(self, front):
        if getattr(self, "_z_front", None) == front:
            return
        self._z_front = front
        self._z_hook(self, front)
