"""로지텍 기기(Bolt/Unifying 수신기에 연결된 마우스·키보드) 배터리를 HID++ 2.0 으로 직접 읽어요.

- 프로토콜 순서와 상수는 오픈소스 LGSTrayEx(GPL-3.0)의 구현을 참고했어요. 혼자 쓰는 용도 전제예요.
- 부품: hidapi 파이썬 패키지 (`pip install hidapi`). 없으면 이 기능은 조용히 꺼져요.
- 실제 기기에서의 동작은 윈도우에서만 확인할 수 있어요. 문제 확인용: `python logi_battery.py` (진단 출력).
- Qt 없이 단독으로 동작해요.
"""
import re
import time

LOGITECH = 0x046D
VENDOR_PAGE = 0xFF00
USAGE_SHORT, USAGE_LONG = 0x0001, 0x0002
SW_ID = 0x0A
F_FEATURE_SET, F_DEVICE_NAME = 0x0001, 0x0005
F_BAT_LEVEL, F_BAT_VOLT, F_BAT_UNIFIED = 0x1000, 0x1001, 0x1004

LIPO = [4186, 4156, 4143, 4133, 4122, 4113, 4103, 4094, 4086, 4075, 4067, 4059, 4051, 4043, 4035, 4027, 4019, 4011, 4003, 3997,
        3989, 3983, 3976, 3969, 3961, 3955, 3949, 3942, 3935, 3929, 3922, 3916, 3909, 3902, 3896, 3890, 3883, 3877, 3870, 3865,
        3859, 3853, 3848, 3842, 3837, 3833, 3828, 3824, 3819, 3815, 3811, 3808, 3804, 3800, 3797, 3793, 3790, 3787, 3784, 3781,
        3778, 3775, 3772, 3770, 3767, 3764, 3762, 3759, 3757, 3754, 3751, 3748, 3744, 3741, 3737, 3734, 3730, 3726, 3724, 3720,
        3717, 3714, 3710, 3706, 3702, 3697, 3693, 3688, 3683, 3677, 3671, 3666, 3662, 3658, 3654, 3646, 3633, 3612, 3579, 3537]


def voltage_to_percent(mv):
    for i, v in enumerate(LIPO):
        if mv >= v:
            return len(LIPO) - i
    return 0


def valid_level_flags(b):
    f = b & 0x0F
    return f != 0 and (f & (f - 1)) == 0


def is_charging(code):
    return code in (1, 2, 4)           # 1 충전, 2 느린 충전, 4 충전 오류 (0x1000/0x1004 기준)


class Err(str):
    """오류 응답. 글자로는 'error' 와 같고(기존 비교 그대로 동작), code 에 기기가 알려 준 오류 번호가 들어 있어요."""
    code = None

    def __new__(cls, code=None):
        o = super().__new__(cls, "error")
        o.code = code
        return o

    def __repr__(self):
        return f"'error' 코드 {self.code}"


class Link:
    """한 수신기(짧은/긴 HID++ 통로)에 요청을 보내고 응답을 기다려요. 시험할 때는 이 클래스를 가짜로 바꿔요."""

    def __init__(self, short, long_, log=None):
        self.short, self.long, self.log = short, long_, log or (lambda *_: None)

    def _send(self, frame):
        if self.short is not None:
            self.short.write(bytes(frame[:7]))
        else:                                         # 긴 통로만 있으면 20바이트로 보내요
            self.long.write(bytes([0x11]) + bytes(frame[1:7]) + bytes(13))

    def _read_any(self):
        for h in (self.short, self.long):
            if h is not None:
                data = h.read(20)
                if data:
                    return bytes(data)
        return None

    def request(self, dev, feat, func, params=(0, 0, 0), timeout=0.5):
        """(응답 파라미터 bytes) 또는 None(시간 초과) 또는 'error'. 응답의 기능 번호·소프트웨어 ID 가 같은 것만 받아요."""
        frame = [0x10, dev, feat, (func << 4) | SW_ID] + list(params)[:3]
        frame += [0] * (7 - len(frame))
        self._send(frame)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            d = self._read_any()
            if not d:
                time.sleep(0.01)
                continue
            if d[0] not in (0x10, 0x11) or len(d) < 7 or d[1] != dev:
                continue
            if d[2] == 0xFF and len(d) >= 6 and d[3] == feat and (d[4] & 0x0F) == SW_ID:
                return Err(d[5])                                 # HID++ 2.0 오류: 내 요청(소프트웨어 ID 같음)에 대한 것만 받아요
            if d[2] == 0x8F and len(d) >= 6 and d[3] == feat:
                return Err(d[5])                                 # HID++ 1.0 오류
            if d[2] == feat and (d[3] & 0x0F) == SW_ID:
                return d[4:]
        return None


def ask(link, dev, feat, func, params=(0, 0, 0), tries=3, timeout=0.8):
    """요청을 보내고 응답(bytes)을 받아요. 키보드처럼 졸다가 늦게 답하는 기기를 위해 시간 초과면 몇 번 더 시도해요. 오류 응답이면 바로 'error'."""
    r = None
    for i in range(tries):
        r = link.request(dev, feat, func, params, timeout=timeout)
        if isinstance(r, (bytes, bytearray)):
            return r
        if r == "error" and i + 1 < tries:                    # 오류도 일시적일 수 있어요(바쁨·잠에서 깨는 중): 잠깐 쉬고 다시
            time.sleep(0.25)
    return r


def read_device(link, dev, log=None):
    """수신기의 dev 번호 기기 하나를 읽어요 -> {'name','battery','charging','feature'} 또는 None."""
    log = log or (lambda *_: None)
    ok = False
    for _ in range(6):                                # 잠든 기기를 깨우려고 몇 번 더 두드려요
        r = link.request(dev, 0x00, 1, (0, 0, 0x5A), timeout=0.4)
        if isinstance(r, (bytes, bytearray)):
            ok = True
            break
        if r == "error":
            log(f"  기기 {dev}: 연결된 기기 없음(오류 응답)")
            return None
    if not ok:
        log(f"  기기 {dev}: 응답 없음")
        return None
    r = ask(link, dev, 0x00, 0, (0x00, F_FEATURE_SET & 0xFF, 0))      # 루트: IFeatureSet 위치
    if not isinstance(r, (bytes, bytearray)) or r[0] == 0:
        log(f"  기기 {dev}: 기능 목록을 못 읽음 (루트 응답: {r!r})")
        return None
    fs = r[0]
    r = ask(link, dev, fs, 0)
    if not isinstance(r, (bytes, bytearray)):
        log(f"  기기 {dev}: 기능 개수를 못 읽음 (응답: {r!r})")
        return None
    count = r[0]
    fmap = {}
    for i in range(count + 1):
        r = ask(link, dev, fs, 1, (i, 0, 0))
        if not isinstance(r, (bytes, bytearray)):
            log(f"  기기 {dev}: 기능 {i}번을 못 읽음 (응답: {r!r}) — 여기까지 읽은 {len(fmap)}개로 계속해요")
            break
        fmap[(r[0] << 8) | r[1]] = i
    log(f"  기기 {dev}: 기능 {len(fmap)}개, 배터리 기능 = {[hex(k) for k in (F_BAT_LEVEL, F_BAT_VOLT, F_BAT_UNIFIED) if k in fmap]}")
    name = f"로지텍 기기 {dev}"
    if F_DEVICE_NAME in fmap:
        idx = fmap[F_DEVICE_NAME]
        r = link.request(dev, idx, 0)
        if isinstance(r, (bytes, bytearray)):
            n, s = r[0], b""
            while len(s) < n:
                c = link.request(dev, idx, 1, (len(s), 0, 0))
                if not isinstance(c, (bytes, bytearray)):
                    break
                s += bytes(c).rstrip(b"\0") if len(c) < 3 else bytes(c)
                if not c.strip(b"\0"):
                    break
            name = s.split(b"\0")[0].decode("utf-8", "ignore").strip() or name
    for feat, func in ((F_BAT_LEVEL, 0), (F_BAT_UNIFIED, 1), (F_BAT_VOLT, 0)):
        if feat not in fmap:
            continue
        r = ask(link, dev, fmap[feat], func)
        if not isinstance(r, (bytes, bytearray)):
            log(f"  기기 {dev}: 배터리 기능 0x{feat:04x} 응답 없음 ({r!r})")
            continue
        if feat == F_BAT_LEVEL:
            return {"name": name, "battery": int(r[0]), "charging": is_charging(r[2]), "feature": "0x1000"}
        if feat == F_BAT_UNIFIED:
            if not valid_level_flags(r[1]):
                continue
            return {"name": name, "battery": int(r[0]), "charging": is_charging(r[2]), "feature": "0x1004"}
        mv = (r[0] << 8) | r[1]
        return {"name": name, "battery": voltage_to_percent(mv), "charging": bool(r[2] & 0x80), "feature": "0x1001"}
    log(f"  기기 {dev} ({name}): 읽을 수 있는 배터리 기능이 없음")
    return None


def _group_key(path):
    p = path.decode() if isinstance(path, bytes) else str(path)
    return re.sub(r"&col\d+", "", p).lower()


def merge_groups(groups, log=None):
    """짧은 통로만 있는 묶음과 긴 통로만 있는 묶음이 따로 잡히는 경우가 있어요 (윈도우가 통로마다 경로 끝 번호를 다르게 줄 때).
    같은 제품 번호(pid)의 '짧은 것만' + '긴 것만' 묶음을 하나로 합쳐요. 응답은 반대쪽 통로로 오기 때문에 합치지 않으면 응답을 못 받아요."""
    log = log or (lambda *_: None)
    out, singles = {}, {}
    for key, g in groups.items():
        if len(g) >= 2:
            out[key] = g
        else:
            pid = next(iter(g.values())).get("product_id", 0)
            singles.setdefault(pid, []).append((key, g))
    for pid, items in singles.items():
        shorts = [it for it in items if USAGE_SHORT in it[1]]
        longs = [it for it in items if USAGE_LONG in it[1]]
        rest = [it for it in items if it not in shorts and it not in longs]
        for (ks, gs), (kl, gl) in zip(shorts, longs):
            out[ks] = {**gs, **gl}
            log(f"짧은 통로와 긴 통로를 하나로 합쳤어요 (pid=0x{pid:04X})")
        for it in shorts[len(longs):] + longs[len(shorts):] + rest:
            out[it[0]] = it[1]
    return out


def prepare_receiver(link, log=None):
    """수신기에게 '기기 상태 알림'을 켜고 연결된 기기가 스스로 알리게 해요 (LGSTrayEx 와 같은 순서). 응답은 읽고 버려요."""
    log = log or (lambda *_: None)
    if link.short is None:
        return
    for frame in ([0x10, 0xFF, 0x80, 0x00, 0x0F, 0x0F, 0x00], [0x10, 0xFF, 0x81, 0x02, 0, 0, 0], [0x10, 0xFF, 0x80, 0x02, 0x02, 0, 0]):
        try:
            link.short.write(bytes(frame))
        except Exception as exc:
            log(f"  수신기 준비 명령 실패: {exc}")
            return
        end = time.monotonic() + 0.4
        while time.monotonic() < end:                      # 응답과 기기 알림을 비워 두면 이어지는 요청과 섞이지 않아요
            if not link._read_any():
                time.sleep(0.01)
    time.sleep(0.3)


def read_all(log=None):
    """연결된 로지텍 수신기를 모두 찾아 기기 배터리를 읽어요 -> [{'name','battery','charging'}]. hidapi 가 없으면 []."""
    log = log or (lambda *_: None)
    try:
        import hid
    except Exception as exc:
        log(f"hidapi 를 불러오지 못했어요: {exc}")
        return []
    groups = {}
    for d in hid.enumerate(LOGITECH, 0):
        if d.get("usage_page") == VENDOR_PAGE and d.get("usage") in (USAGE_SHORT, USAGE_LONG):
            groups.setdefault(_group_key(d["path"]), {})[d["usage"]] = d
    groups = merge_groups(groups, log)
    log(f"HID++ 통로 묶음 {len(groups)}개")
    out, seen = [], set()
    for key, g in groups.items():
        handles = {}
        for usage, d in g.items():
            try:
                h = hid.device()
                h.open_path(d["path"])
                h.set_nonblocking(1)
                handles[usage] = h
            except Exception as exc:
                log(f"  열기 실패 pid=0x{d.get('product_id', 0):04X} usage={usage}: {exc}")
        if not handles:
            continue
        pid = next(iter(g.values())).get("product_id", 0)
        log(f"수신기/기기 pid=0x{pid:04X} 통로 {sorted(handles)} (짧은 통로=1, 긴 통로=2)")
        link = Link(handles.get(USAGE_SHORT), handles.get(USAGE_LONG), log)
        try:
            prepare_receiver(link, log)
            for dev in range(1, 7):
                res = read_device(link, dev, log)
                if res and res["name"] not in seen:
                    seen.add(res["name"])
                    out.append(res)
        finally:
            for h in handles.values():
                try:
                    h.close()
                except Exception:
                    pass
    return out


def summarize(lines, found):
    """진단 줄들을 위젯에 보여 줄 짧은 한 줄로 줄여요."""
    if found:
        return ""
    text = " ".join(lines)
    if "hidapi" in text:
        return "로지: hidapi 설치 안 됨"
    if "통로 묶음 0개" in text:
        return "로지: 수신기를 못 찾음"
    if "열기 실패" in text:
        return "로지: 수신기 열기 실패 (다른 프로그램이 점유?)"
    return "로지: 연결된 기기 응답 없음"


if __name__ == "__main__":                            # 진단용: 무엇이 보이는지 그대로 출력해요
    print("로지텍 배터리 진단 (결과를 복사해서 보내 주세요)")
    res = read_all(log=print)
    print("\n결과:")
    for r in res:
        print(f"  {r['name']}: {r['battery']}%{' (충전 중)' if r['charging'] else ''}  [{r['feature']}]")
    if not res:
        print("  읽힌 기기 없음")
