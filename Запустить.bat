@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3 -c "import PySide6" 2>nul
if errorlevel 1 (
    echo Первый запуск: ставлю PySide6, это минута-другая...
    py -3 -m pip install --user -r requirements.txt
)
start "" pyw -3 main.py
