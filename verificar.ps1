# Hermes — verificar.ps1
# Corre todo lo que debe estar en verde antes de una corrida o un tag:
#   1. ruff (estilo e imports)      2. pytest con cobertura del paquete
#   3. comprobación de la API key sin imprimirla   4. configuración cargable
# Uso:  .\verificar.ps1          (desde la raíz del repo, con el venv creado)

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $raiz
$py = Join-Path $raiz ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Host "No existe .venv. Crea el entorno: uv venv .venv --python 3.12; uv pip install -e .[dev]"; exit 1 }

Write-Host "`n== 1/4 ruff =="
& $py -m ruff check hermes tests fase1.py senal.py descargar_datos.py calibracion.py control_positivo.py potencia.py run_research.py
if ($LASTEXITCODE -ne 0) { Write-Host "ruff: FALLA"; exit 1 }

Write-Host "`n== 2/4 pytest + cobertura =="
& $py -m pytest -q tests --cov=hermes --cov-report=term-missing:skip-covered --cov-fail-under=70
if ($LASTEXITCODE -ne 0) { Write-Host "pytest: FALLA"; exit 1 }

Write-Host "`n== 3/4 configuración =="
& $py -c "from hermes.config import cfg; c=cfg(); print('config ok ·', c.version, '· motor', c.motor, '·', len(c.nombres_estrategias()), 'estrategias')"
if ($LASTEXITCODE -ne 0) { exit 1 }

Write-Host "`n== 4/4 API key (no se imprime) =="
$k = [Environment]::GetEnvironmentVariable('DATABENTO_API_KEY', 'User')
if (-not $k) { $k = $env:DATABENTO_API_KEY }
if ($k) { Write-Host "DATABENTO_API_KEY: presente (len=$($k.Length))" } else { Write-Host "DATABENTO_API_KEY: AUSENTE (solo hace falta para hermes datos / validar con días degradados)" }

Write-Host "`nTODO EN VERDE"
exit 0
