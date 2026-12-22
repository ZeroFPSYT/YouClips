# -*- coding: utf-8 -*-
"""Las API keys del programa: dónde viven, de qué servicio son y si andan.

Todas en el .env, con el mismo formato que ya usaba Groq: `GROQ_API_KEY_1`,
`GROQ_API_KEY_2`… Cada servicio acepta varias, porque se pueden sacar gratis
con varias cuentas y rotar entre ellas cuando una llega al límite. La de
Ollama que se guardaba sola como `OLLAMA_API_KEY` se sigue leyendo.

Probar una key no la gasta: Groq y Gemini tienen un listado de modelos que no
cobra nada. Ollama no tiene uno así, y la prueba es una búsqueda de un solo
resultado. Por eso lo que dio cada prueba queda anotado (por huella, nunca
la key) y no se vuelve a probar cada vez que se abre AJUSTES.
"""
import os
import re
import json
import base64
import hashlib
import threading
from datetime import datetime, timedelta

from shared.paths import ENV_FILE, CLAVES_ESTADO_FILE

ARCHIVO_ESTADO = CLAVES_ESTADO_FILE
HORAS_ENTRE_PRUEBAS = 24

SERVICIOS = {
    "groq": {
        "nombre": "Groq",
        "uso": "títulos y subtítulos",
        "env": "GROQ_API_KEY",
        "prefijo": "gsk_",
        "url": "https://console.groq.com/keys",
        "necesaria": True,
        "pasos": [
            "Entrá a console.groq.com/keys e iniciá sesión (es gratis).",
            "Tocá \"Create API Key\" y copiala.",
            "Pegala en AJUSTES → CLAVES y apretá Agregar.",
        ],
        "sin_ella": "sin ella no hay títulos con IA ni subtítulos",
    },
    "ollama": {
        "nombre": "Ollama",
        "uso": "búsqueda semanal",
        "env": "OLLAMA_API_KEY",
        "prefijo": None,
        "url": "https://ollama.com/settings/keys",
        "necesaria": False,
        "pasos": [
            "Entrá a ollama.com/settings/keys e iniciá sesión (es gratis).",
            "Tocá \"Add API Key\" y copiala.",
            "Pegala en AJUSTES → CLAVES y apretá Agregar.",
        ],
        "sin_ella": "sin ella no se busca qué cambió en Shorts y TikTok",
    },
    "gemini": {
        "nombre": "Gemini",
        "uso": "mira el clip: juego y avisos",
        "env": "GEMINI_API_KEY",
        # "AQ." es el formato nuevo (desde mayo de 2026); "AIza", el viejo,
        # que Google dejó de aceptar en septiembre de 2026.
        "prefijo": ("AQ.", "AIza"),
        "url": "https://aistudio.google.com/apikey",
        "necesaria": False,
        "pasos": [
            "Entrá a aistudio.google.com/apikey e iniciá sesión (es gratis).",
            "Tocá \"Create API key\" y copiala.",
            "Pegala en AJUSTES → CLAVES y apretá Agregar.",
        ],
        "sin_ella": "sin ella no se reconoce el juego ni se avisa si se filtra algo",
    },
}

ORDEN = ("groq", "ollama", "gemini")

# Las IAs que el usuario trae con su clave (pipeline/ia/proveedores.py): se
# listan en AJUSTES → IA solo si tienen alguna, y no se avisan al arrancar.
from pipeline.ia import proveedores as _ia  # noqa: E402

PROPIAS = _ia.ORDEN
for _id in PROPIAS:
    _p = _ia.PROVEEDORES[_id]
    SERVICIOS[_id] = {
        "nombre": _p["nombre"],
        "uso": "la IA que elegiste",
        "env": _p["env"],
        "prefijo": _p["prefijo"],
        "url": _p["url"],
        "necesaria": False,
        "propia": True,
        "pasos": [],
        "sin_ella": "",
    }

# Las claves nuevas de Google (AQ.) son iguales para Gemini (AI Studio) y
# Vertex AI: se prueban contra las dos (11/11: que nadie edite el .env).
GOOGLE_COMPARTIDO = "AQ."

# Lo que puede dar una prueba.
OK, CUPO, MAL, RED = "ok", "cupo", "mal", "red"


# ------------------------------------------------------------- el .env

def _nombre_y_numero(nombre, env):
    """`GROQ_API_KEY_3` → 3, `OLLAMA_API_KEY` → 0, otra cosa → None."""
    if nombre == env:
        return 0
    m = re.fullmatch(re.escape(env) + r"_(\d+)", nombre)
    return int(m.group(1)) if m else None


def _lineas(ruta):
    try:
        with open(ruta, "rb") as f:
            crudo = f.read()
    except FileNotFoundError:
        return []
    # El Bloc de notas puede guardarlo «UTF-8 con BOM» (la primera key no se
    # reconocía) o en ANSI (una tilde en un comentario tiraba un error).
    try:
        texto = crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = crudo.decode("cp1252", errors="replace")
    return texto.splitlines()


# Todo lo que cambia el .env pasa por acá, de a uno: se lee, se cambia y se
# reemplaza. La ventana de YouTube lo hacía por su cuenta, con el mismo
# archivo temporal, y si coincidía con una key que se estaba agregando una
# de las dos escrituras se perdía.
_candado = threading.RLock()


def _valor(valor):
    """Un valor ocupa una línea: con un salto adentro, lo que sigue quedaba
    como otra variable."""
    return "".join(str(valor).splitlines()).strip()


# ------------------------------------------------------------- el cifrado
#
# El .env vive en Documentos, que es lo que OneDrive sincroniza y lo que entra
# en cualquier copia de seguridad: en texto plano, quien lo leyera podía subir
# videos al canal y gastar los cupos de las IAs. Cada valor se guarda cifrado
# con DPAPI, el cifrado de Windows atado a tu usuario en esta PC: lo abren el
# launcher, el bot y los uploaders, que corren con tu usuario, y nadie más.
#
# Un valor escrito a mano, en texto plano, se sigue leyendo, y queda cifrado
# la próxima vez que se guarda algo. El archivo no sirve en otra PC ni con
# otro usuario: ahí las claves se leen vacías y hay que volver a cargarlas.
MARCA_CIFRADO = "dpapi:"
# (cifrar, descifrar), de bytes a bytes. None: el de Windows, si es Windows.
CIFRADO = None


def _dpapi(datos, cifrar):
    """CryptProtectData / CryptUnprotectData. Lanza OSError si Windows dice
    que no (un valor cifrado por otro usuario o en otra PC)."""
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_char))]

    SIN_VENTANAS = 0x1      # CRYPTPROTECT_UI_FORBIDDEN
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    bufer = ctypes.create_string_buffer(datos, len(datos))
    entrada = BLOB(len(datos), ctypes.cast(bufer, ctypes.POINTER(ctypes.c_char)))
    salida = BLOB()
    funcion = crypt32.CryptProtectData if cifrar else crypt32.CryptUnprotectData
    if not funcion(ctypes.byref(entrada), None, None, None, None, SIN_VENTANAS,
                   ctypes.byref(salida)):
        raise OSError("Windows no pudo " + ("cifrar" if cifrar else "descifrar"))
    try:
        return ctypes.string_at(salida.pbData, salida.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(salida.pbData, ctypes.c_void_p))


def _cifrado():
    if CIFRADO is not None:
        return CIFRADO
    if os.name != "nt":
        return None
    return (lambda datos: _dpapi(datos, True), lambda datos: _dpapi(datos, False))


def _proteger(valor):
    """El valor como se guarda. Si no se puede cifrar queda como estaba:
    perder una clave es peor que dejarla como antes."""
    cifrado = _cifrado()
    if not valor or valor.startswith(MARCA_CIFRADO) or cifrado is None:
        return valor
    try:
        return MARCA_CIFRADO + base64.b64encode(
            cifrado[0](valor.encode("utf-8"))).decode("ascii")
    except Exception:
        return valor


def _abrir(valor):
    """El valor de verdad. Uno cifrado que no se puede abrir (otra PC, otro
    usuario) se lee vacío: como si no estuviera."""
    if not valor.startswith(MARCA_CIFRADO):
        return valor
    cifrado = _cifrado()
    try:
        return cifrado[1](base64.b64decode(valor[len(MARCA_CIFRADO):])).decode("utf-8")
    except Exception:
        return ""


def _valor_de(texto):
    """Lo que hay a la derecha del «=», sin comillas y abierto."""
    return _abrir(texto.strip().strip('"').strip("'"))


def _linea_protegida(linea):
    """La misma línea con su valor cifrado, si es una variable y no lo estaba."""
    nombre, igual, valor = linea.strip().partition("=")
    nombre = nombre.strip()
    if not igual or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", nombre):
        return linea
    valor = valor.strip().strip('"').strip("'")
    protegido = _proteger(valor)
    return linea if protegido == valor else f"{nombre}={protegido}"


def proteger_archivo(ruta=None):
    """Cifra lo que haya quedado en texto plano (un .env de antes, o una
    línea escrita a mano). True si cambió algo. Lo llama el launcher al abrir."""
    ruta = ruta or ENV_FILE
    with _candado:
        lineas = _lineas(ruta)
        if not any(_linea_protegida(l) != l for l in lineas):
            return False
        _escribir(ruta, lineas)
        return True


def _escribir(ruta, lineas):
    lineas = [_linea_protegida(l) for l in lineas]
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + ("\n" if lineas else ""))
    os.replace(tmp, ruta)


def leer(servicio, ruta=None):
    """Las keys de un servicio, en orden, sin repetidas ni vacías."""
    env = SERVICIOS[servicio]["env"]
    encontradas = []
    for linea in _lineas(ruta or ENV_FILE):
        nombre, igual, valor = linea.strip().partition("=")
        if not igual:
            continue
        n = _nombre_y_numero(nombre.strip(), env)
        if n is None:
            continue
        valor = _valor_de(valor)
        if valor:
            encontradas.append((n, valor))
    salida = []
    for _, valor in sorted(encontradas, key=lambda x: x[0]):
        if valor not in salida:
            salida.append(valor)
    return salida


def agregar(servicio, key, ruta=None):
    """Suma la key al .env sin tocar el resto. False si ya estaba."""
    ruta = ruta or ENV_FILE
    key = _valor(key)
    with _candado:
        if not key or key in leer(servicio, ruta):
            return False
        env = SERVICIOS[servicio]["env"]
        lineas = _lineas(ruta)
        usados = [_nombre_y_numero(l.partition("=")[0].strip(), env) for l in lineas]
        siguiente = max([n for n in usados if n is not None] + [0]) + 1
        lineas.append(f"{env}_{siguiente}={key}")
        _escribir(ruta, lineas)
    return True


def quitar(servicio, key, ruta=None):
    """Borra esa key del .env. Las demás lineas quedan como estaban."""
    ruta = ruta or ENV_FILE
    env = SERVICIOS[servicio]["env"]
    with _candado:
        quedan = []
        for linea in _lineas(ruta):
            nombre, igual, valor = linea.strip().partition("=")
            if (igual and _nombre_y_numero(nombre.strip(), env) is not None
                    and _valor_de(valor) == key.strip()):
                continue
            quedan.append(linea)
        _escribir(ruta, quedan)


def leer_variable(nombre, ruta=None):
    """Una variable suelta del .env (la contraseña de OBS, por ejemplo)."""
    for linea in _lineas(ruta or ENV_FILE):
        n, igual, valor = linea.strip().partition("=")
        if igual and n.strip() == nombre:
            return _valor_de(valor)
    return ""


def escribir_variable(nombre, valor, ruta=None):
    """La pone o la reemplaza, sin tocar las demás líneas. Vacía, la borra."""
    escribir_variables({nombre: valor}, ruta)


def escribir_variables(valores, ruta=None):
    """Varias de una vez ({nombre: valor}), en una sola escritura."""
    ruta = ruta or ENV_FILE
    with _candado:
        lineas = [l for l in _lineas(ruta)
                  if l.strip().partition("=")[0].strip() not in valores]
        for nombre, valor in valores.items():
            valor = _valor(valor or "")
            if valor:
                lineas.append(f"{nombre}={valor}")
        _escribir(ruta, lineas)


def reconocer(key):
    """De qué servicio es, por cómo empieza. None si no se sabe: las que no
    tienen forma fija (Ollama, Mistral) o la comparten («sk-» de OpenAI,
    DeepSeek y Qwen) las dice el usuario (`hay_que_elegir`), y las de Google
    se reconocen probándolas (`candidatos`)."""
    key = key.strip()
    if key.startswith(GOOGLE_COMPARTIDO):
        return None       # Gemini o Vertex AI: se sabe probándola
    for servicio in ORDEN + PROPIAS:
        prefijo = SERVICIOS[servicio]["prefijo"]
        if prefijo and key.startswith(prefijo):   # str o tupla de str
            return servicio
    return None


def candidatos(key):
    """Contra qué servicios probar una clave que no se reconoce por su forma."""
    key = key.strip()
    if key.startswith(GOOGLE_COMPARTIDO):
        return ["gemini", "vertex"]
    if key.startswith("sk-"):
        return list(_ia.SK_SUELTAS)
    return ["ollama"] + list(_ia.SIN_FORMA)


def _empresa(servicio):
    return "Google" if servicio in ("gemini", "vertex") else servicio


def hay_que_elegir(key):
    """True si los candidatos son de empresas distintas: probarla contra
    todas sería mandarle la clave de una a las otras. Hay que preguntar."""
    return len({_empresa(s) for s in candidatos(key)}) > 1


def identificar(key, probar_con=None, entre=None):
    """Prueba la clave contra cada candidato y devuelve (servicio, resultado)
    del primero que la acepta, o (None, último resultado).

    Una clave solo sale hacia una empresa: si los candidatos son de varias
    («sk-» puede ser de OpenAI, DeepSeek o Qwen), en `entre` va la que
    eligió el usuario. Sin eso no se prueba contra ninguna.
    """
    probar_con = probar_con or probar
    posibles = list(entre) if entre else candidatos(key)
    if len({_empresa(s) for s in posibles}) > 1:
        return None, {"estado": MAL, "motivo": "hay que elegir de qué IA es"}
    ultimo = {"estado": RED, "motivo": "no se pudo probar"}
    for servicio in posibles:
        res = probar_con(servicio, key)
        if res.get("estado") in (OK, CUPO):
            return servicio, res
        ultimo = res
    return None, ultimo


def enmascarar(key):
    """Lo que se muestra: el principio y el final, nunca la key entera."""
    key = key.strip()
    if len(key) <= 10:
        return key[:2] + "…"
    return f"{key[:4]}…{key[-4:]}"


def huella(key):
    return hashlib.sha1(key.strip().encode("utf-8")).hexdigest()[:12]


# ------------------------------------------------------------- probar

def _resultado(codigo):
    if codigo == 200:
        return {"estado": OK, "motivo": "funciona"}
    if codigo == 429:
        return {"estado": CUPO, "motivo": "sin cupo por ahora"}
    if codigo == 402:
        # La clave pasó (si no, sería 401), pero el servicio pide pago: la
        # búsqueda web de Ollama, desde noviembre de 2026 (14/11).
        return {"estado": CUPO, "motivo": "anda, pero el servicio pide pago"}
    if codigo in (400, 401, 403):
        return {"estado": MAL, "motivo": "no funciona: no es válida"}
    return {"estado": RED, "motivo": f"no se pudo probar ({codigo})"}


def probar(servicio, key, timeout=15):
    """Prueba la key contra su servicio. Nunca lanza."""
    import requests
    key = key.strip()
    try:
        if servicio == "groq":
            r = requests.get("https://api.groq.com/openai/v1/models",
                             headers={"Authorization": f"Bearer {key}"},
                             timeout=timeout)
        elif servicio == "gemini":
            r = requests.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                # En el encabezado: las keys nuevas (AQ.) no andan en la URL.
                headers={"x-goog-api-key": key},
                params={"pageSize": 1}, timeout=timeout)
        elif servicio == "ollama":
            r = requests.post("https://ollama.com/api/web_search",
                              headers={"Authorization": f"Bearer {key}"},
                              json={"query": "youtube shorts", "max_results": 1},
                              timeout=timeout)
        elif servicio in PROPIAS:
            from pipeline.ia import cliente
            return _resultado(cliente.probar_clave(servicio, key, timeout))
        else:
            return {"estado": RED, "motivo": "servicio desconocido"}
    except Exception:
        return {"estado": RED, "motivo": "no se pudo probar (sin conexión)"}
    return _resultado(r.status_code)


# ------------------------------------------------- lo que dio cada prueba

def leer_estados(ruta=None):
    try:
        with open(ruta or ARCHIVO_ESTADO, encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except Exception:
        return {}


def anotar(key, resultado, ruta=None, ahora=None):
    ruta = ruta or ARCHIVO_ESTADO
    datos = leer_estados(ruta)
    datos[huella(key)] = dict(resultado,
                              fecha=(ahora or datetime.now()).strftime("%Y-%m-%d %H:%M"))
    try:
        os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(datos, f, indent=2, ensure_ascii=False)
        os.replace(tmp, ruta)
    except Exception:
        pass


def estado_de(key, estados):
    return estados.get(huella(key))


def toca_probar(key, estados, ahora=None):
    """Sin prueba anotada, o con una de hace más de un día."""
    e = estado_de(key, estados)
    if not e:
        return True
    try:
        cuando = datetime.strptime(e.get("fecha", ""), "%Y-%m-%d %H:%M")
    except ValueError:
        return True
    return (ahora or datetime.now()) - cuando > timedelta(hours=HORAS_ENTRE_PRUEBAS)


# ------------------------------------------------------------- rotar

class SinKeys(RuntimeError):
    """No hay keys, o ninguna sirvió."""


def rotar(keys, llamada):
    """Llama con cada key hasta que una sirve.

    `llamada(key)` devuelve lo que haya que devolver, o lanza. Si lanza un
    error HTTP de key vencida o sin cupo, se pasa a la siguiente; cualquier
    otro error también se reintenta con la siguiente, porque puede ser de esa
    cuenta. Si ninguna sirve, se relanza el último error.
    """
    if not keys:
        raise SinKeys("no hay keys cargadas")
    ultimo = None
    for key in keys:
        try:
            return llamada(key)
        except Exception as e:
            ultimo = e
            continue
    raise ultimo


# ------------------------------------------------------------- avisos

def faltantes(ruta=None, estados=None):
    """Lo que hay que avisar al arrancar el bot: [(servicio, motivo)]."""
    estados = leer_estados() if estados is None else estados
    avisos = []
    for servicio in ORDEN:
        s = SERVICIOS[servicio]
        keys = leer(servicio, ruta)
        if not s["necesaria"]:
            continue
        if not keys:
            avisos.append((servicio, "falta"))
            continue
        probadas = [estado_de(k, estados) for k in keys]
        if all(p and p.get("estado") == MAL for p in probadas):
            avisos.append((servicio, "ninguna_anda"))
    return avisos


def linea_de_estado(ruta=None, estados=None):
    """Lo único que la consola dice de las IAs: si cada una está activa.
    «🧠 Groq activa · Ollama sin key · Gemini activa». Nunca un pedazo de
    key: eso está en AJUSTES → IA."""
    estados = leer_estados() if estados is None else estados
    partes = []
    for servicio in ORDEN + PROPIAS:
        nombre = SERVICIOS[servicio]["nombre"]
        keys = leer(servicio, ruta)
        if not keys:
            if servicio in ORDEN:
                partes.append(f"{nombre} sin key")
            continue
        probadas = [(estado_de(k, estados) or {}).get("estado") for k in keys]
        if all(p == MAL for p in probadas):
            partes.append(f"{nombre} no funciona")
        elif all(p == CUPO for p in probadas):
            partes.append(f"{nombre} sin cupo")
        else:
            partes.append(f"{nombre} activa")
    return "🧠 " + " · ".join(partes)


def aviso_de_arranque(ruta=None, estados=None):
    """Las lineas para la consola al apretar INICIAR. Vacio si no falta nada."""
    lineas = []
    for servicio, motivo in faltantes(ruta, estados):
        s = SERVICIOS[servicio]
        if motivo == "falta":
            lineas.append(f"⚠️ Falta la key de {s['nombre']}: {s['sin_ella']}.")
        else:
            lineas.append(f"⚠️ Ninguna key de {s['nombre']} funciona: "
                          f"{s['sin_ella']}.")
        for i, paso in enumerate(s["pasos"], 1):
            lineas.append(f"   {i}. {paso}")
    for servicio in ORDEN:
        s = SERVICIOS[servicio]
        if not s["necesaria"] and not leer(servicio, ruta):
            lineas.append(f"ℹ️ Opcional: falta la key de {s['nombre']} "
                          f"({s['sin_ella']}). Se saca gratis en "
                          f"{s['url'].split('//')[1]}")
    return lineas
