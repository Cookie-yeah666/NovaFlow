@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set STUDYFORGE_AGENT_WORKER_MODE=queue
cd /d "%~dp0"
title NovaFlow Agent Worker

echo Starting persistent NovaFlow Coding Agent Worker
python -m app.agent.worker
