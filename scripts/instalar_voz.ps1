#Requires -Version 5.1
<#
.SYNOPSIS
    Instala la voz de Hermes: "Microsoft Jorge" (es-MX, masculina), la voz natural del Narrador de Windows 11,
    local y sin internet, expuesta a SAPI con NaturalVoiceSAPIAdapter v0.2.9; y el respaldo Piper es_MX-ald.

.DESCRIPTION
    Idempotente: lo que ya está instalado se salta. Compatible con Windows PowerShell 5.1.
      1) NaturalVoiceSAPIAdapter v0.2.9            -> modelos\voz_natural\adaptador
      2) Voz Jorge 1.0.2.0 (.Msix, se abre como zip) -> modelos\voz_natural\NarratorVoices\es-MX-Jorge
         (la 1.0.2.0 es la última versión que funciona con el adaptador)
      3) HKCU:\Software\NaturalVoiceSAPIAdapter\Enumerator: NarratorVoicePath, NoEdgeVoices = 1, NoAzureVoices = 1
         (la clave se crea solo si no existe: nunca New-Item -Force sobre ella, porque la recrea y borra sus valores)
      4) Si Jorge no aparece todavía: registra adaptador\x64 y adaptador\x86 con regsvr32 /s
         (UNA sola elevación UAC con Start-Process -Verb RunAs)
      5) Respaldo: piper.exe (rhasspy/piper 2023.11.14-2, Windows amd64) -> modelos\piper\piper
                   y es_MX-ald-medium (.onnx y .onnx.json)          -> modelos\piper\voces
      6) Lista las voces SAPI: debe salir "Microsoft Jorge | es-MX | Male".

    Uso (desde la raíz del repo, SIN elevar; el script pide UAC solo para regsvr32):
        powershell -NoProfile -ExecutionPolicy Bypass -File scripts\instalar_voz.ps1

    Código de salida: 0 = Jorge listo · 3 = Jorge no, pero Piper sí (Hermes habla con Piper) · 1 = ninguna voz.
    Hermes elige la voz al arrancar: después de instalar, reinicie `hermes interfaz`.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'      # en 5.1 la barra de progreso hace lentísimo Invoke-WebRequest
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

# ------------------------------------------------------------------------------------------- rutas --
$raiz       = Split-Path -Parent $PSScriptRoot
$modelos    = Join-Path $raiz 'modelos'
$vozNatural = Join-Path $modelos 'voz_natural'
$adaptador  = Join-Path $vozNatural 'adaptador'
$narrator   = Join-Path $vozNatural 'NarratorVoices'
$jorgeDir   = Join-Path $narrator 'es-MX-Jorge'
$piperRaiz  = Join-Path $modelos 'piper'
$piperDir   = Join-Path $piperRaiz 'piper'
$piperExe   = Join-Path $piperDir 'piper.exe'
$voces      = Join-Path $piperRaiz 'voces'
$descargas  = Join-Path ([IO.Path]::GetTempPath()) 'hermes_instalar_voz'

$urlAdaptador = 'https://github.com/gexgd0419/NaturalVoiceSAPIAdapter/releases/download/v0.2.9/NaturalVoiceSAPIAdapter_v0.2.9_x86_x64.zip'
$urlJorge     = 'https://dl.nvdacn.com/NVDA-Addons/TTS/NaturalVoices/MicrosoftWindows.Voice.es-MX.Jorge.1_1.0.2.0_x64__cw5n1h2txyewy.Msix'
$urlPiper     = 'https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip'
$urlVozPiper  = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_MX/ald/medium'
$modeloPiper  = 'es_MX-ald-medium'

$claveAdaptador = 'HKCU:\Software\NaturalVoiceSAPIAdapter\Enumerator'
$dll64 = Join-Path $adaptador 'x64\NaturalVoiceSAPIAdapter.dll'
$dll86 = Join-Path $adaptador 'x86\NaturalVoiceSAPIAdapter.dll'

# ------------------------------------------------------------------------------------- utilidades --
function Escribir-Paso([string]$texto) {
    Write-Host ''
    Write-Host "== $texto" -ForegroundColor Cyan
}

function Asegurar-Carpeta([string]$ruta) {
    if (-not (Test-Path -LiteralPath $ruta)) {
        New-Item -ItemType Directory -Path $ruta | Out-Null
    }
}

function Descargar([string]$url, [string]$destino) {
    if ((Test-Path -LiteralPath $destino) -and ((Get-Item -LiteralPath $destino).Length -gt 0)) {
        Write-Host "   ya descargado: $(Split-Path -Leaf $destino)"
        return
    }
    Asegurar-Carpeta (Split-Path -Parent $destino)
    $parcial = "$destino.parcial"
    for ($intento = 1; $intento -le 3; $intento++) {
        try {
            Write-Host "   descargando $url"
            Invoke-WebRequest -Uri $url -OutFile $parcial -UseBasicParsing
            Move-Item -LiteralPath $parcial -Destination $destino -Force
            return
        } catch {
            if (Test-Path -LiteralPath $parcial) { Remove-Item -LiteralPath $parcial -Force }
            if ($intento -ge 3) { throw "No pude descargar $url : $($_.Exception.Message)" }
            Write-Warning "   intento $intento falló ($($_.Exception.Message)); reintento"
            Start-Sleep -Seconds (3 * $intento)
        }
    }
}

function Expandir-Zip([string]$zip, [string]$destino) {
    # Expand-Archive de 5.1 solo acepta .zip: el .Msix se copia a .zip antes de llamar a esta función.
    if (Test-Path -LiteralPath $destino) { Remove-Item -LiteralPath $destino -Recurse -Force }
    Asegurar-Carpeta $destino
    Expand-Archive -LiteralPath $zip -DestinationPath $destino -Force
}

function Obtener-VocesSapi {
    # En un PowerShell nuevo, para que SAPI vuelva a enumerar las voces (y el adaptador recién registrado).
    $cmd = '$ProgressPreference = ''SilentlyContinue''; Add-Type -AssemblyName System.Speech; ' +
           '$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; ' +
           'foreach ($v in $s.GetInstalledVoices()) { $i = $v.VoiceInfo; ''{0} | {1} | {2}'' -f $i.Name, $i.Culture, $i.Gender }'
    $b64 = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($cmd))
    $anterior = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $salida = & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -OutputFormat Text -EncodedCommand $b64
    } finally {
        $ErrorActionPreference = $anterior
    }
    return @($salida | ForEach-Object { "$_".Trim() } | Where-Object { $_ -match '^[^|]+ \| [^|]+ \| ' })
}

function Jorge-Presente([string[]]$lista) {
    foreach ($v in $lista) {
        $n = $v.ToLowerInvariant()
        if ($n.Contains('jorge') -and -not $n.Contains('online') -and $n.Contains('es-mx')) { return $true }
    }
    return $false
}

function Fijar-Registro {
    $padre = Split-Path -Parent $claveAdaptador
    if (-not (Test-Path -LiteralPath $padre)) { New-Item -Path $padre | Out-Null }
    if (-not (Test-Path -LiteralPath $claveAdaptador)) { New-Item -Path $claveAdaptador | Out-Null }
    New-ItemProperty -LiteralPath $claveAdaptador -Name 'NarratorVoicePath' -Value $narrator -PropertyType String -Force | Out-Null
    New-ItemProperty -LiteralPath $claveAdaptador -Name 'NoEdgeVoices' -Value 1 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -LiteralPath $claveAdaptador -Name 'NoAzureVoices' -Value 1 -PropertyType DWord -Force | Out-Null
}

Write-Host "Hermes - instalación de la voz (raíz: $raiz)"
Asegurar-Carpeta $modelos
Asegurar-Carpeta $descargas

# ------------------------------------------------------------------- 1) NaturalVoiceSAPIAdapter --
Escribir-Paso '1) NaturalVoiceSAPIAdapter v0.2.9'
if ((Test-Path -LiteralPath $dll64) -and (Test-Path -LiteralPath $dll86)) {
    Write-Host "   ya está en $adaptador"
} else {
    $zip = Join-Path $descargas 'NaturalVoiceSAPIAdapter_v0.2.9_x86_x64.zip'
    Descargar $urlAdaptador $zip
    $tmp = Join-Path $descargas 'adaptador'
    Expandir-Zip $zip $tmp
    # el zip puede traer x64\ y x86\ en la raíz o dentro de una carpeta: se busca la base
    $dll = Get-ChildItem -LiteralPath $tmp -Recurse -Filter 'NaturalVoiceSAPIAdapter.dll' |
           Where-Object { $_.Directory.Name -eq 'x64' } | Select-Object -First 1
    if (-not $dll) { throw "El zip del adaptador no trae x64\NaturalVoiceSAPIAdapter.dll" }
    Asegurar-Carpeta $adaptador
    Copy-Item -Path (Join-Path $dll.Directory.Parent.FullName '*') -Destination $adaptador -Recurse -Force
    Remove-Item -LiteralPath $tmp -Recurse -Force
    if (-not ((Test-Path -LiteralPath $dll64) -and (Test-Path -LiteralPath $dll86))) {
        throw "Tras descomprimir faltan $dll64 o $dll86"
    }
    Write-Host "   listo: $adaptador"
}

# ----------------------------------------------------------------------- 2) voz Jorge (.Msix) --
Escribir-Paso '2) Voz natural Microsoft Jorge 1.0.2.0 (es-MX)'
$jorgeLista = (Test-Path -LiteralPath $jorgeDir) -and
              ((Test-Path -LiteralPath (Join-Path $jorgeDir 'AppxManifest.xml')) -or
               (@(Get-ChildItem -LiteralPath $jorgeDir -Recurse -File -ErrorAction SilentlyContinue).Count -gt 0))
if ($jorgeLista) {
    Write-Host "   ya está en $jorgeDir"
} else {
    $msix = Join-Path $descargas 'MicrosoftWindows.Voice.es-MX.Jorge.1_1.0.2.0_x64__cw5n1h2txyewy.Msix'
    Descargar $urlJorge $msix
    $comoZip = Join-Path $descargas 'Jorge.zip'
    Copy-Item -LiteralPath $msix -Destination $comoZip -Force
    Asegurar-Carpeta $narrator
    Expandir-Zip $comoZip $jorgeDir
    Remove-Item -LiteralPath $comoZip -Force
    Write-Host "   listo: $jorgeDir"
}

# ----------------------------------------------------------------------------------- 3) registro --
Escribir-Paso '3) Registro del adaptador (HKCU)'
Fijar-Registro
$valores = Get-ItemProperty -LiteralPath $claveAdaptador
Write-Host "   NarratorVoicePath = $($valores.NarratorVoicePath)"
Write-Host "   NoEdgeVoices = $($valores.NoEdgeVoices) · NoAzureVoices = $($valores.NoAzureVoices)"

# -------------------------------------------------------------------------- 4) registrar el DLL --
Escribir-Paso '4) Registro del adaptador en SAPI (regsvr32)'
$lista = Obtener-VocesSapi
if (Jorge-Presente $lista) {
    Write-Host '   Jorge ya aparece en SAPI: no hace falta registrar nada.'
} else {
    $sistema = if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
        Join-Path $env:SystemRoot 'Sysnative'
    } else {
        Join-Path $env:SystemRoot 'System32'
    }
    $reg64 = Join-Path $sistema 'regsvr32.exe'
    $reg32 = Join-Path $env:SystemRoot 'SysWOW64\regsvr32.exe'
    $q = { param($s) $s.Replace("'", "''") }
    $elevado = @"
`$r1 = (Start-Process -FilePath '$(& $q $reg64)' -ArgumentList '/s "$(& $q $dll64)"' -Wait -PassThru).ExitCode
`$r2 = (Start-Process -FilePath '$(& $q $reg32)' -ArgumentList '/s "$(& $q $dll86)"' -Wait -PassThru).ExitCode
exit ([int](`$r1 -ne 0) + 2 * [int](`$r2 -ne 0))
"@
    $b64 = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($elevado))
    Write-Host '   Jorge no aparece todavía: registro el adaptador (Windows pedirá permiso de administrador una vez).'
    try {
        $p = Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -PassThru -WindowStyle Hidden `
             -ArgumentList "-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand $b64"
        switch ($p.ExitCode) {
            0       { Write-Host '   regsvr32 x64 y x86: OK' }
            1       { Write-Warning '   regsvr32 x64 falló' }
            2       { Write-Warning '   regsvr32 x86 falló' }
            default { Write-Warning "   regsvr32 falló (código $($p.ExitCode))" }
        }
    } catch {
        Write-Warning "   No se pudo elevar (¿se canceló el UAC?): $($_.Exception.Message)"
    }
}

# --------------------------------------------------------------------------------- 5) Piper --
Escribir-Paso '5) Respaldo: Piper es_MX-ald-medium'
if (Test-Path -LiteralPath $piperExe) {
    Write-Host "   piper.exe ya está en $piperDir"
} else {
    $zip = Join-Path $descargas 'piper_windows_amd64.zip'
    Descargar $urlPiper $zip
    $tmp = Join-Path $descargas 'piper'
    Expandir-Zip $zip $tmp
    $exe = Get-ChildItem -LiteralPath $tmp -Recurse -Filter 'piper.exe' | Select-Object -First 1
    if (-not $exe) { throw 'El zip de Piper no trae piper.exe' }
    Asegurar-Carpeta $piperRaiz
    if (Test-Path -LiteralPath $piperDir) { Remove-Item -LiteralPath $piperDir -Recurse -Force }
    Copy-Item -LiteralPath $exe.Directory.FullName -Destination $piperDir -Recurse -Force
    Remove-Item -LiteralPath $tmp -Recurse -Force
    if (-not (Test-Path -LiteralPath $piperExe)) { throw "Tras descomprimir falta $piperExe" }
    Write-Host "   listo: $piperExe"
}
Asegurar-Carpeta $voces
foreach ($ext in @('.onnx', '.onnx.json')) {
    $destino = Join-Path $voces "$modeloPiper$ext"
    Descargar "$urlVozPiper/$modeloPiper$ext" $destino
}
$onnx = Join-Path $voces "$modeloPiper.onnx"
if ((Get-Item -LiteralPath $onnx).Length -lt 1MB) {
    Write-Warning "   $onnx pesa menos de 1 MB: la descarga parece incompleta (bórrelo y vuelva a correr)."
}

# ---------------------------------------------------------------------------- 6) voces SAPI --
Escribir-Paso '6) Voces SAPI instaladas'
$lista = Obtener-VocesSapi
if ($lista.Count -eq 0) { Write-Host '   (ninguna)' }
foreach ($v in $lista) { Write-Host "   $v" }

$jorgeOk = Jorge-Presente $lista
$piperOk = (Test-Path -LiteralPath $piperExe) -and (Test-Path -LiteralPath $onnx) -and
           (Test-Path -LiteralPath (Join-Path $voces "$modeloPiper.onnx.json"))
Write-Host ''
if ($jorgeOk) {
    Write-Host 'Listo: "Microsoft Jorge | es-MX | Male" está en SAPI. Hermes hablará con Jorge (reinicie `hermes interfaz`).' -ForegroundColor Green
    Remove-Item -LiteralPath $descargas -Recurse -Force -ErrorAction SilentlyContinue
    exit 0
}
if ($piperOk) {
    Write-Warning 'Jorge NO aparece en SAPI. Hermes usará el respaldo Piper es_MX-ald (nunca otra voz de Windows).'
    exit 3
}
Write-Warning 'Ni Jorge ni Piper quedaron listos: Hermes solo mostrará el texto.'
exit 1
