"""화면 배치 계산 (격자 → 화면 좌표), 흐림 배경(윈도우 아크릴), 둥근 영역."""
from collections import namedtuple

from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QPainterPath, QRegion
from PySide6.QtWidgets import QApplication

import layout_store as LS

Geo = namedtuple("Geo", "screen scale cw rh g x0 y0 key side", defaults=("right",))


def compute_geo(cfg, rows=None):
    """rows = 위젯 박스가 실제로 쓰는 격자 줄 범위 (위 줄, 끝 다음 줄). 세로 위치가 '가운데'면 이 범위가 화면 세로 가운데 오도록 해요."""
    screens = QApplication.screens()
    i = cfg.get("monitor", -1)
    screen = screens[i] if 0 <= i < len(screens) else QApplication.primaryScreen()
    sg = screen.geometry()
    key = f"{sg.width()}x{sg.height()}"
    prof = {"margin_right": 20, "margin_top": 40, "scale": "auto", "side": "right", "valign": "center"}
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
    y0 = round(prof["margin_top"])                            # 세로 위치가 '위쪽에 붙임'(top) 이면 위 여백 그대로
    if prof.get("valign") == "center" and rows:
        pitch = rh + g
        block = (rows[1] - rows[0]) * pitch - g               # 첫 페이지 박스가 실제로 쓰는 줄들의 높이
        top = max(8, (sg.height() - block) // 2)             # 화면 가운데에서 그 높이의 절반만큼 위
        y0 = top - rows[0] * pitch                            # 격자 맨 위 줄의 자리 (쓰지 않는 위쪽 줄이 있으면 화면 밖일 수도 있어요)
        if len(rows) >= 4:                                    # 모든 페이지 범위: 더 긴 페이지가 화면 아래로 넘치면 그만큼만 위로 올려요 (위쪽은 8px 여유)
            over = (y0 + rows[3] * pitch - g) - (sg.height() - 8)
            if over > 0:
                y0 -= over
    if prof.get("valign") == "bottom" and rows:                  # 아래쪽에 붙임: 쓰는 줄의 아랫변이 화면 아래 여백(margin_top) 만큼 위에 오게
        pitch = rh + g
        block = (rows[1] - rows[0]) * pitch - g
        top = max(8, sg.height() - round(prof["margin_top"]) - block)
        y0 = top - rows[0] * pitch
    return Geo(screen, s, cw, rh, g, x0, y0, key, "left" if prof.get("side") == "left" else "right")


def cell_rect(geo, c, r, w, h):
    """격자 칸 -> 화면 안쪽 좌표 QRect"""
    return QRect(geo.x0 + c * (geo.cw + geo.g), geo.y0 + r * (geo.rh + geo.g),
                 w * geo.cw + (w - 1) * geo.g, h * geo.rh + (h - 1) * geo.g)


def rounded_region(rect, radius):
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), radius, radius)
    return QRegion(path.toFillPolygon().toPolygon())
