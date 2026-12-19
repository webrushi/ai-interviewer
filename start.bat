@echo off
call "%~dp0.venv\Scripts\activate.bat"
start "" http://127.0.0.1:8001
uvicorn app.main:app --reload --port 8001
