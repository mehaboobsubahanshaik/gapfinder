# Starts the GapFinder backend (FastAPI, port 8000) and frontend (Vite, port 5173) in two windows.
# Usage: .\run_dev.ps1          (from the project root, after the one-time setup in README.md)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not (Test-Path "$root\.venv\Scripts\python.exe")) {
  Write-Host "Python virtual environment not found. Run the setup steps in README.md first." -ForegroundColor Red
  exit 1
}
if (-not (Test-Path "$root\frontend\node_modules")) {
  Write-Host "frontend\node_modules not found. Run 'npm install' inside the frontend folder first." -ForegroundColor Red
  exit 1
}
if (-not (Test-Path "$root\.env")) {
  Copy-Item "$root\.env.example" "$root\.env"
  Write-Host "Created .env from .env.example - add your GEMINI_API_KEY to it." -ForegroundColor Yellow
}

Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root'; .\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\frontend'; npm run dev"

Write-Host ""
Write-Host "Backend:  http://localhost:8000  (API docs at /docs)" -ForegroundColor Green
Write-Host "Frontend: http://localhost:5173" -ForegroundColor Green
Write-Host "Demo login: student@demo.com / demo123" -ForegroundColor Green
