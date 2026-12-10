"""블루투스 기기 배터리 잔량 (윈도우 PowerShell로 읽어요). Qt 없이 단독으로 동작."""
import json
import subprocess
import sys

# 속성 키 {104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2 = 기기가 알려 주는 배터리 %
PS_SCRIPT = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$r = Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue | ForEach-Object {
  $p = Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2' -ErrorAction SilentlyContinue | Where-Object { $_.Type -ne 'Empty' }
  if ($p -and $null -ne $p.Data) { [PSCustomObject]@{ Name = $_.FriendlyName; Battery = [int]$p.Data } }
}
if ($r) { ConvertTo-Json -InputObject @($r) -Compress }
"""


def parse(text):
    text = (text or "").strip()
    if not text:
        return []
    data = json.loads(text)
    if isinstance(data, dict):
        data = [data]
    seen, out = set(), []
    for d in data:
        name, level = str(d.get("Name", "")).strip(), d.get("Battery")
        if not name or level is None or name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "battery": max(0, min(100, int(level)))})
    return out


def fetch_battery(only_names=None, timeout=40):
    if sys.platform != "win32":
        return []
    res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_SCRIPT],
                         capture_output=True, text=True, encoding="utf-8", timeout=timeout,
                         creationflags=0x08000000)        # 콘솔 창이 깜빡이지 않게
    devices = parse(res.stdout)
    if only_names:
        devices = [d for d in devices if any(n.lower() in d["name"].lower() for n in only_names)]
    return devices


# 윈도우에 등록된(페어링된) 블루투스 기기 이름. 서비스용 항목(BTHENUM\DEV_ 가 아닌 것)은 빼요.
PS_PAIRED = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$r = Get-PnpDevice -Class Bluetooth -PresentOnly -ErrorAction SilentlyContinue |
  Where-Object { $_.InstanceId -match '^(BTHENUM|BTHLE)\\DEV_' -and $_.FriendlyName } |
  ForEach-Object { [PSCustomObject]@{ Name = $_.FriendlyName; Status = $_.Status } }
if ($r) { ConvertTo-Json -InputObject @($r) -Compress }
"""


def parse_paired(text):
    text = (text or "").strip()
    if not text:
        return []
    data = json.loads(text)
    if isinstance(data, dict):
        data = [data]
    seen, out = set(), []
    for d in data:
        name = str(d.get("Name", "")).strip()
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def fetch_paired(timeout=40):
    """윈도우 설정에 보이는 블루투스 기기 이름 목록 (배터리 값은 없음). 읽을 수 없으면 []."""
    if sys.platform != "win32":
        return []
    res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_PAIRED],
                         capture_output=True, text=True, encoding="utf-8", timeout=timeout,
                         creationflags=0x08000000)
    return parse_paired(res.stdout)
