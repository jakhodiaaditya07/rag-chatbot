@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
  set PY_CMD=py
) else (
  where python >nul 2>nul
  if %errorlevel%==0 (
    set PY_CMD=python
  ) else if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    set PY_CMD="%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
  ) else if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" (
    set PY_CMD="%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
  ) else (
    echo Python was not found. Please install Python 3.10+.
    pause
    exit /b 1
  )
)

%PY_CMD% -c "import fastapi, uvicorn, pypdf" >nul 2>nul
if not %errorlevel%==0 (
  echo Installing required Python packages...
  %PY_CMD% -m pip install -r requirements.txt
)

start "" http://127.0.0.1:8000
%PY_CMD% -m uvicorn src.app:app --host 127.0.0.1 --port 8000
pause
