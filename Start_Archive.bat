@echo off
cd /d "%~dp0"
echo Starting Doon University PYQs Archive Server...
python scripts\serve_archive.py
pause
