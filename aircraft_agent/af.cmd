@echo off
set PYTHONUTF8=1
set PYTHONPATH=%~dp0
"%~dp0..\.venv\Scripts\python.exe" -m af %*
