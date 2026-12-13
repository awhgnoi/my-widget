"""음악(현재 재생 곡)·볼륨 조절. 윈도우에서만 동작하고, 필요한 부품이 없으면 조용히 꺼져요."""
import asyncio
import queue
import sys
import threading
import time

from PySide6.QtCore import QObject, Signal

# 윈도우 가상 키 코드 (미디어/볼륨 키)
VK_VOLUME_MUTE, VK_VOLUME_DOWN, VK_VOLUME_UP = 0xAD, 0xAE, 0xAF
VK_MEDIA_NEXT, VK_MEDIA_PREV, VK_MEDIA_PLAY_PAUSE = 0xB0, 0xB1, 0xB3


def send_media_key(vk):
    """키보드의 미디어 키를 누른 것처럼 보내요. 지금 재생 중인 앱(크롬의 유튜브 뮤직 등)에 적용돼요."""
    if sys.platform != "win32":
        print("미디어 키는 윈도우에서만 보낼 수 있어요:", hex(vk))
        return
    import ctypes
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)   # 2 = 키 떼기


class MediaPoller(QObject):
    """윈도우가 알고 있는 '지금 재생 중인 미디어'(제목, 가수, 앨범 그림)를 주기적으로 읽어요."""
    info = Signal(object)

    def __init__(self):
        super().__init__()
        self.cmds = queue.Queue()                 # 화면에서 온 명령 (이름, 값)
        self.local_repeat = False                 # 한 곡 반복을 위젯이 직접 처리할지 (앱이 반복 설정을 지원하지 않을 때)

    def command(self, name, arg=None):
        """다음·이전·셔플·반복 명령을 넣어요. 재생 정보를 읽는 쪽 스레드가 곧 처리해요."""
        self.cmds.put((name, arg))

    def start(self):
        threading.Thread(target=lambda: asyncio.run(self._loop()), daemon=True).start()

    @staticmethod
    async def run_command(session, name, arg=None):
        """윈도우 미디어 세션에 직접 명령해요. 앱이 받아들이면 True. 안 받아들이거나 오류면 False (호출한 쪽이 대신 방법을 써요)."""
        if session is None:
            return False
        try:
            if name == "next":
                return bool(await session.try_skip_next_async())
            if name == "prev":
                return bool(await session.try_skip_previous_async())
            if name == "shuffle":
                return bool(await session.try_change_shuffle_active_async(bool(arg)))
            if name == "repeat":
                from winrt.windows.media import MediaPlaybackAutoRepeatMode as R
                return bool(await session.try_change_auto_repeat_mode_async({"off": R.NONE, "one": R.TRACK, "all": R.LIST}[arg]))
            if name == "seek0":
                return bool(await session.try_change_playback_position_async(0))
        except Exception as exc:                                  # noqa: BLE001
            print("미디어 명령 실패:", name, exc)
        return False

    async def _drain(self, session):
        while not self.cmds.empty():
            name, arg = self.cmds.get()
            ok = await self.run_command(session, name, arg)
            print(f"음악 명령 {name}{'' if arg is None else ' ' + str(arg)}: {'받아들임' if ok else '앱이 받아들이지 않음'}")
            if not ok and name in ("next", "prev"):
                send_media_key(VK_MEDIA_NEXT if name == "next" else VK_MEDIA_PREV)      # 대신 키보드 미디어 키

    @staticmethod
    def modes(session):
        """앱이 알려 주는 셔플·반복 상태: {"can_shuffle","can_repeat","shuffle"(True/False/None),"repeat"("off"/"one"/"all"/None)}. 읽지 못하면 빈 값."""
        out = {"can_shuffle": False, "can_repeat": False, "shuffle": None, "repeat": None}
        try:
            pb = session.get_playback_info()
            ctl = pb.controls
            out["can_shuffle"], out["can_repeat"] = bool(ctl.is_shuffle_enabled), bool(ctl.is_repeat_enabled)
            sh = pb.is_shuffle_active
            out["shuffle"] = None if sh is None else bool(sh)
            ar = pb.auto_repeat_mode
            out["repeat"] = None if ar is None else {0: "off", 1: "one", 2: "all"}.get(int(ar))
        except Exception:                                         # noqa: BLE001
            pass
        return out

    async def _loop(self):
        try:
            from winrt.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as Manager,
                GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status)
        except Exception as exc:
            self.info.emit({"title": None, "error": "음악 정보를 읽는 부품(winrt)이 없어요"})
            print("winrt 불러오기 실패:", exc)
            return
        manager, last_key = None, None
        retry, last_hash = 0, None
        session, last_seek = None, 0.0
        while True:
            try:
                if manager is None:
                    manager = await Manager.request_async()
                session = manager.get_current_session()
                if session is None:
                    last_key, retry, last_hash = None, 0, None
                    self.info.emit({"title": None, "thumb": None})
                else:
                    props = await session.try_get_media_properties_async()
                    playing = session.get_playback_info().playback_status == Status.PLAYING
                    key = (props.title, props.artist)
                    out = {"title": props.title or "", "artist": props.artist or "", "playing": playing,
                           "album": getattr(props, "album_title", "") or ""}
                    try:
                        out["source"] = session.source_app_user_model_id
                    except Exception:
                        pass
                    out.update(self._timeline(session, playing))
                    out.update(self.modes(session))
                    if self.local_repeat and playing and out.get("dur") and out["dur"] - out["pos"] <= 1.6 and time.monotonic() - last_seek > 6.0:
                        last_seek = time.monotonic()                          # 곡 끝이 가까우면 처음으로 되돌려요 (한 곡 반복)
                        await self.run_command(session, "seek0")
                    if key != last_key:                       # 곡이 바뀜: 그림을 읽고, 윈도우가 그림을 늦게 바꾸는 경우를 위해 몇 번 더 확인
                        last_key, retry = key, 4
                        data = await self._thumbnail(props)
                        data = None if data is False else data
                        last_hash = hash(data)
                        out["thumb"] = data
                    elif retry > 0:
                        retry -= 1
                        data = await self._thumbnail(props)
                        if data is not False and hash(data) != last_hash:     # 그림이 뒤늦게 바뀌었으면 다시 알려요 (읽기 실패는 무시)
                            last_hash = hash(data)
                            out["thumb"] = data
                    self.info.emit(out)
            except Exception as exc:
                print("음악 정보 읽기 실패:", exc)
                manager = None
            for _ in range(5 if self.local_repeat else 15):              # 한 곡 반복 중에는 더 자주 확인해요
                await asyncio.sleep(0.1)
                if not self.cmds.empty():
                    await self._drain(session)
                    break

    @staticmethod
    def _timeline(session, playing):
        """재생 위치/길이(초). 읽을 수 없으면 둘 다 None — 윈도우 실제 동작은 확인 불가라서 실패해도 조용히 넘어가요."""
        try:
            from datetime import datetime, timezone
            tl = session.get_timeline_properties()
            dur = (tl.end_time - tl.start_time).total_seconds()
            pos = (tl.position - tl.start_time).total_seconds() if hasattr(tl, "start_time") else tl.position.total_seconds()
            if playing:                           # 위치는 '마지막으로 알린 시각' 기준이라 지난 시간만큼 더해요
                try:
                    age = (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds()
                    if 0 <= age < 6 * 3600:
                        pos += age
                except Exception:
                    pass
            if dur <= 0:
                return {"pos": None, "dur": None}
            return {"pos": max(0.0, min(pos, dur)), "dur": dur}
        except Exception:
            return {"pos": None, "dur": None}

    @staticmethod
    async def _thumbnail(props):
        try:
            from winrt.windows.storage.streams import Buffer, DataReader, InputStreamOptions
            ref = props.thumbnail
            if ref is None:
                return None
            buf = Buffer(5_000_000)
            stream = await ref.open_read_async()
            await stream.read_async(buf, buf.capacity, InputStreamOptions.READ_AHEAD)
            reader = DataReader.from_buffer(buf)
            data = bytearray(reader.unconsumed_buffer_length)
            reader.read_bytes(data)
            return bytes(data)
        except Exception as exc:
            print("앨범 그림 읽기 실패:", exc)
            return False                      # False = 읽기 실패 (None = 그림이 없는 곡)


class VolumeController(QObject):
    """윈도우 마스터 볼륨(pycaw). 별도 스레드에서 읽고 쓰고, 바뀐 값을 알려 줘요."""
    state = Signal(int, bool)        # 퍼센트(-1이면 사용 불가), 음소거 여부

    def __init__(self):
        super().__init__()
        self.q = queue.Queue()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def set_percent(self, pct):
        self.q.put(("set", max(0, min(100, int(pct)))))

    def toggle_mute(self):
        self.q.put(("mute", None))

    @staticmethod
    def _endpoint():
        from pycaw.pycaw import AudioUtilities
        dev = AudioUtilities.GetSpeakers()
        if hasattr(dev, "EndpointVolume"):
            return dev, dev.EndpointVolume
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import IAudioEndpointVolume
        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return dev, cast(iface, POINTER(IAudioEndpointVolume))

    @staticmethod
    def _read(dev, vol):
        if hasattr(dev, "volume_percent"):
            pct = dev.volume_percent
        else:
            pct = vol.GetMasterVolumeLevelScalar() * 100
        return int(round(pct)), bool(vol.GetMute())

    @staticmethod
    def _write(dev, vol, pct):
        if hasattr(dev, "volume_percent"):
            dev.volume_percent = pct
        else:
            vol.SetMasterVolumeLevelScalar(pct / 100.0, None)

    def _run(self):
        if sys.platform != "win32":
            self.state.emit(-1, False)
            return
        try:
            import comtypes
            comtypes.CoInitialize()
            dev, vol = self._endpoint()
        except Exception as exc:
            print("볼륨 제어(pycaw) 사용 불가:", exc)
            self.state.emit(-1, False)
            return
        ticks, last = 0, None
        while True:
            try:
                cmd = self.q.get(timeout=1.0)
            except queue.Empty:
                cmd = None
            try:
                ticks += 1
                if ticks % 10 == 0:                  # 가끔 기본 출력 장치가 바뀌었는지 다시 확인
                    dev, vol = self._endpoint()
                if cmd:
                    if cmd[0] == "set":
                        self._write(dev, vol, cmd[1])
                    elif cmd[0] == "mute":
                        vol.SetMute(0 if vol.GetMute() else 1, None)
                pct, muted = self._read(dev, vol)
                if (pct, muted) != last:                 # 값이 바뀌었을 때만 알려요 (1초마다 같은 값을 계속 보내지 않게)
                    last = (pct, muted)
                    self.state.emit(pct, muted)
            except Exception as exc:
                print("볼륨 읽기/쓰기 실패:", exc)


# ───────── 앱별 볼륨 (pycaw 세션) — 윈도우에서만, 실제 동작은 확인 불가 ─────────
def list_app_sessions():
    """[(앱 이름, 0~100, 실행 파일 경로)] 소리를 내는 앱 목록. 읽을 수 없으면 빈 목록."""
    if sys.platform != "win32":
        return []
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities
        comtypes.CoInitialize()
        out = []
        for s in AudioUtilities.GetAllSessions():
            if s.Process is None:
                continue
            name = s.Process.name().rsplit(".", 1)[0]
            try:
                exe = s.Process.exe()
            except Exception:
                exe = ""
            out.append((name, int(round(s.SimpleAudioVolume.GetMasterVolume() * 100)), exe))
        return out
    except Exception as exc:
        print("앱별 볼륨 읽기 실패:", exc)
        return []


def set_app_volume(name, pct):
    if sys.platform != "win32":
        return
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities
        comtypes.CoInitialize()
        for s in AudioUtilities.GetAllSessions():
            if s.Process is not None and s.Process.name().rsplit(".", 1)[0] == name:
                s.SimpleAudioVolume.SetMasterVolume(max(0, min(100, pct)) / 100.0, None)
    except Exception as exc:
        print("앱별 볼륨 설정 실패:", exc)



# ───────── 키워드로 앱 볼륨 찾기 (유튜브 뮤직 전용 볼륨용) — 윈도우에서만, 실제 동작은 확인 불가 ─────────
def _sessions():
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    return AudioUtilities.GetAllSessions()


def _session_text(s):
    name = ""
    try:
        if s.Process is not None:
            name = s.Process.name()
    except Exception:
        pass
    disp = ""
    try:
        disp = s.DisplayName or ""
    except Exception:
        pass
    return f"{name} {disp}".lower(), name, disp


def match_sessions(keywords):
    """이름(프로세스 이름·표시 이름)에 keywords 중 하나가 들어간 세션들. [(세션, 프로세스 이름, 표시 이름)]"""
    keys = [k.strip().lower() for k in keywords if k and k.strip()]
    out = []
    if sys.platform != "win32" or not keys:
        return out
    for s in _sessions():
        text, name, disp = _session_text(s)
        if any(k in text for k in keys):
            out.append((s, name, disp))
    return out


def describe_sessions():
    """상태 점검용: 지금 보이는 모든 오디오 세션 [(프로세스, 표시 이름, 퍼센트)]. 오류는 예외로 올려요."""
    if sys.platform != "win32":
        raise RuntimeError("윈도우에서만 확인 가능")
    out = []
    for s in _sessions():
        _t, name, disp = _session_text(s)
        out.append((name or "(알 수 없음)", disp, int(round(s.SimpleAudioVolume.GetMasterVolume() * 100))))
    return out


class AppVolume(QObject):
    """키워드에 맞는 앱(예: 크롬)의 볼륨을 읽고 바꿔요. 별도 스레드에서 처리하고, 마지막 요청만 적용해요."""
    state = Signal(int, int)             # (퍼센트 -1=못 찾음, 찾은 세션 수)

    def __init__(self):
        super().__init__()
        self.q = queue.Queue()
        self.started = False

    def _start(self):
        if not self.started:
            self.started = True
            threading.Thread(target=self._run, daemon=True).start()

    def read(self, keywords):
        self._start()
        self.q.put(("read", tuple(keywords), None))

    def set(self, keywords, pct):
        self._start()
        self.q.put(("set", tuple(keywords), max(0, min(100, int(pct)))))

    def _run(self):
        while True:
            cmd = self.q.get()
            try:
                while not self.q.empty():                 # 쌓인 요청 중 마지막 값만 적용
                    nxt = self.q.get_nowait()
                    if nxt[0] == "set" or cmd[0] != "set":
                        cmd = nxt
                kind, keys, pct = cmd
                found = match_sessions(keys)
                if kind == "set" and found:
                    for s, _n, _d in found:
                        s.SimpleAudioVolume.SetMasterVolume(pct / 100.0, None)
                if found:
                    vals = [int(round(s.SimpleAudioVolume.GetMasterVolume() * 100)) for s, _n, _d in found]
                    self.state.emit(max(vals), len(found))
                else:
                    self.state.emit(-1, 0)
            except Exception as exc:
                print("앱 볼륨 처리 실패:", exc)
                self.state.emit(-1, 0)
