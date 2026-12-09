# Start NrityaGuru on Windows:  powershell -ExecutionPolicy Bypass -File .\start.ps1
# Website http://localhost:3001, API http://127.0.0.1:8010/docs. Close the two windows to stop.
$root = $PSScriptRoot
$env:Path = "C:\Program Files\nodejs;$env:Path"
Start-Process powershell -WorkingDirectory "$root\backend" -ArgumentList '-NoExit', '-Command', '.\.venv\Scripts\python.exe -m alembic upgrade head; .\.venv\Scripts\python.exe -m app.db.seed; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010'
Start-Process powershell -WorkingDirectory "$root\frontend" -ArgumentList '-NoExit', '-Command', 'npm.cmd run dev -- --port 3001 --hostname localhost'
Start-Sleep -Seconds 10
Start-Process "http://localhost:3001"
