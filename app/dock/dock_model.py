"""독의 순수 계산 (Qt 없이 단독으로 동작).
 - 고정한 프로그램 목록(앞쪽 = 독, 서랍)의 저장 형식과 편집(추가·이동·제거·서랍 오가기)
 - 열려 있는 창을 프로그램에 짝짓기 (같은 크롬이라도 '앱 창'과 일반 창을 구분)
 - 아이콘 확대 효과·칸 배치·화면 안으로 줄이기 계산, 창이 겹쳐 쌓인 모양, 왼쪽 클릭이 할 일
길이 단위는 '프로토타입 단위'예요 (아이콘 54, 간격 10). 실제 화면에서는 배율(u)을 곱해서 써요."""
import hashlib
import os
import re

IC = 54.0                       # 아이콘 기본 크기
GAP = 10.0                      # 칸 사이 간격
PAD = 12.0                      # 독 안쪽 여백
SEP_BOX = 9.0                   # 구분선 칸 (선 1 + 양옆 4)
TILE_W = {"dl": 54.0, "memo": 100.0, "calc": 100.0, "clock": 128.0}
MAG = (1.42, 1.18, 1.06, 1.0)   # 마우스가 올라간 아이콘(0)과 옆(1, 2, 3칸 이상)의 확대 배율
LIFT = 14.0                     # 확대될 때 위로 더 뜨는 정도 (배율 1 당)
SMALL = 0.6                     # 서랍 안 작은 아이콘 배율
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "whale.exe", "vivaldi.exe", "opera.exe"}   # 한 프로그램이 '앱 창'을 여러 개 가질 수 있는 것들
PROXY_EXES = {"chrome_proxy.exe": "chrome.exe", "msedge_proxy.exe": "msedge.exe"}   # 크롬·엣지가 '앱으로 설치'한 바로가기가 부르는 실행 파일 (실제 창은 chrome.exe, msedge.exe 에서 열려요)
MAX_APPS = 40


# ───────────── 저장 형식 ─────────────
def make_id(path, args=""):
    key = str(path).strip().lower() + "|" + str(args).strip().lower()
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]


def default_name(path):
    base = os.path.basename(str(path).replace("\\", "/").rstrip("/")) or str(path)
    stem = os.path.splitext(base)[0]
    return stem or base


def clean_entry(d):
    """저장된 항목 하나 → {'id','name','path','args','match'}. 이상하면 None."""
    if not isinstance(d, dict):
        return None
    path = str(d.get("path") or "").strip()
    if not path:
        return None
    args = str(d.get("args") or "").strip()
    name = str(d.get("name") or "").strip() or default_name(path)
    raw = d.get("match")
    match = [str(x).strip() for x in raw if str(x).strip()] if isinstance(raw, list) else []
    return {"id": make_id(path, args), "name": name[:60], "path": path, "args": args, "match": match}


def public(entry):
    """파일에 저장할 모양 (id 는 경로에서 다시 만들어요)."""
    out = {"name": entry["name"], "path": entry["path"]}
    if entry.get("args"):
        out["args"] = entry["args"]
    if entry.get("match"):
        out["match"] = list(entry["match"])
    return out


class DockData:
    """독 목록(apps)과 서랍 목록(drawer). 같은 프로그램은 둘 중 한 곳에만 있어요."""

    def __init__(self, apps=None, drawer=None):
        self.apps, self.drawer = [], []
        seen = set()
        for lst, src in ((self.apps, apps), (self.drawer, drawer)):
            for raw in src or []:
                e = clean_entry(raw)
                if e and e["id"] not in seen and len(self.apps) + len(self.drawer) < MAX_APPS:
                    seen.add(e["id"])
                    lst.append(e)

    @classmethod
    def from_json(cls, data):
        data = data if isinstance(data, dict) else {}
        return cls(data.get("apps"), data.get("drawer"))

    def to_json(self):
        return {"version": 1, "apps": [public(e) for e in self.apps], "drawer": [public(e) for e in self.drawer]}

    def ids(self):
        return [e["id"] for e in self.apps]

    def index(self, id_):
        return next((i for i, e in enumerate(self.apps) if e["id"] == id_), -1)

    def find(self, id_):
        return next((e for e in self.apps + self.drawer if e["id"] == id_), None)

    def where(self, id_):
        if self.index(id_) >= 0:
            return "dock"
        if any(e["id"] == id_ for e in self.drawer):
            return "drawer"
        return None

    def _take(self, id_):
        for lst in (self.apps, self.drawer):
            for i, e in enumerate(lst):
                if e["id"] == id_:
                    return lst.pop(i)
        return None

    def add(self, entry, index=None, drawer=False):
        """새 항목을 독(또는 서랍)에 넣어요. 이미 어딘가에 있으면 옮겨요. 넣었으면 True (개수 한도를 넘으면 False)."""
        e = clean_entry(entry)
        if not e:
            return False
        cur = self._take(e["id"])
        if cur is not None:
            e = dict(cur, name=cur["name"])
        elif len(self.apps) + len(self.drawer) >= MAX_APPS:
            return False
        lst = self.drawer if drawer else self.apps
        i = len(lst) if index is None else max(0, min(len(lst), int(index)))
        lst.insert(i, e)
        return True

    def move(self, id_, index):
        """독 안에서 위치만 바꿔요 (서랍에 있으면 독으로 옮겨요)."""
        e = self._take(id_)
        if e is None:
            return False
        i = max(0, min(len(self.apps), int(index)))
        self.apps.insert(i, e)
        return True

    def remove(self, id_):
        return self._take(id_) is not None

    def to_drawer(self, id_, index=None):
        e = self._take(id_)
        if e is None:
            return False
        i = len(self.drawer) if index is None else max(0, min(len(self.drawer), int(index)))
        self.drawer.insert(i, e)
        return True


# ───────────── 열린 창 ↔ 프로그램 짝짓기 ─────────────
def exe_name(path):
    return os.path.basename(str(path).replace("\\", "/")).lower()


def real_exe(path):
    """실행 파일 경로를 소문자로. 크롬·엣지의 앱 바로가기용 프록시(chrome_proxy.exe)는 창이 열리는 진짜 브라우저 이름으로 바꿔요."""
    p = str(path or "").lower()
    cut = max(p.rfind("\\"), p.rfind("/"))
    name = p[cut + 1:]
    return p[:cut + 1] + PROXY_EXES[name] if name in PROXY_EXES else p


_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff"), None)
_BROWSER_TITLE = re.compile(r"\s[-\u2013\u2014]\s(?:google\s)?chrome(?:\s(?:beta|dev|canary))?$|\s[-\u2013\u2014]\s(?:microsoft\s)?edge$|"
                            r"\s[-\u2013\u2014]\s(?:brave|vivaldi|opera|whale|chromium)$", re.I)


def squash(text):
    """비교용 글: 소문자로 바꾸고 공백·보이지 않는 글자를 없애요 (예: '네이버 지도' 와 '네이버지도' 가 같아져요)."""
    return "".join(str(text or "").translate(_INVISIBLE).lower().split())


def is_browser_title(title):
    """보통 브라우저 창의 제목인가: 제목 끝에 ' - Chrome' 같은 브라우저 이름이 붙어요. 앱 창(바로가기로 설치한 앱)은 이게 안 붙어요."""
    return bool(_BROWSER_TITLE.search(str(title or "").translate(_INVISIBLE).strip()))


def is_app_kind(entry, target):
    """크롬 같은 브라우저의 '앱 창' 바로가기인가 (실행 인수에 --app 이 있거나, 창 제목 키워드를 따로 적어 둔 경우)."""
    exe, args = target
    if exe_name(real_exe(exe)) not in BROWSERS:
        return False
    return "--app" in (args or "").lower() or bool(entry.get("match"))


def keywords(entry):
    """앱 창 제목에서 찾을 글자들: 따로 적은 match, 없으면 항목 이름. 공백은 무시해서 비교해요."""
    kw = [squash(k) for k in entry.get("match") or [] if k]
    kw = [k for k in kw if k]
    return kw or ([squash(entry["name"])] if entry.get("name") and squash(entry["name"]) else [])


def group_windows(entries, windows, targets):
    """entries: 독·서랍 항목들, windows: [{'hwnd','title','exe','z',…}] (앞에 있는 창부터), targets: {id: (실행 파일 경로, 인수)}.
    돌려주는 값: (by_id = {id: [창…]}, extras = [{'exe', 'windows'}…] — 고정하지 않았지만 열려 있는 프로그램들).
    같은 브라우저 안에서는 '앱 창'(제목 끝에 브라우저 이름이 없는 창)만 앱 항목이 가져가고, 일반 브라우저 창은 일반 브라우저 항목으로 가요."""
    by_id = {e["id"]: [] for e in entries}
    by_path, by_name = {}, {}
    for e in entries:
        exe = real_exe((targets.get(e["id"]) or ("", ""))[0])
        if exe:
            by_path.setdefault(exe, []).append(e)
            by_name.setdefault(exe_name(exe), []).append(e)
    extras = {}
    for w in windows:
        wexe = real_exe(w.get("exe") or "")
        cands = by_path.get(wexe)
        if not cands:
            by = by_name.get(exe_name(wexe)) if wexe else None
            same = by and len({real_exe((targets.get(x["id"]) or ("", ""))[0]) for x in by}) == 1
            cands = by if same else None                 # 경로는 달라도 이름이 같고, 그 이름을 가진 프로그램이 한 종류뿐일 때만 (예: 스토어판 메모장)
        picked = None
        if cands:
            title = squash(w.get("title"))
            if not is_browser_title(w.get("title")):
                best = 0
                for e in cands:                                 # 제목에 들어 있는 글자가 가장 긴(= 가장 구체적인) 앱 항목이 가져가요 (예: 'YouTube' 보다 'YouTube Music')
                    if is_app_kind(e, targets[e["id"]]):
                        n = max((len(k) for k in keywords(e) if k in title), default=0)
                        if n > best:
                            picked, best = e, n
            if picked is None:
                plain = [e for e in cands if not is_app_kind(e, targets[e["id"]])]
                picked = plain[0] if plain else None
        if picked is not None:
            by_id[picked["id"]].append(w)
        elif wexe:
            extras.setdefault(wexe, []).append(w)
    return by_id, [{"exe": k, "windows": v} for k, v in extras.items()]


def click_action(wins, fg_hwnd):
    """아이콘을 왼쪽 클릭했을 때: 열린 창이 없으면 실행, 있으면 그 창으로.
    wins = 그 프로그램의 창들 (앞에 있는 창부터). 이미 그 프로그램이 앞에 있고 창이 여럿이면 다음 창으로 넘어가요 (Alt+Tab 처럼)."""
    if not wins:
        return ("launch", 0)
    order = [w["hwnd"] for w in wins]
    if fg_hwnd in order:
        if len(order) == 1:
            return ("none", order[0])
        return ("activate", order[(order.index(fg_hwnd) + 1) % len(order)])
    return ("activate", order[0])


# ───────────── 배치 ─────────────
def magnified(n, hover, u, base=IC):
    """아이콘 n 개의 크기: 마우스가 올라간 번호(hover)에 가까울수록 커져요. hover 가 None 이면 모두 기본 크기."""
    if hover is None:
        return [base * u] * n
    return [base * u * MAG[min(len(MAG) - 1, abs(i - hover))] for i in range(n)]


def layout(n_pinned, n_run, hover, u, base=IC, gap_scale=1.0, sizes=None):
    """독 안쪽 배치 (왼쪽 끝 = 0). 돌려주는 값:
      dict(icons=[(x, 크기)…], seps=[x…], dl=x, memo=x, calc=x, clock=x, width=전체 폭, pill_h=판 높이)
    아이콘은 고정한 것들 다음에 (있으면) 구분선을 두고 '열려 있지만 고정하지 않은' 것들이 와요.
    sizes 를 주면(움직이는 중인 크기) 확대 계산 대신 그 크기를 그대로 써요."""
    n = n_pinned + n_run
    sizes = list(sizes) if sizes is not None else magnified(n, hover, u, base)
    gap = GAP * u * gap_scale
    x = PAD * u
    out = {"icons": [], "seps": [], "dl": x}
    x += TILE_W["dl"] * u + gap
    out["seps"].append(x + 4 * u)
    x += SEP_BOX * u + gap
    for i in range(n):
        if i == n_pinned and n_run:
            x -= gap - 5 * u
            out["seps"].append(x)
            x += 1 * u + 5 * u
        out["icons"].append((x, sizes[i]))
        x += sizes[i] + gap
    if n:
        x -= gap
    x += gap
    out["seps"].append(x + 4 * u)
    x += SEP_BOX * u + gap
    for key in ("memo", "calc", "clock"):
        out[key] = x
        x += TILE_W[key] * u + gap
    x -= gap
    out["width"] = x + PAD * u
    out["pill_h"] = (base + 2 * PAD) * u
    return out


def max_width(n_pinned, n_run, u, base=IC):
    """아이콘이 가장 크게 확대됐을 때의 폭 (창 크기와 화면 안으로 줄이는 계산에 써요)."""
    best = layout(n_pinned, n_run, None, u, base)["width"]
    for h in range(n_pinned + n_run):
        best = max(best, layout(n_pinned, n_run, h, u, base)["width"])
    return best


def fit_scale(width, screen_w, edge=10, max_pct=100):
    """독 전체가 화면 가로 안에 들어오도록 줄이는 배율 (1 이하). max_pct = 화면 가로에서 독이 차지해도 되는 최대 비율(%)."""
    avail = max(100.0, screen_w - 2 * edge)
    avail = min(avail, max(100.0, screen_w * max(30.0, min(100.0, float(max_pct))) / 100.0))
    return min(1.0, avail / max(1.0, width))


def run_dots(n_windows):
    """아이콘 아래 '열려 있음' 점 개수: 창이 없으면 0, 하나면 1, 둘 이상이면 2 (아이콘을 겹쳐 그리지 않아요)."""
    n = int(n_windows or 0)
    return 0 if n <= 0 else (1 if n == 1 else 2)


def clamp_left(center, width, lo, hi, edge=10):
    """가운데가 center 인 폭 width 의 상자를 [lo+edge, hi-edge] 안으로 맞춘 왼쪽 값."""
    left = center - width / 2.0
    return max(lo + edge, min(hi - edge - width, left))


def flyout_pos(fly, bar, gap, scr, center_x=None, edge=8):
    """윈도우의 '숨겨진 아이콘' 창 fly=(왼,위,오른,아래) 를 상태 막대 bar=(왼,위,오른,아래) 의 ^ 단추 쪽으로 옮길 때의 왼쪽 위 자리 (x, y).
    막대가 화면 아래쪽 절반에 있으면 막대 위로 gap 만큼 띄우고, 위쪽 절반이면 막대 아래에 놓아요.
    가로는 center_x(^ 단추의 가운데)에 맞추되 막대의 오른쪽 끝을 넘지 않고, 화면 scr=(왼,위,오른,아래) 안에 edge 만큼 떨어져 들어오게 해요."""
    fw, fh = fly[2] - fly[0], fly[3] - fly[1]
    cx = (bar[0] + bar[2]) / 2.0 if center_x is None else center_x
    x = min(cx - fw / 2.0, bar[2] - fw)
    x = max(scr[0] + edge, min(x, scr[2] - edge - fw))
    below = (bar[1] + bar[3]) / 2.0 < (scr[1] + scr[3]) / 2.0
    y = bar[3] + gap if below else bar[1] - gap - fh
    y = max(scr[1] + edge, min(y, scr[3] - edge - fh))
    return round(x), round(y)


def drop_index(xs, x):
    """끌고 있는 아이콘을 x 에서 놓으면 들어갈 자리 번호. xs = 현재 아이콘들의 가운데 x 목록."""
    for i, cx in enumerate(xs):
        if x < cx:
            return i
    return len(xs)


# ───────────── 달력 (시계 칸을 누르면 뜨는 작은 달력) ─────────────
def month_grid(year, month, week_start=0):
    """그 달을 담는 6주 × 7일 날짜 표 (datetime.date). week_start: 0 = 일요일부터, 1 = 월요일부터. 앞뒤 달의 날짜도 채워져요."""
    from datetime import date, timedelta
    first = date(int(year), int(month), 1)
    back = first.weekday() if int(week_start) == 1 else (first.weekday() + 1) % 7
    start = first - timedelta(days=back)
    return [[start + timedelta(days=r * 7 + c) for c in range(7)] for r in range(6)]


def shift_month(year, month, delta):
    """(year, month) 에서 delta 달 뒤(음수면 앞)의 (year, month)."""
    m = int(year) * 12 + (int(month) - 1) + int(delta)
    return m // 12, m % 12 + 1


# ───────────── 알림·표시용 글 ─────────────
def clock_parts(now):
    """시계 칸 글: ('오후', '8:24', '12월 13일 일')."""
    wd = "월화수목금토일"[now.weekday()]
    return ("오전" if now.hour < 12 else "오후", f"{now.hour % 12 or 12}:{now.minute:02d}", f"{now.month}월 {now.day}일 {wd}")


EXT_COLORS = {
    "pdf": "#e03131", "skp": "#c0392b", "jpg": "#2f9e44", "jpeg": "#2f9e44", "png": "#2f9e44", "gif": "#2f9e44", "webp": "#2f9e44",
    "xlsx": "#1e7d43", "xls": "#1e7d43", "csv": "#1e7d43", "docx": "#2b579a", "doc": "#2b579a", "hwp": "#1c6cb8", "hwpx": "#1c6cb8",
    "pptx": "#d24726", "ppt": "#d24726", "zip": "#868e96", "7z": "#868e96", "rar": "#868e96", "exe": "#495057", "msi": "#495057",
    "txt": "#6b7280", "dwg": "#e8590c", "dxf": "#e8590c", "mp4": "#7048e8", "mp3": "#d6336c", "skb": "#c0392b",
}


def ext_badge(name):
    """파일 이름 → (표시 글자 최대 4자, 색). 확장자가 없으면 ('', 회색)."""
    ext = os.path.splitext(str(name))[1].lstrip(".").lower()
    return ext[:4].upper(), EXT_COLORS.get(ext, "#6b7280")


# ───────────── 계산기 ─────────────
def calc_fmt(x):
    """계산기 화면에 보일 글: 11자 안에 들어가게 소수 자릿수를 줄이고, 그래도 넘으면 지수 표기."""
    import math
    import re
    if not math.isfinite(x):
        return "오류"
    v = float(f"{x:.11g}")
    for prec in range(11, 0, -1):
        s = f"{v:.{prec}g}"
        if "e" not in s and len(s) <= 11:
            return s
    return re.sub(r"e([+-])0+(\d)", r"e\1\2", f"{v:.5e}")


def calc_run(a, b, op):
    if op == "+":
        return a + b
    if op == "\u2212" or op == "-":
        return a - b
    if op == "\u00d7" or op == "*":
        return a * b
    if op == "\u00f7" or op == "/":
        return float("nan") if b == 0 else a / b
    return b


class Calc:
    """아이폰 계산기처럼 동작하는 간단한 계산기 (버튼을 누른 순서대로 계산해요)."""
    OPS = ("\u00f7", "\u00d7", "\u2212", "+")
    ALIAS = {"*": "\u00d7", "/": "\u00f7", "-": "\u2212"}

    def __init__(self):
        self.reset()

    def reset(self):
        self.disp, self.acc, self.op, self.fresh = "0", None, None, True
        self.line = ""                                                # 화면 윗줄(연한 색)에 보일 입력한 수식

    def _cur(self):
        try:
            return float(self.disp)
        except ValueError:
            return float("nan")

    def press(self, k):
        k = self.ALIAS.get(k, k)
        cur = self._cur()
        if len(k) == 1 and k.isdigit():
            self.disp = k if self.fresh or self.disp == "0" else (self.disp + k if len(self.disp) < 11 else self.disp)
            self.fresh = False
        elif k == ".":
            self.disp = "0." if self.fresh else (self.disp if "." in self.disp else self.disp + ".")
            self.fresh = False
        elif k == "AC":
            self.reset()
        elif k == "\u00b1":
            self.disp = calc_fmt(-cur)
        elif k == "%":
            self.disp = calc_fmt(cur / 100)
        elif k == "\u232b":                                           # 지우기(한 글자)
            if not self.fresh and self.disp not in ("0", "\uc624\ub958") and len(self.disp) > 1:
                self.disp = self.disp[:-1] if self.disp[:-1] not in ("-", "") else "0"
            else:
                self.disp, self.fresh = "0", True if self.disp in ("0", "\uc624\ub958") else self.fresh
        elif k == "=":
            if self.op is None or self.acc is None:
                return
            self.line = f"{calc_fmt(self.acc)} {self.op} {calc_fmt(cur)} ="
            self.disp = calc_fmt(calc_run(self.acc, cur, self.op))
            self.acc, self.op, self.fresh = None, None, True
        elif k in self.OPS:
            acc = calc_run(self.acc, cur, self.op) if self.op is not None and self.acc is not None and not self.fresh else cur
            self.acc, self.op, self.fresh, self.disp = acc, k, True, calc_fmt(acc)
            self.line = f"{calc_fmt(acc)} {k}"


# ───────────────────────── 공학용 계산기 ─────────────────────────
class CalcError(Exception):
    pass


class SciCalc:
    """공학용 계산기: 수식을 입력한 대로 모아 두었다가 '='를 누르면 한 번에 계산해요(곱셈·나눗셈이 먼저, 괄호·거듭제곱·함수 지원).
    화면 윗줄(line)에는 입력한 수식이, 아랫줄(disp)에는 입력 중인 숫자나 지금까지의 계산값이 나와요."""
    BIN = ("+", "\u2212", "\u00d7", "\u00f7", "^")
    POST = ("!", "%", "\u00b2", "\u00b3", "\u207b\u00b9")                 # ! % ² ³ ⁻¹
    FUNCS = ("sin(", "cos(", "tan(", "asin(", "acos(", "atan(", "ln(", "log(", "\u221a(", "\u221b(", "exp(", "tenpow(")
    CONSTS = {"\u03c0": 3.141592653589793, "e": 2.718281828459045}
    SHOW = {"asin(": "sin\u207b\u00b9(", "acos(": "cos\u207b\u00b9(", "atan(": "tan\u207b\u00b9(", "exp(": "e\u02e3(", "tenpow(": "10\u02e3(", "*": "\u00d7"}
    MAXLEN = 15

    def __init__(self, deg=True):
        self.deg = deg
        self.reset()

    def reset(self):
        self.toks, self.done, self.result = [], False, ""
        self.disp, self.line = "0", ""

    # --- 토큰 종류
    @staticmethod
    def _isnum(t):
        return bool(t) and (t[0] in "0123456789.")

    def _operand_end(self, t):
        return self._isnum(t) or t in self.CONSTS or t == ")" or t in self.POST

    def _depth(self):
        d = 0
        for t in self.toks:
            if t in self.FUNCS or t == "(":
                d += 1
            elif t == ")":
                d -= 1
        return d

    # --- 입력
    def press(self, k):
        k = {"*": "\u00d7", "/": "\u00f7", "-": "\u2212", "\u00b7": "\u00d7"}.get(k, k)
        if k == "AC":
            self.reset()
            return
        if k == "\u232b":
            self._backspace()
        elif k == "=":
            self._equals()
        else:
            self._enter(k)
        self._refresh()

    def _fresh_start(self):
        """'=' 뒤에 새로 입력을 시작할 때: 이전 식을 비워요."""
        if self.done:
            self.toks.clear()                                       # 같은 목록 객체를 그대로 써서 호출한 쪽의 참조가 어긋나지 않게 해요
            self.done, self.result = False, ""

    def _enter(self, k):
        t = self.toks
        if k in ("\u00b1",):
            self._negate()
            return
        if k in tuple("0123456789."):
            self._fresh_start()
            if t and self._isnum(t[-1]) and "e" not in t[-1]:
                cur = t[-1]
                if k == "." and "." in cur:
                    return
                if len(cur) < self.MAXLEN:
                    t[-1] = cur + k
                return
            if t and self._operand_end(t[-1]):
                t.append("\u00d7")
            t.append("0." if k == "." else k)
            return
        if k in self.BIN:
            if self.done:
                if self.result in ("", "\uc624\ub958"):
                    self.reset()
                else:
                    self.toks, self.done = [self.result], False
                    t = self.toks
            if not t:
                if k == "\u2212":
                    t.append("\u2212")
                elif k in ("+",):
                    return
                else:
                    t.extend(["0", k])
                return
            if t[-1] in self.BIN:
                if k == "\u2212" and t[-1] in ("\u00d7", "\u00f7", "^"):
                    t.append("\u2212")                              # 5×−3 처럼 뒤의 마이너스는 부호
                else:
                    t[-1] = k
            elif t[-1] == "(" or t[-1] in self.FUNCS:
                if k == "\u2212":
                    t.append("\u2212")
            else:
                t.append(k)
            return
        if k in self.POST:
            self._fresh_start()
            if t and self._operand_end(t[-1]):
                t.append(k)
            return
        if k in self.CONSTS or k in self.FUNCS or k == "(":
            self._fresh_start()
            if t and self._operand_end(t[-1]):
                if k not in self.CONSTS or not (self._isnum(t[-1])):      # 2π 처럼 숫자 바로 뒤의 상수는 곱하기를 생략
                    t.append("\u00d7")
            t.append(k)
            return
        if k == ")":
            if self._depth() > 0 and t and self._operand_end(t[-1]):
                t.append(")")

    def _negate(self):
        t = self.toks
        self._fresh_start()
        t = self.toks
        if not t:
            t.append("\u2212")
            return
        i = len(t) - 1
        if not self._operand_end(t[i]) or t[i] == ")":
            return
        unary = i >= 1 and t[i - 1] == "\u2212" and (i == 1 or t[i - 2] in self.BIN or t[i - 2] == "(" or t[i - 2] in self.FUNCS)
        if unary:
            del t[i - 1]
        else:
            t.insert(i, "\u2212")

    def _backspace(self):
        if self.done:
            self.reset()
            return
        t = self.toks
        if not t:
            return
        if self._isnum(t[-1]) and len(t[-1]) > 1:
            t[-1] = t[-1][:-1]
            if t[-1] in ("0", ""):
                t.pop()
        else:
            t.pop()

    def _equals(self):
        if self.done or not self.toks:
            return
        t = list(self.toks)
        while t and (t[-1] in self.BIN or t[-1] == "\u2212"):
            t.pop()
        if not t:
            return
        depth = 0
        for x in t:
            depth += 1 if (x in self.FUNCS or x == "(") else (-1 if x == ")" else 0)
        t.extend([")"] * max(0, depth))
        self.line_toks = t
        try:
            val = self.evaluate(t)
            self.result = repr(val)
            self.disp = calc_fmt(val)
            self.line = self.text_of(t) + " ="
        except CalcError:
            self.result, self.disp = "\uc624\ub958", "\uc624\ub958"
            self.line = self.text_of(t) + " ="
        self.toks = t
        self.done = True

    # --- 화면
    def text_of(self, toks):
        out = []
        for i, x in enumerate(toks):
            shown = self.SHOW.get(x, x)
            binary = x in self.BIN and (x != "\u2212" or (i > 0 and self._operand_end(toks[i - 1])))     # 맨 앞이나 연산자 뒤의 마이너스는 부호
            out.append(f" {shown} " if binary else shown)
        return "".join(out).strip()

    def _refresh(self):
        if self.done:
            return
        t = self.toks
        self.line = self.text_of(t)
        if not t:
            self.disp = "0"
            return
        if self._isnum(t[-1]):
            self.disp = t[-1]
            if len(t) == 1:
                return
        tt = list(t)
        while tt and (tt[-1] in self.BIN or tt[-1] == "\u2212"):
            tt.pop()
        depth = sum(1 if (x in self.FUNCS or x == "(") else (-1 if x == ")" else 0) for x in tt)
        tt.extend([")"] * max(0, depth))
        if not tt or (len(tt) == 1 and self._isnum(tt[0])):
            return
        try:
            self.disp = calc_fmt(self.evaluate(tt))
        except CalcError:
            pass                                                    # 아직 덜 쓴 식이면 아랫줄은 그대로 둬요

    # --- 계산 (eval 을 쓰지 않고 직접 해석해요)
    def evaluate(self, toks):
        import math
        self._t, self._i = list(toks), 0
        try:
            v = self._expr()
            if self._i != len(self._t):
                raise CalcError("식이 끝나지 않았어요")
            if isinstance(v, complex) or not math.isfinite(v):
                raise CalcError("계산할 수 없어요")
            return float(v)
        except (ZeroDivisionError, OverflowError, ValueError) as exc:
            raise CalcError(str(exc))

    def _peek(self):
        return self._t[self._i] if self._i < len(self._t) else None

    def _next(self):
        t = self._peek()
        self._i += 1
        return t

    def _expr(self):
        v = self._term()
        while self._peek() in ("+", "\u2212"):
            op = self._next()
            r = self._term()
            v = v + r if op == "+" else v - r
        return v

    def _starts_factor(self, t):
        return t is not None and (self._isnum(t) or t in self.CONSTS or t == "(" or t in self.FUNCS)

    def _term(self):
        v = self._unary()
        while True:
            t = self._peek()
            if t in ("\u00d7", "\u00f7"):
                self._next()
                r = self._unary()
                if t == "\u00d7":
                    v = v * r
                else:
                    if r == 0:
                        raise CalcError("0으로 나눌 수 없어요")
                    v = v / r
            elif self._starts_factor(t):                            # 2π, 3(4+5), 2sin(30) 처럼 곱하기 생략
                v = v * self._unary()
            else:
                return v

    def _unary(self):
        t = self._peek()
        if t in ("+", "\u2212"):
            self._next()
            v = self._unary()
            return -v if t == "\u2212" else v
        return self._power()

    def _power(self):
        base = self._postfix()
        if self._peek() == "^":
            self._next()
            ex = self._unary()
            if base == 0 and ex < 0:
                raise CalcError("0의 음수 거듭제곱")
            v = base ** ex
            if isinstance(v, complex):
                raise CalcError("실수가 아니에요")
            return v
        return base

    def _postfix(self):
        import math
        v = self._primary()
        while self._peek() in self.POST:
            p = self._next()
            if p == "!":
                if v < 0 or v != int(v) or v > 170:
                    raise CalcError("팩토리얼 범위 밖")
                v = float(math.factorial(int(v)))
            elif p == "%":
                v = v / 100
            elif p == "\u00b2":
                v = v * v
            elif p == "\u00b3":
                v = v * v * v
            elif p == "\u207b\u00b9":
                if v == 0:
                    raise CalcError("0의 역수")
                v = 1 / v
        return v

    def _primary(self):
        import math
        t = self._next()
        if t is None:
            raise CalcError("식이 덜 끝났어요")
        if self._isnum(t):
            try:
                return float(t)
            except ValueError:
                raise CalcError("숫자가 이상해요")
        if t in self.CONSTS:
            return self.CONSTS[t]
        if t == "(":
            v = self._expr()
            if self._next() != ")":
                raise CalcError("괄호가 안 닫혔어요")
            return v
        if t in self.FUNCS:
            v = self._expr()
            if self._peek() == ")":
                self._next()
            return self._func(t, v, math)
        raise CalcError("알 수 없는 입력")

    def _snap(self, v):
        return 0.0 if abs(v) < 1e-14 else v

    def _func(self, name, v, math):
        rad = (lambda x: x) if not self.deg else math.radians
        if name == "sin(":
            return self._snap(math.sin(rad(v)))
        if name == "cos(":
            return self._snap(math.cos(rad(v)))
        if name == "tan(":
            c = math.cos(rad(v))
            if abs(c) < 1e-14:
                raise CalcError("tan 정의 안 됨")
            return self._snap(math.tan(rad(v)))
        if name in ("asin(", "acos("):
            if v < -1 or v > 1:
                raise CalcError("범위 밖")
            r = math.asin(v) if name == "asin(" else math.acos(v)
            return math.degrees(r) if self.deg else r
        if name == "atan(":
            r = math.atan(v)
            return math.degrees(r) if self.deg else r
        if name == "ln(":
            if v <= 0:
                raise CalcError("로그의 값은 0보다 커야 해요")
            return math.log(v)
        if name == "log(":
            if v <= 0:
                raise CalcError("로그의 값은 0보다 커야 해요")
            return math.log10(v)
        if name == "\u221a(":
            if v < 0:
                raise CalcError("음수의 제곱근")
            return math.sqrt(v)
        if name == "\u221b(":
            return math.copysign(abs(v) ** (1 / 3), v)
        if name == "exp(":
            return math.exp(v)
        if name == "tenpow(":
            return 10.0 ** v
        raise CalcError("알 수 없는 함수")
