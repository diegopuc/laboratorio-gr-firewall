@echo off
setlocal
cd /d "%~dp0"
echo ChatLab - laboratorio de grupo
set /p CHATLAB_COUNT=Quantidade de clientes (1 a 64): 
py scripts\gerar_grupo.py %CHATLAB_COUNT%
if errorlevel 1 goto erro
docker compose -f compose.grupo.json up -d --build
if errorlevel 1 goto erro
echo.
echo Use os enderecos dos alunos apresentados acima.
echo Painel do professor: http://127.0.0.1:18080
pause
exit /b 0
:erro
echo Nao foi possivel iniciar. Verifique os dados e o Docker Desktop.
pause
exit /b 1
