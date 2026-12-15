"""애니메이션 도구. Qt 기본 애니메이션은 초당 약 60번만 갱신돼서 120~144Hz 모니터에서는 덜 부드러워 보여요.
여기서는 설정한 초당 횟수(기본 120)로 갱신하는 같은 모양의 애니메이션(Anim)을 쓰고, 한 개의 타이머를 같이 써요."""
import sys

from PySide6.QtCore import QElapsedTimer, QEasingCurve, QObject, QTimer, Qt, Signal

FPS = 120
_running = []                      # 지금 움직이는 Anim 들
_timer = None


def interval_ms(fps=None):
    return max(1, round(1000 / max(30, min(240, int(fps or FPS)))))


def _tick():
    for a in list(_running):
        try:
            a._step()
        except RuntimeError:                              # 움직이던 창·박스가 이미 지워졌으면 그 애니메이션은 버려요
            if a in _running:
                _running.remove(a)
    if not _running and _timer is not None:
        _timer.stop()


def _ensure_timer():
    global _timer
    if _timer is None:
        _timer = QTimer()
        _timer.setTimerType(Qt.PreciseTimer)
        _timer.timeout.connect(_tick)
    _timer.setInterval(interval_ms())
    if not _timer.isActive():
        _timer.start()


def setup(fps=120):
    """프로그램을 시작할 때와 설정을 적용할 때 불러요. 초당 갱신 횟수를 정해요 (30~240)."""
    global FPS
    try:
        FPS = max(30, min(240, int(fps)))
    except (TypeError, ValueError):
        FPS = 120
    if _timer is not None:
        _timer.setInterval(interval_ms())
    if sys.platform == "win32":
        try:                                             # 윈도우 기본 타이머는 약 15.6ms 단위라 해상도를 1ms 로 올려요
            import ctypes
            ctypes.windll.winmm.timeBeginPeriod(1)
        except Exception as exc:                         # noqa: BLE001
            print("타이머 해상도 설정 실패 (기본 해상도를 써요):", exc)


class Anim(QObject):
    """QPropertyAnimation 과 같은 쓰임새(setDuration, setStartValue, setEndValue, setEasingCurve, start, stop, finished)."""
    finished = Signal()
    valueChanged = Signal(float)

    def __init__(self, target=None, prop=None, parent=None):
        super().__init__(parent if parent is not None else target)
        self.target = target
        self.prop = prop.decode() if isinstance(prop, (bytes, bytearray)) else prop
        self.dur, self.a, self.b = 250, 0.0, 1.0
        self.curve = QEasingCurve(QEasingCurve.Linear)
        self.clock = QElapsedTimer()
        self.value = 0.0

    def setDuration(self, ms):
        self.dur = max(0, int(ms))

    def duration(self):
        return self.dur

    def setStartValue(self, v):
        self.a = float(v)

    def setEndValue(self, v):
        self.b = float(v)

    def setEasingCurve(self, c):
        self.curve = c if isinstance(c, QEasingCurve) else QEasingCurve(c)

    def isRunning(self):
        return self in _running

    def _apply(self, v):
        self.value = v
        if self.target is not None and self.prop:
            self.target.setProperty(self.prop, v)
        self.valueChanged.emit(v)

    def start(self):
        if self in _running:
            _running.remove(self)
        if self.dur <= 0:                                # 시간이 0 이면 바로 끝값으로
            self._apply(self.b)
            self.finished.emit()
            return
        self.clock.restart()
        self._apply(self.a)
        _running.append(self)
        _ensure_timer()

    def stop(self):
        if self in _running:
            _running.remove(self)

    def _step(self):
        t = min(1.0, self.clock.elapsed() / self.dur)
        v = self.a + (self.b - self.a) * self.curve.valueForProgress(t)
        if t >= 1.0:
            if self in _running:
                _running.remove(self)
            self._apply(self.b)
            self.finished.emit()
        else:
            self._apply(v)
