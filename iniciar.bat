@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "VENV=%LOCALAPPDATA%\NexoApp\venv"
if defined NEXO_VENV set "VENV=%NEXO_VENV%"
set "PYW=%VENV%\Scripts\pythonw.exe"
set "PY=%VENV%\Scripts\python.exe"
set "SELLO=%~dp0logs\ventana_ok.txt"

echo.
echo   Abriendo NexoOffice...
echo.

rem Comprobar que el entorno existe y usa Python 3.11/3.12 (no 3.15).
set "VENVVER="
if exist "%PY%" (
  "%PY%" -c "import sys;print(str(sys.version_info[0])+'.'+str(sys.version_info[1]))" > "%TEMP%\nexo_venvver.txt" 2>nul
  if exist "%TEMP%\nexo_venvver.txt" set /p VENVVER=<"%TEMP%\nexo_venvver.txt"
)
set "ENTORNO_OK=0"
if "%VENVVER%"=="3.11" set "ENTORNO_OK=1"
if "%VENVVER%"=="3.12" set "ENTORNO_OK=1"
if not exist "%PYW%" set "ENTORNO_OK=0"
if "%ENTORNO_OK%"=="0" (
  echo   Faltan dependencias o el entorno no es compatible. Ejecutando el instalador...
  call "%~dp0instalar.bat"
)
if not exist "%PYW%" (
  echo   No se pudo preparar el entorno.
  pause
  exit /b 1
)

if exist "%~dp0logs" del /q "%SELLO%" >nul 2>&1

start "" "%PYW%" "%~dp0run_nexo.py"

rem Espera a que la ventana confirme que se dibujo.
set /a intentos=0
:bucle
timeout /t 2 /nobreak >nul
if exist "%SELLO%" goto :ok
set /a intentos+=1
if %intentos% lss 8 goto :bucle

echo.
echo   NexoOffice no confirmo la apertura de la ventana.
echo   Mostrando el error en consola para diagnosticar:
echo.
"%PY%" "%~dp0run_nexo.py"
echo.
echo   Registro completo: %~dp0logs\nexo.log
pause
exit /b 1

:ok
exit /b 0
