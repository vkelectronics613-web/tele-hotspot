@echo off
echo ==============================================
echo Building TeleHotspot Windows Executable (.exe)
echo ==============================================
python -m pip install -r requirements.txt
python -m PyInstaller --noconsole --onefile --name "TeleHotspot" telehotspot_pc.py
echo.
echo Build Complete! Your standalone executable is in: dist\TeleHotspot.exe
pause
