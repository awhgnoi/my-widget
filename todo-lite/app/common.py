"""공통 도구: 글꼴, 시간 표기, 설정 파일 읽기·쓰기 (경량판)."""
import json
import os

from PySide6.QtGui import QFont

from paths import ROOT as BASE

FONT_FAMILIES = ["Malgun Gothic", "맑은 고딕", "Noto Sans CJK KR", "Noto Sans CJK SC"]


def load_json(name, default):
    try:
        with open(BASE / name, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(default, dict) and isinstance(data, dict):
            merged = dict(default)
            merged.update(data)
            return merged
        return data
    except Exception:                                       # noqa: BLE001
        return default


def save_json(name, data):
    """임시 파일에 먼저 쓰고 바꿔치기해요 (쓰는 도중 꺼져도 설정 파일이 반쯤 잘리지 않게)."""
    path = BASE / name
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except OSError:
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except OSError:
            pass


def make_font(size, bold=False):
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def fmt_time(dt, hour24):
    if hour24:
        return f"{dt.hour:02d}:{dt.minute:02d}"
    return f"{'오전' if dt.hour < 12 else '오후'} {dt.hour % 12 or 12}:{dt.minute:02d}"
