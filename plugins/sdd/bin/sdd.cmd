@echo off
rem Launcher for PowerShell and cmd. Git Bash uses the `sdd` script next to this file.
setlocal
set "SDD_MAIN=%~dp0..\lib\main.py"
if defined SDD_PYTHON (
  "%SDD_PYTHON%" -I -B -X utf8 "%SDD_MAIN%" %*
  exit /b %ERRORLEVEL%
)
py -3 -I -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if not errorlevel 1 (
  py -3 -I -B -X utf8 "%SDD_MAIN%" %*
  exit /b %ERRORLEVEL%
)
python -I -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if not errorlevel 1 (
  python -I -B -X utf8 "%SDD_MAIN%" %*
  exit /b %ERRORLEVEL%
)
echo sdd: Python 3.8 or newer was not found. Install it with: winget install --id Python.Python.3.12 -e --scope user 1>&2
exit /b 2
