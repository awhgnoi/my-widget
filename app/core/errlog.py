"""오류 기록과 알림 준비 (Qt 없이 단독으로 동작).
실행 중 처리되지 않은 오류는 widget.log 에 남기고, 요약을 PENDING 에 쌓아요. 컨트롤러가 이걸 보고 트레이 알림을 띄워요."""
import logging
import logging.handlers
import sys
import threading
import traceback

PENDING = []                       # 아직 알리지 않은 오류 요약


def install(log):
    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error(text)
        try:
            if sys.__stderr__ is not None:                 # python.exe 로 실행했다면 화면에도 보여 줘요
                sys.__stderr__.write(text)
        except Exception:                                  # noqa: BLE001
            pass
        PENDING.append(f"{exc_type.__name__}: {exc}")
        del PENDING[:-20]
    sys.excepthook = hook

    def thread_hook(args):
        hook(args.exc_type, args.exc_value, args.exc_traceback)
    threading.excepthook = thread_hook


def setup(path):
    """widget.log 에 모든 출력과 오류를 남기도록 설정해요. 로그 객체를 돌려줘요."""
    log = logging.getLogger("widget")
    if not log.handlers:
        h = logging.handlers.RotatingFileHandler(path, maxBytes=400_000, backupCount=1, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(h)
    log.setLevel(logging.INFO)

    class Tee:
        """출력을 widget.log 에 남기고, 콘솔이 있으면(python.exe) 화면에도 그대로 보여 줘요. pythonw 에는 콘솔이 없어서 파일에만 남아요."""
        encoding, errors = "utf-8", "replace"
        _local = threading.local()                         # 스레드마다 따로 '기록 중' 표시 (다른 스레드의 출력이 버려지지 않게)
        _widget_tee = True

        def __init__(self, orig):
            self.orig = orig

        def write(self, s):
            if getattr(Tee._local, "busy", False):         # 기록 중에 또 기록하려는 경우(오류 보고 등)는 건너뛰어요
                return len(s) if isinstance(s, str) else 0
            Tee._local.busy = True
            try:
                if s.strip():
                    log.info(s.rstrip())
                if self.orig is not None:
                    try:
                        self.orig.write(s)
                    except Exception:                      # noqa: BLE001
                        pass
            finally:
                Tee._local.busy = False
            return len(s)

        def flush(self):
            if self.orig is not None:
                try:
                    self.orig.flush()
                except Exception:                          # noqa: BLE001
                    pass

        def isatty(self):
            return False
    if not getattr(sys.stdout, "_widget_tee", False):                   # 두 번 감싸지 않아요
        sys.stdout, sys.stderr = Tee(sys.stdout), Tee(sys.stderr)
    install(log)
    return log
