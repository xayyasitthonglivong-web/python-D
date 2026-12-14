@echo off
cd /d "%~dp0"
set CLIPDROP_PUBLIC_USER=teacher
set CLIPDROP_PUBLIC_PASSWORD=FPbWRUvhC0KZ0GlFFUZZfOGD
echo Starting protected ClipDrop public demo on port 8001...
py -m uvicorn app:app --host 127.0.0.1 --port 8001
pause
