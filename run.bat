@echo off
rem Ranger menu. Run locally or in Docker.
cd /d "%~dp0"
if /i "%~1"=="run" goto run_local
if /i "%~1"=="docker" goto run_docker

:menu
echo.
echo Ranger
echo.
echo   1  Run here ^(local^)
echo   2  Run in Docker
echo   Q  Quit
echo.
choice /c 12Q /n /m "What do you want to do? "
if errorlevel 3 exit /b 0
if errorlevel 2 goto run_docker
goto run_local

:run_local
echo Running Ranger locally...
uv run --extra service --extra stealth ranger
exit /b

:run_docker
echo Running Ranger in Docker...
docker compose up -d --build
pause
exit /b
