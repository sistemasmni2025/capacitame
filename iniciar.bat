@echo off
cd /d "%~dp0"
rem si "python" no esta en el PATH usa el lanzador "py" que instala Python en Windows
set PY=python
where python >nul 2>nul || set PY=py
start "" http://localhost:8000
%PY% server.py 8000
pause
