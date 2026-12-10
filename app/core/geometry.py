"""화면 배치 계산 (격자 → 화면 좌표), 흐림 배경(윈도우 아크릴), 둥근 영역."""
import sys
from collections import namedtuple

from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QPainterPath, QRegion
from PySide6.QtWidgets import QApplication

import layout_store as LS

Geo = namedtuple("Geo", "screen scale cw rh g x0 y0 key side", defaults=("right",))


def compute_geo(cfg):
    screens = QApplication.screens()
    i = cfg.get("monitor", -1)
    screen = screens[i] if 0 <= i < len(screens) else QApplication.primaryScreen()
    sg = screen.geometry()
    key = f"{sg.width()}x{sg.height()}"
    prof = {"margin_right": 20, "margin_top": 40, "scale": "auto", "side": "right"}
    prof.update(cfg.get("profiles", {}).get(key, {}))
    auto = max(sg.width(), sg.height()) / 1920.0                # 긴 쪽 기준: 세로로 돌린 모니터도 같은 크기로 보여요
    try:
        if cfg.get("same_scale", True):                           # 모니터를 바꿔도 같은 배율 (기본)
            s = float(cfg.get("scale_pct", 100)) / 100.0
        else:
            s = float(prof["scale"]) if prof["scale"] != "auto" else auto
    except (TypeError, ValueError):
        s = auto
    if s <= 0:
        s = auto
    cw, rh, g = round(LS.CELL_W * s), round(LS.CELL_H * s), round(LS.GAP * s)
    gw = LS.COLS * cw + (LS.COLS - 1) * g
    if prof.get("side") == "left":
        x0 = round(prof["margin_right"])                       # 왼쪽에 붙이기 (여백 = 왼쪽 가장자리에서)
    else:
        x0 = sg.width() - round(prof["margin_right"]) - gw     # 화면 안쪽 좌표
    return Geo(screen, s, cw, rh, g, x0, round(prof["margin_top"]), key, "left" if prof.get("side") == "left" else "right")


def cell_rect(geo, c, r, w, h):
    """격자 칸 -> 화면 안쪽 좌표 QRect"""
    return QRect(geo.x0 + c * (geo.cw + geo.g), geo.y0 + r * (geo.rh + geo.g),
                 w * geo.cw + (w - 1) * geo.g, h * geo.rh + (h - 1) * geo.g)


def rounded_region(rect, radius):
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), radius, radius)
    return QRegion(path.toFillPolygon().toPolygon())
