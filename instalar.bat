@echo off
setlocal
title Instalador de NexoOffice - Oficina de agentes IA
cd /d "%~dp0"

echo.
echo  ============================================
echo   Instalando dependencias de NexoOffice
echo  ============================================
echo.

set "VENV=%LOCALAPPDATA%\NexoApp\venv"
set "PYPATH="

rem 1) Python ya instalado en el PATH o en la ruta tipica de winget
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYPATH=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYPATH if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PYPATH=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PYPATH (
  for /f "delims=" %%i in ('where python 2^>nul') do if not defined PYPATH set "PYPATH=%%i"
)

if not defined PYPATH (
  echo  No se encontro Python. Instalando Python 3.12 con winget...
  winget install --id Python.Python.3.12 -e --scope user --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYPATH=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)

if not defined PYPATH (
  echo.
  echo  ERROR: no se pudo instalar Python automaticamente.
  echo  Instalalo a mano desde https://www.python.org/downloads/windows/
  echo  y vuelve a ejecutar este archivo.
  pause
  exit /b 1
)

echo  Python: %PYPATH%
echo  Entorno: %VENV%
echo.

if not exist "%VENV%\Scripts\python.exe" (
  echo  Creando entorno virtual...
  "%PYPATH%" -m venv "%VENV%"
  if errorlevel 1 (
    echo  ERROR al crear el entorno virtual.
    pause
    exit /b 1
  )
)

echo  Instalando paquetes (puede tardar unos minutos)...
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip --quiet --disable-pip-version-check
"%VENV%\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt" --disable-pip-version-check
if errorlevel 1 (
  echo.
  echo  ERROR al instalar paquetes. Revisa tu conexion a Internet.
  pause
  exit /b 1
)

echo.
echo  ============================================
echo   Listo. Abre Nexo con "iniciar.bat"
echo  ============================================
echo.
pause
