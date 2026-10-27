"""
Hermes — ejecucion/voz.py
Voz del orbe: Hermes habla (TTS) y escucha el micrófono (STT) con palabra de activación.

  hablar(texto)   → edge-tts (voz neural en español, servicio gratuito de Microsoft Edge, requiere
                    internet) reproducido con pygame; sin internet cae a pyttsx3 (SAPI de Windows, que
                    en esta máquina solo tiene voces en inglés).
  Escucha         → hilo que escucha el micrófono de forma continua con Vosk (modelo español offline en
                    datos/modelos/vosk-model-small-es-0.42). Cuando oye la palabra de activación ("hermes")
                    toma lo que sigue como comando y llama al callback. Nada sale de la máquina: Vosk es local.

Config [voz] en hermes.toml: activa, palabra, voz_edge, tasa, modelo_vosk, dispositivo, hablar_eventos.
"""

from __future__ import annotations

import asyncio
import json
import queue
import tempfile
import threading
import time
from pathlib import Path

from ..config import RAIZ
from ..log import get

log = get("voz")


class Voz:
    def __init__(self, cfg: dict | None = None):
        cfg = dict(cfg or {})
        self.voz_edge = str(cfg.get("voz_edge", "es-CO-GonzaloNeural"))
        self.tasa = str(cfg.get("tasa", "+5%"))
        self._lock = threading.Lock()
        self._ok_edge = True

    def _edge(self, texto: str) -> bool:
        try:
            import edge_tts
            import pygame
        except ImportError:
            return False
        tmp = Path(tempfile.gettempdir()) / f"hermes_voz_{int(time.time()*1000)}.mp3"
        try:
            async def _gen():
                await edge_tts.Communicate(texto, self.voz_edge, rate=self.tasa).save(str(tmp))
            asyncio.run(_gen())
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.music.load(str(tmp))
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                time.sleep(0.05)
            pygame.mixer.music.unload()
            return True
        except Exception as e:  # noqa: BLE001 — sin red o sin audio: se cae al TTS local
            log.warning(f"edge-tts falló ({type(e).__name__}: {e}); uso la voz local")
            return False
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def _local(self, texto: str) -> bool:
        try:
            import pyttsx3
            eng = pyttsx3.init()
            eng.say(texto)
            eng.runAndWait()
            return True
        except Exception as e:  # noqa: BLE001
            log.warning(f"pyttsx3 falló: {type(e).__name__}: {e}")
            return False

    def hablar(self, texto: str, bloquear: bool = False) -> None:
        texto = (texto or "").strip()
        if not texto:
            return
        texto = texto[:600]

        def _run():
            with self._lock:
                if not (self._ok_edge and self._edge(texto)):
                    self._ok_edge = False
                    self._local(texto)

        if bloquear:
            _run()
        else:
            threading.Thread(target=_run, daemon=True).start()


class Escucha:
    """Escucha continua con palabra de activación. callback(texto_comando) en un hilo aparte."""

    def __init__(self, callback, cfg: dict | None = None):
        cfg = dict(cfg or {})
        self.callback = callback
        self.palabra = str(cfg.get("palabra", "hermes")).lower()
        self.modelo_path = Path(cfg.get("modelo_vosk", "datos/modelos/vosk-model-small-es-0.42"))
        if not self.modelo_path.is_absolute():
            self.modelo_path = RAIZ / self.modelo_path
        self.dispositivo = cfg.get("dispositivo", None)
        self.ventana_s = float(cfg.get("ventana_s", 6.0))     # segundos para decir el comando tras la palabra
        self._stop = threading.Event()
        self._hilo: threading.Thread | None = None
        self.ultimo_oido = ""
        self.estado = "apagada"

    def disponible(self) -> tuple[bool, str]:
        try:
            import sounddevice as sd  # noqa: F401
            import vosk  # noqa: F401
        except ImportError as e:
            return False, f"falta paquete: {e.name}"
        if not self.modelo_path.exists():
            return False, f"falta el modelo Vosk en {self.modelo_path}"
        return True, "ok"

    def iniciar(self) -> str:
        ok, msg = self.disponible()
        if not ok:
            self.estado = "no disponible"
            return f"Escucha no disponible: {msg}"
        if self._hilo and self._hilo.is_alive():
            return "La escucha ya está activa."
        self._stop.clear()
        self._hilo = threading.Thread(target=self._bucle, daemon=True)
        self._hilo.start()
        self.estado = "escuchando"
        return f"Escucha activa: di «{self.palabra}» y luego el comando."

    def detener(self) -> str:
        self._stop.set()
        self.estado = "apagada"
        return "Escucha apagada."

    def _bucle(self) -> None:
        import sounddevice as sd
        import vosk

        vosk.SetLogLevel(-1)
        modelo = vosk.Model(str(self.modelo_path))
        fs = 16000
        rec = vosk.KaldiRecognizer(modelo, fs)
        q: queue.Queue = queue.Queue()

        def cb(indata, frames, t, status):
            q.put(bytes(indata))

        armado_hasta = 0.0
        try:
            with sd.RawInputStream(samplerate=fs, blocksize=4000, dtype="int16", channels=1, device=self.dispositivo, callback=cb):
                while not self._stop.is_set():
                    try:
                        data = q.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    if rec.AcceptWaveform(data):
                        texto = json.loads(rec.Result()).get("text", "").strip().lower()
                        if not texto:
                            continue
                        self.ultimo_oido = texto
                        ahora = time.time()
                        if self.palabra in texto:
                            cmd = texto.split(self.palabra, 1)[1].strip()
                            if cmd:
                                self._despachar(cmd)
                                armado_hasta = 0.0
                            else:
                                armado_hasta = ahora + self.ventana_s      # dijo solo la palabra: espera el comando
                        elif ahora < armado_hasta:
                            self._despachar(texto)
                            armado_hasta = 0.0
        except Exception as e:  # noqa: BLE001
            self.estado = f"error: {type(e).__name__}: {e}"
            log.error(f"escucha detenida: {self.estado}")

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
