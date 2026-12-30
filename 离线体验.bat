@echo off
setlocal
cd /d "%~dp0"
set "ROOT=%~1"
if not defined ROOT set "ROOT=%~dp0examples\mini_store"
py -3 -B -m code_review_agent --demo --web --open-browser --port 0 --workspace "%ROOT%\."
if errorlevel 1 pause
