"""에어팟 배터리·연결 알림: 에어팟이 주변으로 계속 보내는 블루투스 신호(애플 제조사 데이터)를 읽어요. Qt 없이 단독으로 동작.

- 신호 안에는 왼쪽/오른쪽/케이스 배터리와 충전 중 여부가 들어 있어요 (뚜껑을 열거나 귀에서 뺐을 때 특히 잘 나와요).
- 읽는 방법은 공개된 코드(OpenPods, AirPods-Windows-Service)를 따랐고, 내 PC에서 실제로 잡히는지는 진단으로 확인해야 해요.
- 윈도우 블루투스 신호는 bleak 라이브러리로 받아요 (requirements.txt 에 들어 있고 run.bat 이 설치해요).
"""
import asyncio
import threading
import time

APPLE_ID = 0x004C
GAP_SEC = 30.0                      # 이만큼 신호가 없다가 다시 잡히면 '새로 나타남'(뚜껑 열림·연결)으로 봐요


def _pct(nibble):
    """0~10 → 0~100%, 15 이상은 '알 수 없음'(-1)."""
    return nibble * 10 if nibble <= 10 else -1


def parse(data):
    """애플 제조사 데이터(회사 번호 뒤의 27바이트)에서 배터리를 뽑아요. 에어팟 신호가 아니면 None."""
    if not data or len(data) != 27 or data[0] != 0x07 or data[1] != 0x19:
        return None
    flipped = not (data[5] >> 4) & 0x2                       # 상태 바이트의 한 비트로 왼쪽·오른쪽 순서가 뒤집혀요
    hi, lo = data[6] >> 4, data[6] & 0x0F
    left, right = (hi, lo) if flipped else (lo, hi)
    flags, case = data[7] >> 4, data[7] & 0x0F
    cl, cr = (0x2, 0x1) if flipped else (0x1, 0x2)
    return {"left": _pct(left), "right": _pct(right), "case": _pct(case),
            "charging_left": bool(flags & cl), "charging_right": bool(flags & cr), "charging_case": bool(flags & 0x4),
            "model": (data[3] << 8) | data[4]}


class Watcher:
    """백그라운드로 블루투스 신호를 계속 들어요. on_event(reading) 은 '새로 나타났을 때' 별도 스레드에서 불려요."""

    def __init__(self, on_event=None):
        self.on_event = on_event
        self.min_rssi = -70
        self.cooldown = 60.0
        self.status = "꺼져 있어요"
        self.last = None                  # 가장 최근에 본 (가까운) 에어팟 값
        self.last_time = 0.0
        self._near_time = float("-inf")             # 가까운 신호를 마지막으로 본 시각
        self._event_time = float("-inf")
        self._best = {}                   # 주소 → (시각, 신호세기, 값)
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    # --- 신호 한 개 처리 (테스트에서도 직접 불러요) ---
    def feed(self, address, rssi, data, now=None):
        now = time.monotonic() if now is None else now
        reading = parse(bytes(data) if data is not None else None)
        if reading is None:
            return None
        fire = False
        with self._lock:
            self._best[address] = (now, rssi, reading)
            for a in [a for a, v in self._best.items() if now - v[0] > 10]:        # 오래된 주소는 잊어요
                del self._best[a]
            near = [v for v in self._best.values() if v[1] is not None and v[1] >= self.min_rssi]
            if not near:
                return reading
            _, _, cur = max(near, key=lambda v: v[1])                             # 제일 가까운(신호 센) 에어팟
            self.last, self.last_time = cur, now
            if now - self._near_time > GAP_SEC and now - self._event_time > self.cooldown:
                fire, self._event_time = True, now
            self._near_time = now
            self.status = "신호를 받고 있어요"
        if fire and self.on_event:
            try:
                self.on_event(cur)
            except Exception as exc:           # noqa: BLE001
                print("에어팟 알림 처리 실패:", exc)
        return reading

    def latest(self, max_age=600.0):
        """최근 max_age 초 안에 본 값 (없으면 None)."""
        with self._lock:
            if self.last and time.monotonic() - self.last_time <= max_age:
                return dict(self.last)
        return None

    # --- 시작·정지 ---
    def start(self, min_rssi=-70, cooldown=60.0):
        self.min_rssi, self.cooldown = int(min_rssi), float(cooldown)
        if self._thread and self._thread.is_alive():
            self._stop.clear()                  # 껐다 바로 켠 경우: 아직 돌고 있는 감시를 이어서 써요
            return
        try:
            import bleak  # noqa: F401
        except Exception:                       # noqa: BLE001
            self.status = "bleak 가 없어요 (run.bat 으로 한 번 실행하면 설치돼요)"
            return
        self._stop.clear()
        self.status = "신호를 기다리는 중이에요"
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self.status = "꺼져 있어요"

    def _run(self):
        try:
            asyncio.run(self._scan())
        except Exception as exc:                # noqa: BLE001
            self.status = f"블루투스를 읽지 못했어요: {exc}"
            print("에어팟 신호 읽기 실패:", exc)

    async def _scan(self):
        from bleak import BleakScanner

        def cb(device, adv):
            md = getattr(adv, "manufacturer_data", None) or {}
            if APPLE_ID in md:
                self.feed(device.address, getattr(adv, "rssi", None), md[APPLE_ID])

        while not self._stop.is_set():
            scanner = BleakScanner(detection_callback=cb)
            await scanner.start()
            try:
                while not self._stop.is_set():
                    await asyncio.sleep(1.0)
            finally:
                await scanner.stop()


WATCHER = Watcher()


if __name__ == "__main__":                            # 진단용: 12초 동안 애플 기기가 보내는 신호를 그대로 출력해요
    print("에어팟 신호 진단 (결과를 복사해서 보내 주세요)")
    print("에어팟 케이스 뚜껑을 열어 둔 채로 기다려 주세요 (12초)")
    try:
        from bleak import BleakScanner
    except Exception as exc:                          # noqa: BLE001
        raise SystemExit(f"bleak 를 불러오지 못했어요: {exc}")

    async def _diag():
        seen = {}

        def cb(device, adv):
            md = getattr(adv, "manufacturer_data", None) or {}
            if APPLE_ID in md:
                seen[device.address] = (adv.rssi, bytes(md[APPLE_ID]))

        async with BleakScanner(detection_callback=cb):
            await asyncio.sleep(12)
        return seen

    res = asyncio.run(_diag())
    print(f"\n애플 신호 {len(res)}개 (주소 일부만 표시)")
    best = None
    for addr, (rssi, data) in sorted(res.items(), key=lambda kv: -(kv[1][0] or -999)):
        r = parse(data)
        print(f"  {addr[:8]}..  신호 {rssi}  길이 {len(data)}  {'에어팟 형식' if r else '에어팟 아님'}")
        if r and best is None:
            best = r
    if best:
        f = lambda v: f"{v}%" if v >= 0 else "알 수 없음"
        print(f"\n가장 센 에어팟 신호: 왼쪽 {f(best['left'])}, 오른쪽 {f(best['right'])}, 케이스 {f(best['case'])}")
    else:
        print("\n에어팟 형식의 신호를 못 받았어요")
