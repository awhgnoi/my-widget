"""설정창 '날씨 장소' 탭: 장소 추가·삭제·이름 바꾸기·순서 바꾸기, 주소 / 지도 링크 / 좌표로 위치 정하기."""
import threading
from urllib.parse import quote

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QPushButton, QVBoxLayout,
                               QWidget)

import geo
import ui_style as UI
import weather
from common import open_target


class Job(QObject):
    """오래 걸리는 일(인터넷 검색)을 따로 돌리고 결과를 화면 쪽으로 돌려줘요."""
    done = Signal(object, object)                   # (결과, 오류)

    def run(self, fn):
        def work():
            try:
                res, err = fn(), None
            except Exception as exc:                # noqa: BLE001
                res, err = None, exc
            self.done.emit(res, err)
        threading.Thread(target=work, daemon=True).start()


class PlacesTab(QWidget):
    changed = Signal()                              # 장소 목록이 바뀜 (다른 탭의 장소 선택 목록 갱신용)

    def __init__(self, cfg):
        super().__init__()
        self.places = []
        self.next_id = 1000
        for i, p in enumerate(cfg.get("places", [])):
            d = {"name": p.get("name", f"장소 {i + 1}"), "query": p.get("query", ""), "lat": p.get("lat"), "lon": p.get("lon"), "url": p.get("url", ""), "_orig": i, "_id": i}
            self.places.append(d)
        if not self.places:
            self.places.append(self.new_place(1))
        self.row = 0
        self.jobs = []
        self.pending = set()
        self.cands = []
        self.loading = False

        lay = QVBoxLayout(self)
        lay.addWidget(UI.title("날씨 장소"))
        lay.addWidget(UI.hint("날씨 박스의 장소 이름을 누르면 아래 순서대로 바뀌어요. 이름과 주소만 적으면 위치는 자동으로 찾아요."))
        top = QHBoxLayout()
        self.list = QListWidget()
        self.list.setMinimumHeight(110)
        self.list.setMaximumHeight(170)
        self.list.currentRowChanged.connect(self.select)
        top.addWidget(self.list, 1)
        side = QVBoxLayout()
        for text, fn in (("추가", self.add_place), ("삭제", self.del_place), ("위로", lambda: self.move(-1)), ("아래로", lambda: self.move(1))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            if text == "삭제":
                UI.danger(b)
            side.addWidget(b)
        side.addStretch(1)
        top.addLayout(side)
        lay.addLayout(top)

        form = UI.left_form()
        self.name = QLineEdit()
        self.name.textEdited.connect(self.on_name)
        self.query = QLineEdit()
        self.query.setPlaceholderText("예: 서울 서초구 양재동")
        self.query.textEdited.connect(self.on_query)
        self.query.editingFinished.connect(self.auto_find)
        self.find_btn = QPushButton("주소로 위치 찾기")
        self.find_btn.clicked.connect(lambda: self.find_location(True))
        self.more_btn = QPushButton("다른 후보 보기")
        self.more_btn.clicked.connect(self.pick_candidate)
        self.more_btn.hide()
        qrow = QHBoxLayout()
        qrow.addWidget(self.query, 1)
        qrow.addWidget(self.find_btn)
        qrow.addWidget(self.more_btn)
        host = QWidget()
        host.setLayout(qrow)
        qrow.setContentsMargins(0, 0, 0, 0)
        self.link = QLineEdit()
        self.link.setPlaceholderText("네이버 지도 링크 또는 '위도, 경도' (예: 37.4846, 127.0346)")
        self.link.returnPressed.connect(self.apply_link)
        self.link_btn = QPushButton("적용")
        self.link_btn.clicked.connect(self.apply_link)
        self.naver_btn = QPushButton("네이버 지도에서 찾기")
        self.naver_btn.clicked.connect(self.open_naver)
        lrow = QHBoxLayout()
        lrow.addWidget(self.link, 1)
        lrow.addWidget(self.link_btn)
        lrow.addWidget(self.naver_btn)
        host2 = QWidget()
        host2.setLayout(lrow)
        lrow.setContentsMargins(0, 0, 0, 0)
        form.addRow("이름", self.name)
        form.addRow("주소", host)
        form.addRow("지도 링크·좌표", host2)
        self.status = UI.wrapped(QLabel())
        form.addRow("위치", self.status)
        wrap = QWidget()
        wrap.setLayout(form)
        lay.addWidget(wrap)
        lay.addWidget(UI.hint("네이버 지도에서 장소를 찾은 뒤 주소창의 링크를 붙여넣고 '적용'을 누르세요. 링크에서 좌표를 읽지 못하면 '확인 불가'로 표시돼요. "
                              "이 경우 주소 검색이나 '위도, 경도' 숫자를 쓰세요."))
        lay.addWidget(UI.hint("날씨 값은 Open-Meteo 에서 받아요. 네이버 날씨에는 확인된 공식 API가 없어서, 네이버와 값이 다를 수 있어요."))
        wf = UI.left_form()
        self.wurl = QLineEdit(cfg.get("weather_url", ""))
        wf.addRow("날씨 박스를 누르면 열 주소", self.wurl)
        self.purl = QLineEdit()
        self.purl.setPlaceholderText("선택: 이 장소만 따로 열 주소 (비우면 위 주소)")
        self.purl.textEdited.connect(self.on_purl)
        wf.addRow("선택한 장소의 주소", self.purl)
        self.wmodel = QComboBox()
        for m, name in weather.MODELS:
            self.wmodel.addItem(name, m)
        self.wmodel.setCurrentIndex(max(0, self.wmodel.findData(cfg.get("weather_model", ""))))
        wf.addRow("예보 모델 (Open-Meteo)", self.wmodel)
        self.wkey = QLineEdit(cfg.get("weather_kma_key", ""))
        self.wkey.setEchoMode(QLineEdit.Password)
        self.wkey.setPlaceholderText("선택: 기상청 초단기실황 인증키 (공공데이터포털 data.go.kr)")
        wf.addRow("기상청 인증키", self.wkey)
        wf.addRow("", UI.hint("인증키를 넣으면 '현재' 기온·습도·바람·비/눈이 기상청 관측값(네이버 날씨와 같은 기준)이 돼요. 시간별·일별 예보는 Open-Meteo 그대로예요. "
                              "weather.com 은 무료 공개 API가 없어서 쓰지 못해요. 인증키는 이 PC의 설정에만 저장되고 내보내기·GitHub 에는 들어가지 않아요."))
        host3 = QWidget()
        host3.setLayout(wf)
        lay.addWidget(host3)
        lay.addStretch(1)
        self.refresh_list(0)

    def new_place(self, n):
        self.next_id += 1
        return {"name": f"장소 {n}", "query": "", "lat": None, "lon": None, "url": "", "_orig": None, "_id": self.next_id}

    # --- 목록 ---
    def label(self, p):
        has = p.get("lat") is not None and p.get("lon") is not None
        return f"{p['name']}   ·   {p.get('query') or '주소 없음'}   ·   {'위치 설정됨' if has else '위치 미설정'}"

    def refresh_list(self, select):
        self.loading = True
        self.list.clear()
        for p in self.places:
            self.list.addItem(self.label(p))
        self.loading = False
        self.list.setCurrentRow(max(0, min(select, len(self.places) - 1)))
        self.changed.emit()

    def cur(self):
        return self.places[self.row] if 0 <= self.row < len(self.places) else None

    def select(self, row):
        if self.loading or row < 0:
            return
        self.row = row
        p = self.cur()
        self.name.setText(p["name"])
        self.query.setText(p.get("query", ""))
        self.purl.setText(p.get("url", ""))
        self.link.clear()
        self.cands = []
        self.more_btn.hide()
        self.show_status()

    def show_status(self, extra=""):
        p = self.cur()
        if p.get("lat") is not None and p.get("lon") is not None:
            txt = f"위도 {p['lat']:.5f} · 경도 {p['lon']:.5f}"
        else:
            txt = "미설정 — 설정하기 전에는 서울 시청 기준 날씨가 나와요"
        self.status.setText(txt + (f"\n{extra}" if extra else ""))
        self.list.item(self.row).setText(self.label(p))

    # --- 추가·삭제·이동 ---
    def add_place(self):
        self.places.append(self.new_place(len(self.places) + 1))
        self.refresh_list(len(self.places) - 1)
        self.name.setFocus()
        self.name.selectAll()

    def del_place(self):
        if len(self.places) <= 1:
            self.status.setText("장소는 하나 이상 있어야 해요.")
            return
        del self.places[self.row]
        self.refresh_list(min(self.row, len(self.places) - 1))

    def move(self, d):
        i, j = self.row, self.row + d
        if 0 <= j < len(self.places):
            self.places[i], self.places[j] = self.places[j], self.places[i]
            self.refresh_list(j)

    # --- 입력 ---
    def on_name(self, text):
        p = self.cur()
        if p is not None:
            p["name"] = text
            self.list.item(self.row).setText(self.label(p))
            self.changed.emit()

    def on_purl(self, text):
        p = self.cur()
        if p is not None:
            p["url"] = text.strip()

    def on_query(self, text):
        p = self.cur()
        if p is not None:
            p["query"] = text
            p["_dirty"] = True                         # 주소를 고쳤으니 위치를 다시 찾을 대상
            self.list.item(self.row).setText(self.label(p))

    # --- 위치 찾기 ---
    def auto_find(self):
        p = self.cur()
        q = p.get("query", "").strip() if p else ""
        if not q:
            return
        dirty = p.pop("_dirty", False)
        if dirty or (p.get("lat") is None and p.get("_tried") != q):
            self.find_location(False)

    def find_location(self, manual):
        p = self.cur()
        q = (p.get("query") or "").strip() if p else ""
        if not q:
            if manual:
                self.show_status("주소를 먼저 적어 주세요.")
            return
        row = self.row
        if (row, q) in self.pending:
            return
        p["_tried"] = q
        self.pending.add((row, q))
        self.status.setText(f"'{q}' 위치를 찾는 중…")
        job = Job()
        self.jobs.append(job)
        job.done.connect(lambda res, err, row=row, q=q, job=job: self.found(row, q, res, err, job))
        job.run(lambda: geo.search(q))

    def found(self, row, q, res, err, job):
        self.pending.discard((row, q))
        if job in self.jobs:
            self.jobs.remove(job)
        if row >= len(self.places) or self.places[row].get("query", "").strip() != q:
            return                                       # 그 사이 다른 장소/주소로 바뀌었으면 버려요
        p = self.places[row]
        if row != self.row:
            if res:
                p["lat"], p["lon"] = res[0]["lat"], res[0]["lon"]
                self.list.item(row).setText(self.label(p))
            return
        if err is not None:
            self.show_status(f"검색에 실패했어요: {err}")
        elif not res:
            self.show_status("주소로 위치를 찾지 못했어요 (확인 불가). 지도 링크나 '위도, 경도'를 붙여넣어 주세요.")
        else:
            self.cands = res
            p["lat"], p["lon"] = res[0]["lat"], res[0]["lon"]
            self.show_status(f"찾은 곳: {res[0]['name'][:60]}")
            self.more_btn.setVisible(len(res) > 1)
        self.changed.emit()

    def pick_candidate(self):
        p = self.cur()
        if not self.cands or p is None:
            return
        labels = [f"{c['name'][:70]}  ({c['lat']:.4f}, {c['lon']:.4f})" for c in self.cands]
        pick, ok = QInputDialog.getItem(self, "위치 고르기", "맞는 곳을 고르세요", labels, 0, False)
        if ok:
            c = self.cands[labels.index(pick)]
            p["lat"], p["lon"] = c["lat"], c["lon"]
            self.show_status(f"고른 곳: {c['name'][:60]}")

    def apply_link(self):
        text = self.link.text().strip()
        p = self.cur()
        if not text or p is None:
            return
        row = self.row
        self.status.setText("좌표를 읽는 중…")
        job = Job()
        self.jobs.append(job)
        job.done.connect(lambda res, err, row=row, job=job: self.link_done(row, res, err, job))
        job.run(lambda: geo.from_text(text))

    def link_done(self, row, res, err, job):
        if job in self.jobs:
            self.jobs.remove(job)
        if row >= len(self.places):
            return
        p = self.places[row]
        if res:
            p["lat"], p["lon"] = res
            if row == self.row:
                self.link.clear()
                self.show_status("링크/좌표에서 위치를 읽었어요.")
        elif row == self.row:
            self.show_status("링크/글에서 좌표를 읽지 못했어요 (확인 불가). 주소 검색을 쓰거나 '위도, 경도' 숫자를 붙여넣어 주세요."
                             + (f" ({err})" if err else ""))
        self.changed.emit()

    def open_naver(self):
        p = self.cur()
        q = ((p.get("query") or p.get("name")) if p else "") or ""
        open_target("https://map.naver.com/p/search/" + quote(q) if q else "https://map.naver.com/")

    # --- 저장용 ---
    def names(self):
        return [p["name"] or f"장소 {i + 1}" for i, p in enumerate(self.places)]

    def index_of(self, pid):
        """장소 고유 번호 → 지금 목록에서의 순서 (없으면 None)."""
        for i, p in enumerate(self.places):
            if p.get("_id") == pid:
                return i
        return None

    def remap(self, old_index):
        """예전 장소 번호 → 지금 번호 (지워졌으면 0)."""
        for i, p in enumerate(self.places):
            if p.get("_orig") == old_index:
                return i
        return 0

    def collect(self):
        out = []
        for i, p in enumerate(self.places):
            d = {"name": p["name"].strip() or f"장소 {i + 1}", "query": p.get("query", "").strip(),
                 "lat": p.get("lat"), "lon": p.get("lon")}
            if (p.get("url") or "").strip():
                d["url"] = p["url"].strip()
            out.append(d)
        return out
