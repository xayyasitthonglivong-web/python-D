@echo off
cd /d "%~dp0"
echo Starting ClipDrop presentation mode...
start "" http://127.0.0.1:8000
echo If the page does not open, check that the existing ClipDrop server is running.
