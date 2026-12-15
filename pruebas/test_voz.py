"""Pruebas del motor de voz de Nexo (:mod:`nexo.voz`).

Uso
---
::

    python -m pruebas.test_voz --sin-audio    # no reproduce ni graba audio real
    python -m pruebas.test_voz                # prueba de verdad la voz y el micrófono

La prueba no necesita interacción y no da por hecho que haya audio: si falta
una dependencia o un dispositivo, el caso correspondiente se marca OMITIDO o
FALLO sin colgarse. Imprime ``OK`` / ``FALLO`` / ``OMITIDO`` por caso y un
resumen final; el código de salida es 0 sólo si no hubo fallos.
"""

from __future__ import annotations

import argparse
import importlib
import logging
import socket
import sys
import threading
import time
import traceback
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Optional

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

_VERBOSO = False
_SIN_AUDIO = False

# Resultados acumulados de la prueba.
_RESULTADOS = {"ok": 0, "fallo": 0, "omitido": 0}


class Omitida(Exception):
    """Se lanza cuando un caso no se puede ejecutar en este equipo."""


class _Contador:
    """Contador con evento, para esperar callbacks disparados desde otros hilos."""

    def __init__(self, meta: int = 1) -> None:
        self._meta = meta
        self._valor = 0
        self._bloqueo = threading.Lock()
        self._evento = threading.Event()

    @property
    def valor(self) -> int:
        with self._bloqueo:
            return self._valor

    def incrementar(self) -> None:
        with self._bloqueo:
            self._valor += 1
            alcanzado = self._valor >= self._meta
        if alcanzado:
            self._evento.set()

    def esperar(self, timeout: float) -> int:
        self._evento.wait(timeout)
        return self.valor


# ----------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------
def _hay_internet(timeout: float = 4.0) -> bool:
    """Comprueba la conexión abriendo un socket al servicio de voz de Bing."""
    destinos = (("speech.platform.bing.com", 443), ("www.google.com", 443))
    for host, puerto in destinos:
        try:
            with socket.create_connection((host, puerto), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def _config_de_prueba() -> Any:
    """Configuración real de Nexo si está disponible; si no, una mínima."""
    try:
        from nexo.config import Config  # importación tardía a propósito

        return Config()
    except Exception:  # noqa: BLE001 - la prueba debe correr igual
        class _ConfigMinima:
            nombre_asistente = "Nexo"
            voz_activa = True
            voz_nombre = ""
            voz_velocidad = 175
            voz_volumen = 1.0
            stt_habilitado = True

        return _ConfigMinima()


def _formatear_nota(nota: Any) -> str:
    if nota is None:
        return ""
    texto = str(nota).strip()
    return f" -> {texto}" if texto else ""


def _correr_caso(nombre: str, funcion: Callable[[], Any]) -> None:
    """Ejecuta un caso, imprime el resultado y acumula el resumen."""
    inicio = time.perf_counter()
    try:
        nota = funcion()
    except Omitida as exc:
        _RESULTADOS["omitido"] += 1
        print(f"[OMITIDO] {nombre} ({time.perf_counter() - inicio:.2f} s){_formatear_nota(exc)}")
        return
    except Exception as exc:  # noqa: BLE001 - una prueba que falla no debe abortar el resto
        _RESULTADOS["fallo"] += 1
        print(
            f"[FALLO]   {nombre} ({time.perf_counter() - inicio:.2f} s) -> "
            f"{type(exc).__name__}: {exc}"
        )
        if _VERBOSO:
            traceback.print_exc()
        return
    _RESULTADOS["ok"] += 1
    print(f"[OK]      {nombre} ({time.perf_counter() - inicio:.2f} s){_formatear_nota(nota)}")


# ----------------------------------------------------------------------
# Casos
# ----------------------------------------------------------------------
def _caso_construccion(modulo: ModuleType, motor: Any) -> str:
    """El motor se construye con crear_motor y expone la API obligatoria."""
    for nombre in ("MotorVoz", "crear_motor", "VOCES_PREFERIDAS", "VOZ_PREDETERMINADA"):
        assert hasattr(modulo, nombre), f"el módulo no expone {nombre}"
    assert motor is not None, "crear_motor() devolvió None"
    assert isinstance(motor, modulo.MotorVoz), "crear_motor() no devolvió un MotorVoz"

    metodos = (
        "voces_disponibles",
        "hablar",
        "detener",
        "esperar",
        "escuchar",
        "stt_disponible",
        "probar_tts",
        "cerrar",
    )
    for metodo in metodos:
        assert callable(getattr(motor, metodo, None)), f"falta el método {metodo}()"
    assert isinstance(motor.disponible, bool), "disponible no es un booleano"
    return f"disponible={motor.disponible}, stt_disponible={motor.stt_disponible()}"


def _caso_voces(motor: Any) -> str:
    """voces_disponibles() devuelve una lista de nombres no vacía."""
    voces = motor.voces_disponibles()
    assert isinstance(voces, list), f"voces_disponibles() devolvió {type(voces).__name__}"
    assert voces, "voces_disponibles() devolvió una lista vacía"
    assert all(isinstance(voz, str) and voz.strip() for voz in voces), (
        "voces_disponibles() contiene valores vacíos o no textuales"
    )
    assert len(voces) == len(set(voces)), "voces_disponibles() contiene duplicados"
    return f"{len(voces)} voces; primera: {voces[0]}"


def _caso_control(motor: Any) -> str:
    """detener() y esperar() son inocuos sin nada en cola y no se cuelgan."""
    inicio = time.perf_counter()
    motor.detener()
    motor.esperar(0.5)
    motor.detener()
    demora = time.perf_counter() - inicio
    assert demora < 2.0, f"detener()/esperar() tardaron {demora:.2f} s"
    return f"detener() y esperar() en {demora:.2f} s"


def _caso_cola_no_bloqueante(motor: Any) -> str:
    """hablar() encola y vuelve; el callback corre; detener() cancela la cola.

    Para no reproducir audio en ``--sin-audio`` se reemplazan temporalmente la
    síntesis y la voz local por versiones que fallan rápido.
    """

    def sintesis_desactivada(texto: str, ruta: Optional[str] = None) -> str:
        raise RuntimeError("prueba sin audio: síntesis desactivada")

    def local_desactivado(texto: str) -> bool:
        return False

    motor.__dict__["_generar_mp3"] = sintesis_desactivada
    motor.__dict__["_hablar_local"] = local_desactivado
    try:
        # 1) hablar() no debe bloquear y el callback debe invocarse.
        primer_callback = threading.Event()
        inicio = time.perf_counter()
        motor.hablar("Texto de prueba sin reproducir sonido.", al_terminar=primer_callback.set)
        demora = time.perf_counter() - inicio
        assert demora < 1.0, f"hablar() bloqueó {demora:.2f} s (debe ser no bloqueante)"
        assert primer_callback.wait(10.0), "el callback al_terminar no se invocó"
        motor.esperar(5.0)

        # 2) detener() debe vaciar la cola e invocar los callbacks pendientes.
        contador = _Contador(meta=3)
        for _ in range(3):
            motor.hablar("Texto en cola.", al_terminar=contador.incrementar)
        motor.detener()
        invocados = contador.esperar(5.0)
        assert invocados == 3, f"se invocaron {invocados} de 3 callbacks al detener"
        motor.esperar(2.0)
        return "no bloqueante; callbacks 4/4"
    finally:
        # Restaura los métodos reales de la clase.
        motor.__dict__.pop("_generar_mp3", None)
        motor.__dict__.pop("_hablar_local", None)


def _caso_mp3(modulo: ModuleType, motor: Any) -> str:
    """edge-tts genera un MP3 válido (sin reproducirlo), si hay Internet."""
    if modulo._edge_tts is None:
        raise Omitida("edge-tts no está instalado")
    if not _hay_internet():
        raise Omitida("sin conexión a Internet")

    generador = getattr(motor, "_generar_mp3", None)
    if not callable(generador):
        raise AssertionError("el motor no puede generar MP3 (¿motor mudo?)")
    ruta = generador("Hola, esta es la prueba de voz de Nexo.")
    try:
        assert ruta, "no se obtuvo la ruta del MP3"
        archivo = Path(ruta)
        assert archivo.exists(), f"no existe el MP3 generado: {ruta}"
        tamano = archivo.stat().st_size
        assert tamano > 1000, f"el MP3 es demasiado pequeño ({tamano} bytes)"
        with archivo.open("rb") as lectura:
            cabecera = lectura.read(3)
        return f"MP3 de {tamano} bytes ({ruta}); cabecera={cabecera!r}"
    finally:
        if ruta:
            Path(ruta).unlink(missing_ok=True)


def _caso_escuchar(motor: Any) -> str:
    """escuchar() no se cuelga y con micrófono silencioso devuelve ""."""
    inicio = time.perf_counter()
    texto = motor.escuchar(segundos_max=1.0, silencio_fin=0.4)
    demora = time.perf_counter() - inicio
    assert isinstance(texto, str), f"escuchar() devolvió {type(texto).__name__}"
    assert demora < 30.0, f"escuchar() tardó {demora:.1f} s (parece colgado)"
    if _SIN_AUDIO:
        assert texto == "", f"en --sin-audio se esperaba '' y se obtuvo {texto!r}"
    return f"stt_disponible={motor.stt_disponible()}, {demora:.2f} s, texto={texto!r}"


def _caso_microfonos(modulo: ModuleType) -> str:
    """Lista los micrófonos y resuelve el elegido por nombre."""
    # Limpieza de nombres de dispositivos.
    assert modulo._limpiar_nombre_microfono(
        "Headset (@System32\\drivers\\bthhfenum.sys,#2;%1 Hands-Free%0;(XG92))"
    ) == "Headset (XG92)"
    assert modulo._limpiar_nombre_microfono("Asignador de sonido Microsoft - Input") == ""
    assert modulo._limpiar_nombre_microfono("Stereo Mix (Realtek HD Audio Stereo input)") == ""
    assert modulo._limpiar_nombre_microfono("Input ()") == ""
    assert modulo._limpiar_nombre_microfono("Microphone (Realtek Audio)") == "Microphone (Realtek Audio)"

    entradas = modulo.entradas_microfono()
    assert isinstance(entradas, list), type(entradas).__name__
    nombres = [entrada["nombre"] for entrada in entradas]
    assert len(nombres) == len(set(nombres)), f"nombres duplicados: {nombres}"
    for nombre in nombres:
        bajo = nombre.lower()
        assert "@system32" not in bajo and "bthhfenum" not in bajo, nombre
        assert "asignador" not in bajo and "stereo mix" not in bajo, nombre
    for entrada in entradas:
        assert isinstance(entrada["indice"], int) and entrada["nombre"]
        assert entrada["canales"] >= 1

    assert modulo.dispositivo_entrada("") is None, "vacío debe ser el predeterminado"
    assert modulo.dispositivo_entrada("no-existe-este-microfono") is None
    if not entradas:
        raise Omitida("este equipo no expone micrófonos a PortAudio")

    elegido = entradas[0]
    assert modulo.dispositivo_entrada(elegido["nombre"]) == elegido["indice"]
    assert modulo.dispositivo_entrada(elegido["nombre"].lower()) is not None
    return f"{len(entradas)} micrófonos; resuelve por nombre"


def _caso_texto_para_voz(modulo: ModuleType) -> str:
    """El markdown se limpia antes de hablar (sin asteriscos ni almohadillas)."""
    limpio = modulo.limpiar_para_voz(
        "**Hola**, esto es *importante*.\n## Título\n- uno\n- dos"
    )
    for simbolo in ("*", "#", "-"):
        assert simbolo not in limpio, limpio
    assert "Hola" in limpio and "importante" in limpio, limpio
    limpio2 = modulo.limpiar_para_voz("Mira [la guía](https://ejemplo.com) y `código`.")
    assert "la guía" in limpio2 and "http" not in limpio2 and "`" not in limpio2, limpio2
    assert modulo.limpiar_para_voz("") == ""
    assert (
        modulo.limpiar_para_voz("Texto normal con acentos: árbol")
        == "Texto normal con acentos: árbol"
    )
    return "markdown eliminado"


def _caso_amplificar(modulo: ModuleType) -> str:
    """Una grabación floja se amplifica antes de transcribir."""
    import numpy as np

    silencio = np.zeros(1600, dtype=np.int16).tobytes()
    assert modulo.amplificar_audio(silencio) == silencio

    flojo = np.full(1600, 300, dtype=np.int16).tobytes()
    ampliado = modulo.amplificar_audio(flojo)
    assert len(ampliado) == len(flojo)
    pico_nuevo = float(np.max(np.abs(np.frombuffer(ampliado, dtype=np.int16))))
    assert pico_nuevo > 300 * 2, f"no amplificó: {pico_nuevo}"
    return f"pico 300 -> {int(pico_nuevo)}"


def _caso_umbral(modulo: ModuleType) -> str:
    """El umbral se adapta a micrófonos flojos (Bluetooth)."""
    assert modulo._umbral_desde_ruido(0.0005) == 0.004
    assert abs(modulo._umbral_desde_ruido(0.02) - 0.06) < 1e-9
    assert modulo._umbral_desde_ruido(0.9) == 0.08
    assert modulo._umbral_desde_ruido(float("nan")) == 0.004
    return "umbral ajustado a micrófonos flojos"


def _caso_selector_simple(modulo: ModuleType) -> str:
    """«Predeterminado» o «Bluetooth»: detección del auricular y resolución."""
    from unittest import mock

    reales = [
        {"name": "Asignador de sonido Microsoft - Input", "max_input_channels": 2, "default_samplerate": 44100.0},
        {"name": "Microphone (Realtek Audio)", "max_input_channels": 2, "default_samplerate": 44100.0},
        {"name": "Headset (XG92)", "max_input_channels": 1, "default_samplerate": 16000.0},
    ]
    with mock.patch.object(modulo._sounddevice, "query_devices", return_value=reales):
        bt = modulo.microfono_bluetooth()
        assert bt is not None and bt["nombre"] == "Headset (XG92)", bt
        assert modulo.dispositivo_entrada("bluetooth") == bt["indice"]
        assert modulo.dispositivo_entrada("") is None
        assert modulo.dispositivo_entrada("Headset (XG92)") == bt["indice"]

    sin_bt = reales[:2]
    with mock.patch.object(modulo._sounddevice, "query_devices", return_value=sin_bt):
        assert modulo.microfono_bluetooth() is None
        assert modulo.dispositivo_entrada("bluetooth") is None  # cae al predeterminado
    return "selector simple ok"


def _caso_idioma_texto(modulo: ModuleType) -> str:
    """Detecta el idioma del texto para elegir voz española o inglesa."""
    assert modulo.idioma_de_texto("Hello, can you help me with my class report?") == "en"
    assert modulo.idioma_de_texto("This is a test of the English voice") == "en"
    assert modulo.idioma_de_texto("Necesito una rúbrica para el curso de estructuras") == "es"
    assert modulo.idioma_de_texto("La carga viva cambia según el uso del edificio") == "es"
    # Textos demasiado cortos no deben cambiar la voz.
    assert modulo.idioma_de_texto("Sí.") == ""
    assert modulo.idioma_de_texto("Ok gracias") == ""
    assert modulo.VOZ_INGLES.startswith("en-")
    return "es/en detectados"


def _caso_cerrar(modulo: ModuleType, config: Any) -> str:
    """cerrar() es idempotente y hablar() después de cerrar no lanza."""
    motor = modulo.crear_motor(config)
    motor.detener()
    motor.esperar(0.1)
    motor.cerrar()
    motor.cerrar()  # segunda vez: no debe fallar
    motor.hablar("Este texto debe descartarse sin excepción.")
    motor.esperar(0.2)
    return "cerrar() dos veces sin excepciones"


def _caso_hablar_real(motor: Any) -> str:
    """Reproduce una frase de verdad y espera a que termine."""
    if not motor.disponible:
        raise Omitida("el TTS no está disponible en este equipo")
    terminado = threading.Event()
    inicio = time.perf_counter()
    motor.hablar(
        "Hola, soy Nexo. Esta es una prueba de voz del asistente.",
        al_terminar=terminado.set,
    )
    demora_cola = time.perf_counter() - inicio
    assert demora_cola < 1.0, f"hablar() bloqueó {demora_cola:.2f} s (debe ser no bloqueante)"
    assert terminado.wait(90.0), "la reproducción no terminó en 90 s"
    motor.esperar(5.0)
    return f"audio terminado en {time.perf_counter() - inicio:.1f} s"


def _caso_escuchar_real(motor: Any) -> str:
    """Escucha 4 s del micrófono real (sin exigir que se hable)."""
    inicio = time.perf_counter()
    texto = motor.escuchar(segundos_max=4.0)
    demora = time.perf_counter() - inicio
    return f"{demora:.2f} s; reconocido={texto!r}"


# ----------------------------------------------------------------------
# Programa principal
# ----------------------------------------------------------------------
def main(argv: Optional[list[str]] = None) -> int:
    global _VERBOSO, _SIN_AUDIO

    analizador = argparse.ArgumentParser(description="Prueba del motor de voz de Nexo")
    analizador.add_argument(
        "--sin-audio",
        action="store_true",
        help="no reproduce audio real ni graba del micrófono",
    )
    analizador.add_argument("-v", "--verboso", action="store_true", help="muestra más detalles")
    argumentos = analizador.parse_args(argv)
    _VERBOSO = argumentos.verboso
    _SIN_AUDIO = argumentos.sin_audio

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

    logging.basicConfig(
        level=logging.DEBUG if _VERBOSO else logging.ERROR,
        format="  [%(levelname)s] %(name)s: %(message)s",
    )
    if not _VERBOSO:
        logging.getLogger().setLevel(logging.ERROR)

    print("=" * 60)
    print(" Prueba del motor de voz de Nexo")
    print(f" Python {sys.version.split()[0]} | modo={'--sin-audio' if _SIN_AUDIO else 'audio real'}")
    print("=" * 60)

    # Importación del módulo (nunca debe lanzar).
    inicio = time.perf_counter()
    try:
        modulo = importlib.import_module("nexo.voz")
    except Exception as exc:  # noqa: BLE001
        print(f"[FALLO]   importación de nexo.voz -> {type(exc).__name__}: {exc}")
        if _VERBOSO:
            traceback.print_exc()
        print("\nRESUMEN: 0 OK, 0 OMITIDO, 1 FALLO")
        return 1
    _RESULTADOS["ok"] += 1
    print(f"[OK]      importación de nexo.voz ({time.perf_counter() - inicio:.2f} s)")

    config = _config_de_prueba()
    try:
        motor = modulo.crear_motor(config)
    except Exception as exc:  # noqa: BLE001 - crear_motor promete no lanzar
        print(f"[FALLO]   crear_motor() -> {type(exc).__name__}: {exc}")
        if _VERBOSO:
            traceback.print_exc()
        motor = None
    else:
        _RESULTADOS["ok"] += 1
        print(f"[OK]      crear_motor() -> {type(motor).__name__}")

    try:
        if motor is not None:
            _correr_caso("API pública del motor", lambda: _caso_construccion(modulo, motor))
            _correr_caso("voces_disponibles()", lambda: _caso_voces(motor))
            _correr_caso("detener() y esperar()", lambda: _caso_control(motor))
            if _SIN_AUDIO:
                _correr_caso(
                    "hablar() no bloqueante y detener()",
                    lambda: _caso_cola_no_bloqueante(motor),
                )
            else:
                _correr_caso("hablar() con audio real", lambda: _caso_hablar_real(motor))
            _correr_caso("MP3 con edge-tts", lambda: _caso_mp3(modulo, motor))
            _correr_caso("escuchar() sin colgarse", lambda: _caso_escuchar(motor))
            _correr_caso("micrófonos disponibles", lambda: _caso_microfonos(modulo))
            _correr_caso("selector simple Bluetooth", lambda: _caso_selector_simple(modulo))
            _correr_caso("idioma del texto (voz es/en)", lambda: _caso_idioma_texto(modulo))
            _correr_caso("texto limpio para voz", lambda: _caso_texto_para_voz(modulo))
            _correr_caso("amplificación de audio flojo", lambda: _caso_amplificar(modulo))
            _correr_caso("umbral adaptativo", lambda: _caso_umbral(modulo))
            if not _SIN_AUDIO:
                _correr_caso("escuchar() con micrófono real", lambda: _caso_escuchar_real(motor))
            else:
                _RESULTADOS["omitido"] += 1
                print("[OMITIDO] escuchar() con micrófono real (modo --sin-audio)")
            _correr_caso("cerrar() idempotente", lambda: _caso_cerrar(modulo, config))
    finally:
        if motor is not None:
            try:
                motor.cerrar()
            except Exception:  # noqa: BLE001
                pass

    total = sum(_RESULTADOS.values())
    print("-" * 60)
    print(
        f"RESUMEN: {_RESULTADOS['ok']} OK, {_RESULTADOS['omitido']} OMITIDO, "
        f"{_RESULTADOS['fallo']} FALLO (de {total} casos)"
    )
    return 0 if _RESULTADOS["fallo"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
