# -*- coding: utf-8 -*-
"""Memes de la biblioteca del usuario, encima del clip cuando dice la frase.

La biblioteca es la carpeta `Memes/`: cada archivo se llama como la frase que
lo dispara, y puede tener varias separadas por «;»:

    el cazador cazado; cazador resultó cazado.mp4

Se busca cada frase en la transcripción (con las correcciones de la fase 3),
sin mayúsculas, signos ni tildes. El meme aparece con la primera palabra de
la frase y va ENCIMA del clip, que sigue andando por debajo: no hay pausa y
el clip no se alarga (decisión del usuario, 03/10). Mientras suena el meme, del
clip se resta la pista del micrófono: se escuchan el meme y el juego, sin la
voz del usuario. No depende de Gemini: son las frases exactas del usuario.

Reglas (decididas por el usuario el 03/10):
  · hasta MAXIMO memes por clip, nunca dos a la vez;
  · al menos SEPARACION segundos entre el comienzo de uno y el del otro: si
    un meme cae más cerca del anterior, se saltea. Desde el 08/10, solo
    entre los de frase: un sugerido puede ir RESPIRO después de otro;
  · cada meme dura lo que dura: no se corta ni se estira. Si termina después
    que el clip, el clip espera con su último cuadro.

Cómo se ve (AJUSTES → EDITOR): pantalla completa, o en un recuadro con el
clip alrededor. Lo arma pipeline/media/render.py.
"""
import os
import re
import json
import difflib
import subprocess
import unicodedata

from shared.paths import programa, CARPETA_MEMES, BASE_DIR, IDLE_PRIORITY_CLASS, SIN_VENTANA

EXTENSIONES = (".mp4", ".mov", ".webm", ".mkv", ".gif")
MAXIMO = 3
SEPARACION = 8.0
# Los sugeridos no esperan SEPARACION (08/10: el momento lo elige
# Gemini mirando el clip): solo esto entre uno y otro, porque su segundo
# puede errar por uno o dos y sin aire quedarían pegados.
RESPIRO = 1.0
# Un meme más largo que esto no es un meme: suele ser un video que quedó en
# la carpeta por error. No se corta (dura lo que dura): se saltea y se avisa.
DURACION_MAXIMA = 20.0

# Las variantes de cada meme, para no alargar los nombres de los archivos:
#     que buena pregunta Dorothy.mp4 = buena pregunta Dorothy; que pregunta Dorothy
ARCHIVO_FRASES = "frases.txt"
ARCHIVO_ETIQUETAS = "etiquetas.txt"
# Desde el 08/10, en la carpeta Memes van solo los videos: las frases,
# las etiquetas y sus copias, en Memes/Datos. Las de antes se mudan solas.
CARPETA_DATOS = "Datos"
# Una palabra larga se acepta escrita un poco distinta (los nombres propios
# salen como suenan: «Dority», «Doroty», «Dorothy»). Las cortas, exactas: si
# no, «no» y «lo» serían lo mismo.
LETRAS_PARA_TOLERAR = 5
PARECIDO_MINIMO = 0.75
# El meme arranca cuando empieza la frase que coincidió (decisión del usuario,
# 03/10), un poco antes de la primera palabra: la transcripción a veces
# marca el comienzo tarde y se escucharía el arranque de la sílaba. Nunca
# antes de que termine la palabra anterior.
MARGEN_ANTES = 0.15
# Una frase corta y común («no creo»: 1 o 2 palabras de 4 letras o menos)
# salta solo si se dice suelta: con una pausa antes y después, o separada
# por un signo en la transcripción. Si no, saltaría en cada «no creo que
# gane» (03/10).
PALABRAS_CORTA = 2
PAUSA_SUELTA = 0.4
CORTA_DESPUES = ".,;:!?…"
CORTA_ANTES = "¿¡"

ESTILOS = {"Pantalla completa": "completa", "Recuadro": "recuadro"}
ESTILO_POR_DEFECTO = "Recuadro"
# Lo que quedó guardado con nombres de antes.
ESTILOS_VIEJOS = {"Recuadro con pausa": "Recuadro"}


def prendido(cfg):
    return bool((cfg or {}).get("memes_enabled", True))


# Memes sugeridos por YouClips (decisión del usuario, 06/10): Gemini, al mirar el
# clip, propone un meme de la biblioteca para un momento donde no se dijo la
# frase (una muerte ridícula, un fail, una jugada épica). Van debajo de los
# de frase: solo entran si no chocan con ellos.
SUGERIDOS_POR_CLIP = 2
# Un sugerido tiene que empezar al menos esto antes del final del clip. (Los
# de frase van donde se dijo la frase, que siempre está en el clip; si
# terminan después, el clip espera con su último cuadro.)
FIN_MINIMO = 2.0


def sugeridos_prendidos(cfg):
    return prendido(cfg) and bool((cfg or {}).get("memes_sugeridos", True))


def de_gemini(sugeridos, biblio):
    """Los memes que propuso Gemini, como los de frase: [{en, archivo, nombre,
    frase: "", sugerido, motivo}]. Solo los de la biblioteca, por nombre."""
    por_nombre = {_comparable(m["nombre"]): m for m in biblio or []}
    salida = []
    for s in sugeridos or []:
        meme = por_nombre.get(_comparable(str(s.get("meme") or "")))
        try:
            en = float(s.get("segundo"))
        except (TypeError, ValueError):
            continue
        if meme and en >= 0:
            salida.append({"en": round(en, 3), "archivo": meme["archivo"],
                           "nombre": meme["nombre"], "frase": "", "sugerido": True,
                           "motivo": " ".join(str(s.get("motivo") or "").split())})
    return sorted(salida, key=lambda m: m["en"])[:SUGERIDOS_POR_CLIP]


def etiqueta_estilo(cfg):
    """Lo que se ve en el desplegable de AJUSTES → EDITOR."""
    valor = (cfg or {}).get("memes_estilo")
    valor = ESTILOS_VIEJOS.get(valor, valor)
    return valor if valor in ESTILOS else ESTILO_POR_DEFECTO


def estilo(cfg):
    """«completa» o «recuadro», según lo elegido en AJUSTES → EDITOR."""
    return ESTILOS[etiqueta_estilo(cfg)]


def normalizar(texto):
    """Las palabras sin mayúsculas, signos ni tildes: «¡Cazador, CAZADO!» →
    ["cazador", "cazado"]."""
    texto = unicodedata.normalize("NFD", str(texto or "").lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.findall(r"[a-z0-9ñ]+", texto)


def _es_meme(archivo):
    return (os.path.splitext(archivo)[1].lower() in EXTENSIONES
            and not archivo.startswith("."))


def nombre_limpio(archivo):
    """El nombre sin extensiones, aunque haya dos: con las extensiones
    ocultas de Windows, renombrar a «x.mp4» deja «x.mp4.mp4»."""
    nombre = os.path.basename(str(archivo or "")).strip()
    while os.path.splitext(nombre)[1].lower() in EXTENSIONES:
        nombre = os.path.splitext(nombre)[0].strip()
    return nombre


def _comparable(nombre):
    """Para encontrar el meme de una línea de frases.txt: sin signos,
    mayúsculas, tildes ni extensiones."""
    return tuple(normalizar(nombre_limpio(nombre)))


def carpeta_datos(carpeta=None):
    return os.path.join(carpeta or CARPETA_MEMES, CARPETA_DATOS)


def ruta_frases(carpeta=None):
    return os.path.join(carpeta_datos(carpeta), ARCHIVO_FRASES)


def ruta_etiquetas(carpeta=None):
    return os.path.join(carpeta_datos(carpeta), ARCHIVO_ETIQUETAS)


def mudar_datos(carpeta=None):
    """Lleva frases.txt, etiquetas.txt y sus copias (.bak) de Memes a
    Memes/Datos. Si en Datos ya hay uno, el de afuera queda al lado como
    «.anterior»: no se pierde nada."""
    carpeta = carpeta or CARPETA_MEMES
    for nombre in (ARCHIVO_FRASES, ARCHIVO_ETIQUETAS):
        for sufijo in ("", ".bak"):
            origen = os.path.join(carpeta, nombre + sufijo)
            if not os.path.isfile(origen):
                continue
            try:
                os.makedirs(carpeta_datos(carpeta), exist_ok=True)
                destino = os.path.join(carpeta_datos(carpeta), nombre + sufijo)
                if os.path.exists(destino):
                    # F16: sin pisar un .anterior que ya estuviera.
                    destino += ".anterior"
                    n = 1
                    while os.path.exists(destino):
                        destino, n = f"{destino.rsplit('.anterior', 1)[0]}.anterior{n}", n + 1
                os.replace(origen, destino)
            except OSError:
                pass


def _leer_lineas(carpeta, nombre_archivo):
    """([(clave, texto)], [problemas]) de un archivo «archivo = algo»
    (frases.txt, etiquetas.txt). `clave` es el nombre del archivo del meme en
    minúsculas, como está en la carpeta.

    El meme se puede nombrar con o sin la extensión. Las líneas vacías y las
    que empiezan con # no cuentan. Los problemas son para AJUSTES: una línea
    sin «=», o un meme que no está en la carpeta (se renombró o se borró).
    """
    mudar_datos(carpeta)
    try:
        with open(os.path.join(carpeta_datos(carpeta), nombre_archivo), "rb") as f:
            crudo = f.read()
    except OSError:
        return [], []
    try:
        lineas = crudo.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        # Guardado como ANSI (el Bloc de notas viejo): con una tilde, leerlo
        # como UTF-8 tiraba un error y el clip entero fallaba.
        lineas = crudo.decode("cp1252", errors="replace").splitlines()
    try:
        hay = {_comparable(a): a.lower() for a in sorted(os.listdir(carpeta)) if _es_meme(a)}
    except OSError:
        hay = {}
    pares, problemas = [], []
    for n, linea in enumerate(lineas, 1):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        if "=" not in linea:
            problemas.append(f"línea {n}: falta el «=» entre el meme y lo que sigue")
            continue
        meme, texto = (x.strip() for x in linea.split("=", 1))
        clave = hay.get(_comparable(meme))
        if not clave:
            # Cómo se llaman de verdad, para ver la diferencia de un vistazo.
            nombres = ", ".join(f"«{v}»" for v in list(hay.values())[:3])
            problemas.append(f"línea {n}: «{meme}» no está en la carpeta"
                             + (f" (hay: {nombres})" if nombres else ""))
            continue
        pares.append((clave, texto))
    return pares, problemas


def leer_variantes(carpeta=None):
    """({nombre del meme en minúsculas: [frases]}, [problemas]) de frases.txt."""
    pares, problemas = _leer_lineas(carpeta or CARPETA_MEMES, ARCHIVO_FRASES)
    variantes = {}
    for clave, texto in pares:
        variantes.setdefault(clave, []).extend(f.strip() for f in texto.split(";") if f.strip())
    return variantes, problemas


def leer_etiquetas(carpeta=None):
    """{nombre del meme en minúsculas: etiquetas} de etiquetas.txt: cuándo se
    usa cada meme («humor, euforia, vocabulario fuerte»). Las escribe
    «Buscar memes nuevos» en AJUSTES (pipeline/variantes_memes) o el usuario a mano."""
    pares, _ = _leer_lineas(carpeta or CARPETA_MEMES, ARCHIVO_ETIQUETAS)
    return {clave: " ".join(texto.split()) for clave, texto in pares if texto.strip()}


def biblioteca(carpeta=None):
    """[{archivo, nombre, frases}] de la carpeta. `frases` es una lista de
    listas de palabras ya normalizadas: las del nombre del archivo y las de
    frases.txt."""
    carpeta = carpeta or CARPETA_MEMES
    try:
        archivos = sorted(os.listdir(carpeta))
    except OSError:
        return []
    variantes, _ = leer_variantes(carpeta)
    etiquetas = leer_etiquetas(carpeta)
    salida = []
    for archivo in archivos:
        if not _es_meme(archivo):
            continue
        nombre = nombre_limpio(archivo)
        frases = []
        for f in nombre.split(";") + variantes.get(archivo.lower(), []):
            palabras = normalizar(f)
            if palabras and palabras not in frases:
                frases.append(palabras)
        if frases:
            salida.append({"archivo": os.path.join(carpeta, archivo),
                           "nombre": nombre.split(";")[0].strip(), "frases": frases,
                           "etiquetas": etiquetas.get(archivo.lower(), "")})
    return salida


# Las palabras de relleno: no hacen falta para reconocer la frase dicha en otro
# orden («pero tanta violencia por qué»). Las usa también variantes_memes.
RELLENO = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "lo", "de", "del",
    "al", "a", "y", "e", "o", "que", "ay", "uy", "eh", "ah", "oh", "bueno",
    "che", "pero", "pues", "bah", "en", "con", "por", "para", "se", "me", "te",
    "le", "les", "mi", "tu", "su", "es", "son", "fue", "era", "porque", "como",
    "muy", "tan", "ya", "si", "no", "qu", "cuando", "donde",
}
# Las palabras importantes de la frase, en cualquier orden, dentro de esto.
VENTANA_FLEXIBLE = 3.0


def importantes(frase):
    """Las palabras de la frase que la hacen reconocible."""
    return [p for p in frase if p not in RELLENO]


def parecidas(dicha, de_la_frase):
    """La palabra dicha cuenta como la de la frase: igual o, si las dos son
    largas, apenas distinta («dority» y «dorothy»)."""
    if dicha == de_la_frase:
        return True
    if min(len(dicha), len(de_la_frase)) < LETRAS_PARA_TOLERAR:
        return False
    return difflib.SequenceMatcher(None, dicha, de_la_frase).ratio() >= PARECIDO_MINIMO


def _comun(palabras):
    """1 o 2 palabras cortas («no creo», «a ver»): se dicen todo el tiempo.
    «cazador cazado» no: es propia del meme."""
    return (0 < len(palabras) <= PALABRAS_CORTA
            and all(len(p) < LETRAS_PARA_TOLERAR for p in palabras))


def _suelta(palabras, tokens, k, n):
    """La frase de los tokens k..k+n-1 se dijo aparte: pausa o signo antes y
    después (o es el principio o el final de lo que se dijo)."""
    i, j = tokens[k][1], tokens[k + n - 1][1]
    # Una palabra de Whisper partida («no-creo» dentro de otra) no es suelta.
    if (k > 0 and tokens[k - 1][1] == i) or (k + n < len(tokens) and tokens[k + n][1] == j):
        return False

    def corte(antes, despues):
        if antes is None or despues is None:
            return True
        hueco = float(despues.get("start", 0)) - float(antes.get("end", 0))
        return (hueco >= PAUSA_SUELTA
                or str(antes.get("word", "")).strip().endswith(tuple(CORTA_DESPUES))
                or str(despues.get("word", "")).strip().startswith(tuple(CORTA_ANTES)))
    previa = palabras[i - 1] if i > 0 else None
    siguiente = palabras[j + 1] if j + 1 < len(palabras) else None
    return corte(previa, palabras[i]) and corte(palabras[j], siguiente)


def buscar(palabras, biblio, no_sueltas=None):
    """Dónde se dice cada frase: [{en, archivo, nombre, frase}], con `en` en
    el reloj del original: un poco antes de la primera palabra de la frase
    que coincidió, para que el meme la tape desde el principio.

    En `no_sueltas` quedan las frases cortas que se dijeron dentro de otra
    oración, y por eso no van: [(segundo, frase)]."""
    tokens = []      # (palabra normalizada, índice de la palabra de Whisper)
    for i, p in enumerate(palabras or []):
        for t in normalizar(p.get("word", "")):
            tokens.append((t, i))
    solo = [t for t, _ in tokens]
    encontrados = []
    for meme in biblio:
        for frase in meme["frases"]:
            n = len(frase)
            for k in range(len(solo) - n + 1):
                if all(parecidas(d, f) for d, f in zip(solo[k:k + n], frase)):
                    if _comun(frase) and not _suelta(palabras, tokens, k, n):
                        if no_sueltas is not None:
                            no_sueltas.append((float(palabras[tokens[k][1]].get("start", 0)),
                                               " ".join(solo[k:k + n])))
                        continue
                    desde = k
                    i = tokens[desde][1]
                    en = float(palabras[i].get("start", 0)) - MARGEN_ANTES
                    if i > 0:
                        en = max(en, float(palabras[i - 1].get("end", 0)))
                    # La frase como se dijo, no como está escrita en el meme.
                    encontrados.append({"en": round(max(0.0, en), 3),
                                        "archivo": meme["archivo"],
                                        "nombre": meme["nombre"],
                                        "frase": " ".join(solo[desde:k + n])})
    # En otro orden (07/10): «pero tanta violencia por qué». Las
    # palabras importantes de la frase, todas, en un tramo corto. Las frases
    # cortas y comunes no: esas van solo exactas y sueltas.
    for meme in biblio:
        for frase in meme["frases"]:
            if _comun(frase):
                continue
            claves = importantes(frase)
            if len(claves) < 2:
                continue
            k = 0
            while k < len(solo):
                if not any(parecidas(solo[k], c) for c in claves):
                    k += 1
                    continue
                inicio = float(palabras[tokens[k][1]].get("start", 0))
                usadas, fin = set(), k
                for j in range(k, min(len(solo), k + len(frase) + 3)):
                    if float(palabras[tokens[j][1]].get("start", 0)) - inicio > VENTANA_FLEXIBLE:
                        break
                    for n, c in enumerate(claves):
                        if n not in usadas and parecidas(solo[j], c):
                            usadas.add(n)
                            fin = j
                            break
                    if len(usadas) == len(claves):
                        break
                if len(usadas) < len(claves):
                    k += 1
                    continue
                i = tokens[k][1]
                en = inicio - MARGEN_ANTES
                if i > 0:
                    en = max(en, float(palabras[i - 1].get("end", 0)))
                en = round(max(0.0, en), 3)
                if not any(e["archivo"] == meme["archivo"] and abs(e["en"] - en) < VENTANA_FLEXIBLE
                           for e in encontrados):
                    encontrados.append({"en": en, "archivo": meme["archivo"],
                                        "nombre": meme["nombre"],
                                        "frase": " ".join(solo[k:fin + 1])})
                k = fin + 1
    encontrados.sort(key=lambda m: m["en"])
    return encontrados


def info_del_archivo(ruta):
    """(duración, tiene audio) con ffprobe, o (None, False) si no se pudo."""
    try:
        r = subprocess.run(
            [programa("ffprobe"), "-v", "error", "-show_entries",
             "format=duration:stream=codec_type", "-of", "json", os.path.abspath(ruta)],
            capture_output=True, text=True, cwd=BASE_DIR,
            creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
        datos = json.loads(r.stdout or "{}")
        dur = float((datos.get("format") or {}).get("duration") or 0)
        audio = any(s.get("codec_type") == "audio" for s in datos.get("streams") or [])
        return (dur if dur > 0 else None), audio
    except Exception:
        return None, False


def tamano(ruta):
    """(ancho, alto) del video, o None."""
    try:
        r = subprocess.run(
            [programa("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height", "-of", "csv=p=0:s=x", os.path.abspath(ruta)],
            capture_output=True, text=True, cwd=BASE_DIR,
            creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
        ancho, alto = r.stdout.strip().split("\n")[0].split("x")[:2]
        return int(ancho), int(alto)
    except Exception:
        return None


def elegir(encontrados, cortes, duracion_final, _info=None, avisos=None):
    """Los memes que entran, con las reglas del usuario. `en` pasa al reloj del
    clip ya recortado; se guarda también el del original."""
    from pipeline.edicion import mover_tiempo
    _info = _info or info_del_archivo
    avisos = avisos if avisos is not None else []
    elegidos, usados, medidos = [], set(), {}
    for m in encontrados:
        if len(elegidos) >= MAXIMO:
            break
        en = mover_tiempo(m["en"], cortes or [])
        if en is None:
            continue            # la frase quedó en una parte recortada
        if m["archivo"] in usados:
            continue
        if elegidos:
            anterior = elegidos[-1]
            if en < anterior["en"] + anterior["duracion"]:
                avisos.append(f"«{m['nombre']}» quedaba encima de «{anterior['nombre']}»: "
                              f"lo salteo.")
                continue
            if en - anterior["en"] < SEPARACION:
                avisos.append(f"«{m['nombre']}» quedó a {en - anterior['en']:.0f} s del "
                              f"anterior (mínimo {SEPARACION:.0f}): lo salteo.")
                continue
        if m["archivo"] not in medidos:
            medidos[m["archivo"]] = _info(m["archivo"])
        duracion, audio = medidos[m["archivo"]]
        if not duracion:
            avisos.append(f"«{m['nombre']}»: no pude leer el archivo.")
            continue
        if duracion > DURACION_MAXIMA:
            avisos.append(f"«{m['nombre']}» dura {duracion:.0f} s (más de "
                          f"{DURACION_MAXIMA:.0f}): lo salteo.")
            continue
        usados.add(m["archivo"])
        elegidos.append(dict(m, en=round(en, 3), en_original=m["en"],
                             duracion=round(duracion, 3), audio=bool(audio)))
    return elegidos


def planear(palabras, cortes, duracion_final, cfg, carpeta=None, _info=None,
            avisos=None, no_sueltas=None, sugeridos=None):
    """Los memes de este clip, o [] si están apagados o no hay ninguno. Los
    `sugeridos` por Gemini se suman después de los de frase, si entran."""
    if not prendido(cfg):
        return []
    biblio = biblioteca(carpeta)
    if not biblio:
        return []
    _info = _info or info_del_archivo
    elegidos = elegir(buscar(palabras, biblio, no_sueltas), cortes, duracion_final,
                      _info, avisos)
    if sugeridos and sugeridos_prendidos(cfg):
        elegidos = _sumar_sugeridos(elegidos, de_gemini(sugeridos, biblio), cortes,
                                    _info, avisos if avisos is not None else [],
                                    duracion_final)
    return elegidos


def _sumar_sugeridos(elegidos, sugeridos, cortes, _info, avisos, duracion_final=None):
    """Cada sugerido entra si queda lugar (MAXIMO), no repite archivo y
    deja RESPIRO antes y después de cada otro meme."""
    from pipeline.edicion import mover_tiempo
    elegidos = list(elegidos)
    for m in sugeridos:
        if len(elegidos) >= MAXIMO:
            break
        en = mover_tiempo(m["en"], cortes or [])
        if en is None or any(e["archivo"] == m["archivo"] for e in elegidos):
            continue
        # Un sugerido tiene que caer adentro del clip (07/10: uno
        # después del final congeló la imagen casi dos minutos).
        if duracion_final and en > duracion_final - FIN_MINIMO:
            avisos.append(f"«{m['nombre']}» (sugerido) caía después del final del clip: "
                          f"lo salteo.")
            continue
        duracion, audio = _info(m["archivo"])
        if not duracion or duracion > DURACION_MAXIMA:
            continue
        choca = any(en < e["en"] + e["duracion"] + RESPIRO
                    and e["en"] < en + duracion + RESPIRO for e in elegidos)
        if choca:
            avisos.append(f"«{m['nombre']}» (sugerido) quedaba cerca de otro meme: lo salteo.")
            continue
        elegidos.append(dict(m, en=round(en, 3), en_original=m["en"],
                             duracion=round(duracion, 3), audio=bool(audio)))
    return sorted(elegidos, key=lambda e: e["en"])


def clave(meme):
    """Cómo se nombra un meme para quitarlo desde el preview: «meme@23.40»,
    con el segundo del original, que no cambia aunque se deshaga el recorte."""
    return f"meme@{float(meme.get('en_original', meme.get('en', 0))):.2f}"


def reubicar(memes, cortes, duracion_final):
    """Los memes con su lugar en un clip con otros cortes (al deshacer el
    recorte, cada uno vuelve a donde se dijo la frase)."""
    from pipeline.edicion import mover_tiempo
    salida = []
    for m in memes or []:
        en = mover_tiempo(m.get("en_original", m["en"]), cortes or [])
        if en is None:
            continue
        salida.append(dict(m, en=round(en, 3)))
    return salida


def cuando_suena(memes):
    """[(desde, hasta)] de cada meme en el clip final. Van encima del clip:
    no corren nada."""
    return [(m["en"], m["en"] + m["duracion"]) for m in memes or []]


def duracion_con_memes(duracion_clip, memes):
    """Lo que dura el clip final: el clip, o más si el último meme termina
    después (el clip espera con su último cuadro)."""
    return max([duracion_clip or 0.0] + [b for _, b in cuando_suena(memes)])


def describir(memes):
    lineas = []
    for m in memes or []:
        if m.get("sugerido"):
            por = f" — {m['motivo']}" if m.get("motivo") else ""
            lineas.append(f"😂 Meme sugerido: «{m['nombre']}» en {_hms(m['en'])}{por} "
                          f"({m['duracion']:.0f} s).")
            continue
        lineas.append(f"😂 Meme: «{m['nombre']}» en {_hms(m['en'])}, al decir «{m['frase']}» "
                      f"({m['duracion']:.0f} s).")
    return lineas


def contar(carpeta=None):
    """(memes, frases) de la biblioteca, para AJUSTES."""
    biblio = biblioteca(carpeta)
    return len(biblio), sum(len(m["frases"]) for m in biblio)


def _hms(segundos):
    m, s = divmod(int(round(segundos)), 60)
    return f"{m}:{s:02d}"
