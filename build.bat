@echo off
cd /d "%~dp0"
set PY=python
py -3.12 -c "import sys" >nul 2>&1 && set PY=py -3.12
echo Python: %PY%
%PY% --version
echo.
echo [1/3] Installing packages...
%PY% -m pip install --upgrade requests pynput mss numpy pillow psutil pyinstaller
if errorlevel 1 goto nopython
echo.
echo [2/3] Installing OCR (item names in shop list)...
%PY% -m pip install --upgrade rapidocr onnxruntime
if errorlevel 1 goto noocr
echo.
echo [3/3] Building exe...
%PY% -m PyInstaller --onefile --noconsole --name HanusSolsRadar --icon icon.ico --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 --collect-all rapidocr --collect-binaries onnxruntime HanusSols.pyw
if errorlevel 1 goto fail
goto done
:noocr
echo.
echo OCR could not be installed on this Python version. Building without it.
echo (Alerts and shop photos still work. Only item-name reading is skipped.)
echo To get OCR: install Python 3.12 with  py install 3.12  and run build.bat again.
echo.
echo [3/3] Building exe...
%PY% -m PyInstaller --onefile --noconsole --name HanusSolsRadar --icon icon.ico --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 HanusSols.pyw
if errorlevel 1 goto fail
:done
echo.
echo DONE! dist\HanusSolsRadar.exe
explorer dist
pause
exit /b
:nopython
echo.
echo Package install failed. Install Python 3.12 from python.org (check "Add python.exe to PATH").
pause
exit /b
:fail
echo.
echo Build failed. Send a screenshot of this window.
pause
