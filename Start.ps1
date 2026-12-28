param([int]$Port = 8000)

$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $inspectionPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $inspectionPython)) {
        py -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Не удалось создать виртуальное окружение Python.' }
    }

    & $inspectionPython -c 'from importlib.util import find_spec; raise SystemExit(any(find_spec(m) is None for m in ("fastapi", "multipart", "uvicorn", "cv2", "PIL", "ultralytics")))'
    if ($LASTEXITCODE -ne 0) {
        & $inspectionPython -m pip install -r requirements.txt
        if ($LASTEXITCODE -ne 0) { throw 'Не удалось установить зависимости проекта.' }
    }

    Write-Host "Осмотр упаковки — http://127.0.0.1:$Port/"
    & $inspectionPython -m uvicorn main:app --host 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) { throw 'Сервис FastAPI завершился с ошибкой.' }
} finally {
    Pop-Location
}
