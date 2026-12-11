@echo off
rem Starts the Python backend and the React frontend, then opens the app.
start "Voice Agent - backend" cmd /k "cd /d %~dp0backend && ..\venv\Scripts\python server.py"
start "Voice Agent - frontend" cmd /k "cd /d %~dp0frontend && npm run dev"
timeout /t 5 /nobreak >nul
start "" http://localhost:5173
