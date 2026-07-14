@echo off
python "%~dp0shmoo_to_html.py" --gui
if errorlevel 1 (
    echo.
    echo ERROR: Python is not installed or not on PATH.
    echo Download Python from https://python.org
    pause
)
