# Cài môi trường phát triển cục bộ. Chạy từ thư mục gốc dự án:
#   powershell -ExecutionPolicy Bypass -File scripts\dev\setup.ps1
# Không chạm tới git.
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $root

function Has($cmd) { return [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }

# 1. Python 3.12
$py = $null
if (Has "py") {
  & py -3.12 --version 2>$null
  if ($LASTEXITCODE -eq 0) { $py = @("py", "-3.12") }
}
if (-not $py -and (Has "python")) {
  $v = & python --version 2>&1
  if ($v -match "Python 3\.(1[2-9])") { $py = @("python") }
}
if (-not $py) {
  Write-Error "Khong tim thay Python 3.12 tro len. Cai Python 3.12 roi chay lai (hoac: conda create -n explorer python=3.12)."
}
Write-Host "Dung Python:" ($py -join " ")

# 2. Backend
Set-Location (Join-Path $root "backend")
if (-not (Test-Path ".venv")) {
  # Không dùng $py[1..($py.Length-1)]: khi $py chỉ có một phần tử, 1..0 là dãy ngược.
  $pyArgs = @($py | Select-Object -Skip 1)
  & $py[0] @pyArgs -m venv .venv
}
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -e ".[dev]"

# 3. Frontend
Set-Location (Join-Path $root "frontend")
if (Has "npm") { & npm install } else { Write-Warning "Khong tim thay npm/Node. Cai Node 20 tro len roi chay: cd frontend; npm install" }

# 4. File .env cục bộ
Set-Location $root
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env" }

# 5. PostgreSQL cục bộ bằng Docker
if (Has "docker") {
  & docker compose up -d db
} else {
  Write-Warning "Khong tim thay Docker. Can PostgreSQL 16 chay o localhost:5432 (user/mat khau/db: explorer)."
}

Write-Host ""
Write-Host "Xong. Kich hoat backend:  backend\.venv\Scripts\Activate.ps1"
Write-Host "Chay frontend:            cd frontend; npm run dev"
