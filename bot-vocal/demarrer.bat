@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv || goto erreur
)
.venv\Scripts\python -m pip install -q -r requirements.txt || goto erreur
.venv\Scripts\python bot.py || goto erreur
exit /b 0
:erreur
echo.
echo Le bot s'est arrete. Lis le message ci-dessus.
pause
