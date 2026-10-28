"""
Hermes — interfaz/voz_sapi.py
La voz de Hermes: una sola, siempre la misma, "Microsoft Jorge" (es-MX, masculina), la voz natural del
Narrador de Windows 11, local y sin internet, expuesta a SAPI con NaturalVoiceSAPIAdapter
(scripts/instalar_voz.ps1 la instala).

  Síntesis   un PowerShell PERSISTENTE (se arranca una vez, sin ventana, stdin/stdout UTF-8 por líneas)
             con System.Speech. Protocolo: al arrancar responde "LISTO\\t<voz elegida>\\t<voces>"; por cada
             frase recibe "<ruta.wav>\\t<texto>" y contesta "OK" o "ERR\\t<motivo>". Timeout 40 s + largo/20.
             Si muere se rearranca (como máximo un intento cada 5 s) y ANTES de cada arranque se vuelven a
             fijar en el registro los valores del adaptador (si se borran, SAPI pasa a ver solo
             "Jorge Online", que no habla sin red).
  Política   si Jorge no está, NUNCA se habla con otra voz de Windows: respaldo Piper es_MX-ald y, si
             tampoco está, motor "texto" (no habla; el texto sale en el panel igual). El motor se elige UNA
             vez por sesión y no cambia: si Jorge muere y al rearrancar ya no aparece, Hermes se queda
             callado en vez de pasar a otra voz.
  Audio      el WAV se reproduce con MCI (winmm.mciSendStringW: open / play / close en el mismo hilo).
             En vez de "play X wait" (spec A.8) se usa "play X" y se sondea "status X mode" cada 30 ms:
             el alias de MCI pertenece al hilo que lo abrió y un stop/close desde otro hilo no corta un
             "play wait" (verificado en Windows 11). callar() levanta un evento y el hilo que reproduce
             hace stop + close al instante (≤ 30 ms).
  Caché      frases de hasta 80 caracteres (ya pasadas por para_voz), máx. 64, en state/voz_cache/<hash>.wav.

Config [voz]: motor_tts = "sapi", voz_sapi = "Jorge", velocidad_sapi = 0, respaldo = "piper".
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from pathlib import Path

from ..config import RAIZ
from ..log import get
from .habla import para_voz

log = get("voz")

CREATE_NO_WINDOW = 0x08000000

VOZ_REQUERIDA = "jorge"            # la voz elegida debe contener esto…
VOZ_PROHIBIDA = "online"           # …y no esto (Jorge Online necesita red)
VOZ_PIPER = "es_MX-ald-medium"

LIMITE_TEXTO = 1500                # caracteres máximos que se leen de un mensaje
TIMEOUT_BASE_S = 40.0              # timeout de síntesis = TIMEOUT_BASE_S + len(texto) / 20
TIMEOUT_LISTO_S = 30.0             # espera del "LISTO" al arrancar PowerShell
REARRANQUE_MIN_S = 5.0             # como máximo un arranque del proceso SAPI cada 5 s
CACHE_MAX_CHARS = 80
CACHE_MAX_ENTRADAS = 64

CLAVE_ADAPTADOR = r"Software\NaturalVoiceSAPIAdapter\Enumerator"

# Script de síntesis persistente: TAL CUAL el de Kairós, solo con el prefijo HERMES_ en las variables.
SCRIPT_SAPI = (
    "$ErrorActionPreference='Continue';[Console]::InputEncoding=[Text.Encoding]::UTF8;"
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;Add-Type -AssemblyName System.Speech;"
    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "$q=([string]$env:HERMES_SAPI_VOZ).ToLowerInvariant();$sel='';$todas=@();$cand=@();"
    "foreach($v in $s.GetInstalledVoices()){if(-not $v.Enabled){continue};$n=$v.VoiceInfo.Name;$todas+=$n;"
    "$m=$n.ToLowerInvariant();if($q -ne '' -and $m.Contains($q)){$cand+=$n}};"
    "if($cand.Count -gt 0){$loc=@($cand|Where-Object{$q.Contains('online') -or -not "
    "$_.ToLowerInvariant().Contains('online')});$ex=@($loc|Where-Object{$_.ToLowerInvariant() -eq $q -or "
    "$_.ToLowerInvariant() -eq ('microsoft '+$q)});if($ex.Count -gt 0){$sel=$ex[0]}elseif($loc.Count -gt 0)"
    "{$sel=$loc[0]}};if($sel -ne ''){try{$s.SelectVoice($sel)}catch{$sel=''}};"
    "try{$s.Rate=[int]$env:HERMES_SAPI_RATE}catch{};"
    "Write-Output ('LISTO'+[char]9+$sel+[char]9+($todas -join '|'));"
    "while($true){$l=[Console]::In.ReadLine();if($l -eq $null){break};$p=$l.Split([char]9,2);"
    "if($p.Length -lt 2){continue};try{$s.SetOutputToWaveFile($p[0]);$s.Speak($p[1]);$s.SetOutputToNull();"
    "Write-Output 'OK'}catch{$s.SetOutputToNull();Write-Output ('ERR'+[char]9+$_.Exception.Message)}}"
)


# ------------------------------------------------------------------------------------- rutas --
def rutas(raiz: Path = RAIZ) -> dict[str, Path]:
    """Rutas de la voz, relativas a la raíz del repo."""
    raiz = Path(raiz)
    natural = raiz / "modelos" / "voz_natural"
    piper = raiz / "modelos" / "piper"
    return {
        "adaptador": natural / "adaptador",
        "narrator": natural / "NarratorVoices",
        "jorge": natural / "NarratorVoices" / "es-MX-Jorge",
        "piper_exe": piper / "piper" / "piper.exe",
        "piper_modelo": piper / "voces" / f"{VOZ_PIPER}.onnx",
        "piper_config": piper / "voces" / f"{VOZ_PIPER}.onnx.json",
        "cache": raiz / "state" / "voz_cache",
    }


def voz_aceptable(nombre: str) -> bool:
    """Política estricta: solo Jorge local (contiene 'jorge' y no 'online')."""
    n = (nombre or "").lower()
    return VOZ_REQUERIDA in n and VOZ_PROHIBIDA not in n


def piper_disponible(raiz: Path = RAIZ) -> bool:
    r = rutas(raiz)
    return r["piper_exe"].is_file() and r["piper_modelo"].is_file() and r["piper_config"].is_file()


def fijar_registro(raiz: Path = RAIZ, _winreg=None) -> bool:
    """Vuelve a fijar los 3 valores del adaptador en HKCU (solo si existe modelos/voz_natural/NarratorVoices).

    Crea la clave solo si no existe (abrirla nunca borra sus valores). Devuelve True si los escribió.
    """
    carpeta = rutas(raiz)["narrator"]
    if not carpeta.is_dir():
        return False
    if _winreg is None:
        if sys.platform != "win32":
            return False
        import winreg as _winreg
    acceso = _winreg.KEY_SET_VALUE | _winreg.KEY_QUERY_VALUE
    try:
        clave = _winreg.OpenKey(_winreg.HKEY_CURRENT_USER, CLAVE_ADAPTADOR, 0, acceso)
    except FileNotFoundError:
        clave = _winreg.CreateKeyEx(_winreg.HKEY_CURRENT_USER, CLAVE_ADAPTADOR, 0, acceso)
    try:
        _winreg.SetValueEx(clave, "NarratorVoicePath", 0, _winreg.REG_SZ, str(carpeta))
        _winreg.SetValueEx(clave, "NoEdgeVoices", 0, _winreg.REG_DWORD, 1)
        _winreg.SetValueEx(clave, "NoAzureVoices", 0, _winreg.REG_DWORD, 1)
    finally:
        _winreg.CloseKey(clave)
    return True


# --------------------------------------------------------------------------- proceso SAPI --
class ProcesoSapi:
    """PowerShell persistente con System.Speech que sintetiza a archivo WAV (protocolo LISTO/OK/ERR)."""

    def __init__(self, voz: str = "Jorge", velocidad: int = 0, raiz: Path = RAIZ,
                 popen: Callable = subprocess.Popen, registro: Callable = fijar_registro):
        self.voz = str(voz)
        self.velocidad = int(velocidad)
        self.raiz = Path(raiz)
        self._popen = popen
        self._registro = registro
        self._proc = None
        self._lineas: queue.Queue = queue.Queue()
        self._ultimo_arranque: float | None = None
        self._lock = threading.Lock()
        self.elegida = ""
        self.todas: list[str] = []
        self.arranques = 0
        self.errores: deque[str] = deque(maxlen=20)       # últimas líneas de stderr (diagnóstico)

    def vivo(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def puede_arrancar(self) -> bool:
        return self._ultimo_arranque is None or time.monotonic() - self._ultimo_arranque >= REARRANQUE_MIN_S

    def arrancar(self) -> bool:
        """Arranca el proceso y espera el LISTO. Respeta el mínimo de 5 s entre arranques."""
        with self._lock:
            if not self.puede_arrancar():
                return False
            self._ultimo_arranque = time.monotonic()
            self._matar()
            try:
                self._registro(self.raiz)
            except Exception as e:  # noqa: BLE001 — sin registro igual se intenta
                log.warning(f"no pude fijar el registro del adaptador de voz: {type(e).__name__}: {e}")
            env = dict(os.environ)
            env["HERMES_SAPI_VOZ"] = self.voz
            env["HERMES_SAPI_RATE"] = str(self.velocidad)
            cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                   "-Command", SCRIPT_SAPI]
            self.arranques += 1
            self.elegida, self.todas = "", []
            try:
                proc = self._popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env=env, creationflags=CREATE_NO_WINDOW)
            except OSError as e:
                log.warning(f"no pude arrancar PowerShell para la voz: {e}")
                return False
            self._proc = proc
            self._lineas = queue.Queue()
            threading.Thread(target=self._leer, args=(proc.stdout, self._lineas), daemon=True,
                             name="hermes-voz-sapi-out").start()
            if getattr(proc, "stderr", None) is not None:
                threading.Thread(target=self._drenar, args=(proc.stderr,), daemon=True,
                                 name="hermes-voz-sapi-err").start()
            linea = self._esperar(lambda x: x.startswith("LISTO"), TIMEOUT_LISTO_S)
            if linea is None:
                log.warning("el proceso de voz SAPI no respondió LISTO; lo cierro")
                self._matar()
                return False
            partes = linea.split("\t")
            self.elegida = partes[1].strip() if len(partes) > 1 else ""
            self.todas = [v for v in (partes[2].split("|") if len(partes) > 2 else []) if v.strip()]
            return True

    def sintetizar(self, ruta: Path, texto: str) -> tuple[bool, str]:
        """Pide la síntesis de `texto` a `ruta`. (True, "") si respondió OK."""
        with self._lock:
            proc = self._proc
            if proc is None or proc.poll() is not None:
                return False, "el proceso de voz no está vivo"
            limpio = " ".join(str(texto).replace("\t", " ").split())
            while True:                                     # descarta respuestas viejas
                try:
                    if self._lineas.get_nowait() is None:
                        self._matar()
                        return False, "el proceso de voz terminó"
                except queue.Empty:
                    break
            try:
                proc.stdin.write(f"{ruta}\t{limpio}\n".encode())
                proc.stdin.flush()
            except (OSError, ValueError, AttributeError) as e:
                self._matar()
                return False, f"no pude escribirle al proceso de voz: {e}"
            timeout = TIMEOUT_BASE_S + len(limpio) / 20.0
            r = self._esperar(lambda x: x == "OK" or x.startswith("ERR"), timeout)
            if r is None:
                motivo = "el proceso de voz terminó" if proc.poll() is not None else f"sin respuesta en {timeout:.0f} s"
                self._matar()
                return False, motivo
            if r == "OK":
                return True, ""
            return False, (r.split("\t", 1)[1] if "\t" in r else r)

    def cerrar(self) -> None:
        """Cierra el proceso sin esperar a una síntesis en curso (esa recibe EOF y falla)."""
        proc = self._proc
        if proc is None:
            return
        try:
            proc.stdin.close()                              # el script sale del bucle al leer null
        except (OSError, ValueError, AttributeError):
            pass
        try:
            proc.wait(timeout=2)
        except Exception:  # noqa: BLE001
            pass
        if self._proc is proc:
            self._matar()
        else:                                               # ya lo reemplazó otro arranque: solo este
            try:
                if proc.poll() is None:
                    proc.kill()
            except OSError:
                pass

    # ---------------------------------------------------------------------------------------
    def _matar(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.kill()
        except OSError:
            pass
        for flujo in ("stdin", "stdout", "stderr"):
            try:
                f = getattr(proc, flujo, None)
                if f is not None:
                    f.close()
            except (OSError, ValueError):
                pass

    @staticmethod
    def _leer(flujo, cola: queue.Queue) -> None:
        try:
            for crudo in iter(flujo.readline, b""):
                cola.put(crudo.decode("utf-8", "replace").lstrip("﻿").rstrip("\r\n"))
        except (OSError, ValueError):
            pass
        finally:
            cola.put(None)

    def _drenar(self, flujo) -> None:
        try:
            for crudo in iter(flujo.readline, b""):
                linea = crudo.decode("utf-8", "replace").strip()
                if linea:
                    self.errores.append(linea)
        except (OSError, ValueError):
            pass

    def _esperar(self, pred: Callable[[str], bool], timeout: float) -> str | None:
        """Primera línea que cumple `pred` antes del timeout; None si vence o el proceso termina."""
        limite = time.monotonic() + timeout
        while True:
            resto = limite - time.monotonic()
            if resto <= 0:
                return None
            try:
                linea = self._lineas.get(timeout=resto)
            except queue.Empty:
                return None
            if linea is None:
                return None
            linea = linea.lstrip("﻿")
            if pred(linea):
                return linea
            if linea.strip():
                log.debug(f"voz SAPI (ignorado): {linea[:200]}")


# --------------------------------------------------------------------------------- Piper --
def sintetizar_piper(exe: Path, modelo: Path, ruta: Path, texto: str, timeout: float) -> tuple[bool, str]:
    """Piper es_MX-ald: texto por stdin, --output_file <ruta>."""
    try:
        r = subprocess.run([str(exe), "--model", str(modelo), "--output_file", str(ruta)],
                           input=(texto.replace("\n", " ") + "\n").encode("utf-8"),
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout,
                           cwd=str(Path(exe).parent), creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return False, f"Piper sin respuesta en {timeout:.0f} s"
    except OSError as e:
        return False, f"no pude ejecutar Piper: {e}"
    if r.returncode != 0:
        return False, f"Piper salió con {r.returncode}: {r.stderr.decode('utf-8', 'replace')[-300:]}"
    if not Path(ruta).is_file() or Path(ruta).stat().st_size <= 44:
        return False, "Piper no escribió el audio"
    return True, ""


# ------------------------------------------------------------------------------------- MCI --
def _ruta_corta(ruta: Path) -> str:
    """MCI se atraganta con rutas largas: usa el nombre corto 8.3 si la ruta pasa de 100 caracteres."""
    s = str(ruta)
    if len(s) <= 100 or sys.platform != "win32":
        return s
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(s, buf, 1024)
        if 0 < n < 1024:
            return buf.value
    except (AttributeError, OSError):
        pass
    return s


class ReproductorMCI:
    """Reproduce WAV con winmm.mciSendStringW. reproducir() bloquea; detener() corta desde otro hilo.

    Los alias de MCI son del hilo que los abre: un "stop <alias>" mandado desde otro hilo responde 263
    ("device is not open") y un "play <alias> wait" sigue hasta el final (verificado en Windows 11). Por eso
    el hilo que reproduce hace open / play / close él mismo y, en lugar de "wait", sondea "status <alias>
    mode" cada 30 ms; detener() levanta un evento y ese mismo hilo hace stop + close al instante.
    """

    SONDEO_S = 0.03

    def __init__(self):
        self._lock = threading.Lock()
        self._actual: tuple[str, threading.Event] | None = None
        self._n = 0
        self._mci_fn = None

    def _mci(self, comando: str) -> tuple[int, str]:
        if self._mci_fn is None:
            winmm = ctypes.WinDLL("winmm")
            fn = winmm.mciSendStringW
            fn.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
            fn.restype = ctypes.c_uint
            self._mci_fn = fn
        buf = ctypes.create_unicode_buffer(256)
        return int(self._mci_fn(comando, buf, 255, None)), buf.value

    @staticmethod
    def _error(codigo: int) -> str:
        try:
            buf = ctypes.create_unicode_buffer(256)
            ctypes.WinDLL("winmm").mciGetErrorStringW(codigo, buf, 255)
            return f"{codigo}: {buf.value}"
        except (AttributeError, OSError):
            return str(codigo)

    def reproducir(self, ruta: Path, cancelado: Callable[[], bool] = lambda: False) -> bool:
        """Reproduce `ruta` hasta el final (True) o hasta detener() (False)."""
        evento = threading.Event()
        with self._lock:
            if cancelado():
                return False
            self._n += 1
            alias = f"hermesvoz{os.getpid()}x{self._n}"
            self._actual = (alias, evento)
        try:
            r, _ = self._mci(f'open "{_ruta_corta(ruta)}" type waveaudio alias {alias}')
            if r != 0:
                log.warning(f"MCI no abrió el audio ({self._error(r)})")
                return False
            try:
                if evento.is_set():
                    return False
                r, _ = self._mci(f"play {alias}")
                if r != 0:
                    log.warning(f"MCI no reprodujo el audio ({self._error(r)})")
                    return False
                while not evento.wait(self.SONDEO_S):
                    r, modo = self._mci(f"status {alias} mode")
                    if r != 0 or modo.strip().lower() != "playing":
                        break
                if evento.is_set():
                    self._mci(f"stop {alias}")
                    return False
                return True
            finally:
                self._mci(f"close {alias}")
        finally:
            with self._lock:
                if self._actual is not None and self._actual[0] == alias:
                    self._actual = None

    def detener(self) -> None:
        """Corta lo que suene: el hilo que reproduce hace stop + close en ≤ 30 ms."""
        with self._lock:
            actual = self._actual
        if actual is not None:
            actual[1].set()


# ------------------------------------------------------------------------------- VozHermes --
class VozHermes:
    """La voz de Hermes (Jorge por SAPI, respaldo Piper, si no solo texto). Ver el docstring del módulo."""

    def __init__(self, cfg: dict | None = None, raiz: Path = RAIZ,
                 on_estado: Callable[[str], None] | None = None, *,
                 _popen: Callable = subprocess.Popen, _reproductor=None,
                 _registro: Callable = fijar_registro, _piper: Callable = sintetizar_piper):
        cfg = dict(cfg or {})
        self.motor_tts = str(cfg.get("motor_tts", "sapi")).strip().lower()
        self.voz_sapi = str(cfg.get("voz_sapi", "Jorge"))
        self.velocidad = int(cfg.get("velocidad_sapi", 0))
        self.respaldo = str(cfg.get("respaldo", "piper")).strip().lower()
        self.raiz = Path(raiz)
        self.rutas = rutas(self.raiz)
        self.on_estado = on_estado
        self.escucha = None                 # Escucha opcional: se pausa mientras Hermes habla
        self.motor = ""                     # "" hasta iniciar(); luego "sapi" | "piper" | "texto"
        self.voz = ""                       # nombre de la voz ("" si texto)
        self.ultimo_error = ""
        self._popen = _popen
        self._registro = _registro
        self._piper = _piper
        self._reproductor = _reproductor if _reproductor is not None else ReproductorMCI()
        self._sapi: ProcesoSapi | None = None
        self._init_lock = threading.Lock()
        self._lock = threading.Lock()       # una frase a la vez
        self._gen = 0                       # sube con cada callar(): descarta lo pendiente
        self._gen_lock = threading.Lock()
        self._activa: int | None = None     # generación de la frase que se está diciendo
        self._cola: queue.Queue = queue.Queue()
        self._hilo: threading.Thread | None = None
        self._cerrada = False

    # -------------------------------------------------------------------------------- motor --
    def iniciar(self) -> str:
        """Elige el motor UNA vez por sesión: 'sapi' (Jorge) | 'piper' | 'texto'."""
        with self._init_lock:
            if self.motor:
                return self.motor
            motor, voz = "texto", ""
            if self.motor_tts == "sapi":
                proc = ProcesoSapi(self.voz_sapi, self.velocidad, self.raiz, popen=self._popen,
                                   registro=self._registro)
                if proc.arrancar() and voz_aceptable(proc.elegida):
                    motor, voz, self._sapi = "sapi", proc.elegida, proc
                else:
                    log.warning(f"Jorge no está disponible en SAPI (elegida {proc.elegida!r}; voces: "
                                f"{', '.join(proc.todas) or 'ninguna'}). No uso otra voz de Windows.")
                    proc.cerrar()
            usar_piper = self.motor_tts == "piper" or (self.motor_tts == "sapi" and self.respaldo == "piper")
            if motor == "texto" and usar_piper:
                if piper_disponible(self.raiz):
                    motor, voz = "piper", VOZ_PIPER
                else:
                    log.warning("Piper es_MX-ald tampoco está (scripts/instalar_voz.ps1); Hermes solo muestra texto.")
            self.motor, self.voz = motor, voz
            log.info(f"voz: motor {motor}" + (f" ({voz})" if voz else " (sin voz: solo texto)"))
            return motor

    # ------------------------------------------------------------------------------- hablar --
    def hablar(self, texto: str, bloquear: bool = False) -> None:
        """Dice `texto` (pasado por para_voz). En un hilo aparte salvo bloquear=True; una frase a la vez."""
        t = para_voz(texto)[:LIMITE_TEXTO].strip()
        if not t or self._cerrada:
            return
        gen = self._gen
        if bloquear:
            self._decir(t, gen)
            return
        self._cola.put((t, gen))
        if self._hilo is None or not self._hilo.is_alive():
            self._hilo = threading.Thread(target=self._trabajar, daemon=True, name="hermes-voz")
            self._hilo.start()

    def callar(self) -> None:
        """Stop + close MCI al instante y descarta lo pendiente."""
        with self._gen_lock:
            self._gen += 1
            estaba = self._activa is not None
        while True:
            try:
                self._cola.get_nowait()
            except queue.Empty:
                break
        try:
            self._reproductor.detener()
        except Exception as e:  # noqa: BLE001
            log.warning(f"no pude detener el audio: {type(e).__name__}: {e}")
        if estaba:
            self._notificar("reposo")

    def hablando(self) -> bool:
        activa = self._activa
        return activa is not None and activa == self._gen

    def cerrar(self) -> None:
        self._cerrada = True
        self.callar()
        self._cola.put(None)
        if self._sapi is not None:
            self._sapi.cerrar()

    # ---------------------------------------------------------------------------------------
    def _trabajar(self) -> None:
        while True:
            item = self._cola.get()
            if item is None:
                return
            try:
                self._decir(*item)
            except Exception as e:  # noqa: BLE001 — la voz nunca tumba al agente
                log.warning(f"la voz falló: {type(e).__name__}: {e}")

    def _notificar(self, estado: str) -> None:
        if self.on_estado is None:
            return
        try:
            self.on_estado(estado)
        except Exception as e:  # noqa: BLE001
            log.warning(f"on_estado({estado!r}) falló: {type(e).__name__}: {e}")

    def _decir(self, t: str, gen: int) -> None:
        with self._lock:
            if gen != self._gen or self._cerrada:
                return
            if self.iniciar() == "texto":
                return
            with self._gen_lock:
                if gen != self._gen:
                    return
                self._activa = gen
            self._notificar("hablando")
            escucha = self.escucha
            pausada = False
            wav, temporal = None, False
            try:
                if escucha is not None:
                    try:
                        escucha.pausada = True
                        pausada = True
                    except Exception:  # noqa: BLE001
                        pass
                wav, temporal = self._wav_para(t)
                if wav is not None and gen == self._gen:
                    self._reproductor.reproducir(wav, cancelado=lambda: gen != self._gen)
            finally:
                if temporal and wav is not None:
                    try:
                        Path(wav).unlink(missing_ok=True)
                    except OSError:
                        pass
                if pausada:
                    try:
                        escucha.pausada = False
                    except Exception:  # noqa: BLE001
                        pass
                with self._gen_lock:
                    self._activa = None
                self._notificar("reposo")

    def clave_cache(self, t: str) -> str:
        base = f"{self.motor}|{self.voz}|{self.velocidad}|{t}"
        return hashlib.sha256(base.encode("utf-8")).hexdigest()[:24]

    def _wav_para(self, t: str) -> tuple[Path | None, bool]:
        """(ruta del WAV, es_temporal). Usa la caché para frases cortas."""
        if len(t) <= CACHE_MAX_CHARS:
            cache = self.rutas["cache"]
            ruta = cache / f"{self.clave_cache(t)}.wav"
            if ruta.is_file() and ruta.stat().st_size > 44:
                try:
                    os.utime(ruta)                       # la más usada es la más nueva
                except OSError:
                    pass
                return ruta, False
            cache.mkdir(parents=True, exist_ok=True)
            parcial = cache / f"_{uuid.uuid4().hex[:12]}.wav"
            if self._sintetizar(parcial, t):
                try:
                    os.replace(parcial, ruta)
                except OSError:
                    return parcial, True
                self._podar_cache()
                return ruta, False
            parcial.unlink(missing_ok=True)
            return None, False
        carpeta = Path(tempfile.gettempdir()) / "hermes_voz"
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta = carpeta / f"{uuid.uuid4().hex[:12]}.wav"
        if self._sintetizar(ruta, t):
            return ruta, True
        ruta.unlink(missing_ok=True)
        return None, False

    def _podar_cache(self) -> None:
        try:
            wavs = [p for p in self.rutas["cache"].glob("*.wav") if not p.name.startswith("_")]
            wavs.sort(key=lambda p: p.stat().st_mtime)
            for p in wavs[: max(0, len(wavs) - CACHE_MAX_ENTRADAS)]:
                p.unlink(missing_ok=True)
        except OSError as e:
            log.debug(f"no pude podar la caché de voz: {e}")

    def _sintetizar(self, ruta: Path, t: str) -> bool:
        if self.motor == "sapi":
            proc = self._sapi
            if proc is None:
                return False
            if not proc.vivo():
                if not proc.puede_arrancar():
                    self.ultimo_error = "proceso de voz caído; se rearranca como máximo cada 5 s"
                    log.warning(self.ultimo_error)
                    return False
                log.warning("el proceso de voz SAPI murió; lo rearranco")
                if not proc.arrancar():
                    self.ultimo_error = "no pude rearrancar el proceso de voz"
                    return False
                if not voz_aceptable(proc.elegida):
                    # Nunca cambiar de voz a mitad de sesión: sin Jorge, Hermes se queda callado.
                    self.ultimo_error = (f"Jorge ya no aparece en SAPI (elegida {proc.elegida!r}); "
                                         "me quedo callado")
                    log.warning(self.ultimo_error)
                    proc.cerrar()
                    return False
            ok, motivo = proc.sintetizar(ruta, t)
        elif self.motor == "piper":
            r = self.rutas
            ok, motivo = self._piper(r["piper_exe"], r["piper_modelo"], ruta, t, TIMEOUT_BASE_S + len(t) / 20.0)
        else:
            return False
        if not ok:
            self.ultimo_error = motivo
            log.warning(f"la síntesis de voz falló ({self.motor}): {motivo}")
        return ok
