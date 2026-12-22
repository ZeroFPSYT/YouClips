# -*- coding: utf-8 -*-
"""Completa Memes/Datos/frases.txt (variantes) y etiquetas.txt (cuándo se usa).

Lo usa «Buscar memes nuevos» en AJUSTES → EDITOR → MEMES (decisión del usuario,
08/10; antes era un .bat). Por cada meme, un modelo liviano lo mira y busca
en internet qué meme es y cómo se usa hoy en redes y en ediciones; el mejor
modelo lo mira con eso (10/10) y escribe las variantes (cómo lo diría un jugador, en otro orden, cómo lo
escribiría mal un transcriptor) y las etiquetas («humor, euforia,
vocabulario fuerte»). Que las escriba el mismo Gemini que después edita
hace que las entienda igual. Sin Gemini, las variantes salen de la regla de
abajo y las etiquetas quedan vacías.

Solo los nuevos no toca lo que ya está: lo editado a mano queda. «Rehacer
también los otros» guarda antes una copia (.bak) y rehace todo. Cada meme se
guarda apenas termina: si se detiene a mitad, lo hecho queda.

La regla sin IA: la frase completa, sin la primera palabra (o las dos
primeras), las tres y las dos últimas, y sin las palabras de relleno del
principio o del final.

Una variante corta salta cuando no se quiere («una locura» se dice seguido):
una variante acortada necesita dos palabras que no sean de relleno, y una
larga que no sea de todos los días.
"""
import os
import re
import time
import shutil

from pipeline import memes

# Se sacan del principio o del final de la frase, nunca del medio: la
# búsqueda pide las palabras seguidas, y sin una del medio la variante no
# coincidiría con lo que se dice.
RELLENO = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "lo", "de", "del",
    "al", "a", "y", "e", "o", "que", "ay", "uy", "eh", "ah", "oh", "bueno",
    "che", "pero", "pues", "bah", "en", "con", "por", "para", "se", "me", "te",
    "le", "les", "mi", "tu", "su", "es", "son", "fue", "era",
}
# Palabras largas que se dicen todo el tiempo: solas no alcanzan para que una
# variante sea propia de un meme.
COMUNES = {
    "porque", "bueno", "entonces", "cuando", "donde", "ahora", "estoy",
    "estas", "tengo", "tiene", "tenes", "hacer", "puede", "quiero", "nada",
    "todos", "todas", "mucho", "mucha", "siempre", "nunca", "despues",
    "antes", "pasar", "pasando", "gente", "cosas", "verdad", "mira", "mirar",
    "vamos", "dale", "ahi", "esto", "esta", "este", "eso", "algo",
}


from shared.protocol import sin_etiquetas
from pipeline.seo.juego import texto_seguro

LARGO_ETIQUETAS = 200
PESO_MAXIMO = 60 * 1024 * 1024    # lo que pesa un meme, con mucho margen

def _palabras(frase):
    """Las palabras como se escribieron (con tildes y mayúsculas), sin signos."""
    return re.findall(r"[^\W_]+", frase)


# En un meme de pocas palabras, una sola palabra rara alcanza («es un papucho»
# → «papucho»), si es así de larga.
LETRAS_PALABRA_SOLA = 7


def _propia(palabras, sola=False):
    """Alcanza para que la variante sea de este meme y no de cualquier charla:
    dos palabras que no sean de relleno, y una larga que no sea de todos los
    días. «pregunta Dorothy» sí; «una locura» no. Con `sola`, también una
    palabra rara y larga."""
    normales = [" ".join(memes.normalizar(p)) for p in palabras]
    con_peso = [n for n in normales if n not in RELLENO]
    if sola and len(con_peso) == 1:
        return len(con_peso[0]) >= LETRAS_PALABRA_SOLA and con_peso[0] not in COMUNES
    return len(con_peso) >= 2 and any(
        len(n) >= memes.LETRAS_PARA_TOLERAR and n not in COMUNES for n in con_peso)


def _sin_relleno(palabras):
    p = list(palabras)
    while p and " ".join(memes.normalizar(p[0])) in RELLENO:
        p.pop(0)
    while p and " ".join(memes.normalizar(p[-1])) in RELLENO:
        p.pop()
    return p


def proponer(nombre):
    """Las variantes de una frase, de la más completa a la más corta."""
    salida, vistas = [], set()
    for frase in str(nombre).split(";"):
        p = _palabras(frase)
        candidatas = [p]
        if len(p) >= 3:
            candidatas.append(p[1:])
        if len(p) >= 5:
            candidatas.append(p[2:])
        candidatas.append(_sin_relleno(p))
        if len(p) >= 5:
            candidatas.append(p[-3:])
        if len(p) >= 3:
            candidatas.append(p[-2:])
        for i, c in enumerate(candidatas):
            clave = tuple(memes.normalizar(" ".join(c)))
            # La completa va siempre: es el nombre que le puso el usuario.
            if clave and clave not in vistas and (i == 0 or _propia(c, sola=len(p) <= 3)):
                vistas.add(clave)
                salida.append(" ".join(c))
    return salida


def _leer(ruta):
    try:
        with open(ruta, "rb") as f:
            crudo = f.read()
    except FileNotFoundError:
        return ""
    try:
        return crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return crudo.decode("cp1252", errors="replace")


# ------------------------------------------------------------------ Gemini

# Paso 1 (10/10): un modelo liviano mira el meme y busca en internet
# qué es y cómo se usa. Buscar es lo largo y no necesita el mejor modelo.
INVESTIGAR = """Este video corto es un meme que se usa al editar clips de videojuegos.
El archivo se llama «{nombre}».
Miralo, escuchalo y buscá en internet qué meme es, de dónde sale y cómo se usa
hoy en redes sociales y en ediciones de video: en qué situaciones, con qué
emoción y con qué tono. Respondé en un párrafo corto, sin listas."""

# Paso 2: el mejor modelo lo mira y escribe, con lo que se encontró como pista.
PEDIDO = """Este video corto es un meme que se usa al editar clips de videojuegos.
El archivo se llama «{nombre}».
Miralo y escuchalo.{investigado}

Respondé SOLO con este JSON:
{{"que_es": "qué meme es y de dónde sale, en una línea",
 "etiquetas": "cuándo se usa: situaciones, emociones y tono, en pocas palabras separadas por comas",
 "variantes": ["formas en que un jugador diría esta frase en voz alta mientras juega"]}}

Las variantes: la frase como se dice en el meme; las partes que la gente
dice solas; el mismo sentido con las palabras en otro orden; y cómo la
escribiría mal un transcriptor automático (nombres propios, palabras pegadas).
Como mucho {maximo}. Nunca una palabra suelta de todos los días («no», «bien»,
«dale»)."""

INVESTIGADO = """

Un ayudante buscó en internet qué meme es y cómo se usa hoy:
«{texto}»
Usalo como pista: si no coincide con lo que ves y escuchás, manda lo que ves."""

# Lo que se pasa de la búsqueda al paso 2, como mucho.
LARGO_INVESTIGADO = 1500

MAXIMO_VARIANTES = 8
ENCABEZADO_ETIQUETAS = ("# Cuándo se usa cada meme: archivo = etiquetas\n"
                        "# Las escribe «Buscar memes nuevos» (AJUSTES); se pueden editar a mano.\n")
ENCABEZADO_FRASES = ("# Variantes de cada meme: archivo = frase; otra frase\n"
                     "# Las escribe «Buscar memes nuevos» (AJUSTES); se pueden editar a mano.\n")


def _cuerpo_busqueda(video_b64, prompt):
    from pipeline.vision import _cuerpo as cuerpo_de_vision
    cuerpo = cuerpo_de_vision(video_b64, prompt)
    # Buscar en internet no anda junto con pedir JSON: acá se pide texto.
    cuerpo.pop("generationConfig", None)
    cuerpo["tools"] = [{"google_search": {}}]
    return cuerpo


def _livianos(lista):
    """Para buscar: primero los Lite, y el mejor (el de los clips) al final."""
    from pipeline.juez import orden_barato
    return orden_barato(lista) + lista[:1] if len(lista) > 1 else list(lista)


def investigar(video_b64, nombre, keys, _post=None, _get=None):
    """Paso 1: qué meme es y cómo se usa hoy, según un modelo liviano que lo
    mira y busca en internet. Texto corto, o "" si no se pudo."""
    from pipeline import vision

    def leer(respuesta, modelo):
        texto = " ".join(vision._texto_de(respuesta).split())
        return texto[:LARGO_INVESTIGADO] if len(texto) >= 20 else None
    texto, _ = vision.pedir(keys, _cuerpo_busqueda(video_b64, INVESTIGAR.format(nombre=nombre)),
                            leer, orden=_livianos, _post=_post, _get=_get)
    return texto or ""


def consultar(ruta, nombre, keys, _post=None, _get=None, _copiar=None):
    """Lo que Gemini dice del meme: {que_es, etiquetas, variantes}, o None.
    Un modelo liviano busca qué es y cómo se usa; el mejor lo mira y escribe.
    Si la búsqueda falla, el mejor lo hace solo con lo que ve."""
    import base64
    import tempfile
    from pipeline import vision
    _copiar = _copiar or vision.hacer_copia_liviana
    # Un video largo que quedó en la carpeta de memes no es un meme: no se
    # manda entero a Google.
    try:
        if os.path.getsize(ruta) > PESO_MAXIMO:
            return None
    except OSError:
        return None
    temp = tempfile.mkdtemp()
    copia = _copiar(ruta, os.path.join(temp, "meme.mp4"))
    try:
        if not copia:
            return None
        with open(copia, "rb") as f:
            video = base64.b64encode(f.read()).decode("ascii")
    finally:
        shutil.rmtree(temp, ignore_errors=True)

    try:
        encontrado = investigar(video, nombre, keys, _post=_post, _get=_get)
    except Exception:
        encontrado = ""

    def leer(respuesta, modelo):
        datos = vision.interpretar_json(vision._texto_de(respuesta))
        if not isinstance(datos, dict):
            return None
        variantes = [str(v) for v in datos.get("variantes") or [] if str(v).strip()]
        # Salen de una búsqueda en internet y después van en el pedido de
        # cada clip: cortas, sin enlaces ni etiquetas.
        etiquetas = sin_etiquetas(texto_seguro(datos.get("etiquetas"), LARGO_ETIQUETAS))
        if not variantes and not etiquetas:
            return None
        return {"que_es": " ".join(str(datos.get("que_es") or "").split()),
                "etiquetas": etiquetas, "variantes": variantes, "modelo": modelo}

    prompt = PEDIDO.format(nombre=nombre, maximo=MAXIMO_VARIANTES,
                           investigado=INVESTIGADO.format(texto=encontrado) if encontrado else "")
    # vision._cuerpo ya pide JSON y no busca: el mejor modelo, primero.
    resultado, _ = vision.pedir(keys, vision._cuerpo(video, prompt), leer,
                                _post=_post, _get=_get)
    if resultado:
        resultado["investigado"] = encontrado
    return resultado


def limpiar_variantes(variantes, nombre):
    """Las de Gemini que sirven: sin repetidas, sin la del nombre, sin
    palabras sueltas de todos los días. Como mucho MAXIMO_VARIANTES."""
    salida, vistas = [], {tuple(memes.normalizar(nombre))}
    for v in variantes or []:
        v = " ".join(str(v).replace(";", ",").split())
        clave = tuple(memes.normalizar(v))
        if not clave or clave in vistas:
            continue
        if len(clave) == 1 and (len(clave[0]) < LETRAS_PALABRA_SOLA or clave[0] in COMUNES
                                or clave[0] in RELLENO):
            continue
        vistas.add(clave)
        salida.append(v)
    return salida[:MAXIMO_VARIANTES]


def _actualizar(ruta, cambios, encabezado):
    """Reemplaza la línea de cada meme de `cambios` ({archivo: texto}) o la
    agrega al final. Lo demás queda como estaba. UTF-8, saltos de Windows."""
    texto = _leer(ruta).replace("\r\n", "\n").replace("\r", "\n")
    lineas = texto.split("\n") if texto else []
    pendientes = dict(cambios)
    for i, linea in enumerate(lineas):
        limpia = linea.strip()
        if not limpia or limpia.startswith("#") or "=" not in limpia:
            continue
        clave = memes._comparable(limpia.split("=", 1)[0])
        for archivo in list(pendientes):
            if memes._comparable(archivo) == clave:
                lineas[i] = f"{archivo} = {pendientes.pop(archivo)}"
                break
    texto = "\n".join(lineas).rstrip("\n")
    if not texto.strip():
        texto = encabezado.rstrip("\n")
    for archivo, valor in pendientes.items():
        texto += f"\n\n{archivo} = {valor}"
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(texto + "\n")
    # En Windows no se puede reemplazar un archivo abierto: si el bot justo
    # lo está leyendo, se espera un momento.
    for intento in range(5):
        try:
            os.replace(tmp, ruta)
            return
        except PermissionError:
            if intento == 4:
                raise
            time.sleep(0.2)


def _memes(carpeta):
    try:
        return sorted(a for a in os.listdir(carpeta) if memes._es_meme(a))
    except OSError:
        return []


def pendientes(carpeta=None, todos=False, etiquetas=True):
    """([{archivo, falta_frases, faltan_etiquetas}], cuántos memes hay). Sin
    `todos`, solo los que no tienen frases o etiquetas. Sin `etiquetas` (no
    hay key: no se pueden hacer), solo los que no tienen frases."""
    carpeta = carpeta or memes.CARPETA_MEMES
    archivos = _memes(carpeta)
    con_frases = {memes._comparable(a) for a in memes.leer_variantes(carpeta)[0]}
    con_etiquetas = {memes._comparable(a) for a in memes.leer_etiquetas(carpeta)}
    salida = []
    for archivo in archivos:
        clave = memes._comparable(archivo)
        falta_frases = todos or clave not in con_frases
        faltan_etiquetas = etiquetas and (todos or clave not in con_etiquetas)
        if falta_frases or faltan_etiquetas:
            salida.append({"archivo": archivo, "falta_frases": falta_frases,
                           "faltan_etiquetas": faltan_etiquetas})
    return salida, len(archivos)


def respaldar(carpeta=None):
    """Antes de rehacer todo: frases.txt.bak y etiquetas.txt.bak, en Datos.

    F16 (15/11): cada «rehacer» pisaba el .bak anterior, y con dos seguidos
    se perdía lo editado a mano. El anterior pasa a uno con fecha (quedan
    los últimos RESPALDOS)."""
    from datetime import datetime
    for ruta in (memes.ruta_frases(carpeta), memes.ruta_etiquetas(carpeta)):
        if not os.path.exists(ruta):
            continue
        if os.path.exists(ruta + ".bak"):
            os.replace(ruta + ".bak", f"{ruta}.bak-{datetime.now():%Y%m%d-%H%M%S}")
            viejos = sorted(n for n in os.listdir(os.path.dirname(ruta))
                            if n.startswith(os.path.basename(ruta) + ".bak-"))
            for n in viejos[:-RESPALDOS]:
                try:
                    os.remove(os.path.join(os.path.dirname(ruta), n))
                except OSError:
                    pass
        shutil.copy2(ruta, ruta + ".bak")


RESPALDOS = 5


def procesar(carpeta, pendiente, keys, _consultar=None):
    """Completa un meme y lo guarda enseguida. Devuelve {archivo, variantes,
    etiquetas, que_es, con_gemini, error}: `error` si había key y no se pudo."""
    carpeta = carpeta or memes.CARPETA_MEMES
    _consultar = _consultar or consultar
    archivo = pendiente["archivo"]
    nombre = memes.nombre_limpio(archivo)
    dicho, error = None, ""
    if keys:
        try:
            dicho = _consultar(os.path.join(carpeta, archivo), nombre, keys)
        except Exception as e:
            error = str(e) or type(e).__name__
        if not dicho and not error:
            error = "no contestó"
    hecho = {"archivo": archivo, "variantes": [], "etiquetas": "",
             "que_es": (dicho or {}).get("que_es", ""), "con_gemini": bool(dicho),
             "error": error}
    if pendiente.get("falta_frases"):
        variantes = limpiar_variantes((dicho or {}).get("variantes"), nombre)
        vistas = {tuple(memes.normalizar(x)) for x in variantes}
        for v in proponer(nombre):
            if tuple(memes.normalizar(v)) not in vistas:
                variantes.append(v)
        hecho["variantes"] = variantes
        _actualizar(memes.ruta_frases(carpeta), {archivo: " ; ".join(variantes)},
                    ENCABEZADO_FRASES)
    if pendiente.get("faltan_etiquetas") and dicho and dicho.get("etiquetas"):
        hecho["etiquetas"] = dicho["etiquetas"]
        _actualizar(memes.ruta_etiquetas(carpeta), {archivo: dicho["etiquetas"]},
                    ENCABEZADO_ETIQUETAS)
    return hecho


def completar_todo(carpeta=None, todos=False, keys=None, _consultar=None):
    """Variantes y etiquetas de los memes nuevos (o de todos), de una vez.
    Devuelve lo que hizo procesar() con cada uno."""
    carpeta = carpeta or memes.CARPETA_MEMES
    lista, _ = pendientes(carpeta, todos, etiquetas=bool(keys))
    if todos:
        respaldar(carpeta)
    return [procesar(carpeta, p, keys, _consultar) for p in lista]
