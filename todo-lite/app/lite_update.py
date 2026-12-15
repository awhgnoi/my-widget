"""GitHub 공개 저장소의 '폴더 하나'에서 새 버전을 받아 자동으로 바꿔 줘요. (공개 저장소만, 토큰 없음)
- 저장소에서 그 폴더(기본 todo-lite)를 마지막으로 바꾼 커밋 번호(sha)를 확인 → 지난번과 다르면 zip 을 받아 검사 → 내 자료 파일은 건드리지 않고 코드만 덮어써요.
- 덮어쓰기 전 원래 파일은 backups/code_시각/ 에 보관해요(최근 5개만 남겨요). 처음 한 번은 '기준점'만 기록하고 바꾸지 않아요.
- 부품 목록(requirements.txt)이 바뀌었으면 전용 환경(.venv)에 설치까지 한 뒤 다시 시작해요."""
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from paths import ROOT as HERE

API = "https://api.github.com"
ARCHIVE = "https://codeload.github.com"
STATE = "update_state.json"
KEEP = {"calendars.json", "lite.json", "todo.json", "holidays_user.json", "update_state.json"}      # 내 자료: 업데이트가 덮어쓰지 않아요
SKIP_DIRS = {".venv", "backups", "__pycache__", ".git"}
MAX_ZIP = 50 * 1024 * 1024
KEEP_BACKUPS = 5


def _unsafe(name):
    """zip 안의 파일 이름이 폴더 밖으로 나가는 모양인가: 위로 올라가기(..), 절대 경로, 드라이브 글자·':' 가 든 이름."""
    return ".." in name.replace("\\", "/").split("/") or ":" in name or name.startswith(("/", "\\"))


def _skip(rel):
    n = rel.name
    return any(x in SKIP_DIRS for x in rel.parts) or n in KEEP or n.endswith("cache.json") or n.startswith("widget.log") \
        or n.endswith((".tmp", ".pyc", ".lnk"))


def _get(url, headers=None, timeout=20, limit=1024 * 1024):
    req = urllib.request.Request(url, headers={"User-Agent": "todo-lite-updater", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("받을 파일이 너무 커요")
    return data


def explain(exc):
    import socket
    import urllib.error
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 404:
            return "저장소(또는 브랜치)를 찾지 못했어요. 이름이 맞는지, 공개(Public) 저장소인지 확인해 주세요."
        if exc.code in (403, 429):
            return "GitHub 요청 한도에 걸렸어요. 한두 시간 뒤에 다시 시도해 주세요."
        return f"GitHub 가 오류를 돌려줬어요 ({exc.code})."
    if isinstance(exc, (urllib.error.URLError, socket.timeout, TimeoutError)):
        return "인터넷에 연결하지 못했어요. 연결을 확인해 주세요."
    return f"{type(exc).__name__}: {exc}"[:160]


def valid_repo(repo):
    parts = str(repo).strip().split("/")
    ok = lambda s: bool(s) and not s.startswith(".") and all(c.isalnum() or c in "-_." for c in s)          # noqa: E731
    return len(parts) == 2 and ok(parts[0]) and ok(parts[1])


def valid_path(p):
    p = str(p).strip().strip("/")
    return bool(p) and not _unsafe(p) and all(c.isalnum() or c in "-_./" for c in p)


def latest_sha(repo, branch, path):
    """저장소의 path 폴더를 마지막으로 바꾼 커밋 번호 (다른 폴더만 바뀐 커밋은 무시해요)."""
    q = f"sha={urllib.request.quote(str(branch))}&path={urllib.request.quote(str(path).strip('/'))}&per_page=1"
    data = json.loads(_get(f"{API}/repos/{repo}/commits?{q}").decode("utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError(f"저장소에서 '{path}' 폴더를 찾지 못했어요")
    sha = str(data[0].get("sha", "")).strip()
    if len(sha) < 7 or not all(c in "0123456789abcdef" for c in sha):
        raise ValueError("커밋 번호를 읽지 못했어요")
    return sha


def read_state(root=HERE):
    try:
        return json.loads((Path(root) / STATE).read_text(encoding="utf-8"))
    except Exception:                                                  # noqa: BLE001
        return {}


def write_state(st, root=HERE):
    tmp = Path(root) / (STATE + ".tmp")
    try:
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, Path(root) / STATE)
    finally:
        if tmp.exists():
            tmp.unlink()


def prune_backups(root=HERE, keep=KEEP_BACKUPS):
    d = Path(root) / "backups"
    try:
        olds = sorted([p for p in d.iterdir() if p.is_dir() and p.name.startswith("code_")], key=lambda p: p.name)
        for p in olds[:-keep] if keep > 0 else olds:
            shutil.rmtree(p, ignore_errors=True)
    except OSError:
        pass


def apply_zip(data, path, root=HERE):
    """zip 안의 path 폴더 코드를 검사한 뒤 root 에 덮어써요. (바뀐 파일 수, 백업 폴더, requirements 바뀜 여부) 를 돌려줘요."""
    root = Path(root)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in z.namelist() if not n.endswith("/")]
    suffix = path.strip("/") + "/"
    base = None
    for n in names:
        if n.endswith(suffix + "main.py"):
            cand = n[: -len("main.py")]
            if cand + "app/lite_ctl.py" in names:
                base = cand
                break
    if base is None:
        raise ValueError("main.py 와 app/lite_ctl.py 가 있는 폴더를 찾지 못했어요")
    files = {}
    for n in names:
        if not n.startswith(base) or _unsafe(n[len(base):]):
            continue
        rel = Path(n[len(base):])
        if rel.is_absolute() or _skip(rel):
            continue
        files[rel] = z.read(n)
    for rel, b in files.items():                                       # 코드가 문법 오류 없이 읽히는지 먼저 확인해요
        if rel.suffix == ".py":
            compile(b, str(rel), "exec")
    bdir = root / "backups" / f"code_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    changed, req, done = 0, False, []
    try:
        for rel, b in files.items():
            dst = root / rel
            existed = dst.exists()
            if existed:
                if dst.read_bytes() == b:
                    continue
                (bdir / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, bdir / rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".tmp")
            try:
                tmp.write_bytes(b)
                os.replace(tmp, dst)
            finally:
                if tmp.exists():
                    tmp.unlink()
            done.append((rel, existed))
            changed += 1
            req = req or rel.name == "requirements.txt"
    except Exception:
        for rel, existed in reversed(done):                            # 절반만 바뀐 코드가 남지 않게 되돌려요
            try:
                if existed:
                    shutil.copy2(bdir / rel, root / rel)
                else:
                    (root / rel).unlink()
            except OSError:
                pass
        raise
    prune_backups(root)
    return changed, (str(bdir) if bdir.exists() else ""), req


def venv_python(root=HERE):
    p = Path(root) / ".venv" / "Scripts" / "pythonw.exe"
    return p if sys.platform.startswith("win") and p.exists() else None


def install_requirements(root=HERE):
    """부품 목록이 바뀌었으면 전용 환경에 설치해요 (윈도우 전용 환경이 있을 때만). 성공하면 True."""
    py = Path(root) / ".venv" / "Scripts" / "python.exe"
    if not (sys.platform.startswith("win") and py.exists()):
        return False
    try:
        r = subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(Path(root) / "requirements.txt"), "-q"],
                           cwd=str(root), timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except Exception:                                                  # noqa: BLE001
        return False


def check(repo, branch, path, force=False, apply=True, root=HERE):
    """한 번 확인해요. 결과: dict(status=..., msg=...). status: baseline/same/updated/available/error"""
    try:
        if not valid_repo(repo) or not valid_path(path):
            return {"status": "error", "msg": "저장소 이름은 '사용자/저장소', 폴더는 'todo-lite' 같은 모양이어야 해요"}
        st = read_state(root)
        sha = latest_sha(repo, branch, path)
        same_src = st.get("repo") == repo and st.get("branch") == branch and st.get("path") == path
        if same_src and st.get("sha") == sha:
            st["checked"] = time.time()
            write_state(st, root)
            return {"status": "same", "msg": "이미 최신이에요", "sha": sha}
        if not same_src and not force:
            write_state({"repo": repo, "branch": branch, "path": path, "sha": sha, "checked": time.time()}, root)
            return {"status": "baseline", "msg": "현재 버전을 기준으로 기록했어요. 다음 변경부터 자동으로 받아요", "sha": sha}
        if not apply:
            return {"status": "available", "msg": "새 버전이 있어요", "sha": sha}
        data = _get(f"{ARCHIVE}/{repo}/zip/{sha}", timeout=60, limit=MAX_ZIP)
        changed, bdir, req = apply_zip(data, path, root)
        inst = install_requirements(root) if req else True
        write_state({"repo": repo, "branch": branch, "path": path, "sha": sha, "checked": time.time(), "applied": time.time()}, root)
        return {"status": "updated", "msg": f"파일 {changed}개를 새로 받았어요", "sha": sha, "changed": changed, "backup": bdir,
                "req": req, "installed": inst}
    except Exception as exc:                                           # noqa: BLE001
        return {"status": "error", "msg": explain(exc)}


def peek(repo, branch, path, root=HERE):
    """새 버전이 있는지만 봐요 (아무것도 받거나 바꾸지 않아요). status: available / same / error"""
    try:
        if not valid_repo(repo) or not valid_path(path):
            return {"status": "error", "msg": "저장소 이름이나 폴더 모양이 올바르지 않아요"}
        sha = latest_sha(repo, branch, path)
        st = read_state(root)
        if st.get("repo") == repo and st.get("branch") == branch and st.get("path") == path and st.get("sha") == sha:
            return {"status": "same", "msg": "최신 버전이에요", "sha": sha}
        return {"status": "available", "msg": "새 버전이 있어요", "sha": sha}
    except Exception as exc:                                           # noqa: BLE001
        return {"status": "error", "msg": explain(exc)}


def restart():
    """새 프로그램을 띄워요(윈도우는 전용 환경의 pythonw 로 검은 창 없이). 이전 프로그램이 끝나길 기다리는 일은 새 프로그램이 직접 해요."""
    py = venv_python()
    if py is not None:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        subprocess.Popen([str(py), str(HERE / "main.py"), "--after-update"], cwd=str(HERE), close_fds=True, creationflags=flags)
    else:
        subprocess.Popen([sys.executable, str(HERE / "main.py"), "--after-update"], cwd=str(HERE), close_fds=True)


class _Worker(QThread):
    done = Signal(dict)

    def __init__(self, args, force, only_peek, parent=None):
        super().__init__(parent)
        self.args, self.force, self.only_peek = args, force, only_peek

    def run(self):
        self.done.emit(peek(*self.args) if self.only_peek else check(*self.args, force=self.force))


class LiteUpdater(QObject):
    """주기적으로 확인하고, 새 버전을 받으면 알림을 띄운 뒤 다시 시작해요."""
    finished = Signal(dict)
    PEEK_GAP = 300.0

    def __init__(self, ctl):
        super().__init__(ctl.app)
        self.ctl, self.worker = ctl, None
        self.available = False
        self._last_peek = -1e9
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.run(False))
        self.watch = QTimer(self)                                  # 설정과 상관없이 읽기만 하는 확인 (30분마다)
        self.watch.timeout.connect(self.refresh_available)
        self.watch.start(30 * 60 * 1000)
        QTimer.singleShot(8000, self.refresh_available)
        QTimer.singleShot(20000, lambda: self.run(False))
        self.reschedule()

    def args(self):
        c = self.ctl.conf
        return (c["update_repo"], c["update_branch"], c["update_path"])

    def reschedule(self):
        self.timer.stop()
        if self.ctl.conf["auto_update"]:
            self.timer.start(self.ctl.conf["update_hours"] * 3600 * 1000)

    def set_available(self, res):
        st = res.get("status")
        if st == "available":
            self.available = True
        elif st in ("same", "baseline", "updated"):
            self.available = False

    def refresh_available(self, force=False):
        now = time.monotonic()
        if not force and now - self._last_peek < self.PEEK_GAP:
            return False
        if self.worker and self.worker.isRunning():
            return False
        self._last_peek = now
        self.worker = _Worker(self.args(), False, True, self)
        self.worker.done.connect(self.set_available)
        self.worker.start()
        return True

    def run(self, force=False):
        if self.worker and self.worker.isRunning():
            return False
        if not force and not self.ctl.conf["auto_update"]:
            return False
        self.worker = _Worker(self.args(), force, False, self)
        self.worker.done.connect(self._done)
        self.worker.start()
        return True

    def _done(self, res):
        if res.get("status") in ("updated", "same", "baseline"):
            self.available = False
        self.finished.emit(res)
        if res.get("status") == "updated":
            extra = ""
            if res.get("req") and not res.get("installed"):
                extra = " (부품 설치를 확인하지 못했어요. 안 켜지면 run.bat 을 한 번 실행해 주세요)"
            self.ctl.notify("업데이트", res["msg"] + ". 잠시 뒤 다시 시작해요." + extra)
            QTimer.singleShot(2500, self._restart)

    def _restart(self):
        restart()
        self.ctl.quit()
