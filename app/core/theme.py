"""윈도우 테마(라이트/다크, 강조 색)를 읽어서 위젯 색으로 바꿔 줘요."""
import sys

from PySide6.QtGui import QColor

DEFAULT_ACCENT = "#0a84ff"        # 라이트·다크 모두 같은 강조 색


def windows_apps_dark():
    """윈도우 '앱 모드'가 다크면 True (레지스트리 AppsUseLightTheme: 0=다크, 1=라이트)."""
    if sys.platform != "win32":
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except Exception:
        return True


def windows_accent():
    """윈도우가 쓰는 창 강조 색(DwmGetColorizationColor, 0xAARRGGBB). 못 읽으면 None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        color = ctypes.c_uint32()
        opaque = ctypes.c_int32()
        if ctypes.windll.dwmapi.DwmGetColorizationColor(ctypes.byref(color), ctypes.byref(opaque)) == 0:
            v = color.value
            return QColor((v >> 16) & 255, (v >> 8) & 255, v & 255)
    except Exception:
        pass
    return None


class Theme:
    def __init__(self):
        self.refresh("dark", DEFAULT_ACCENT)

    def refresh(self, mode="auto", accent="auto"):
        """accent: 'auto' = 기본 파란색(라이트·다크 동일), 'windows' = 윈도우 강조 색, '#rrggbb' = 직접 지정."""
        dark = mode == "dark" or (mode == "auto" and windows_apps_dark())
        acc = None
        if accent == "windows":
            acc = windows_accent()
        elif accent and accent != "auto":
            c = QColor(accent)
            acc = c if c.isValid() else None
        if acc is None:
            acc = QColor(DEFAULT_ACCENT)
        self._build(dark, acc)

    def _build(self, dark, acc):
        self.dark = dark
        self.accent = acc
        light = acc.lightness()
        self.accent_text = QColor(acc)                      # 다크에서도 라이트와 같은 색 (밝기 보정 없음)
        self.accent_on = QColor("#ffffff") if light < 150 else QColor("#111827")   # 강조 색 위의 글자
        if dark:
            self.card_bg = QColor(16, 20, 30)
            self.panel_bg, self.panel_border = QColor(66, 64, 70, 214), QColor(255, 255, 255, 34)
            self.track, self.track2 = QColor(255, 255, 255, 46), QColor(255, 255, 255, 90)
            self.card_hi = QColor(255, 255, 255, 26)
            self.shadow = 120
            self.text, self.text_hi, self.text_mid = "#ffffff", "#f3f4f6", "#e5e7eb"
            self.text2, self.text3 = "#9ca3af", "#6b7280"
            self.divider, self.border = QColor(255, 255, 255, 40), QColor(255, 255, 255, 28)
            self.btn = ("rgba(255,255,255,0.10)", "rgba(255,255,255,0.22)", "rgba(255,255,255,0.32)")
            self.sun, self.sat = "#f87171", "#60a5fa"
            self.cloud = {"partly": "#e5e7eb", "cloudy": "#d1d5db", "rain": "#9ca3af", "snow": "#cbd5e1", "thunder": "#6b7280"}
            self.snow_dot, self.rain_drop = "#ffffff", "#60a5fa"
        else:
            self.card_bg = QColor(255, 255, 255)
            self.panel_bg, self.panel_border = QColor(250, 248, 245, 218), QColor(255, 255, 255, 190)
            self.track, self.track2 = QColor(0, 0, 0, 30), QColor(0, 0, 0, 62)
            self.card_hi = QColor(255, 255, 255, 120)
            self.shadow = 70
            self.text, self.text_hi, self.text_mid = "#111827", "#1f2937", "#374151"
            self.text2, self.text3 = "#6b7280", "#9ca3af"
            self.divider, self.border = QColor(0, 0, 0, 30), QColor(0, 0, 0, 26)
            self.btn = ("rgba(0,0,0,0.06)", "rgba(0,0,0,0.12)", "rgba(0,0,0,0.18)")
            self.sun, self.sat = "#dc2626", "#2563eb"
            self.cloud = {"partly": "#cbd5e1", "cloudy": "#9ca3af", "rain": "#6b7280", "snow": "#94a3b8", "thunder": "#4b5563"}
            self.snow_dot, self.rain_drop = "#3b82f6", "#2563eb"


T = Theme()
