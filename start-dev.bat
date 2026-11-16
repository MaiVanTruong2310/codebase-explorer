@echo off
rem Khởi động nhanh: PostgreSQL (Docker), backend :8000, frontend :5173. Ctrl+C để tắt.
rem Chi tiết: scripts\dev\start.py. Cần cài môi trường một lần: scripts\dev\setup.ps1
chcp 65001 >nul
set "ROOT=%~dp0"
if not exist "%ROOT%backend\.venv\Scripts\python.exe" (
  echo [start] Chua co backend\.venv. Cai mot lan: powershell -ExecutionPolicy Bypass -File scripts\dev\setup.ps1
  pause
  exit /b 1
)
"%ROOT%backend\.venv\Scripts\python.exe" "%ROOT%scripts\dev\start.py" %*
if errorlevel 1 pause
