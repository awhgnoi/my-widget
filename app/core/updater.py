"""GitHub 공개 저장소에서 새 버전을 받아 자동으로 바꿔 줘요. (공개 저장소만, 토큰 없음)
- 저장소의 최신 커밋 번호(sha)를 확인 → 지난번과 다르면 zip 을 받아 검사 → 내 설정 파일은 건드리지 않고 코드만 덮어써요.
- 덮어쓰기 전 원래 파일은 backups/code_시각/ 에 보관해요. 처음 한 번은 '기준점'만 기록하고 바꾸지 않아요."""
import io
import json
import os
import shutil
import sys
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

API = "https://api.github.com"
ARCHIVE = "https://codeload.github.com"
from paths import ROOT as HERE, cleanup_legacy
STATE = "update_state.json"
KEEP = {"calendars.json", "config.json", "layout.json", "update_state.json"}
SKIP_DIRS = {".venv", "backups", "__pycache__", ".git"}


def _skip(rel: Path):
    n = rel.name
    return (rel.parts and rel.parts[0] in SKIP_DIRS) or any(x in SKIP_DIRS for x in rel.parts) or n in KEEP \
        or n.endswith("cache.json") or n.startswith("widget.log") or n.endswith((".tmp", ".pyc", ".lnk"))


def _get(url, headers=None, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "top-right-widget-updater", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def valid_repo(repo: str) -> bool:
    parts = repo.strip().split("/")
    ok = lambda s: bool(s) and not s.startswith(".") and all(c.isalnum() or c in "-_." for c in s)          # noqa: E731
    return len(parts) == 2 and ok(parts[0]) and ok(parts[1])


def latest_sha(repo, branch):
    raw = _get(f"{API}/repos/{repo}/commits/{branch}", {"Accept": "application/vnd.github.sha"})
    sha = raw.decode().strip()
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


def apply_zip(data: bytes, root=HERE):
    """zip 안의 코드를 검사한 뒤 root 에 덮어써요. (바뀐 파일 수, 백업 폴더, requirements 바뀜 여부) 를 돌려줘요."""
    root = Path(root)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in z.namelist() if not n.endswith("/")]
    base = None
    for n in names:
        if n.endswith("/main.py") or n == "main.py":
            cand = n[: -len("main.py")]
            if cand + "app/core/controller.py" in names or cand + "controller.py" in names:
                base = cand
                break
    if base is None:
        raise ValueError("main.py 와 controller.py 가 있는 위젯 폴더를 찾지 못했어요")
    files = {}
    for n in names:
        if not n.startswith(base):
            continue
        rel = Path(n[len(base):])
        if ".." in rel.parts or rel.is_absolute() or _skip(rel):
            continue
        files[rel] = z.read(n)
    for rel, b in files.items():                                       # 코드가 문법 오류 없이 읽히는지 먼저 확인해요
        if rel.suffix == ".py":
            compile(b, str(rel), "exec")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    bdir = root / "backups" / f"code_{stamp}"
    changed, req = 0, False
    for rel, b in files.items():
        dst = root / rel
        if dst.exists():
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
        changed += 1
        req = req or rel.name == "requirements.txt"
    cleanup_legacy(root)                                               # 폴더 구조가 바뀐 버전이면 옛 .py 를 치워요
    return changed, (str(bdir) if bdir.exists() else ""), req


def check(repo, branch, force=False, apply=True, root=HERE):
    """한 번 확인해요. 결과: dict(status=..., msg=...). status: baseline/same/updated/available/error"""
    try:
        if not valid_repo(repo):
            return {"status": "error", "msg": "저장소 이름은 '사용자/저장소' 모양이어야 해요"}
        st = read_state(root)
        sha = latest_sha(repo, branch)
        same_src = st.get("repo") == repo and st.get("branch") == branch
        if same_src and st.get("sha") == sha:
            st["checked"] = time.time()
            write_state(st, root)
            return {"status": "same", "msg": "이미 최신이에요", "sha": sha}
        if not same_src and not force:
            write_state({"repo": repo, "branch": branch, "sha": sha, "checked": time.time()}, root)
            return {"status": "baseline", "msg": "현재 버전을 기준으로 기록했어요. 다음 변경부터 자동으로 받아요", "sha": sha}
        if not apply:
            return {"status": "available", "msg": "새 버전이 있어요", "sha": sha}
        data = _get(f"{ARCHIVE}/{repo}/zip/{sha}", timeout=60)
        changed, bdir, req = apply_zip(data, root)
        write_state({"repo": repo, "branch": branch, "sha": sha, "checked": time.time(), "applied": time.time()}, root)
        return {"status": "updated", "msg": f"파일 {changed}개를 새로 받았어요", "sha": sha, "changed": changed, "backup": bdir, "req": req}
    except Exception as exc:                                           # noqa: BLE001
        return {"status": "error", "msg": f"{type(exc).__name__}: {exc}"[:160]}


def peek(repo, branch, root=HERE):
    """새 버전이 있는지만 봐요 (아무것도 받거나 바꾸지 않아요). status: available / same / error"""
    try:
        if not valid_repo(repo):
            return {"status": "error", "msg": "저장소 이름은 '사용자/저장소' 모양이어야 해요"}
        sha = latest_sha(repo, branch)
        st = read_state(root)
        if st.get("repo") == repo and st.get("branch") == branch and st.get("sha") == sha:
            return {"status": "same", "msg": "최신 버전이에요", "sha": sha}
        return {"status": "available", "msg": "새 버전이 있어요", "sha": sha}
    except Exception as exc:                                           # noqa: BLE001
        return {"status": "error", "msg": f"{type(exc).__name__}: {exc}"[:160]}


def restart():
    """새 프로그램을 띄워요. 윈도우는 검은 창 없이 전용 환경의 pythonw 로 2초 뒤에 켜고(지금 프로그램이 끝날 시간을 줘요), 그 외는 지금 파이썬으로 main.py."""
    import subprocess
    pyw = HERE / ".venv" / "Scripts" / "pythonw.exe"
    if sys.platform.startswith("win") and pyw.exists():
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        cmd = 'ping -n 3 127.0.0.1 >nul & start "" "%s" "%s"' % (pyw, HERE / "main.py")
        subprocess.Popen(["cmd", "/c", cmd], cwd=str(HERE), close_fds=True, creationflags=flags)
    elif sys.platform.startswith("win") and (HERE / "run.bat").exists():
        subprocess.Popen(["cmd", "/c", "start", "/min", "", "cmd", "/c", str(HERE / "run.bat")], cwd=str(HERE), close_fds=True)
    else:
        subprocess.Popen([sys.executable, str(HERE / "main.py")], cwd=str(HERE), close_fds=True)


class _Worker(QThread):
    done = Signal(dict)

    def __init__(self, repo, branch, force, parent=None, only_peek=False):
        super().__init__(parent)
        self.repo, self.branch, self.force, self.only_peek = repo, branch, force, only_peek

    def run(self):
        self.done.emit(peek(self.repo, self.branch) if self.only_peek else check(self.repo, self.branch, self.force))


class AutoUpdater(QObject):
    """주기적으로 확인하고, 새 버전을 받으면 알림을 띄운 뒤 다시 시작해요."""
    finished = Signal(dict)

    def __init__(self, ctl):
        super().__init__(ctl)
        from PySide6.QtCore import QTimer
        self.ctl, self.worker = ctl, None
        self.available = False                 # 새 버전이 있는지 (오른쪽 클릭 메뉴의 '업데이트' 항목이 쓰는 값)
        self.watch = QTimer(self)              # 설정과 상관없이 읽기만 하는 확인 (30분마다)
        self.watch.timeout.connect(self.refresh_available)
        self.watch.start(30 * 60 * 1000)
        QTimer.singleShot(8000, self.refresh_available)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.run(False))
        QTimer.singleShot(20000, lambda: self.run(False))
        self.reschedule()

    def reschedule(self):
        c = self.ctl.cfg
        self.timer.stop()
        if c.get("auto_update") and c.get("update_repo"):
            self.timer.start(max(1, int(c.get("update_hours", 6))) * 3600 * 1000)

    def set_available(self, res):
        self.available = res.get("status") == "available"

    def refresh_available(self):
        """새 버전이 있는지 조용히 확인해 self.available 에 기록해요 (아무것도 바꾸지 않아요)."""
        return self.peek(self.set_available)

    def peek(self, callback):
        """새 버전이 있는지만 확인해서 callback(결과) 로 알려 줘요."""
        c = self.ctl.cfg
        repo = str(c.get("update_repo", "")).strip()
        if not repo or (self.worker and self.worker.isRunning()):
            return False
        self.worker = _Worker(repo, str(c.get("update_branch") or "main").strip(), False, self, only_peek=True)
        self.worker.done.connect(callback)
        self.worker.start()
        return True

    def run(self, force=False):
        c = self.ctl.cfg
        if self.worker and self.worker.isRunning():
            return False
        if not force and not (c.get("auto_update") and c.get("update_repo")):
            return False
        self.worker = _Worker(str(c.get("update_repo", "")).strip(), str(c.get("update_branch") or "main").strip(), force, self)
        self.worker.done.connect(self._done)
        self.worker.start()
        return True

    def _done(self, res):
        if res.get("status") in ("updated", "same"):
            self.available = False
        self.finished.emit(res)
        if res.get("status") == "updated":
            self.ctl.notify("업데이트", res["msg"] + ". 잠시 뒤 다시 시작해요." + (" (부품 목록이 바뀌어 run.bat 이 설치를 새로 확인해요)" if res.get("req") else ""))
            from PySide6.QtCore import QTimer
            QTimer.singleShot(2500, self._restart)

    def _restart(self):
        from PySide6.QtWidgets import QApplication
        restart()
        QApplication.quit()
