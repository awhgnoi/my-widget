"""설정 창 공통 꾸밈: 둥글고 부드러운 스타일시트, 스위치, 색 고르기 버튼."""
from PySide6.QtCore import Property, QRectF, QSize, Qt, Signal

from anim import Anim
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFormLayout, QLabel, QPushButton, QSizePolicy,
                               QSpinBox, QVBoxLayout, QWidget)

from theme import T


_ICONS = {}


def arrow_icons(color):
    """스핀·콤보 화살표 그림을 임시 폴더에 만들어 두고 경로를 돌려줘요."""
    import os
    import tempfile
    key = QColor(color).name()
    if key in _ICONS:
        return _ICONS[key]
    d = os.path.join(tempfile.gettempdir(), "trw_icons")
    os.makedirs(d, exist_ok=True)
    out = {}
    for name in ("up", "down"):
        pm = QPixmap(20, 20)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(key), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        y0, y1 = (12, 7) if name == "up" else (7, 12)
        p.drawPolyline(QPolygonF([QPointF(5.5, y0), QPointF(10, y1), QPointF(14.5, y0)]))
        p.end()
        path = os.path.join(d, f"{name}_{key[1:]}.png")
        pm.save(path, "PNG")
        out[name] = path.replace("\\", "/")
    pm = QPixmap(20, 20)                                   # 체크박스의 흰색 체크 표시
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("white"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline(QPolygonF([QPointF(4.5, 10.5), QPointF(8.5, 14.5), QPointF(15.5, 6)]))
    p.end()
    path = os.path.join(d, "check.png")
    pm.save(path, "PNG")
    out["check"] = path.replace("\\", "/")
    _ICONS[key] = out
    return out


def _light_of(c):
    base = QColor(c)
    h, s, v, _a = base.getHsvF()
    return QColor.fromHsvF((h - 0.04) % 1.0 if h >= 0 else 0, max(0.0, s * 0.78), min(1.0, v + 0.06)).name()


def qss(dark=None, accent=None):
    dark = T.dark if dark is None else dark
    acc = (accent or T.accent).name() if hasattr(accent or T.accent, "name") else str(accent or T.accent)
    acc2 = _light_of(acc)
    grad = f"qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {acc2},stop:1 {acc})"
    if dark:
        # 위젯 박스와 같은 색 (박스 바탕 + 위쪽이 살짝 밝은 유리 느낌)
        bg, text, sub = "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1c212d,stop:0.5 #151924,stop:1 #10141e)", "#f3f4f6", "#9ca3af"
        fld, fld_b, hov, pane = "rgba(255,255,255,0.07)", "rgba(255,255,255,0.13)", "rgba(255,255,255,0.12)", "rgba(255,255,255,0.03)"
        btn, popup = "rgba(255,255,255,0.11)", "#1d2230"
    else:
        bg, text, sub = "#f2f3f7", "#1f2937", "#6b7280"
        fld, fld_b, hov, pane = "rgba(0,0,0,0.045)", "rgba(0,0,0,0.12)", "rgba(0,0,0,0.08)", "rgba(255,255,255,0.65)"
        btn, popup = "rgba(0,0,0,0.07)", "#ffffff"
    ic = arrow_icons(sub)
    return f"""
QDialog, QWidget#root {{ background: {bg}; color: {text}; }}
QLabel {{ color: {text}; }}
QLabel[hint="true"] {{ color: {sub}; font-size: 12px; }}
QLabel[title="true"] {{ font-size: 16px; font-weight: bold; padding-top: 4px; }}
QTabWidget::pane {{ border: 1px solid {fld_b}; border-radius: 18px; background: {pane}; top: -1px; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{ background: transparent; color: {sub}; padding: 7px 13px; margin: 2px 2px 6px 2px; border-radius: 14px; }}
QTabBar::tab:selected {{ background: {grad}; color: white; font-weight: bold; }}
QTabBar::tab:hover:!selected {{ background: {hov}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QListWidget, QTableWidget, QTextEdit {{
  background: {fld}; border: 1px solid {fld_b}; border-radius: 10px; padding: 5px 8px; color: {text};
  selection-background-color: {acc}; selection-color: white; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 1px solid {acc}; }}
QComboBox QAbstractItemView {{ background: {popup}; color: {text}; border: 1px solid {fld_b}; border-radius: 8px;
  selection-background-color: {acc}; selection-color: white; outline: 0; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 26px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 24px; border: none; background: transparent; margin: 3px 3px 0 0; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 24px; border: none; background: transparent; margin: 0 3px 3px 0; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{ background: {hov}; border-radius: 6px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({ic["up"]}); width: 14px; height: 14px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({ic["down"]}); width: 14px; height: 14px; }}
QComboBox {{ padding-right: 28px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 26px; border: none; background: transparent; }}
QComboBox::down-arrow {{ image: url({ic["down"]}); width: 14px; height: 14px; }}
QCheckBox {{ spacing: 8px; color: {text}; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 6px; border: 1px solid {fld_b}; background: {fld}; }}
QCheckBox::indicator:checked {{ background: {grad}; border: 1px solid {acc}; image: url({ic["check"]}); }}
QListWidget::indicator {{ width: 18px; height: 18px; border-radius: 6px; border: 1px solid {fld_b}; background: {fld}; }}
QListWidget::indicator:checked {{ background: {grad}; border: 1px solid {acc}; image: url({ic["check"]}); }}
QListWidget::item {{ padding: 6px 8px; border-radius: 8px; }}
QListWidget::item:selected {{ background: {acc}; color: white; }}
QTableWidget {{ gridline-color: transparent; }}
QTableWidget::item {{ padding: 4px 6px; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; color: {sub}; border: none; padding: 4px 6px; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QPushButton {{ background: {btn}; border: 1px solid {fld}; border-radius: 12px; padding: 8px 16px; color: {text}; }}
QPushButton:hover {{ background: {hov}; }}
QPushButton:pressed {{ background: {fld_b}; }}
QPushButton:disabled {{ color: {sub}; }}
QPushButton[primary="true"] {{ background: {grad}; color: white; font-weight: bold; }}
QPushButton[primary="true"]:hover {{ background: {acc2}; }}
QPushButton[danger="true"] {{ background: #e5484d; color: white; }}
QPushButton[danger="true"]:hover {{ background: #ff5a5f; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {fld_b}; border-radius: 4px; min-height: 28px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {fld_b}; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QSlider::groove:horizontal {{ height: 6px; background: {fld_b}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {grad}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: white; width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; border: 1px solid rgba(0,0,0,0.2); }}
QFrame#pane {{ border: 1px solid {fld_b}; border-radius: 18px; background: {pane}; }}
QListWidget#nav {{ background: transparent; border: none; padding: 2px; outline: 0; }}
QListWidget#nav::item {{ padding: 5px 12px; margin: 1px 0; border-radius: 10px; color: {text}; }}
QListWidget#nav::item:hover:!selected {{ background: {hov}; }}
QListWidget#nav::item:selected {{ background: {grad}; color: white; font-weight: bold; }}
QPushButton[fold="true"] {{ background: transparent; border: none; color: {sub}; padding: 4px 2px; text-align: left; }}
QPushButton[fold="true"]:hover {{ color: {text}; background: transparent; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QStackedWidget {{ background: transparent; }}
QToolTip {{ background: {popup}; color: {text}; border: 1px solid {fld_b}; border-radius: 6px; padding: 4px 6px; }}
QMenu {{ background: {popup}; color: {text}; border: 1px solid {fld_b}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {acc}; color: white; }}
QMenu::separator {{ height: 1px; background: {fld_b}; margin: 5px 8px; }}
"""


def palette(dark=None, accent=None):
    """윈도우 기본 색(라이트/다크)과 상관없이 설정 테마대로 보이게 하는 팔레트."""
    dark = T.dark if dark is None else dark
    acc = QColor(accent or T.accent)
    if dark:
        bg, text, sub, base = QColor("#151924"), QColor("#f3f4f6"), QColor("#9ca3af"), QColor("#1d2230")
    else:
        bg, text, sub, base = QColor("#f2f3f7"), QColor("#1f2937"), QColor("#6b7280"), QColor("#ffffff")
    pal = QPalette()
    for role, col in ((QPalette.Window, bg), (QPalette.WindowText, text), (QPalette.Base, base), (QPalette.AlternateBase, bg),
                      (QPalette.Text, text), (QPalette.Button, base), (QPalette.ButtonText, text), (QPalette.ToolTipBase, base),
                      (QPalette.ToolTipText, text), (QPalette.PlaceholderText, sub), (QPalette.Highlight, acc),
                      (QPalette.HighlightedText, QColor("white"))):
        pal.setColor(role, col)
    return pal


def apply(widget):
    """창에 설정 테마(스타일시트+팔레트)를 입혀요. 배경은 항상 꽉 찬 색이에요 (테마를 바꿔도 글자가 안 묻혀요)."""
    widget.setPalette(palette())
    widget.setStyleSheet(qss())


def hint(text):
    lb = QLabel(text)
    lb.setProperty("hint", True)
    lb.setWordWrap(True)
    return lb


def title(text):
    lb = QLabel(text)
    lb.setProperty("title", True)
    return lb


def primary(btn):
    btn.setProperty("primary", True)
    return btn


def danger(btn):
    btn.setProperty("danger", True)
    return btn


class Switch(QCheckBox):
    """애플 느낌의 켜기/끄기 스위치."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self._pos = 1.0 if self.isChecked() else 0.0
        self.anim = Anim(self, b"knob", self)
        self.anim.setDuration(140)
        self.toggled.connect(self._go)

    def _go(self, on):
        self.anim.stop()
        self.anim.setStartValue(self._pos)
        self.anim.setEndValue(1.0 if on else 0.0)
        self.anim.start()

    def get_pos(self):
        return self._pos

    def set_pos(self, v):
        self._pos = v
        self.update()

    knob = Property(float, get_pos, set_pos)          # 이름을 pos 로 쓰면 위젯 자체의 위치(pos)를 덮어써서 스위치가 엉뚱한 곳으로 움직여요

    def setChecked(self, on):
        super().setChecked(on)
        self.anim.stop()
        self._pos = 1.0 if on else 0.0
        self.update()

    def sizeHint(self):
        extra = (self.fontMetrics().horizontalAdvance(self.text()) + 10) if self.text() else 0
        return QSize(46 + extra, 26)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        off = QColor(120, 124, 135, 150) if T.dark else QColor(160, 164, 175, 190)
        on = QColor(T.accent)
        t = self._pos
        col = QColor(int(off.red() + (on.red() - off.red()) * t), int(off.green() + (on.green() - off.green()) * t),
                     int(off.blue() + (on.blue() - off.blue()) * t), int(off.alpha() + (255 - off.alpha()) * t))
        r = QRectF(1, (self.height() - 24) / 2, 42, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(r, 12, 12)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(r.x() + 2 + 18 * t, r.y() + 2, 20, 20))
        if self.text():
            p.setPen(QColor(T.text))
            p.drawText(QRectF(52, 0, self.width() - 52, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if not self.isEnabled():
            p.fillRect(self.rect(), QColor(0, 0, 0, 0))


def paint_swatch(p, rect, col, selected=False, hover=False):
    """살짝 입체감 있는 둥근 색 견본 (위쪽이 밝고 아래가 진한 그라데이션 + 안쪽 빛 테두리)."""
    p.setRenderHint(QPainter.Antialiasing)
    base = QColor(col)
    r = rect.adjusted(3, 3, -3, -3)
    if selected or hover:
        ring = QColor(T.accent if selected else base)
        ring.setAlpha(230 if selected else 120)
        p.setPen(QPen(ring, 2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rect.adjusted(1, 1, -1, -1))
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, base.lighter(125))
    g.setColorAt(1, base.darker(112))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(r)
    p.setPen(QPen(QColor(255, 255, 255, 90), 1))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(r.adjusted(1, 1, -1, -1))


class Swatch(QPushButton):
    def __init__(self, color, size=26, parent=None):
        super().__init__(parent)
        self.color, self.sel = color, False
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(color)

    def set_selected(self, on):
        self.sel = on
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        paint_swatch(p, QRectF(self.rect()), self.color, self.sel, self.underMouse())


class ColorButton(QPushButton):
    """누르면 색을 고르는 둥근 색 견본. value() = '#rrggbb' 또는 빈 글자(기본색)."""
    changed = Signal(str)

    def __init__(self, value="", default="#0a84ff", parent=None):
        super().__init__(parent)
        self._value, self._default = value or "", default
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._pick)
        self.setToolTip(self._value or "색 직접 고르기")

    def value(self):
        return self._value

    def set_value(self, v):
        self._value = v or ""
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        r = QRectF(self.rect())
        if self._value:
            paint_swatch(p, r, self._value, True, self.underMouse())
        else:                                          # 비어 있으면 무지개 고리 (직접 고르기)
            p.setRenderHint(QPainter.Antialiasing)
            from PySide6.QtGui import QConicalGradient
            g = QConicalGradient(r.center(), 0)
            for i, c in enumerate(("#f87171", "#fbbf24", "#a3e635", "#22d3ee", "#60a5fa", "#a78bfa", "#f472b6", "#f87171")):
                g.setColorAt(i / 7, QColor(c))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(r.adjusted(3, 3, -3, -3))
            p.setBrush(QColor(T.dark and "#262a35" or "#ffffff"))
            p.drawEllipse(r.adjusted(10, 10, -10, -10))

    def _pick(self):
        c = QColorDialog.getColor(QColor(self._value or self._default), self, "색 고르기")
        if c.isValid():
            self._value = c.name()
            self.update()
            self.changed.emit(self._value)


def style_menu(menu):
    """오른쪽 클릭·트레이 메뉴를 둥글고 부드러운 모양으로 (모서리 뒤가 비쳐 보이게)."""
    apply(menu)
    menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WA_TranslucentBackground)


def wrapped(label):
    """줄 바꿈이 되는 글 칸. 폼 안에서 가로로 끝까지 늘어나야 높이가 맞게 계산돼서 글이 잘리지 않아요."""
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return label


def row(form, label, widget, hint_text=None):
    """QFormLayout 한 줄 (이름 + 입력 + 아래 작은 설명)."""
    if not hint_text:
        form.addRow(label, widget)
        return
    wrap = QWidget()
    v = QVBoxLayout(wrap)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(2)
    natural = isinstance(widget, (QCheckBox, QComboBox, QSpinBox, QPushButton))      # 제 크기로 왼쪽에 두는 것들
    if natural:
        v.addWidget(widget, 0, Qt.AlignLeft)
    else:
        v.addWidget(widget)
    v.addWidget(hint(hint_text))
    wrap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    form.addRow(label, wrap)


def left_form():
    f = QFormLayout()
    f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    f.setFormAlignment(Qt.AlignTop)
    f.setHorizontalSpacing(18)
    f.setVerticalSpacing(10)
    f.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
    return f


class Fold(QWidget):
    """'세부 설정' 접이식 칸. 처음에는 접혀 있어요. 자주 안 쓰는 값을 이 안에 넣어요."""

    def __init__(self, text="세부 설정", parent=None):
        super().__init__(parent)
        self._text = text
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(6)
        self.head = QPushButton()
        self.head.setProperty("fold", True)
        self.head.setFlat(True)
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.clicked.connect(self.toggle)
        self.body = QWidget()
        self.body_l = QVBoxLayout(self.body)
        self.body_l.setContentsMargins(0, 0, 0, 0)
        self.body.setVisible(False)
        v.addWidget(self.head, 0, Qt.AlignLeft)
        v.addWidget(self.body)
        self._sync()

    def addLayout(self, lay):
        self.body_l.addLayout(lay)

    def addWidget(self, w):
        self.body_l.addWidget(w)

    def toggle(self):
        self.body.setVisible(not self.body.isVisible())
        self._sync()

    def _sync(self):
        self.head.setText(("\u25be  " if self.body.isVisible() else "\u25b8  ") + self._text)
