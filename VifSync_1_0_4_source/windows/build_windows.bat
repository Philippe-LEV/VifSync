@echo off
cd /d "%~dp0"
py -m pip install pyside6 pyinstaller || goto erreur
py -m PyInstaller --noconfirm --windowed --name VifSync --paths ..\app --icon vifsync.ico --add-data "vifsync.png;." --add-data "..\app\lang;lang" ..\app\main.py || goto erreur
echo.
echo Termine : dist\VifSync\VifSync.exe
pause
exit /b 0
:erreur
echo Echec de la construction.
pause
exit /b 1
