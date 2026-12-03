@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
title StudyForge Science Worker
python -m app.science.worker
