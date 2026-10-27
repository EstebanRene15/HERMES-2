# Hermes — configura ANTHROPIC_API_KEY en el entorno de usuario de Windows y la prueba.
# La clave se escribe oculta y nunca pasa por el chat, el repo ni los logs (regla dura 6).
# El agente y el orbe la toman solos en menos de un minuto: no hace falta reiniciarlos.
#
# De dónde sale la clave: console.anthropic.com -> Settings -> API Keys -> Create Key.
# Debe ser de la misma organización donde están los créditos (Plans & Billing).
# La suscripción Claude Max NO paga la API: son cuentas de cobro distintas.

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
$py = Join-Path $raiz ".venv\Scripts\python.exe"

$seguro = Read-Host "Pega la clave de la API (empieza por sk-ant-api03-)" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($seguro)
try { $clave = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr).Trim() }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }

if (-not $clave.StartsWith("sk-ant-api")) {
    Write-Host ""
    Write-Host "Eso no parece una clave de API de la Console (deben empezar por sk-ant-api03-)." -ForegroundColor Yellow
    Write-Host "Créala en console.anthropic.com -> Settings -> API Keys." -ForegroundColor Yellow
    exit 1
}

[Environment]::SetEnvironmentVariable("ANTHROPIC_API_KEY", $clave, "User")
$env:ANTHROPIC_API_KEY = $clave
Write-Host "Clave guardada en el entorno de usuario. Probando con una llamada mínima (cuesta una fracción de centavo)..."

$prueba = @'
from hermes.ejecucion.cerebro import cliente_anthropic
import anthropic
try:
    r = cliente_anthropic(30).messages.create(model="claude-haiku-5-5", max_tokens=16,
                                              messages=[{"role": "user", "content": "Responde solo: ok"}])
    print("OK: la clave funciona y la cuenta tiene saldo. Hermes empieza a razonar con Claude en menos de un minuto.")
except anthropic.AuthenticationError:
    print("ERROR: la API rechaza la clave (inválida o revocada).")
except anthropic.APIStatusError as e:
    if "credit balance" in str(e).lower():
        print("ERROR: la clave es válida pero esa organización no tiene créditos (Plans & Billing).")
    else:
        print(f"ERROR de la API {e.status_code}: {e.message}")
except anthropic.APIConnectionError:
    print("ERROR: sin conexión con la API.")
'@
Push-Location $raiz
try { $prueba | & $py -X utf8 - }
finally { Pop-Location }
Read-Host "Enter para cerrar"
