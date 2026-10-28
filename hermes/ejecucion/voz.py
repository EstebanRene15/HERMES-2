"""
Hermes — ejecucion/voz.py
El oído de Hermes: escucha el micrófono (STT) con palabra de activación.

  Escucha  hilo que escucha el micrófono de forma continua con Vosk (modelo español offline en
           datos/modelos/vosk-model-small-es-0.42). Cuando oye la palabra de activación ("hermes") toma lo
           que sigue como comando y llama al callback. Nada sale de la máquina: Vosk es local.
           Para el orbe expone además:
             .nivel            0..1, RMS del micrófono suavizado (las ondas del orbe en "escuchando")
             .armado           True mientras espera un comando (tras la palabra o por escuchar_ahora)
             .escuchar_ahora() arma sin palabra de activación (POST /api/escuchar); arranca el hilo si hace falta
             .cancelar()       desarma
             .pausada          mientras Hermes habla se ignora el audio (no se oye a sí mismo)

La voz que habla (TTS) vive en hermes/interfaz/voz_sapi.py (VozHermes: Microsoft Jorge por SAPI, respaldo
Piper, si no solo texto).

Config [voz] en hermes.toml: activa, palabra, modelo_vosk, dispositivo, ventana_s, hablar_eventos.
"""

from __future__ import annotations

import json
import math
import queue
import threading
import time
from array import array
from pathlib import Path

from ..config import RAIZ
from ..log import get

try:  # numpy acelera el RMS; sin él se calcula a mano
    import numpy as _np
except ImportError:  # pragma: no cover
    _np = None

log = get("voz")

FS = 16000
BLOQUE = 1600                  # 0,1 s por bloque: el nivel se refresca 10 veces por segundo
NIVEL_DB_MIN = -55.0           # dBFS que se ven como 0
NIVEL_DB_MAX = -15.0           # dBFS que se ven como 1
EXTENSION_HABLA_S = 1.5        # si está armado y se oye hablar, el plazo se estira


def nivel_de(bloque: bytes) -> float:
    """Nivel 0..1 de un bloque PCM int16 mono (RMS en dBFS mapeado entre -55 y -15 dB)."""
    n = len(bloque) // 2
    if n <= 0:
        return 0.0
    datos = bytes(bloque[: n * 2])
    if _np is not None:
        a = _np.frombuffer(datos, dtype=_np.int16).astype(_np.float64)
        rms = float(_np.sqrt(_np.mean(a * a))) / 32768.0
    else:
        a = array("h")
        a.frombytes(datos)
        rms = math.sqrt(sum(x * x for x in a) / n) / 32768.0
    if rms <= 0.0:
        return 0.0
    db = 20.0 * math.log10(rms)
    return max(0.0, min(1.0, (db - NIVEL_DB_MIN) / (NIVEL_DB_MAX - NIVEL_DB_MIN)))


class Escucha:
    """Escucha continua con palabra de activación. callback(texto_comando) en un hilo aparte."""

    def __init__(self, callback, cfg: dict | None = None, *, _sd=None, _vosk=None):
        cfg = dict(cfg or {})
        self.callback = callback
        self.palabra = str(cfg.get("palabra", "hermes")).lower()
        self.modelo_path = Path(cfg.get("modelo_vosk", "datos/modelos/vosk-model-small-es-0.42"))
        if not self.modelo_path.is_absolute():
            self.modelo_path = RAIZ / self.modelo_path
        self.dispositivo = cfg.get("dispositivo", None)
        self.ventana_s = float(cfg.get("ventana_s", 6.0))     # segundos para decir el comando tras la palabra
        self._stop = threading.Event()
        self._listo = threading.Event()                       # micrófono abierto y modelo cargado
        self._hilo: threading.Thread | None = None
        self._sd, self._vosk = _sd, _vosk                     # inyectables (pruebas sin micrófono)
        self.ultimo_oido = ""
        self.estado = "apagada"
        self.nivel = 0.0
        self.pausada = False
        self._armado_hasta = 0.0
        self._armar_pendiente: float | None = None            # escuchar_ahora() antes de que abra el micrófono

    # ----------------------------------------------------------------------------- estado --
    @property
    def armado(self) -> bool:
        """True mientras espera un comando (sin necesidad de la palabra de activación)."""
        return self._armar_pendiente is not None or time.time() < self._armado_hasta

    def disponible(self) -> tuple[bool, str]:
        if self._sd is None or self._vosk is None:
            try:
                import sounddevice as sd  # noqa: F401
                import vosk  # noqa: F401
            except ImportError as e:
                return False, f"falta paquete: {e.name}"
        if not self.modelo_path.exists():
            return False, f"falta el modelo Vosk en {self.modelo_path}"
        return True, "ok"

    def _activo(self) -> bool:
        return self._hilo is not None and self._hilo.is_alive() and not self._stop.is_set()

    # ---------------------------------------------------------------------------- control --
    def iniciar(self) -> str:
        ok, msg = self.disponible()
        if not ok:
            self.estado = "no disponible"
            return f"Escucha no disponible: {msg}"
        if self._activo():
            return "La escucha ya está activa."
        if self._hilo is not None and self._hilo.is_alive():   # se estaba deteniendo: espera a que salga
            self._hilo.join(timeout=2.0)
        self._stop.clear()
        self._listo.clear()
        self._hilo = threading.Thread(target=self._bucle, daemon=True, name="hermes-escucha")
        self._hilo.start()
        self.estado = "escuchando"
        return f"Escucha activa: di «{self.palabra}» y luego el comando."

    def detener(self) -> str:
        self._stop.set()
        self.cancelar()
        self.nivel = 0.0
        self.estado = "apagada"
        return "Escucha apagada."

    def escuchar_ahora(self, segundos: float | None = None) -> str:
        """Arma la escucha sin palabra de activación: lo próximo que se diga es el comando."""
        dur = float(segundos) if segundos else self.ventana_s
        if self._activo() and self._listo.is_set():
            self._armar_pendiente = None
            self._armado_hasta = time.time() + dur
            return "Escuchando."
        ok, msg = self.disponible()
        if not ok:
            self.estado = "no disponible"
            return f"Escucha no disponible: {msg}"
        self._armar_pendiente = dur                       # el plazo corre cuando abra el micrófono
        if not self._activo():
            self.iniciar()
        return "Escuchando."

    def cancelar(self) -> None:
        """Desarma: vuelve a esperar la palabra de activación."""
        self._armar_pendiente = None
        self._armado_hasta = 0.0

    # ------------------------------------------------------------------------------ bucle --
    def _actualizar_nivel(self, bloque: bytes) -> None:
        inst = nivel_de(bloque)
        # sube rápido y baja suave, para que las ondas del orbe sigan la voz sin parpadear
        self.nivel = inst if inst >= self.nivel else self.nivel * 0.7 + inst * 0.3

    def _bucle(self) -> None:
        try:
            sd = self._sd
            if sd is None:
                import sounddevice as sd
            vosk = self._vosk
            if vosk is None:
                import vosk
            try:
                vosk.SetLogLevel(-1)
            except AttributeError:
                pass
            modelo = vosk.Model(str(self.modelo_path))
            rec = vosk.KaldiRecognizer(modelo, FS)
            q: queue.Queue = queue.Queue(maxsize=300)

            def cb(indata, frames, t, status):
                if self.pausada:                     # Hermes está hablando: no se oye a sí mismo
                    self.nivel = 0.0
                    return
                datos = bytes(indata)
                self._actualizar_nivel(datos)
                try:
                    q.put_nowait(datos)
                except queue.Full:
                    pass

            with sd.RawInputStream(samplerate=FS, blocksize=BLOQUE, dtype="int16", channels=1,
                                   device=self.dispositivo, callback=cb):
                self.estado = "escuchando"
                self._listo.set()
                vio_pausa = False
                while not self._stop.is_set():
                    pendiente = self._armar_pendiente
                    if pendiente is not None:            # el plazo de escuchar_ahora() corre desde aquí
                        self._armado_hasta = time.time() + pendiente
                        self._armar_pendiente = None
                    if self.pausada:
                        vio_pausa = True
                    try:
                        data = q.get(timeout=0.3)
                    except queue.Empty:
                        self.nivel *= 0.5
                        continue
                    if self.pausada:
                        vio_pausa = True
                        continue
                    if vio_pausa:                        # lo de antes de la pausa no se mezcla con lo nuevo
                        vio_pausa = False
                        try:
                            rec.Reset()
                        except AttributeError:
                            pass
                    if rec.AcceptWaveform(data):
                        texto = json.loads(rec.Result()).get("text", "").strip().lower()
                        if texto:
                            self._procesar(texto)
                    elif self.armado:
                        try:
                            parcial = json.loads(rec.PartialResult()).get("partial", "").strip()
                        except (AttributeError, ValueError):
                            parcial = ""
                        if parcial:                      # está hablando: no se le corta a mitad de frase
                            self._armado_hasta = max(self._armado_hasta, time.time() + EXTENSION_HABLA_S)
        except Exception as e:  # noqa: BLE001
            self.estado = f"error: {type(e).__name__}: {e}"
            log.error(f"escucha detenida: {self.estado}")
        finally:
            self._listo.clear()
            self.nivel = 0.0
            if self._armar_pendiente is not None:
                self._armar_pendiente = None

    def _procesar(self, texto: str) -> None:
        self.ultimo_oido = texto
        if self.palabra in texto:
            cmd = texto.split(self.palabra, 1)[1].strip(" ,.")
            if cmd:
                self.cancelar()
                self._despachar(cmd)
            else:
                self._armar_pendiente = None
                self._armado_hasta = time.time() + self.ventana_s      # dijo solo la palabra: espera el comando
        elif self.armado:
            self.cancelar()
            self._despachar(texto)

    def _despachar(self, cmd: str) -> None:
        log.info(f"voz → comando: {cmd!r}")
        try:
            self.callback(cmd)
        except Exception as e:  # noqa: BLE001
            log.warning(f"callback de voz falló: {type(e).__name__}: {e}")


# Normalización de comandos dichos (Vosk no pone tildes ni signos)
EQUIVALENCIAS = {
    "estado": "estado", "como va": "estado", "cómo va": "estado", "que pasa": "estado",
    "posiciones": "posiciones", "posicion": "posiciones",
    "ganancia": "pnl", "perdida": "pnl", "resultado": "pnl", "pnl": "pnl",
    "por que no opera": "por qué no opera", "porque no opera": "por qué no opera", "bloqueo": "por qué no opera",
    "estrategia": "estrategia", "puerta": "puerta", "limites": "límites", "senales": "señales", "señales": "señales",
    "pensamientos": "pensamientos", "pausa": "pausar", "pausar": "pausar", "reanudar": "reanudar", "continuar": "reanudar",
    "kill": "kill", "apagar todo": "kill", "cerrar todo": "kill", "iniciar": "iniciar", "arrancar": "iniciar",
    "detener": "detener", "parar": "detener", "ayuda": "ayuda",
}


def normalizar(cmd: str) -> str:
    c = cmd.strip().lower()
    for k, v in EQUIVALENCIAS.items():
        if c.startswith(k):
            resto = c[len(k):].strip()
            return (v + " " + resto).strip() if v == "iniciar" else v
    return c
