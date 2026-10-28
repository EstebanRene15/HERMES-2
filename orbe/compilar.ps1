# compilar.ps1 — compila el orbe de Hermes (orbe\HermesOrbe.cs → orbe\HermesOrbe.exe).
# Usa el csc.exe que trae Windows (.NET Framework 4.x, C# 5); sin NuGet ni descargas.
# Sale con código distinto de 0 si csc falla.
$ErrorActionPreference = 'Stop'

$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$raiz = Split-Path -Parent $aqui
$fw = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$csc = Join-Path $fw 'csc.exe'
$wpf = Join-Path $fw 'WPF'
$fuente = Join-Path $aqui 'HermesOrbe.cs'
$salida = Join-Path $aqui 'HermesOrbe.exe'
$icono = Join-Path $raiz 'assets\hermes.ico'

if (-not (Test-Path $csc)) { Write-Host "No encuentro csc.exe en $fw"; exit 2 }
if (-not (Test-Path $fuente)) { Write-Host "No encuentro $fuente"; exit 2 }
if (-not (Test-Path $icono)) { Write-Host "No encuentro el icono $icono"; exit 2 }

$referencias = @(
    (Join-Path $wpf 'PresentationFramework.dll'),
    (Join-Path $wpf 'PresentationCore.dll'),
    (Join-Path $wpf 'WindowsBase.dll'),
    (Join-Path $fw 'System.Xaml.dll'),
    (Join-Path $fw 'System.Net.Http.dll'),
    (Join-Path $fw 'System.Web.Extensions.dll'),
    (Join-Path $fw 'System.dll'),
    (Join-Path $fw 'System.Core.dll')
)

$argumentos = @('/nologo', '/target:winexe', '/optimize+', '/codepage:65001', "/win32icon:$icono", "/out:$salida")
foreach ($r in $referencias) { $argumentos += "/reference:$r" }
$argumentos += $fuente

& $csc @argumentos
$codigo = $LASTEXITCODE
if ($codigo -ne 0) {
    Write-Host "csc falló (código $codigo)."
    exit $codigo
}
Write-Host "Compilado: $salida"
exit 0
