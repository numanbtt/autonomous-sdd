@echo off
rem Launcher for PowerShell and cmd. Git Bash uses the `sdd` script next to this file.
rem Each call and its `exit /b` stand on lines of their own: inside brackets cmd fills in the exit code before the program runs.
setlocal
set "SDD_MAIN=%~dp0..\lib\main.py"
if defined SDD_PYTHON goto own
py -3 -I -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if not errorlevel 1 goto launcher
python -I -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if not errorlevel 1 goto python
if /i not "%~1"=="hook" goto missing
rem Without Python the guard can't check anything. Stop only what it exists to check.
findstr /i /c:"push" /c:"pr merge" /c:"mr merge" /c:"set-vote" >nul
if errorlevel 1 exit /b 0
:missing
echo sdd: Python 3.8 or newer was not found. Install it with: winget install --id Python.Python.3.12 -e --scope user 1>&2
exit /b 2
:own
"%SDD_PYTHON%" -I -B -X utf8 "%SDD_MAIN%" %*
exit /b %ERRORLEVEL%
:launcher
py -3 -I -B -X utf8 "%SDD_MAIN%" %*
exit /b %ERRORLEVEL%
:python
python -I -B -X utf8 "%SDD_MAIN%" %*
exit /b %ERRORLEVEL%
