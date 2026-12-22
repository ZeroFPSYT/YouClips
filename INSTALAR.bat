@echo off
chcp 65001 >nul
title YouClips - Instalador
cd /d "%~dp0"
setlocal
mode con: cols=80 lines=33 >nul 2>&1

REM ------------------------------------------------------------------
REM  Busca Python y le deja el resto al asistente, que dibuja y hace
REM  cada paso: launcher\instalador.py. Se puede correr las veces que
REM  quieras: lo que ya esta instalado se saltea.
REM  Para ver como es sin instalar nada:  INSTALAR.bat --simular
REM ------------------------------------------------------------------
set PY=
where py >nul 2>&1
if not errorlevel 1 set PY=py -3
if not "%PY%"=="" goto PYTHON_OK

where python >nul 2>&1
if not errorlevel 1 set PY=python
if not "%PY%"=="" goto PYTHON_OK

for /f %%e in ('echo prompt $E^| cmd') do set "E=%%e"
echo.
echo   %E%[91m✖ No encuentro Python en este equipo.%E%[0m
echo.
echo   Instalalo desde %E%[96mhttps://www.python.org/downloads/%E%[0m
echo   %E%[93mIMPORTANTE:%E%[0m marcá "Add Python to PATH" durante la instalación.
echo   Después volvé a abrir INSTALAR.bat.
echo.
pause
exit /b 1

:PYTHON_OK
%PY% -m launcher.instalador %*
set R=%errorlevel%
if "%R%"=="1" pause
exit /b %R%
