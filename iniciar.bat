
@echo off
title Controle Imobiliario

echo ====================================
echo      CONTROLE IMOBILIARIO
echo ====================================
echo.

cd /d "%~dp0"

echo Verificando o ambiente...

python -m pip show flask >nul 2>&1

if errorlevel 1 (
    echo Flask nao encontrado!
    echo Instale as dependencias com:
    echo python -m pip install -r requirements.txt
    pause
    exit /b
)

echo.
echo Iniciando o sistema...
echo.
    
python app.py

pause
