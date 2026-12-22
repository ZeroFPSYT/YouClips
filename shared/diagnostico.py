# -*- coding: utf-8 -*-
"""El registro técnico: `youclips.log`, en la carpeta del programa.

La consola habla en nombre de YouClips («YouClips está mirando el clip…»):
qué IA respondió, con qué modelo o qué key falló no le sirve a quien usa el
programa. Ese detalle va acá, para encontrar la causa cuando algo anda mal.
Es lo que un día mandaría un botón de «Informar error».

- Nunca guarda una key, ni un pedazo: todo pasa por `limpiar`.
- Tiene tope: al llegar a TOPE bytes pasa a `youclips.log.1` (pisando el
  anterior) y empieza de nuevo. Entre los dos, nunca más de 1 MB.
- Escribe solo el bot. Si falla, no pasa nada: el registro nunca frena un
  clip.
"""
import os
import re
import sys
import logging
import threading
from datetime import datetime

from shared.paths import REGISTROS_DIR

ARCHIVO = os.path.join(REGISTROS_DIR, "youclips.log")
TOPE = 512 * 1024

_candado = threading.Lock()

# Keys de Groq (gsk_), de Gemini (AQ. y la vieja AIza), una key en una URL,
# encabezados con la key, y cualquier ristra larga que parezca un token.
_KEYS = [
    re.compile(r"gsk_[A-Za-z0-9]+"),
    re.compile(r"AIza[0-9A-Za-z_\-]{10,}"),
    re.compile(r"AQ\.[0-9A-Za-z_\-\.]{10,}"),
    re.compile(r"(?i)([?&]key=)[^&\s'\"]+"),
    re.compile(r"(?i)(key%3D)[^&\s'\"]+"),
    # Tokens de Google: el de acceso (ya29.) y el de refresco (1//), enteros
    # aunque lleven puntos o barras en el medio.
    re.compile(r"ya29\.[\w.\-]+"),
    # Ollama: 32 letras, un punto y el resto (22/12: el resto se veía).
    re.compile(r"\b[0-9a-f]{32}\.[A-Za-z0-9_\-]{8,}"),
    re.compile(r"1//[\w\-]{20,}"),
    re.compile(r"(?i)(basic\s+)[A-Za-z0-9+/=]{8,}"),
    re.compile(r"(?i)(x-api-key['\"]?\s*[:=]\s*['\"]?)[^\s'\",}]+"),
    re.compile(r"(?i)(api[_-]?key['\"]?\s*[:=]\s*['\"]?)[^\s'\",}&]+"),
    re.compile(r"(?i)(bearer\s+)[^\s'\"]+"),
    re.compile(r"(?i)(x-goog-api-key['\"]?\s*[:=]\s*['\"]?)[^\s'\",}]+"),
    # Entera y sin extensión: un video o un tema largo («..._23-18-11.mkv»)
    # no es una key (11/11: el registro tapaba nombres de clips).
    re.compile(r"(?<![A-Za-z0-9_\-])[A-Za-z0-9_\-]{32,}(?![A-Za-z0-9_\-]|\.[A-Za-z0-9]{2,4}\b)"),
]


def limpiar(texto):
    """El texto sin ninguna key: cada una queda como [key]."""
    texto = str(texto)
    for patron in _KEYS:
        texto = patron.sub(lambda m: (m.group(1) if m.groups() else "") + "[key]", texto)
    return texto


def motivo(errores, servicio=""):
    """Por qué no contestó la IA, sin nombrarla: dónde se arregla está en
    AJUSTES → IA, que es donde se ve cuál falla. El detalle (qué códigos dio)
    queda en el registro."""
    errores = list(errores or [])
    if servicio:
        anotar(f"{servicio}: no contestó. Errores: {errores or 'sin keys'}")
    if not errores:
        return "falta la key (AJUSTES → IA)"
    if 413 in errores:
        return "el pedido es demasiado grande"
    if all(e in (401, 403) for e in errores):
        return "las keys no funcionan (AJUSTES → IA)"
    if 429 in errores:
        return "se acabó el cupo por ahora (AJUSTES → IA)"
    if all(e == "red" for e in errores):
        return "no hay conexión"
    if all(e == "formato" for e in errores):
        return "la respuesta vino sin el formato pedido"
    return "falló la IA (el detalle quedó en youclips.log)"


def _rotar(ruta):
    try:
        if os.path.getsize(ruta) >= TOPE:
            os.replace(ruta, ruta + ".1")
    except OSError:
        pass


def anotar(texto, ruta=None):
    """Una línea en el registro, con fecha y hora. Nunca lanza."""
    ruta = ruta or ARCHIVO
    momento = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lineas = [l for l in limpiar(texto).splitlines() if l.strip()] or [""]
    try:
        with _candado:
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            _rotar(ruta)
            with open(ruta, "a", encoding="utf-8") as f:
                for linea in lineas:
                    f.write(f"{momento}  {linea}\n")
    except Exception:
        pass


class _Copia:
    """La salida del bot, a la consola y, además, al registro: así el
    detalle técnico queda entre los pasos que se vieron en pantalla.

    Cada hilo junta su línea y la escribe ENTERA, de una vez. El bot imprime
    desde dos hilos (el que renderiza y el que sube), y `print` escribe el
    texto y el salto de línea por separado: se mezclaban
    («Vigilando 'ClipsVerticales'...🤖 BOT V0.11»). Si la mezclada era
    PREVIEW_REQUEST:…, el launcher recibía una ruta con basura y el preview
    no abría.
    """

    def __init__(self, salida, ruta=None):
        self._salida = salida
        self._ruta = ruta
        self._hilo = threading.local()
        self._candado = threading.Lock()

    def _escribir(self, texto):
        with self._candado:
            self._salida.write(texto)
            try:
                self._salida.flush()
            except Exception:
                pass

    def write(self, texto):
        pendiente = getattr(self._hilo, "pendiente", "") + texto
        completas, salto, resto = pendiente.rpartition("\n")
        if salto:
            self._escribir(completas + "\n")
            for linea in completas.split("\n"):
                # Las marcas del protocolo ([STATUS], [VIDEO]…) son para el
                # launcher; en el registro no dicen nada.
                if linea.strip() and not linea.startswith("["):
                    anotar(linea, self._ruta)
        self._hilo.pendiente = resto
        return len(texto)

    def flush(self):
        resto = getattr(self._hilo, "pendiente", "")
        if resto:
            self._hilo.pendiente = ""
            self._escribir(resto)
        else:
            self._salida.flush()

    def __getattr__(self, nombre):
        return getattr(self._salida, nombre)


class _AlRegistro(logging.Handler):
    def emit(self, record):
        anotar(f"{record.levelname}: {record.getMessage()}", self.ruta)


def instalar(ruta=None):
    """En el bot: lo que imprime también queda en el registro, y el logger
    «clipbot» (avisos técnicos: modelos caídos, códigos de error) va solo al
    registro, no a la consola."""
    if sys.stdout is not None and not isinstance(sys.stdout, _Copia):
        sys.stdout = _Copia(sys.stdout, ruta)
    logger = logging.getLogger("clipbot")
    if not any(isinstance(h, _AlRegistro) for h in logger.handlers):
        h = _AlRegistro()
        h.ruta = ruta
        logger.addHandler(h)
    logger.setLevel(logging.INFO)
    logger.propagate = False
