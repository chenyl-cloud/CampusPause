@echo off
setlocal
cd /d "%~dp0"
echo CampusPause 6.4 - Start conversation in the browser or use forms.
where py >nul 2>&1
if errorlevel 1 goto usepython
py -3 -X utf8 run.py %*
goto finish
:usepython
python -X utf8 run.py %*
:finish
if errorlevel 1 (
  echo Run with Python 3.9 or later. See README.md for help.
  pause
)
endlocal
