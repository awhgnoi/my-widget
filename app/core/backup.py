"""설정 자동 백업 (Qt 없이 단독으로 동작). config.json·layout.json·calendars.json 을 backups/ 에 날짜별로 복사하고 최근 N개만 남겨요."""
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

from paths import ROOT as BASE
FILES = ("config.json", "layout.json", "calendars.json")


def _digest(paths):
    h = hashlib.sha1()
    for p in paths:
        h.update(p.name.encode())
        try:
            h.update(p.read_bytes())
        except OSError:
            h.update(b"-")
    return h.hexdigest()


def list_backups(base=None):
    """최근 순 [(폴더 이름, 들어 있는 파일 이름들)]"""
    d = Path(base or BASE) / "backups"
    if not d.is_dir():
        return []
    out = []
    for sub in sorted((x for x in d.iterdir() if x.is_dir()), key=lambda x: x.name, reverse=True):
        out.append((sub.name, sorted(f.name for f in sub.iterdir() if f.is_file())))
    return out


def make_backup(keep=10, base=None):
    """바뀐 내용이 있을 때만 새 백업을 만들어요. 만든 폴더 경로(없으면 None)를 돌려줘요."""
    base = Path(base or BASE)
    src = [base / f for f in FILES if (base / f).exists()]
    if not src:
        return None
    d = base / "backups"
    d.mkdir(exist_ok=True)
    existing = sorted((x for x in d.iterdir() if x.is_dir()), key=lambda x: x.name)
    if existing:
        last = existing[-1]
        old = [last / p.name for p in src if (last / p.name).exists()]
        if len(old) == len(src) and _digest(old) == _digest(src):
            return None                                   # 마지막 백업과 같으면 새로 만들지 않아요
    dest = d / datetime.now().strftime("%Y%m%d-%H%M%S-%f")     # 고정 길이라 이름 순서 = 시간 순서
    dest.mkdir()
    for p in src:
        shutil.copy2(p, dest / p.name)
    old_dirs = sorted((x for x in d.iterdir() if x.is_dir()), key=lambda x: x.name)
    for x in old_dirs[:-max(1, keep)]:
        shutil.rmtree(x, ignore_errors=True)
    return dest


def restore(name, base=None):
    """백업 폴더의 파일을 현재 설정 자리로 되돌려요. 되돌린 파일 이름들을 돌려줘요. (되돌리기 전 상태는 먼저 백업해요)"""
    base = Path(base or BASE)
    src = base / "backups" / name
    if not src.is_dir():
        raise FileNotFoundError(name)
    make_backup(base=base)
    done = []
    for f in FILES:
        if (src / f).exists():
            shutil.copy2(src / f, base / f)
            done.append(f)
    return done
