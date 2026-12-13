@echo off
rem Open a shell in the Ranger project directory.
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat (cmd /k .venv\Scripts\activate.bat) else (cmd /k)
