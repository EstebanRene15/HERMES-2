"""v2.0: la voz de Hermes (VozHermes: Jorge por SAPI persistente, respaldo Piper, si no solo texto) y el oído
(Escucha: nivel, armado, escuchar_ahora, cancelar, pausada). Sin micrófono real, sin PowerShell real y sin
sonido audible: el proceso SAPI, el reproductor, el registro, sounddevice y vosk son falsos. La única prueba
que toca el audio real reproduce un WAV de SILENCIO para comprobar que callar corta al instante."""
import json
import math
import os
import queue
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.ejecucion.voz import Escucha, nivel_de, normalizar  # noqa: E402
from hermes.interfaz import voz_sapi as V  # noqa: E402


def _wav_silencio(ruta: Path, segundos: float = 0.05, fs: int = 16000) -> None:
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(fs)
        w.writeframes(b"\x00\x00" * int(fs * segundos))


def _esperar(cond, timeout=3.0, paso=0.01) -> bool:
    fin = time.monotonic() + timeout
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(paso)
    return cond()


# --------------------------------------------------------------------- proceso SAPI falso --
class _Salida:
    def __init__(self):
        self.q: queue.Queue = queue.Queue()

    def readline(self):
        return self.q.get()

    def close(self):
        pass


class _Entrada:
    def __init__(self, proc):
        self.proc, self.buf, self.cerrada = proc, b"", False

    def write(self, b):
        if self.cerrada:
            raise ValueError("stdin cerrado")
        self.buf += b

    def flush(self):
        while b"\n" in self.buf:
            linea, self.buf = self.buf.split(b"\n", 1)
            self.proc.recibir(linea.decode("utf-8"))

    def close(self):
        self.cerrada = True
        self.proc.terminar()


class ProcFalso:
    """Imita al PowerShell persistente: LISTO al arrancar; por línea "<ruta>\\t<texto>" escribe un WAV y dice OK."""

    def __init__(self, cmd, kw, elegida, todas, responder=True):
        self.cmd, self.kw, self.responder = cmd, kw, responder
        self.stdout, self.stderr, self.stdin = _Salida(), _Salida(), _Entrada(self)
        self.lineas: list[str] = []
        self.vivo = True
        self.stdout.q.put(f"﻿LISTO\t{elegida}\t{'|'.join(todas)}\r\n".encode())
        self.stderr.q.put(b"")

    def recibir(self, linea):
        self.lineas.append(linea)
        if not self.responder:
            return
        ruta, texto = linea.split("\t", 1)
        if "falla" in texto:
            self.stdout.q.put(b"ERR\tno se pudo sintetizar\r\n")
            return
        _wav_silencio(Path(ruta))
        self.stdout.q.put(b"OK\r\n")

    def poll(self):
        return None if self.vivo else 1

    def kill(self):
        self.terminar()

    def terminar(self):
        if self.vivo:
            self.vivo = False
            self.stdout.q.put(b"")

    def wait(self, timeout=None):
        return 0


class FabricaPopen:
    """Popen falso: cada arranque usa la siguiente voz elegida de la lista (la última se repite)."""

    def __init__(self, elegidas=("Microsoft Jorge",), todas=("Microsoft Jorge", "Microsoft David Desktop"),
                 responder=True):
        self.elegidas, self.todas, self.responder = list(elegidas), list(todas), responder
        self.procs: list[ProcFalso] = []

    def __call__(self, cmd, **kw):
        elegida = self.elegidas[min(len(self.procs), len(self.elegidas) - 1)]
        p = ProcFalso(cmd, kw, elegida, self.todas, self.responder)
        self.procs.append(p)
        return p


class ReproductorFalso:
    def __init__(self, bloquear=False, escucha=None):
        self.bloquear, self.escucha = bloquear, escucha
        self.rutas: list[Path] = []
        self.existia: list[bool] = []
        self.pausada_al_sonar: list[bool] = []
        self.empezo = threading.Event()
        self.corte = threading.Event()
        self.detenciones = 0

    def reproducir(self, ruta, cancelado=lambda: False):
        if cancelado():
            return False
        self.rutas.append(Path(ruta))
        self.existia.append(Path(ruta).is_file())
        if self.escucha is not None:
            self.pausada_al_sonar.append(self.escucha.pausada)
        self.empezo.set()
        if self.bloquear:
            return not self.corte.wait(5)
        return True

    def detener(self):
        self.detenciones += 1
        self.corte.set()


class Registro:
    def __init__(self):
        self.llamadas: list[Path] = []

    def __call__(self, raiz):
        self.llamadas.append(Path(raiz))
        return True


def _voz(tmp_path, fab=None, rep=None, cfg=None, piper=None, **kw):
    estados: list[str] = []
    v = V.VozHermes(cfg or {}, raiz=tmp_path, on_estado=estados.append, _popen=fab or FabricaPopen(),
                    _reproductor=rep or ReproductorFalso(), _registro=kw.pop("registro", Registro()),
                    _piper=piper or V.sintetizar_piper)
    return v, estados


def _instalar_piper_falso(raiz: Path) -> None:
    r = V.rutas(raiz)
    for k in ("piper_exe", "piper_modelo", "piper_config"):
        r[k].parent.mkdir(parents=True, exist_ok=True)
        r[k].write_bytes(b"x")


# ------------------------------------------------------------------------------ protocolo --
def test_protocolo_sapi_con_proceso_falso(tmp_path):
    fab, rep, reg = FabricaPopen(), ReproductorFalso(), Registro()
    v, estados = _voz(tmp_path, fab, rep, registro=reg)
    assert v.iniciar() == "sapi"
    assert v.motor == "sapi" and v.voz == "Microsoft Jorge"
    p = fab.procs[0]
    assert p.cmd == ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                     "-Command", V.SCRIPT_SAPI]
    assert p.kw["creationflags"] & V.CREATE_NO_WINDOW
    assert p.kw["stdin"] == subprocess.PIPE and p.kw["stdout"] == subprocess.PIPE
    assert p.kw["env"]["HERMES_SAPI_VOZ"] == "Jorge" and p.kw["env"]["HERMES_SAPI_RATE"] == "0"
    assert reg.llamadas == [tmp_path]                     # el registro se fija ANTES del arranque

    v.hablar("Hola, señor;  el MNQ va +1,2 %", bloquear=True)
    assert len(p.lineas) == 1
    ruta, texto = p.lineas[0].split("\t", 1)
    assert texto == "Hola, señor, el eme ene cu va sube 1,2 %"          # ya pasó por para_voz
    assert Path(ruta).parent == tmp_path / "state" / "voz_cache" and ruta.endswith(".wav")
    assert rep.rutas == [tmp_path / "state" / "voz_cache" / f"{v.clave_cache(texto)}.wav"] and rep.existia == [True]
    assert estados == ["hablando", "reposo"]
    assert not v.hablando()
    # el motor se elige una vez: no se arranca otro proceso
    assert v.iniciar() == "sapi" and len(fab.procs) == 1
    v.cerrar()
    assert not p.vivo and p.stdin.cerrada


def test_script_sapi_es_el_de_kairos_con_prefijo_hermes():
    s = V.SCRIPT_SAPI
    assert "AGENTE_" not in s and s.count("$env:HERMES_SAPI_VOZ") == 1 and s.count("$env:HERMES_SAPI_RATE") == 1
    assert s.startswith("$ErrorActionPreference='Continue';[Console]::InputEncoding=[Text.Encoding]::UTF8;")
    assert "Write-Output ('LISTO'+[char]9+$sel+[char]9+($todas -join '|'))" in s
    assert s.endswith("Write-Output ('ERR'+[char]9+$_.Exception.Message)}}")
    assert '"' not in s                                   # se pasa entero como un argumento de -Command


def test_err_no_mata_el_proceso(tmp_path):
    fab, rep = FabricaPopen(), ReproductorFalso()
    v, estados = _voz(tmp_path, fab, rep)
    v.hablar("esto falla", bloquear=True)
    assert rep.rutas == [] and "no se pudo sintetizar" in v.ultimo_error
    assert fab.procs[0].vivo
    v.hablar("esto sí", bloquear=True)
    assert len(rep.rutas) == 1 and len(fab.procs) == 1
    assert estados == ["hablando", "reposo", "hablando", "reposo"]
    assert not list((tmp_path / "state" / "voz_cache").glob("_*.wav"))   # sin restos parciales


# ------------------------------------------------------------------------------- política --
@pytest.mark.parametrize("elegida", ["", "Microsoft Jorge Online", "Microsoft David Desktop", "Microsoft Sabina"])
def test_sin_jorge_nunca_otra_voz_de_windows(tmp_path, elegida):
    fab = FabricaPopen(elegidas=[elegida], todas=["Microsoft David Desktop", "Microsoft Jorge Online"])
    rep = ReproductorFalso()
    v, estados = _voz(tmp_path, fab, rep)
    assert v.iniciar() == "texto" and v.voz == ""
    assert not fab.procs[0].vivo                          # el proceso SAPI se cierra
    v.hablar("Hola, señor", bloquear=True)
    assert fab.procs[0].lineas == [] and rep.rutas == [] and estados == []


def test_sin_jorge_pasa_a_piper(tmp_path):
    _instalar_piper_falso(tmp_path)
    llamadas = []

    def piper(exe, modelo, ruta, texto, timeout):
        llamadas.append((exe, modelo, texto, timeout))
        _wav_silencio(Path(ruta))
        return True, ""

    fab, rep = FabricaPopen(elegidas=[""]), ReproductorFalso()
    v, estados = _voz(tmp_path, fab, rep, piper=piper)
    assert v.iniciar() == "piper" and v.voz == "es_MX-ald-medium"
    v.hablar("Listo, señor", bloquear=True)
    r = V.rutas(tmp_path)
    assert llamadas[0][:3] == (r["piper_exe"], r["piper_modelo"], "Listo, señor")
    assert llamadas[0][3] == pytest.approx(V.TIMEOUT_BASE_S + len("Listo, señor") / 20)
    assert len(rep.rutas) == 1 and estados == ["hablando", "reposo"]


def test_motor_texto_y_respaldo_apagado(tmp_path):
    _instalar_piper_falso(tmp_path)
    fab = FabricaPopen(elegidas=[""])
    v, _ = _voz(tmp_path, fab, cfg={"respaldo": "ninguno"})
    assert v.iniciar() == "texto"
    fab2 = FabricaPopen()
    v2, _ = _voz(tmp_path, fab2, cfg={"motor_tts": "piper"})
    assert v2.iniciar() == "piper" and fab2.procs == []    # motor piper: ni se arranca SAPI
    fab3 = FabricaPopen()
    v3, _ = _voz(tmp_path, fab3, cfg={"motor_tts": "texto"})
    assert v3.iniciar() == "texto" and fab3.procs == []


def test_voz_aceptable():
    assert V.voz_aceptable("Microsoft Jorge")
    assert V.voz_aceptable("Microsoft Jorge (Natural) - Spanish (Mexico)")
    assert not V.voz_aceptable("Microsoft Jorge Online (Natural) - Spanish (Mexico)")
    assert not V.voz_aceptable("Microsoft David Desktop")
    assert not V.voz_aceptable("")


def test_si_jorge_muere_y_no_vuelve_se_queda_callado(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "REARRANQUE_MIN_S", 0.0)
    _instalar_piper_falso(tmp_path)
    piper_llamadas = []
    fab, rep, reg = FabricaPopen(elegidas=["Microsoft Jorge", ""]), ReproductorFalso(), Registro()
    v, _ = _voz(tmp_path, fab, rep, registro=reg, piper=lambda *a: piper_llamadas.append(a) or (True, ""))
    assert v.iniciar() == "sapi"
    fab.procs[0].terminar()                               # muere el PowerShell
    v.hablar("x" * 120, bloquear=True)                    # (largo: sin caché)
    assert len(fab.procs) == 2                            # se rearrancó…
    assert len(reg.llamadas) == 2                         # …re-fijando el registro antes
    assert not fab.procs[1].vivo and fab.procs[1].lineas == []   # …pero sin Jorge: no se le pide nada
    assert rep.rutas == [] and piper_llamadas == []       # ni otra voz ni Piper
    assert v.motor == "sapi" and v.voz == "Microsoft Jorge"
    assert "Jorge ya no aparece" in v.ultimo_error


def test_rearranque_como_maximo_cada_5_s(tmp_path):
    fab, rep = FabricaPopen(), ReproductorFalso()
    v, _ = _voz(tmp_path, fab, rep)
    assert v.iniciar() == "sapi"
    fab.procs[0].terminar()
    v.hablar("primera frase", bloquear=True)              # < 5 s desde el arranque: no se intenta
    assert len(fab.procs) == 1 and rep.rutas == [] and "5 s" in v.ultimo_error
    v._sapi._ultimo_arranque -= 6.0                       # pasan 6 s
    v.hablar("segunda frase", bloquear=True)
    assert len(fab.procs) == 2 and len(rep.rutas) == 1
    assert fab.procs[1].lineas[0].endswith("\tsegunda frase")


def test_timeout_de_sintesis(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "TIMEOUT_BASE_S", 0.2)
    fab, rep = FabricaPopen(responder=False), ReproductorFalso()
    v, estados = _voz(tmp_path, fab, rep)
    assert v.iniciar() == "sapi"
    t0 = time.monotonic()
    v.hablar("Hola", bloquear=True)                       # timeout = 0,2 + 4/20 = 0,4 s
    dt = time.monotonic() - t0
    assert 0.3 < dt < 3.0
    assert not fab.procs[0].vivo                          # el proceso colgado se mata
    assert "sin respuesta" in v.ultimo_error
    assert rep.rutas == [] and estados == ["hablando", "reposo"] and not v.hablando()
    assert not list((tmp_path / "state" / "voz_cache").glob("*.wav"))


# ---------------------------------------------------------------------------------- caché --
def test_cache_de_frases_cortas(tmp_path):
    fab, rep = FabricaPopen(), ReproductorFalso()
    v, _ = _voz(tmp_path, fab, rep)
    v.hablar("Listo, señor.", bloquear=True)
    v.hablar("Listo,   señor.", bloquear=True)            # misma frase tras para_voz
    assert len(fab.procs[0].lineas) == 1
    assert rep.rutas[0] == rep.rutas[1] and rep.rutas[0].parent == tmp_path / "state" / "voz_cache"
    largo = "Le cuento, señor: " + "todo en orden con los bots y el gestor " * 3
    assert len(largo) > V.CACHE_MAX_CHARS
    v.hablar(largo, bloquear=True)
    v.hablar(largo, bloquear=True)
    assert len(fab.procs[0].lineas) == 3                  # lo largo no se cachea
    assert all(not r.exists() for r in rep.rutas[2:])     # y su WAV temporal se borra
    assert all(r.parent != tmp_path / "state" / "voz_cache" for r in rep.rutas[2:])
    assert len(list((tmp_path / "state" / "voz_cache").glob("*.wav"))) == 1


def test_cache_expulsa_las_mas_viejas(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "CACHE_MAX_ENTRADAS", 3)
    fab = FabricaPopen()
    v, _ = _voz(tmp_path, fab)
    cache = tmp_path / "state" / "voz_cache"
    for f in ["frase a", "frase b", "frase c"]:
        v.hablar(f, bloquear=True)
        time.sleep(0.03)
    v.hablar("frase a", bloquear=True)                    # usarla la rejuvenece
    time.sleep(0.03)
    v.hablar("frase d", bloquear=True)
    quedan = {p.name for p in cache.glob("*.wav")}
    assert quedan == {f"{v.clave_cache(t)}.wav" for t in ["frase a", "frase c", "frase d"]}


def test_clave_de_cache_depende_de_motor_voz_velocidad_y_texto(tmp_path):
    a, _ = _voz(tmp_path, cfg={"velocidad_sapi": 0})
    b, _ = _voz(tmp_path, cfg={"velocidad_sapi": 2})
    a.motor = b.motor = "sapi"
    a.voz = b.voz = "Microsoft Jorge"
    assert a.clave_cache("hola") != b.clave_cache("hola")
    assert a.clave_cache("hola") != a.clave_cache("hola.")
    c, _ = _voz(tmp_path, cfg={"velocidad_sapi": 0})
    c.motor, c.voz = "piper", "es_MX-ald-medium"
    assert a.clave_cache("hola") != c.clave_cache("hola")


# ------------------------------------------------------------------------- callar / hilos --
def test_callar_corta_y_descarta_lo_pendiente(tmp_path):
    fab, rep = FabricaPopen(), ReproductorFalso(bloquear=True)
    v, estados = _voz(tmp_path, fab, rep)
    v.iniciar()
    v.hablar("uno")
    v.hablar("dos")
    v.hablar("tres")
    assert rep.empezo.wait(3)
    assert v.hablando()
    t0 = time.monotonic()
    v.callar()
    assert not v.hablando()                               # al instante
    assert rep.detenciones == 1
    assert _esperar(lambda: estados.count("reposo") >= 1 and v._activa is None, 2.0)
    assert time.monotonic() - t0 < 0.5
    time.sleep(0.3)
    assert len(rep.rutas) == 1                            # "dos" y "tres" se descartaron
    rep.bloquear = False
    v.hablar("cuatro", bloquear=True)
    assert len(rep.rutas) == 2 and fab.procs[0].lineas[-1].endswith("\tcuatro")


def test_una_frase_a_la_vez_y_en_orden(tmp_path):
    fab, rep = FabricaPopen(), ReproductorFalso()
    v, estados = _voz(tmp_path, fab, rep)
    for t in ["uno", "dos", "tres"]:
        v.hablar(t)
    assert _esperar(lambda: len(rep.rutas) == 3)
    assert [ln.split("\t", 1)[1] for ln in fab.procs[0].lineas] == ["uno", "dos", "tres"]
    assert _esperar(lambda: estados == ["hablando", "reposo"] * 3)


def test_escucha_se_pausa_mientras_habla(tmp_path):
    escucha = SimpleNamespace(pausada=False)
    rep = ReproductorFalso(escucha=escucha)
    v, _ = _voz(tmp_path, FabricaPopen(), rep)
    v.escucha = escucha
    v.hablar("Hola, señor", bloquear=True)
    assert rep.pausada_al_sonar == [True]
    assert escucha.pausada is False


def test_on_estado_que_falla_no_tumba_la_voz(tmp_path):
    rep = ReproductorFalso()
    v = V.VozHermes({}, raiz=tmp_path, on_estado=lambda e: 1 / 0, _popen=FabricaPopen(), _reproductor=rep,
                    _registro=Registro())
    v.hablar("hola", bloquear=True)
    assert len(rep.rutas) == 1


# ---------------------------------------------------------------------------- MCI (real) --
@pytest.mark.skipif(sys.platform != "win32", reason="MCI es de Windows")
def test_mci_callar_corta_play_en_curso_desde_otro_hilo(tmp_path):
    """WAV de SILENCIO de 3 s (nada audible): detener() desde otro hilo debe cortar en < 0,5 s."""
    ruta = tmp_path / "silencio.wav"
    _wav_silencio(ruta, segundos=3.0)
    rep = V.ReproductorMCI()
    res = {}

    def tocar():
        res["ok"] = rep.reproducir(ruta)
        res["fin"] = time.monotonic()

    h = threading.Thread(target=tocar)
    h.start()
    time.sleep(0.4)
    if "fin" in res:
        pytest.skip("sin dispositivo de audio para MCI")
    t0 = time.monotonic()
    rep.detener()
    h.join(0.5)
    assert not h.is_alive(), "callar no cortó el play en curso"
    assert res["fin"] - t0 < 0.5 and res["ok"] is False


# ------------------------------------------------------------------------------- registro --
class WinregFalso:
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE, KEY_QUERY_VALUE = 2, 1
    REG_SZ, REG_DWORD = 1, 4

    def __init__(self, existe: bool):
        self.existe = existe
        self.creadas: list[str] = []
        self.valores: dict[str, tuple[int, object]] = {}
        self.cerradas = 0

    def OpenKey(self, raiz, sub, reservado, acceso):
        if not self.existe:
            raise FileNotFoundError(sub)
        return ("clave", sub)

    def CreateKeyEx(self, raiz, sub, reservado, acceso):
        self.creadas.append(sub)
        return ("clave", sub)

    def SetValueEx(self, clave, nombre, reservado, tipo, valor):
        self.valores[nombre] = (tipo, valor)

    def CloseKey(self, clave):
        self.cerradas += 1


@pytest.mark.parametrize("existe", [True, False])
def test_fijar_registro(tmp_path, existe):
    w = WinregFalso(existe)
    assert V.fijar_registro(tmp_path, _winreg=w) is False         # sin NarratorVoices no se toca nada
    assert w.valores == {} and w.creadas == []
    carpeta = tmp_path / "modelos" / "voz_natural" / "NarratorVoices"
    carpeta.mkdir(parents=True)
    assert V.fijar_registro(tmp_path, _winreg=w) is True
    assert w.creadas == ([] if existe else [r"Software\NaturalVoiceSAPIAdapter\Enumerator"])
    assert w.valores == {"NarratorVoicePath": (w.REG_SZ, str(carpeta)),
                         "NoEdgeVoices": (w.REG_DWORD, 1), "NoAzureVoices": (w.REG_DWORD, 1)}
    assert w.cerradas == 1


def test_rutas_relativas_a_la_raiz(tmp_path):
    r = V.rutas(tmp_path)
    assert r["adaptador"] == tmp_path / "modelos" / "voz_natural" / "adaptador"
    assert r["jorge"] == tmp_path / "modelos" / "voz_natural" / "NarratorVoices" / "es-MX-Jorge"
    assert r["piper_exe"] == tmp_path / "modelos" / "piper" / "piper" / "piper.exe"
    assert r["piper_modelo"] == tmp_path / "modelos" / "piper" / "voces" / "es_MX-ald-medium.onnx"
    assert r["cache"] == tmp_path / "state" / "voz_cache"


# ------------------------------------------------------------------- Escucha sin micrófono --
class SDFalso:
    """sounddevice falso: lo que se `enviar` llega al callback del RawInputStream como bloques PCM."""

    def __init__(self):
        self.cola: queue.Queue = queue.Queue()
        self.parametros: dict = {}

    def enviar(self, datos: bytes) -> None:
        self.cola.put(datos)

    def RawInputStream(self, **kw):
        self.parametros = kw
        sd = self

        class _Flujo:
            def __enter__(self):
                self.fin = threading.Event()

                def bombear():
                    while not self.fin.is_set():
                        try:
                            d = sd.cola.get(timeout=0.02)
                        except queue.Empty:
                            continue
                        kw["callback"](d, len(d) // 2, None, None)

                self.h = threading.Thread(target=bombear, daemon=True)
                self.h.start()
                return self

            def __exit__(self, *a):
                self.fin.set()
                self.h.join(1)

        return _Flujo()


class VoskFalso:
    """vosk falso: un bloque que empieza con b"FIN:" es una frase final con ese texto."""

    def __init__(self):
        self.resets = 0
        vf = self

        class Model:
            def __init__(self, ruta):
                self.ruta = ruta

        class KaldiRecognizer:
            def __init__(self, modelo, fs):
                self.ult = b""

            def AcceptWaveform(self, d):
                self.ult = d
                return d.startswith(b"FIN:")

            def Result(self):
                return json.dumps({"text": self.ult[4:].decode("utf-8")})

            def PartialResult(self):
                return json.dumps({"partial": ""})

            def Reset(self):
                vf.resets += 1

        self.Model, self.KaldiRecognizer = Model, KaldiRecognizer

    @staticmethod
    def SetLogLevel(n):
        pass


def _pcm(amplitud: int, n: int = 1600) -> bytes:
    from array import array
    a = array("h", (int(amplitud * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(n)))
    return a.tobytes()


@pytest.fixture
def oido(tmp_path):
    oidos: list[str] = []
    sd, vk = SDFalso(), VoskFalso()
    e = Escucha(oidos.append, {"modelo_vosk": str(tmp_path), "ventana_s": 5.0}, _sd=sd, _vosk=vk)
    yield e, sd, vk, oidos
    e.detener()
    if e._hilo is not None:
        e._hilo.join(2)


_PINGS = iter(range(1, 10**6))


def _ping(sd, oidos):
    """Manda una frase con la palabra y espera a que llegue: todo lo enviado antes ya se procesó."""
    marca = f"ping{next(_PINGS)}"
    sd.enviar(f"FIN:hermes {marca}".encode())
    assert _esperar(lambda: marca in oidos), f"no llegó {marca}"
    oidos.remove(marca)


def test_nivel_de_bloques():
    assert nivel_de(b"") == 0.0
    assert nivel_de(_pcm(0)) == 0.0
    assert nivel_de(_pcm(20000)) > 0.9
    assert 0.0 < nivel_de(_pcm(200)) < 0.5
    assert nivel_de(_pcm(200)) < nivel_de(_pcm(2000)) < nivel_de(_pcm(20000))


def test_escuchar_ahora_arma_sin_palabra(oido):
    e, sd, vk, oidos = oido
    assert not e.armado
    msg = e.escuchar_ahora()
    assert "no disponible" not in msg.lower()
    assert e.armado                                       # armado ya, aunque el micrófono aún esté abriendo
    assert _esperar(e._listo.is_set)
    assert sd.parametros["samplerate"] == 16000 and sd.parametros["channels"] == 1
    sd.enviar(b"FIN:que hora es")
    assert _esperar(lambda: oidos == ["que hora es"])
    assert not e.armado                                   # un comando por armado
    sd.enviar(b"FIN:otra cosa")
    _ping(sd, oidos)
    assert oidos == ["que hora es"]                       # sin palabra y sin armar: no se despacha


def test_palabra_sola_arma_y_cancelar_desarma(oido):
    e, sd, vk, oidos = oido
    assert "activa" in e.iniciar().lower()
    assert _esperar(e._listo.is_set)
    sd.enviar(b"FIN:hermes")
    assert _esperar(lambda: e.armado)
    e.cancelar()
    assert not e.armado
    sd.enviar(b"FIN:algo suelto")
    _ping(sd, oidos)
    assert oidos == []
    sd.enviar(b"FIN:hermes")
    assert _esperar(lambda: e.armado)
    sd.enviar(b"FIN:estado")
    assert _esperar(lambda: oidos == ["estado"])


def test_escuchar_ahora_con_plazo_vence(oido):
    e, sd, vk, oidos = oido
    e.iniciar()
    assert _esperar(e._listo.is_set)
    e.escuchar_ahora(0.2)
    assert e.armado
    assert _esperar(lambda: not e.armado, 2.0)


def test_nivel_sube_con_audio_y_pausada_ignora(oido):
    e, sd, vk, oidos = oido
    e.iniciar()
    assert _esperar(e._listo.is_set)
    sd.enviar(_pcm(20000))
    assert _esperar(lambda: e.nivel > 0.8)
    # Hermes habla: el audio se ignora y el nivel queda en 0
    e.pausada = True
    sd.enviar(_pcm(20000))
    sd.enviar(b"FIN:hermes pausar")
    time.sleep(0.6)
    assert e.nivel == 0.0 and oidos == []
    e.pausada = False
    _ping(sd, oidos)
    assert oidos == [] and vk.resets >= 1                 # lo de antes de la pausa no se mezcla


def test_escucha_sin_modelo_no_disponible(tmp_path):
    e = Escucha(lambda c: None, {"modelo_vosk": str(tmp_path / "no_hay")}, _sd=SDFalso(), _vosk=VoskFalso())
    assert e.escuchar_ahora().startswith("Escucha no disponible")
    assert not e.armado and e._hilo is None


def test_normalizar_se_conserva():
    assert normalizar("como va todo") == "estado"
    assert normalizar("arrancar mes") == "iniciar mes"
    assert normalizar("cerrar todo") == "kill"


def test_voz_vieja_ya_no_existe():
    import hermes.ejecucion.voz as mod
    assert not hasattr(mod, "Voz")
    fuente = Path(mod.__file__).read_text(encoding="utf-8")
    assert "edge_tts" not in fuente and "pygame" not in fuente and "pyttsx3" not in fuente


def test_sin_restos_de_wav_temporales(tmp_path):
    carpeta = Path(V.tempfile.gettempdir()) / "hermes_voz"
    antes = set(carpeta.glob("*.wav")) if carpeta.exists() else set()
    v, _ = _voz(tmp_path)
    v.hablar("una frase larga " * 10, bloquear=True)
    despues = set(carpeta.glob("*.wav")) if carpeta.exists() else set()
    assert despues - antes == set()
    assert os.path.isdir(carpeta)
