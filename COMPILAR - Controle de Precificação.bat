@echo off
setlocal
cd /d "%~dp0"
title COMPILAR - Controle de Precificacao
rem O instalador usa o mesmo ambiente Qt validado pelo modo DEBUG.
set "VENV_DIR=C:\CPQt218"
set "PYTHON_VENV=%VENV_DIR%\Scripts\python.exe"
set "ISCC_EXE=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
echo.
echo === COMPILACAO DO CONTROLE DE PRECIFICACOES ===
if not exist "%PYTHON_VENV%" (
    echo Preparando o ambiente Qt em %VENV_DIR%...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 goto :erro
)
"%PYTHON_VENV%" -c "import pypdf, PySide6; from PySide6 import QtCore; print('Qt validado:', QtCore.qVersion())"
if errorlevel 1 goto :erro

if not exist "%ISCC_EXE%" (
    echo.
    echo Inno Setup nao foi encontrado. O programa foi gerado, mas o instalador nao.
    echo Instale o Inno Setup 6 e execute este arquivo novamente.
    goto :fim
)

echo.
echo Gerando o instalador do Windows...
"%ISCC_EXE%" "PRECIFY.iss"
if errorlevel 1 goto :erro

:fim
echo.
echo Compilacao concluida.
echo Instalador gerado em: instalador\Instalar PRECIFY.exe
pause
exit /b 0

:erro
echo.
echo A compilacao falhou. Leia as mensagens acima antes de tentar novamente.
pause
exit /b 1
