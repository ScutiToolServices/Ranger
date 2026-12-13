@echo off
rem Ranger menu. Run locally or in Docker.
cd /d "%~dp0"
if /i "%~1"=="run" goto run_local
if /i "%~1"=="docker" goto run_docker
if /i "%~1"=="release" goto release

:menu
echo.
echo Ranger
echo.
echo   1  Run here ^(local^)
echo   2  Run in Docker
echo   3  Publish a release
echo   Q  Quit
echo.
choice /c 123Q /n /m "What do you want to do? "
if errorlevel 4 exit /b 0
if errorlevel 3 goto release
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

:release
rem The dry run builds both parts and pushes nothing.
python tools\publish_live.py --release --dry-run || (pause & exit /b 1)
choice /m "Publish this release to GitHub"
if errorlevel 2 exit /b 0
python tools\publish_live.py --release
echo Releases: https://github.com/ScutiToolServices/Ranger/releases
pause
exit /b
