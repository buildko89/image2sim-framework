@echo off
set PYTHONUTF8=1
set PYTHONPATH=%~dp0;%~dp0..\video_agent
"%~dp0..\video_agent\.venv\Scripts\python.exe" -m na %*
