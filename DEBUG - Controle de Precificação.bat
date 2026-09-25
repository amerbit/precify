@echo off
setlocal
cd /d "%~dp0"
title DEBUG - Controle de Precificacao
rem O PySide6 possui muitos arquivos internos. C:\CPQt218 evita o limite
rem de 260 caracteres e o redirecionamento do Python da Microsoft Store.
set "VENV_DIR=C:\CPQt218"
set "PYTHON_VENV=%VENV_DIR%\Scripts\python.exe"
echo.
echo === MODO DEBUG ===
echo O programa sera iniciado pelo codigo-fonte modular.
echo Mantenha esta janela aberta para visualizar mensagens e erros.
echo.
if not exist "%PYTHON_VENV%" (
    echo Preparando o ambiente Qt em %VENV_DIR%...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 goto :erro
)
"%PYTHON_VENV%" -c "import pypdf, PySide6" >nul 2>&1
if errorlevel 1 (
    echo Instalando as dependencias do modo debug...
    "%PYTHON_VENV%" -m pip install --upgrade --force-reinstall -r requirements_sqlite.txt
    if errorlevel 1 goto :erro
)
"%PYTHON_VENV%" -m controle_precificacao
set "CODIGO_ERRO=%ERRORLEVEL%"
echo.
if not "%CODIGO_ERRO%"=="0" (
    echo A execucao terminou com erro %CODIGO_ERRO%.
) else (
    echo A execucao foi encerrada normalmente.
)
pause
exit /b %CODIGO_ERRO%

:erro
echo.
echo Nao foi possivel preparar as dependencias do modo debug.
pause
exit /b 1
