"""위젯(박스)별 상세 설정. 위젯 위에서 오른쪽 클릭 → '이 위젯 설정…' 으로 열어요.
설정 항목 목록(SCHEMA)만 고치면 창이 자동으로 만들어져요."""
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QDoubleSpinBox,
                               QVBoxLayout, QWidget)

import ui_style as UI
from chime import PLACES
from nowheel import protect
from zorder import BackWhenInactive

# 항목: (키, 이름, 종류, 기본값, 부가정보)
#  종류: toggle(켜고 끄기) / choice(고르기, 부가정보=[(값, 글자)…]) / int(숫자, {min,max}) / text(글) / lines(여러 줄 목록) / color(색)
#  부가정보 안의 "top": 점 경로(예: "clock_24h", "bluetooth.refresh_min") 이면 위젯별이 아니라 설정 전체의 그 자리에 저장해요.
#  부가정보 안의 "hint": 항목 아래에 작게 보여 줄 설명
SCHEMA = {
    "clock": ("시계", [
        ("mode", "시계 모양", "choice", "auto", [("auto", "자동 (디지털로 표시)"), ("digital", "항상 디지털"), ("analog", "항상 아날로그")]),
        ("hour24", "24시간제", "toggle", False, {"top": "clock_24h"}),
        ("seconds", "초 표시", "toggle", True, {}),
        ("show_next", "다음 일정·휴일 표시", "toggle", True, {}),
        ("_h_chime", "정시 알림", "head", None, {}),
        ("chime_on", "정각마다 알림", "toggle", True, {"top": "chime.on"}),
        ("chime_times_on", "정해 둔 시각에도 알림", "toggle", True, {"top": "chime.times_on"}),
        ("chime_times", "알림 시각 (한 줄에 하나, 예 12:30)", "lines", [], {"top": "chime.times"}),
        ("chime_place", "알림 나타나는 위치", "choice", "top_center", {"top": "chime.place", "choices": "places"}),
        ("chime_size", "알림 크기 (%)", "int", 100, {"top": "chime.size_pct", "min": 50, "max": 250}),
        ("chime_hold", "알림 머무는 시간 (초)", "float", 5.0, {"top": "chime.hold_sec", "min": 0.5, "max": 60.0, "step": 0.5}),
        ("chime_bg", "알림 배경 색", "color", "", {"top": "chime.bg_color", "default": "#ffffff"}),
        ("chime_fg", "알림 글자 색", "color", "", {"top": "chime.text_color", "default": "#000000"}),
        ("chime_op", "알림 배경 투명도 (%)", "int", 94, {"top": "chime.bg_opacity", "min": 10, "max": 100}),
        ("chime_exit", "알림 사라지는 방식", "choice", "fade", {"top": "chime.exit", "choices": "list", "list": [("fade", "서서히 사라지기"), ("slide", "밀려 나가기")]}),
    ]),
    "weather": ("날씨", [
        ("step_hours", "시간대별 간격", "choice", 2, [(2, "2시간"), (3, "3시간"), (4, "4시간")]),
        ("forecast_days", "주간 예보 줄 수", "int", 7, {"min": 1, "max": 7}),
        ("show_text", "날씨 글자 (맑음·흐림 등)", "toggle", True, {}),
        ("show_pop", "강수확률 표시", "toggle", True, {}),
        ("show_details", "체감·습도·바람 표시", "toggle", True, {"hint": "가로 4칸(4*2 이상) 크기에서 보여요"}),
    ]),
    "calendar": ("달력", [
        ("week_start", "한 주의 시작", "choice", 0, [(0, "일요일"), (1, "월요일")]),
        ("dots", "일정 색 점 표시", "toggle", True, {}),
        ("show_list", "달력 아래 일정 목록", "toggle", True, {"hint": "2*3 이상 또는 가로 4칸 크기에서 보여요"}),
        ("show_holidays", "목록에 휴일 포함", "toggle", True, {}),
        ("holiday_color", "일요일·휴일 글자 색", "color", "", {"default": "#f87171"}),
    ]),
    "events": ("이달 일정", [
        ("range", "표시 범위", "choice", "upcoming", [("upcoming", "오늘부터 다가오는 일정"), ("month", "이번 달 전체 (지난 일정은 흐리게)")]),
        ("count", "최대 줄 수 (0 = 칸에 맞게)", "int", 0, {"min": 0, "max": 20}),
        ("hide_holidays", "휴일 숨기기", "toggle", False, {}),
        ("holiday_color", "휴일 점 색", "color", "", {"default": "#f87171"}),
    ]),
    "music": ("음악", [
        ("wave", "물결 재생바", "toggle", True, {}),
        ("marquee", "긴 제목 옆으로 흐르기", "toggle", True, {}),
        ("marquee_speed", "흐르는 속도", "choice", "normal", [("slow", "느리게"), ("normal", "보통"), ("fast", "빠르게")]),
        ("show_volume", "음량 슬라이더", "toggle", True, {}),
        ("wheel", "마우스 휠로 음량 조절", "toggle", True, {}),
        ("volume_scope", "음량 조절 대상", "choice", "app", [("app", "유튜브 뮤직(앱 소리)만"), ("system", "시스템 전체")]),
        ("app_keywords", "앱 소리를 찾는 이름 (쉼표로 구분)", "text", "chrome",
         {"hint": "윈도우 볼륨 믹서에 보이는 프로그램 이름의 일부예요. 크롬 앱이면 chrome. 같은 프로그램의 다른 소리와 구분되는지는 확인 불가"}),
    ]),
    "volume": ("볼륨", [
        ("wheel", "마우스 휠로 음량 조절", "toggle", True, {}),
        ("mixer_count", "믹서에 보일 앱 수 (0 = 칸에 맞게)", "int", 0, {"min": 0, "max": 8}),
        ("hide_apps", "믹서에서 숨길 앱 이름 (한 줄에 하나)", "lines", [], {}),
    ]),
    "bt": ("배터리", [
        ("fetch", "블루투스 배터리 읽기", "toggle", True, {"top": "bluetooth.fetch"}),
        ("hide", "숨길 기기 이름 (한 줄에 하나)", "lines", [], {"top": "bluetooth.hide"}),
        ("low_threshold", "배터리 부족 기준 (%)", "int", 20, {"min": 1, "max": 90}),
        ("refresh_min", "새로 읽는 간격 (분)", "int", 5, {"top": "bluetooth.refresh_min", "min": 1, "max": 120}),
        ("logi", "로지텍 수신기 기기 직접 읽기", "toggle", True, {"top": "bluetooth.logi"}),
        ("_h_ap", "에어팟 팝업", "head", None, {}),
        ("ap_on", "에어팟 팝업 사용", "toggle", True, {"top": "airpods.on"}),
        ("ap_anim", "에어팟 움직이는 효과", "toggle", True, {"top": "airpods.anim"}),
        ("ap_spin", "에어팟 회전", "choice", "once", {"top": "airpods.spin", "choices": "list", "list": [("once", "나타날 때 한 바퀴"), ("loop", "계속 천천히 회전"), ("none", "회전 없음")]}),
        ("ap_place", "에어팟 팝업 위치", "choice", "top_center", {"top": "airpods.place", "choices": "places"}),
        ("ap_hold", "에어팟 팝업 머무는 시간 (초)", "float", 6.0, {"top": "airpods.hold_sec", "min": 1.0, "max": 60.0, "step": 0.5}),
        ("ap_rssi", "에어팟 인식 거리", "choice", -70, {"top": "airpods.min_rssi", "choices": "list", "list": [(-55, "아주 가까이"), (-70, "가까이 (기본)"), (-85, "조금 멀어도")]}),
    ]),
    "apps": ("프로그램 버튼", [
        ("count", "보일 개수 (0 = 전부)", "int", 0, {"min": 0, "max": 40}),
        ("names", "프로그램 이름", "toggle", True, {"check": "아이콘 아래에 이름 표시", "hint": "아이콘이 40px 이상일 때만 보여요"}),
        ("overflow", "칸에 다 못 넣을 때", "choice", "menu", [("menu", "'+n' 버튼으로 묶기"), ("shrink", "아이콘을 더 작게")]),
    ]),
}


# 창 위쪽에 보여 줄 안내 글
NOTES = {
    "clock": "정시 알림 항목은 설정 > 일반 의 같은 이름 항목과 같은 값이에요. 크기·위치는 위치 설정 화면에서 바꿔요.",
    "bt": "에어팟 팝업의 색·사라지는 방식은 시계 설정의 정시 알림 값을 같이 써요.",
    "music": "크기·위치는 위치 설정 화면에서, 앱 경로는 설정 > 연결·앱 에서 바꿔요.",
    "weather": "장소 추가·삭제·순서는 설정 > 날씨 장소 에서 바꿔요.",
    "calendar": "캘린더별 색과 추가·삭제는 설정 > 캘린더 에서 바꿔요.",
    "events": "캘린더별 색은 설정 > 캘린더 에서 바꿔요.",
    "apps": "프로그램 목록(추가·삭제·순서)은 설정 > 연결·앱 에서 바꿔요.",
}


def clean_times(lines):
    """'시:분' 형식(예: 9:05, 12:30)만 'HH:MM' 으로 고쳐 남기고, 중복은 빼요."""
    out = set()
    for x in lines or []:
        m = re.fullmatch(r"\s*(\d{1,2})\s*[:：]\s*(\d{1,2})\s*", str(x))
        if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            out.add(f"{int(m.group(1)):02d}:{int(m.group(2)):02d}")
    return sorted(out)


def get_path(cfg, path, default=None):
    cur = cfg
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def set_path(cfg, path, value):
    parts = path.split(".")
    cur = cfg
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


def _extra(item):
    return item[4] if len(item) > 4 else {}


def defaults(kind):
    return {it[0]: it[3] for it in SCHEMA.get(kind, ("", []))[1] if it[2] != "head"}


def effective(cfg, kind):
    """위젯의 지금 설정값: 기본값 → cfg['widgets'][kind] → 점 경로(top) 값 순으로 덮어써요."""
    out = defaults(kind)
    out.update((cfg.get("widgets") or {}).get(kind, {}))
    for it in SCHEMA.get(kind, ("", []))[1]:
        if it[2] == "head":
            continue
        ex = it[4] if len(it) > 4 and isinstance(it[4], dict) else {}
        if ex.get("top"):
            v = get_path(cfg, ex["top"])
            if v is not None:
                out[it[0]] = v
    return out


class WidgetSettingsDialog(BackWhenInactive, QDialog):
    def __init__(self, ctl, kind):
        super().__init__()
        self._zorder_init()
        protect(self)
        self.ctl, self.kind = ctl, kind
        name, items = SCHEMA[kind]
        self.items = items
        self.setWindowTitle(f"{name} 설정")
        UI.apply(self)
        lay = QVBoxLayout(self)
        lay.addWidget(UI.title(f"{name} 설정"))
        lay.addWidget(UI.hint("바꾼 값은 '저장'을 누르면 바로 적용돼요. " + NOTES.get(kind, "크기·위치는 위치 설정 화면에서 바꿔요.")))
        self.form = UI.left_form()
        self.fields = {}
        cur = effective(ctl.cfg, kind)
        for it in items:
            key, label, typ, default = it[:4]
            extra = it[4] if len(it) > 4 else {}
            if typ == "head":
                self.form.addRow(UI.title(label))
                continue
            if typ == "choice":
                w = QComboBox()
                if isinstance(extra, dict) and extra.get("choices") == "places":
                    extra = list(PLACES)
                elif isinstance(extra, dict) and extra.get("choices") == "list":
                    extra = list(extra["list"])
                for val, text in extra:
                    w.addItem(text, val)
                i = w.findData(cur[key])
                w.setCurrentIndex(max(i, 0))
                hint_text = None
            elif typ == "toggle":
                w = QCheckBox(extra["check"]) if extra.get("check") else UI.Switch()      # check: 스위치 대신 체크박스
                w.setChecked(bool(cur[key]))
                hint_text = extra.get("hint")
            elif typ == "int":
                w = QSpinBox()
                w.setRange(extra.get("min", 0), extra.get("max", 999))
                w.setValue(int(cur[key]))
                hint_text = extra.get("hint")
            elif typ == "float":
                w = QDoubleSpinBox()
                w.setDecimals(1)
                w.setRange(extra.get("min", 0.0), extra.get("max", 999.0))
                w.setSingleStep(extra.get("step", 0.5))
                w.setValue(float(cur[key]))
                hint_text = extra.get("hint")
            elif typ == "text":
                w = QLineEdit(str(cur[key]))
                hint_text = extra.get("hint")
            elif typ == "lines":
                w = QPlainTextEdit("\n".join(cur[key] or []))
                w.setFixedHeight(76)
                hint_text = extra.get("hint")
            else:                                         # color
                w = UI.ColorButton(cur[key] or "", extra.get("default", "#0a84ff"))
                hint_text = None
            real = it[4] if len(it) > 4 and isinstance(it[4], dict) else {}
            UI.row(self.form, label, w, hint_text)
            self.fields[key] = (w, typ, real.get("top"))
        host = QWidget()
        host.setLayout(self.form)
        lay.addWidget(host)
        lay.addStretch(1)
        row = QHBoxLayout()
        reset, cancel, ok = QPushButton("기본값으로"), QPushButton("취소"), UI.primary(QPushButton("저장"))
        reset.clicked.connect(self.reset_defaults)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self.save)
        row.addWidget(reset)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        self.setMinimumWidth(500)                       # 높이는 내용에 맞게 (고정하면 줄이 겹쳐요)
        self.adjustSize()

    def value_of(self, key):
        w, typ, _top = self.fields[key]
        if typ == "choice":
            return w.currentData()
        if typ == "toggle":
            return w.isChecked()
        if typ in ("int", "float"):
            return w.value()
        if typ == "text":
            return w.text().strip()
        if typ == "lines":
            return [x.strip() for x in w.toPlainText().splitlines() if x.strip()]
        return w.value()

    def reset_defaults(self):
        for it in self.items:
            key, typ, d = it[0], it[2], it[3]
            if typ == "head":
                continue
            w = self.fields[key][0]
            if typ == "choice":
                w.setCurrentIndex(max(w.findData(d), 0))
            elif typ == "toggle":
                w.setChecked(bool(d))
            elif typ == "int":
                w.setValue(int(d))
            elif typ == "float":
                w.setValue(float(d))
            elif typ == "text":
                w.setText(str(d))
            elif typ == "lines":
                w.setPlainText("\n".join(d))
            else:
                w.set_value(d)

    def save(self):
        cfg = self.ctl.cfg
        own = {}
        for it in self.items:
            key = it[0]
            if it[2] == "head":
                continue
            val = self.value_of(key)
            top = self.fields[key][2]
            if top == "chime.times":
                val = clean_times(val)
            if top:
                set_path(cfg, top, val)
            else:
                own[key] = val
        cfg.setdefault("widgets", {})[self.kind] = own
        self.ctl.apply_widget_settings()
        self.accept()
