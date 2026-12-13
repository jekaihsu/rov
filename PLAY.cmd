@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "EXTRACT=Extract the entire ZIP to a writable folder, then run PLAY.cmd again."
set "MISSING=Install Python 3.11 or newer to run the source edition. Alternatively download the portable ZIP."
pushd "%~dp0" || goto unavailable
if not exist "simulator\playtest.py" goto incomplete
if exist "runtime\python.exe" goto portable

set "CHECK=raise SystemExit(__import__('sys').version_info < (3, 11))"
py -3 -I -c "%CHECK%" >nul 2>&1
if not errorlevel 1 goto launcher
python -I -c "%CHECK%" >nul 2>&1
if errorlevel 1 goto missing
python -I -u "simulator\playtest_setup.py"
goto done

:launcher
py -3 -I -u "simulator\playtest_setup.py"
goto done

:portable
"runtime\python.exe" -u "simulator\playtest.py"

:done
if not "%errorlevel%"=="0" goto failed
popd
exit /b 0

:incomplete
popd
:unavailable
echo %EXTRACT%
goto wait

:missing
echo %MISSING%

:failed
popd
:wait
pause
exit /b 1
