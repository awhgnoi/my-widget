@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 지원되는 파이썬 버전을 찾아서 전용 환경(.venv)을 만들고 위젯을 켭니다
set PYCMD=
for %%V in (3.13 3.12 3.14 3.11) do (
  if not defined PYCMD (
    py -%%V -c "import sys" >nul 2>nul && set "PYCMD=py -%%V"
  )
)
if not defined PYCMD set "PYCMD=python"
if not exist ".venv\Scripts\python.exe" (
  echo 전용 환경을 만드는 중... (%PYCMD%)
  %PYCMD% -m venv .venv
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt -q
if errorlevel 1 (
  echo.
  echo 부품 설치에 실패했어요. README.md 의 "설치가 안 될 때"를 확인해 주세요.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check hidapi -q
if errorlevel 1 echo (로지텍 배터리용 hidapi 설치 실패 - 해당 기능만 꺼집니다. 위젯은 계속 실행합니다)
start "" ".venv\Scripts\pythonw.exe" main.py %*
exit
