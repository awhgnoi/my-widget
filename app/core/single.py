"""위젯이 두 개 뜨지 않게 해요 (로컬 소켓). 위젯은 마우스를 대기 전까지 보이지 않아서, 실행 파일을 한 번 더 누르는 일이 생기기 쉬워요.
- 이미 떠 있으면: 새로 켠 쪽은 켜져 있는 위젯에 '다시 실행됨' 신호만 보내고 끝나요 → 켜져 있는 쪽은 설정창을 열어 줘요.
- 비정상 종료로 남은 찌꺼기는 알아서 치워요. 이 기능을 쓸 수 없는 환경에서는 그냥 막지 않고 진행해요.
- 업데이트 뒤 다시 켤 때(--after-update)는 이전 프로그램이 끝날 때까지 잠깐 기다려요."""
import os
import sys
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def instance_name():
    user = os.environ.get("USERNAME") or os.environ.get("USER") or "me"       # 같은 컴퓨터의 다른 사용자와 겹치지 않게
    return os.environ.get("TRW_INSTANCE_NAME") or f"TopRightWidget-{user}"


class SingleInstance(QObject):
    again = Signal()                       # 다른 쪽에서 위젯을 또 켜려고 했을 때

    def __init__(self, name=None):
        super().__init__()
        self.name = name or instance_name()
        self.server = None

    def running(self, signal=True, wait_ms=300):
        """이미 떠 있는 위젯이 있으면 True. signal=True 면 그쪽에 '다시 실행됨' 신호도 보내요."""
        sock = QLocalSocket()
        sock.connectToServer(self.name)
        if not sock.waitForConnected(wait_ms):
            return False
        if signal:
            sock.write(b"again\n")
            sock.flush()
            sock.waitForBytesWritten(wait_ms)
        sock.disconnectFromServer()
        return True

    def claim(self):
        """내가 첫 번째 위젯이 되도록 자리를 잡아요. 잡았으면 True (못 잡아도 위젯 실행을 막지는 않아요)."""
        QLocalServer.removeServer(self.name)                  # 비정상 종료로 남은 파일 정리 (윈도우에서는 할 일이 없어요)
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.UserAccessOption)
        if not server.listen(self.name):
            print("중복 실행 방지를 켜지 못했어요:", server.errorString())
            return False
        server.newConnection.connect(self._on_connection)
        self.server = server
        return True

    def _on_connection(self):
        while self.server is not None and self.server.hasPendingConnections():
            conn = self.server.nextPendingConnection()
            conn.disconnected.connect(conn.deleteLater)
            conn.readyRead.connect(lambda c=conn: self._on_data(c))
            if conn.bytesAvailable():
                self._on_data(conn)

    def _on_data(self, conn):
        data = bytes(conn.readAll())
        if b"again" in data:
            self.again.emit()

    def close(self):
        if self.server is not None:
            self.server.close()
            self.server = None


def start_single(argv=None):
    """중복 실행을 확인해요. 내가 첫 번째 위젯이면 SingleInstance 를, 이미 떠 있으면 None 을 돌려줘요 (그때는 그냥 끝내면 돼요)."""
    argv = sys.argv if argv is None else argv
    single = SingleInstance()
    if "--after-update" in argv:                       # 업데이트로 다시 켠 경우: 이전 프로그램이 끝나길 최대 8초 기다려요
        t0 = time.monotonic()
        while single.running(signal=False) and time.monotonic() - t0 < 8.0:
            time.sleep(0.25)
    if single.running():
        return None
    single.claim()
    return single
