@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    uv venv --python 3.12 .venv || goto fail
)
"%PY%" models\routed-parts\restore.py || goto fail
if /i "%~1"=="cu126" (
    uv pip install --python "%PY%" --torch-backend cu126 -r requirements-cu126.txt || goto fail
) else (
    "%PY%" -c "import torch, torchvision, fastapi, uvicorn, python_multipart, httpx, numpy, PIL" 2>nul
    if errorlevel 1 (
        uv pip install --python "%PY%" --torch-backend cpu -r requirements.txt -c requirements-lock.txt || goto fail
    )
)
if /i "%~1"=="setup" exit /b 0
echo AquaScope API: http://127.0.0.1:8000/docs
echo Press Ctrl+C to stop.
"%PY%" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
if not errorlevel 1 exit /b 0
:fail
echo Setup or startup failed. Check the error above and make sure uv is installed.
pause
exit /b 1
