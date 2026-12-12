"""설정 자동 백업 (Qt 없이 단독으로 동작). config.json·layout.json·calendars.json 을 backups/ 에 날짜별로 복사하고 최근 N개만 남겨요.
backups/ 안에는 업데이트가 남긴 코드 보관 폴더(code_…)도 있어요. 그건 설정 백업이 아니라서 따로 세고 따로 정리해요."""
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

from paths import ROOT as BASE
FILES = ("config.json", "layout.json", "calendars.json", "dock.json")
CODE_PREFIX = "code_"            # 업데이트가 코드를 덮어쓰기 전에 원래 파일을 보관한 폴더
CODE_KEEP = 5                    # 코드 보관 폴더는 최근 5개만 남겨요


def _digest(paths):
    h = hashlib.sha1()
    for p in paths:
        h.update(p.name.encode())
        try:
            h.update(p.read_bytes())
        except OSError:
            h.update(b"-")
    return h.hexdigest()


def _config_dirs(d):
    """설정 백업 폴더들 (오래된 순). 이름이 숫자(날짜)로 시작하는 것만 — code_…, legacy_… 폴더는 빼요."""
    return sorted((x for x in d.iterdir() if x.is_dir() and x.name[:1].isdigit()), key=lambda x: x.name)


def list_backups(base=None):
    """최근 순 [(폴더 이름, 들어 있는 파일 이름들)]"""
    d = Path(base or BASE) / "backups"
    if not d.is_dir():
        return []
    return [(sub.name, sorted(f.name for f in sub.iterdir() if f.is_file())) for sub in reversed(_config_dirs(d))]


def prune_code(keep=CODE_KEEP, base=None):
    """업데이트 때 만든 코드 보관 폴더(code_…)를 최근 keep 개만 남기고 지워요. 지운 개수를 돌려줘요."""
    d = Path(base or BASE) / "backups"
    if not d.is_dir():
        return 0
    old = sorted((x for x in d.iterdir() if x.is_dir() and x.name.startswith(CODE_PREFIX)), key=lambda x: x.name)
    gone = old[:-max(1, keep)]
    for x in gone:
        shutil.rmtree(x, ignore_errors=True)
    return len(gone)


def make_backup(keep=10, base=None):
    """바뀐 내용이 있을 때만 새 백업을 만들어요. 만든 폴더 경로(없으면 None)를 돌려줘요. keep=None 이면 오래된 백업을 지우지 않아요."""
    base = Path(base or BASE)
    src = [base / f for f in FILES if (base / f).exists()]
    if not src:
        return None
    d = base / "backups"
    d.mkdir(exist_ok=True)
    existing = _config_dirs(d)
    if existing:
        last = existing[-1]
        old = [last / p.name for p in src if (last / p.name).exists()]
        if len(old) == len(src) and _digest(old) == _digest(src):
            return None                                   # 마지막 백업과 같으면 새로 만들지 않아요
    dest = d / datetime.now().strftime("%Y%m%d-%H%M%S-%f")     # 고정 길이라 이름 순서 = 시간 순서
    dest.mkdir()
    for p in src:
        shutil.copy2(p, dest / p.name)
    if keep:
        for x in _config_dirs(d)[:-max(1, int(keep))]:
            shutil.rmtree(x, ignore_errors=True)
    prune_code(base=base)
    return dest


def restore(name, keep=None, base=None):
    """백업 폴더의 파일을 현재 설정 자리로 되돌려요. 되돌린 파일 이름들을 돌려줘요. (되돌리기 전 상태는 먼저 백업해요)"""
    base = Path(base or BASE)
    if Path(name).name != name or not name[:1].isdigit():             # 설정 백업 폴더 이름만 받아요 (경로 흉내는 거절)
        raise FileNotFoundError(name)
    src = base / "backups" / name
    if not src.is_dir():
        raise FileNotFoundError(name)
    make_backup(keep=keep, base=base)
    done = []
    for f in FILES:
        if (src / f).exists():
            shutil.copy2(src / f, base / f)
            done.append(f)
    return done
