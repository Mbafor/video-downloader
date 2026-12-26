@echo off
title Video Downloader
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 video_downloader.py
) else (
  python video_downloader.py
)
pause
