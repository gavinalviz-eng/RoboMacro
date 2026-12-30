@echo off
cd /d "%~dp0"
title Robo Macro setup
if exist .venv\ready.txt goto run
echo Setting up Robo Macro (first start only, about 2 minutes)...
rem The screen reader's package exists for 64-bit Python 3.11 to 3.14
set "PY="
for %%v in (3.14 3.13 3.12 3.11) do if not defined PY py -%%v-64 -c "import tkinter" >nul 2>&1 && set "PY=py -%%v-64"
if not defined PY python -c "import sys,tkinter; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,14) and sys.maxsize > 2**32))" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo.
  echo Robo Macro needs 64-bit Python 3.11, 3.12, 3.13 or 3.14.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run this again.
  pause
  exit /b 1
)
%PY% -m venv --clear .venv || goto failed
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt || goto failed
.venv\Scripts\python.exe -c "import onnxruntime" || goto vc
.venv\Scripts\python.exe -c "import mss, numpy, PIL, tkinter, winrt.windows.media.ocr" || goto failed
echo ok>.venv\ready.txt
:run
start "" .venv\Scripts\pythonw.exe main.py
exit /b 0
:vc
echo.
echo The screen reader needs Microsoft's Visual C++ runtime. Install this, then run RoboMacro.bat again:
echo https://aka.ms/vs/17/release/vc_redist.x64.exe
pause
exit /b 1
:failed
echo.
echo Setup didn't finish. The reason is shown above.
pause
exit /b 1
