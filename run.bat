@echo off
cd /d "%~dp0"
".venv\Scripts\epub-recommender.exe" %*
if errorlevel 1 pause
