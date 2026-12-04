@echo off
rem Live camera test: hold an object in front of the webcam.
rem This file is ASCII-only on purpose; see launch.py for why.
cd /d "%~dp0"
"..\.venv\Scripts\python.exe" launch.py live %*
pause