@echo off
cd /d "%~dp0"
rem Find a supported Python, create a private environment (.venv), install parts, then start the app
set PYCMD=
for %%V in (3.13 3.12 3.14 3.11) do (
  if not defined PYCMD (
    py -%%V -c "import sys" >nul 2>nul && set "PYCMD=py -%%V"
  )
)
if not defined PYCMD set "PYCMD=python"
if not exist ".venv\Scripts\python.exe" (
  echo Creating private environment... please wait
  %PYCMD% -m venv .venv
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt -q
if errorlevel 1 (
  echo.
  echo Install failed. See "Install problems" in README.md
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" main.py %*
exit
