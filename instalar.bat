@echo off
setlocal EnableExtensions
title Instalador de NexoOffice - Oficina de agentes IA
cd /d "%~dp0"

set "VENV=%LOCALAPPDATA%\NexoApp\venv"
if defined NEXO_VENV set "VENV=%NEXO_VENV%"
set "LOG=%~dp0logs\instalacion.log"
if not exist "%~dp0logs" mkdir "%~dp0logs"

echo.
echo  ============================================
echo   Instalando dependencias de NexoOffice
echo  ============================================
echo.

rem 1) Buscar un Python compatible (3.11 o 3.12). Python 3.13+ aun no tiene
rem    todas las ruedas precompiladas (por ejemplo pygame) y no se usa.
set "PYPATH="
call :buscar_python

if not defined PYPATH (
  echo  No se encontro Python 3.11/3.12. Instalando Python 3.12 con winget...
  where winget >nul 2>&1
  if not errorlevel 1 (
    winget install --id Python.Python.3.12 -e --scope user --accept-package-agreements --accept-source-agreements
  )
  call :buscar_python
)

if not defined PYPATH call :instalar_python_directo

if not defined PYPATH (
  echo.
  echo  ERROR: no se pudo instalar Python 3.12 automaticamente.
  echo  Descargalo de https://www.python.org/downloads/windows/ - version 3.12, 64 bits
  echo  y vuelve a ejecutar este archivo.
  pause
  exit /b 1
)

echo  Python: %PYPATH%
echo  Entorno: %VENV%
echo.

rem 2) Si el entorno virtual existe pero usa una version incompatible (por
rem    ejemplo Python 3.15) o esta danado, se recrea con Python 3.11/3.12.
set "VENVVER="
if exist "%VENV%\Scripts\python.exe" (
  "%VENV%\Scripts\python.exe" -c "import sys;print(str(sys.version_info[0])+'.'+str(sys.version_info[1]))" > "%TEMP%\nexo_venvver.txt" 2>nul
  if exist "%TEMP%\nexo_venvver.txt" set /p VENVVER=<"%TEMP%\nexo_venvver.txt"
)
if exist "%VENV%\Scripts\python.exe" (
  if not "%VENVVER%"=="3.11" if not "%VENVVER%"=="3.12" (
    echo  El entorno actual usa Python "%VENVVER%" o esta danado. Lo recreo con Python 3.12...
    rmdir /s /q "%VENV%"
  )
)

if not exist "%VENV%\Scripts\python.exe" (
  echo  Creando entorno virtual...
  "%PYPATH%" -m venv "%VENV%"
  if errorlevel 1 (
    echo  ERROR al crear el entorno virtual.
    pause
    exit /b 1
  )
)

rem 3) Instalar solo paquetes precompilados (ruedas): evita compilar pygame
rem    y evita fallos de certificados al descargar herramientas de compilacion.
rem    langdetect es puro Python y no publica rueda: se instala aparte (su
rem    codigo fuente no necesita compilador).
echo  Instalando paquetes (puede tardar unos minutos)...
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip --quiet --disable-pip-version-check --retries 5 --timeout 60 > "%LOG%" 2>&1
"%VENV%\Scripts\python.exe" -m pip install "langdetect>=1.0.9" --quiet --disable-pip-version-check --retries 5 --timeout 60 >> "%LOG%" 2>&1
"%VENV%\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt" --only-binary=:all: --retries 5 --timeout 60 --disable-pip-version-check >> "%LOG%" 2>&1
if errorlevel 1 (
  echo.
  echo  ERROR al instalar paquetes. Revisa el registro: %LOG%
  findstr /i /c:"CERTIFICATE_VERIFY_FAILED" /c:"certificate verify failed" /c:"certificate has expired" "%LOG%" >nul 2>&1
  if not errorlevel 1 (
    echo.
    echo  El error es de certificados/fecha. Revisa que la fecha y la hora de
    echo  Windows sean correctas y vuelve a ejecutar instalar.bat.
    echo  Si sigue igual, actualiza los certificados con:
    echo    "%VENV%\Scripts\python.exe" -m pip install --upgrade certifi
  )
  echo.
  echo  Ultimas lineas del registro:
  powershell -NoProfile -Command "Get-Content -LiteralPath '%LOG%' -Tail 12"
  echo.
  pause
  exit /b 1
)

echo.
echo  ============================================
echo   Listo. Abre NexoOffice con "iniciar.bat"
echo  ============================================
echo.
pause
exit /b 0

rem ----------------------------------------------------------------------
:buscar_python
set "PYPATH="
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYPATH=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYPATH if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PYPATH=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PYPATH if exist "C:\Python312\python.exe" set "PYPATH=C:\Python312\python.exe"
if not defined PYPATH if exist "C:\Python311\python.exe" set "PYPATH=C:\Python311\python.exe"
if not defined PYPATH if exist "%ProgramFiles%\Python312\python.exe" set "PYPATH=%ProgramFiles%\Python312\python.exe"
if not defined PYPATH if exist "%ProgramFiles%\Python311\python.exe" set "PYPATH=%ProgramFiles%\Python311\python.exe"
if not defined PYPATH if exist "%ProgramFiles(x86)%\Python312\python.exe" set "PYPATH=%ProgramFiles(x86)%\Python312\python.exe"
if not defined PYPATH if exist "%ProgramFiles(x86)%\Python311\python.exe" set "PYPATH=%ProgramFiles(x86)%\Python311\python.exe"

rem Lanzador oficial de Python (py -3.12 / py -3.11).
if not defined PYPATH (
  where py >nul 2>&1
  if not errorlevel 1 (
    for /f "usebackq delims=" %%P in (`py -3.12 -c "import sys;print(sys.executable)" 2^>nul`) do if not defined PYPATH set "PYPATH=%%P"
  )
)
if not defined PYPATH (
  where py >nul 2>&1
  if not errorlevel 1 (
    for /f "usebackq delims=" %%P in (`py -3.11 -c "import sys;print(sys.executable)" 2^>nul`) do if not defined PYPATH set "PYPATH=%%P"
  )
)

rem Cualquier python del PATH, validando que sea 3.11 o 3.12.
where python >nul 2>&1
if not errorlevel 1 (
  for /f "delims=" %%P in ('where python 2^>nul') do call :probar_python "%%P"
)
exit /b 0

:probar_python
set "CAND=%~1"
if not exist "%CAND%" exit /b 0
echo "%CAND%" | findstr /i /c:"WindowsApps" >nul && exit /b 0
set "VER="
"%CAND%" -c "import sys;print(str(sys.version_info[0])+'.'+str(sys.version_info[1]))" > "%TEMP%\nexo_pyver.txt" 2>nul
if exist "%TEMP%\nexo_pyver.txt" set /p VER=<"%TEMP%\nexo_pyver.txt"
if "%VER%"=="3.11" set "PYPATH=%CAND%"
if "%VER%"=="3.12" set "PYPATH=%CAND%"
if not "%VER%"=="3.11" if not "%VER%"=="3.12" echo  Python "%VER%" en "%CAND%" no es compatible; se buscara/instalara Python 3.12.
exit /b 0

:instalar_python_directo
echo  Descargando Python 3.12 desde python.org...
set "INSTALADOR=%TEMP%\python-3.12.10-amd64.exe"
if exist "%INSTALADOR%" del /q "%INSTALADOR%"
where curl.exe >nul 2>&1
if not errorlevel 1 (
  curl.exe -L --fail --silent --show-error -o "%INSTALADOR%" "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
) else (
  powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile '%INSTALADOR%'"
)
if not exist "%INSTALADOR%" (
  echo  No se pudo descargar Python 3.12.
  exit /b 0
)
echo  Ejecutando el instalador de Python (puede tardar un minuto)...
"%INSTALADOR%" /quiet InstallAllUsers=0 PrependPath=1 Include_test=0 Include_pip=1
call :buscar_python
exit /b 0
