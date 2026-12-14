@echo off
cd /d "%~dp0"
echo Creating a temporary HTTPS link for your teacher...
echo Keep this window open while your teacher is using ClipDrop.
.\tools\cloudflared.exe tunnel --url http://127.0.0.1:8001
pause
