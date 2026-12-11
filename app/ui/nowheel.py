"""설정창에서 마우스 휠로 숫자·선택 상자·슬라이더 값이 바뀌지 않게 해요.
그 위에서 휠을 굴리면 값은 그대로 두고 설정창 화면만 스크롤돼요 (설정창에 'nowheel' 표시가 있을 때만)."""
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QAbstractScrollArea, QAbstractSpinBox, QApplication, QComboBox, QSlider

_FILTER = None


class _NoWheel(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() != QEvent.Wheel or not isinstance(obj, (QAbstractSpinBox, QComboBox, QSlider)):
            return False
        try:
            if not obj.window().property("nowheel"):
                return False
        except RuntimeError:
            return False
        w = obj.parentWidget()
        while w is not None and not isinstance(w, QAbstractScrollArea):
            w = w.parentWidget()
        if w is not None:
            sb = w.verticalScrollBar()
            dy = ev.angleDelta().y()
            if dy and sb.maximum() > sb.minimum():
                sb.setValue(sb.value() - round(dy / 120.0 * 3 * max(1, sb.singleStep())))
        ev.accept()
        return True                                   # 값은 바꾸지 않아요


def protect(dialog):
    """설정창(QDialog) 하나를 휠 보호 대상으로 표시하고, 보호 장치를 (한 번만) 켜요."""
    global _FILTER
    dialog.setProperty("nowheel", True)
    app = QApplication.instance()
    if app is not None and _FILTER is None:
        _FILTER = _NoWheel(app)
        app.installEventFilter(_FILTER)
