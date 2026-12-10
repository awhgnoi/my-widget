"""프로젝트 폴더 위치와 옛 파일 정리. 설정 파일(config.json 등)은 main.py 가 있는 폴더에 둬요."""
import shutil
from datetime import datetime
from pathlib import Path


def find_root():
    here = Path(__file__).resolve().parent
    for d in (here, *here.parents):
        if (d / "main.py").exists():
            return d
    return here


ROOT = find_root()


def cleanup_legacy(root=None):
    """예전 버전은 .py 파일이 폴더 바로 아래에 있었어요. app 폴더에 같은 이름이 생기면 옛 파일은 backups/legacy_시각/ 로 옮겨요.
    (옛 파일이 남아 있어도 새 코드가 먼저 쓰이지만, 헷갈리지 않게 치워요.) 옮긴 파일 이름 목록을 돌려줘요."""
    root = Path(root or ROOT)
    moved = []
    app = root / "app"
    if not app.is_dir():
        return moved
    new_names = {p.name for p in app.rglob("*.py")}
    old = [p for p in root.glob("*.py") if p.name != "main.py" and p.name in new_names]
    if not old:
        return moved
    dst = root / "backups" / ("legacy_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    for p in old:
        try:
            dst.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(dst / p.name))
            moved.append(p.name)
        except OSError:
            pass
    return moved
