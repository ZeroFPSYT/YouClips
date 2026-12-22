# -*- coding: utf-8 -*-
"""Gemini mira el clip antes de que se escriban los títulos.

Fase 1 de lo acordado con el usuario:
  · QUÉ JUEGO ES, por la imagen y por lo que se dice. Si no es el que se fijó,
    los títulos se escriben con el que se ve —del juego depende todo el
    contexto que recibe la IA— y el preview avisa, con un botón para volver al
    fijado si Gemini se equivocó.
  · QUÉ PASA EN EL CLIP, en dos o tres oraciones concretas, para que el título
    nombre lo que se ve y no solo lo que se dice.
  · SI SE FILTRA ALGO SENSIBLE: desnudos, datos personales, notificaciones con
    nombres. Queda como aviso en el preview, con el segundo exacto.

Se le manda una copia liviana del clip (480 px de alto, 2 cuadros por
segundo, audio mono): entra en un solo pedido, sin subir archivos, y gasta
pocos tokens. Una llamada por clip.

Qué modelo: se le pide a Gemini la lista de los que la key puede usar y se
elige el mejor Flash de PREFERIDOS. Si uno responde que no existe o que no
está en el plan gratis o se quedó sin cupo, se prueba el siguiente (el cupo
gratis es por modelo); cada modelo, con todas las keys antes de bajar. Nunca
lanza: si no puede mirar, devuelve por qué, y el clip sigue como siempre.

Si en AJUSTES → IA se eligió un modelo de Gemini (pipeline/ia/usos.py), se
prueba primero ese, con su esfuerzo; si falla y el respaldo está prendido,
sigue como siempre.
"""
import os
import re
import json
import math
import base64
import difflib
import subprocess

from shared import diagnostico

from shared.paths import programa, BASE_DIR, IDLE_PRIORITY_CLASS, SIN_VENTANA
from shared.protocol import sin_etiquetas

URL = "https://generativelanguage.googleapis.com/v1beta"

# En orden de preferencia. Los que la key no tenga se saltean solos.
PREFERIDOS = [
    "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash",
    "gemini-3-flash", "gemini-3-flash-preview", "gemini-2.5-flash",
    "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite",
]

TIPOS = ("juego", "reaccion", "charla", "otro")
from pipeline.generos import GENEROS
MUSICAS = ("ninguna", "suave", "intensa")
# Un corte más corto que esto no vale la pena; un clip que queda más corto
# que esto no se recorta.
CORTE_MINIMO = 1.5
DURACION_MINIMA_RECORTADO = 10.0

# Por debajo de esta confianza no se cambia el juego fijado: solo se avisa.
CONFIANZA_PARA_CAMBIAR = 0.7
# Un pedido con video en línea no puede pasar de ~20 MB.
MAXIMO_EN_LINEA = 18 * 1024 * 1024

_modelos_cache = {}


def _encabezado(key):
    """La key va en el encabezado, no en la URL: las nuevas de Google (las
    que empiezan con "AQ.") no funcionan como ?key=, y las viejas sí andan
    así también."""
    return {"x-goog-api-key": key}


# ------------------------------------------------------------ el video

def hacer_copia_liviana(video_path, salida):
    """480 px de alto, 2 cuadros por segundo, audio mono. None si no sale."""
    try:
        subprocess.run(
            [programa("ffmpeg"), "-y", "-v", "error", "-i", os.path.abspath(video_path),
             "-vf", "scale=-2:480,fps=2", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "32", "-c:a", "aac", "-ac", "1", "-b:a", "48k",
             os.path.abspath(salida)],
            check=True, capture_output=True, cwd=BASE_DIR,
            creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
        return salida if os.path.exists(salida) else None
    except Exception:
        # ffmpeg crea el archivo apenas arranca: cortado, quedaba a medias.
        try:
            os.remove(salida)
        except OSError:
            pass
        return None


# ------------------------------------------------------------ el pedido

def prompt_analisis(transcripcion="", opciones=None, maximo=None, clips=None, memes=None):
    """El pedido. Con la transcripción de Whisper, también se le pide que
    marque dónde escuchó otra cosa (fase 2, en prueba). Con `opciones` (los
    nombres del juego que estaba abierto en la PC del juego), elige entre
    esos: así reconoce juegos que todavía no conoce. Con `clips` (dónde
    empieza cada uno, en un Multiclips), que recorte dentro de cada clip."""
    bloque = ""
    if opciones:
        lista = ", ".join(f"«{o}»" for o in opciones)
        bloque = (f"\nEN LA PC ESTABA ABIERTO un juego que es uno de estos: {lista}. "
                  f"Si lo que ves es uno de ellos, en JUEGO poné ese nombre EXACTO "
                  f"(elegí por el HUD, el modo y el mapa). Si claramente es otra "
                  f"cosa (por ejemplo, un video en el navegador), decí lo que ves.\n")
    tope = (_PROMPT_TOPE.format(segundos=int(maximo)) if maximo else "")
    if clips and len(clips) > 1:
        tope += _PROMPT_MULTICLIPS.format(
            n=len(clips), inicios=", ".join(f"{i}) segundo {round(c)}"
                                            for i, c in enumerate(clips, 1)))
    formato = _FORMATO
    extra = ""
    if memes:
        from pipeline.memes import SUGERIDOS_POR_CLIP
        lineas = []
        for m in memes[:80]:
            nombre, etiquetas = (m if isinstance(m, (tuple, list)) else (m, ""))
            lineas.append(f"   - «{nombre}»" + (f": {etiquetas}" if etiquetas else ""))
        extra = _PROMPT_MEMES.format(lista="\n".join(lineas), maximo=SUGERIDOS_POR_CLIP)
        formato = _FORMATO[:-1] + _FORMATO_MEMES + "}"
    return (_PROMPT + bloque + _PROMPT_SOMBRA + tope + _PROMPT_GANCHO
            + (_PROMPT_SUBTITULOS.format(texto=transcripcion[:3000])
               if transcripcion else "")
            + extra + "\nRespondé SOLO con este JSON:" + formato)


_PROMPT = """Sos el editor de un canal de clips de videojuegos. Mirá y escuchá
este clip y respondé SOLO con JSON.

TODOS LOS TIEMPOS van en segundos desde el inicio del clip, como número:
un minuto y diez segundos es 70 (o 70.5), NUNCA "1:10", 110 ni 1.10.

1. JUEGO: qué videojuego es. Fijate en la interfaz (HUD, menús, tipografía),
   los personajes, los mapas y lo que se dice en voz alta. Usá el nombre
   oficial y completo. Si no hay forma de saberlo, dejalo vacío.
   En SAGA poné la serie a la que pertenece ("Call of Duty", "Battlefield").
   Puede ser una entrega nueva o una beta que todavía no conocés: si no estás
   seguro de cuál entrega es, decí igual la saga y bajá la confianza.
2. TIPO de clip:
   - "juego": el jugador está jugando.
   - "reaccion": mira y comenta algo que no juega él (un tráiler, un video,
     un stream, una noticia). En SOBRE_QUE decí qué mira ("tráiler de X").
   - "charla": habla con la cámara o con el chat y el juego no es lo central.
   - "otro".
3. DESCRIPCION: qué pasa en el clip, en dos o tres oraciones concretas en
   español: qué hace el jugador, contra qué o quién, cómo termina. Nada de
   adjetivos vacíos. El jugador habla en broma todo el tiempo: apodos y
   chicanas al rival ("cachorro", "perrito", "bebé"), exageraciones e
   insultos de juego NO son literales. Describí lo que se ve en pantalla, no
   lo que dice como si pasara de verdad (si le dice "cachorro" a un enemigo,
   no hay ningún perro).
4. SENSIBLE: todo lo que no conviene publicar y aparezca aunque sea de fondo
   o un instante, con el segundo en que aparece:
   - desnudos o contenido sexual → tipo "desnudo"
   - datos personales: nombres reales, direcciones, teléfonos, mails →
     "datos_personales"
   - PRIVACIDAD DE LA PC: pestañas del navegador y sus títulos, títulos de
     ventanas, la barra de tareas o el escritorio, búsquedas escritas,
     nombres de usuario o de servidores de Discord y de otras apps, chats,
     mensajes y notificaciones → "privacidad"
   - cualquier otra cosa que no convenga mostrar → "otro"
   El overlay del streamer con su propio nombre de canal (por ejemplo el
   marco de la cámara) es parte del diseño: eso NO se avisa.
   Si no hay nada, lista vacía.
4b. GENERO del juego, uno de estos: """ + ", ".join(GENEROS) + """.
   Si no es un juego (charla, reacción a algo que no es un juego), "Otro".
"""

# Fase 2: lo que se calcula y se muestra, pero todavía no se aplica. El usuario
# dice en el preview si estuvo bien; con eso se decide si se activa.
_PROMPT_SOMBRA = """
5. CORTAR: las partes del clip que sobran porque no pasa nada (esperar,
   caminar sin rumbo, menús, cargas, silencios largos sin acción ni charla
   interesante). Solo si cortarlas mejora el clip; si todo aporta, lista vacía.
   Nunca cortes el momento clave ni su reacción.
6. MUSICA: si al clip le conviene música de fondo agregada. Al canal le
   gusta que los shooters y la acción tengan música que sume adrenalina.
   - "intensa" en shooters y acción, AUNQUE se escuchen disparos, explosiones
     o el audio del juego: eso son efectos, no música;
   - "suave" si es charla tranquila o exploración;
   - "ninguna" solo si el juego tiene música propia fuerte sonando, o si el
     jugador está diciendo algo importante que la música taparía.
"""

# El gancho (AJUSTES → EDITOR): el segundo del momento más fuerte, que se
# muestra al principio del clip.
_PROMPT_GANCHO = """
5b. GANCHO: el momento más impactante del clip (la kill, la jugada, el grito,
   el remate del chiste), de 2 a 4 segundos: DESDE un poco antes y HASTA que
   se ve el resultado y la reacción, para que se entienda solo. Tiene que
   estar en una parte que NO marcaste en CORTAR: se muestra al principio y
   después se tiene que ver en el clip. Si no hay uno claro, null.
"""

# Multiclips (decisión del usuario, 05/10): el video son varios clips unidos.
# Se recorta dentro de cada uno; uno entero sale solo si no queda otra.
_PROMPT_MULTICLIPS = """
   ESTE VIDEO SON {n} CLIPS UNIDOS, uno detrás del otro. Empiezan en: {inicios}.
   Los {n} son buenos: NO saques ninguno entero. En CORTAR marcá, dentro de
   cada clip, los tiempos sin acción en pantalla: cuando solo camina por el
   mapa sin correr, cuando ve a un enemigo mucho tiempo y no dispara,
   cargas, pantallas negras o menús. Dejá la acción, los disparos, las
   reacciones y lo justo para entender cada jugada. Con eso tiene que entrar
   en la duración; solo si los {n} están llenos de acción y sigue sin
   entrar, sacá el clip menos intenso.
"""

# La duración máxima de AJUSTES → EDITOR: si sobra, que elija Gemini qué
# más sacar. Lo que siga sobrando lo saca pipeline/edicion.py del principio.
_PROMPT_TOPE = """
   El clip publicado puede durar como mucho {segundos} segundos. Si después
   de sacar lo que sobra sigue durando más, marcá también en CORTAR lo menos
   interesante hasta que entre, sin tocar el momento clave ni su reacción.
"""

_PROMPT_SUBTITULOS = """
7. SUBTITULOS: esta es la transcripción automática del audio. Marcá solo las
   palabras que se escuchan claramente distinto de lo escrito (no corrijas
   puntuación ni muletillas):
   \"\"\"{texto}\"\"\"
"""

# Memes sugeridos por YouClips (AJUSTES → EDITOR, debajo de Memes).
_PROMPT_MEMES = """
8. MEMES: el canal tiene estos memes (videos cortos de humor), con cuándo
   se usa cada uno:
{lista}
   Si en algún momento uno encaja muy bien aunque nadie diga su frase (una
   muerte ridícula, un fail, una jugada épica, una reacción exagerada), o
   si el jugador dice algo con el MISMO SENTIDO que un meme aunque con otras
   palabras, proponelo con el segundo donde tiene que aparecer: justo
   después de lo que pasa o se dice. Respetá cuándo se usa cada uno. Como
   mucho {maximo}, y solo si encajan de verdad; si ninguno, lista vacía. Usá
   el nombre EXACTO de la lista. Nunca en una parte que marcaste en CORTAR.
"""

_FORMATO_MEMES = """,
 "memes": [{"segundo": 42, "meme": "nombre exacto de la lista", "motivo": "por qué encaja"}]"""

_FORMATO = """
{"juego": "nombre oficial o vacío",
 "saga": "la serie a la que pertenece, o vacío",
 "confianza": 0.0,
 "pistas": "qué te hizo reconocerlo",
 "tipo": "juego|reaccion|charla|otro",
 "genero": "uno de la lista",
 "sobre_que": "si es reacción, qué mira; si no, vacío",
 "descripcion": "...",
 "sensible": [{"segundo": 12, "tipo": "desnudo|datos_personales|privacidad|otro",
               "detalle": "qué se ve"}],
 "cortar": [{"desde": 0.0, "hasta": 8.5, "motivo": "espera sin acción"}],
 "gancho": {"desde": 22.0, "hasta": 25.0},
 "musica": {"sugerida": "ninguna|suave|intensa", "juego_tiene_musica": false,
            "motivo": "..."},
 "subtitulos": [{"segundo": 14, "escrito": "palabra transcripta",
                 "se_escucha": "lo que se escucha"}]}"""


def _cuerpo(video_b64, prompt):
    seguridad = [{"category": c, "threshold": "BLOCK_NONE"} for c in (
        "HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH",
        "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT")]
    return {
        "contents": [{"role": "user", "parts": [
            {"inlineData": {"mimeType": "video/mp4", "data": video_b64}},
            {"text": prompt},
        ]}],
        # Sin temperature: desde Gemini 3.6 se ignora y Google avisa que en los
        # modelos que vienen da error 400 (10/10).
        "generationConfig": {"responseMimeType": "application/json"},
        # Tiene que poder describir lo sensible para avisarlo: con los filtros
        # de fábrica, justo esos clips volvían sin respuesta.
        "safetySettings": seguridad,
    }


def modelos_disponibles(key, _get=None):
    """Los modelos de PREFERIDOS que esta key puede usar, en ese orden.

    Si no se puede preguntar, se devuelve PREFERIDOS entero: los que no
    existan fallan con 404 y se saltean.
    """
    if key in _modelos_cache:
        return _modelos_cache[key]
    import requests
    _get = _get or requests.get
    try:
        r = _get(f"{URL}/models", headers=_encabezado(key),
                 params={"pageSize": 200}, timeout=15)
        if r.status_code != 200:
            return list(PREFERIDOS)
        nombres = {m.get("name", "").replace("models/", "")
                   for m in (r.json() or {}).get("models", [])
                   if "generateContent" in (m.get("supportedGenerationMethods") or [])}
    except Exception:
        return list(PREFERIDOS)
    elegidos = [m for m in PREFERIDOS if m in nombres]
    # Uno más nuevo que no esté en la lista: un Flash que no es lite.
    otros = sorted((n for n in nombres if re.fullmatch(r"gemini-[\d.]+-flash", n)
                    and n not in elegidos), reverse=True)
    lista = otros[:1] + elegidos if otros and not elegidos else elegidos + otros
    lista = lista or list(PREFERIDOS)
    _modelos_cache[key] = lista
    return lista


def _texto_de(respuesta):
    """El texto de la respuesta, sin las partes de razonamiento."""
    if not isinstance(respuesta, dict):
        return ""
    cands = respuesta.get("candidates") or []
    if not isinstance(cands, list) or not cands or not isinstance(cands[0], dict):
        return ""
    contenido = cands[0].get("content") or {}
    partes = contenido.get("parts") or [] if isinstance(contenido, dict) else []
    return "".join(str(p.get("text") or "") for p in partes
                   if isinstance(p, dict) and not p.get("thought"))


def interpretar_json(texto):
    """El objeto JSON de una respuesta, aunque venga entre ``` o con texto
    alrededor. None si no hay uno."""
    m = re.search(r"\{.*\}", texto or "", re.DOTALL)
    if not m:
        return None
    try:
        datos = json.loads(m.group(0))
    except Exception:
        return None
    return datos if isinstance(datos, dict) else None


def _segundos(valor):
    """Un tiempo de Gemini: número, o «1:10» (que es 70). None si no se entiende."""
    if isinstance(valor, str) and ":" in valor:
        try:
            partes = [float(x) for x in valor.strip().split(":")]
        except ValueError:
            return None
        total = 0.0
        for x in partes:
            total = total * 60 + x
        return total if math.isfinite(total) and total >= 0 else None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    # F12 (15/11): «inf» o «nan» tiraban el clip más adelante.
    return numero if math.isfinite(numero) and numero >= 0 else None


def interpretar(texto):
    datos = interpretar_json(texto)
    if datos is None:
        return None
    try:
        confianza = float(datos.get("confianza") or 0)
    except (TypeError, ValueError):
        confianza = 0.0
    sensibles = []
    for s in datos.get("sensible") or []:
        if not isinstance(s, dict):
            continue
        segundo = max(0.0, _segundos(s.get("segundo")) or 0.0)
        detalle = " ".join(str(s.get("detalle") or "").split())
        if detalle:
            sensibles.append({"segundo": segundo,
                              "tipo": str(s.get("tipo") or "otro"),
                              "detalle": detalle})
    cortar = []
    for c in datos.get("cortar") or []:
        if not isinstance(c, dict):
            continue
        desde, hasta = _segundos(c.get("desde")), _segundos(c.get("hasta"))
        if desde is None or hasta is None:
            continue
        if hasta > desde >= 0:
            cortar.append({"desde": desde, "hasta": hasta,
                           "motivo": " ".join(str(c.get("motivo") or "").split())})
    gancho = datos.get("gancho")
    if isinstance(gancho, dict):
        gancho = {"desde": _segundos(gancho.get("desde")), "hasta": _segundos(gancho.get("hasta"))}
        if None in gancho.values() or not gancho["hasta"] > gancho["desde"] >= 0:
            gancho = None
    else:
        gancho = _segundos(gancho)
        gancho = gancho if gancho is not None and gancho >= 0 else None
    try:
        puntaje = max(1, min(10, int(round(float(datos.get("puntaje"))))))
    except (TypeError, ValueError):
        puntaje = None
    mejor = datos.get("mejor_tramo") if isinstance(datos.get("mejor_tramo"), dict) else {}
    mejor = {"desde": _segundos(mejor.get("desde")), "hasta": _segundos(mejor.get("hasta"))}
    if None in mejor.values() or not mejor["hasta"] > mejor["desde"] >= 0:
        mejor = None
    musica = datos.get("musica") if isinstance(datos.get("musica"), dict) else {}
    sugerida = str(musica.get("sugerida") or "").strip().lower()
    musica = {"sugerida": sugerida if sugerida in MUSICAS else "",
              "juego_tiene_musica": bool(musica.get("juego_tiene_musica")),
              "motivo": " ".join(str(musica.get("motivo") or "").split())}
    subtitulos = []
    for d in datos.get("subtitulos") or []:
        if not isinstance(d, dict):
            continue
        escrito = " ".join(str(d.get("escrito") or "").split())
        oido = " ".join(str(d.get("se_escucha") or "").split())
        if escrito and oido and escrito.lower() != oido.lower():
            segundo = max(0.0, _segundos(d.get("segundo")) or 0.0)
            subtitulos.append({"segundo": segundo, "escrito": escrito,
                               "se_escucha": oido})
    memes_sugeridos = []
    for d in datos.get("memes") or []:
        if not isinstance(d, dict):
            continue
        segundo = _segundos(d.get("segundo"))
        nombre = " ".join(str(d.get("meme") or "").split())
        if segundo is not None and segundo >= 0 and nombre:
            memes_sugeridos.append({"segundo": segundo, "meme": nombre,
                                    "motivo": " ".join(str(d.get("motivo") or "").split())})
    from pipeline import generos
    genero = str(datos.get("genero") or datos.get("categoria") or "").strip()
    genero = generos.normalizar(genero) if genero else ""
    tipo = str(datos.get("tipo") or "").strip().lower()
    tipo = {"reacción": "reaccion"}.get(tipo, tipo)
    if tipo not in TIPOS:
        tipo = ""
    # Nada de lo que escribe Gemini lleva «<» ni «>»: va a carteles del
    # launcher, que los leerían como etiquetas (shared/protocol.py).
    return sin_etiquetas({
        "juego": " ".join(str(datos.get("juego") or "").split()),
        "saga": " ".join(str(datos.get("saga") or "").split()),
        "tipo": tipo,
        "genero": genero,
        "sobre_que": " ".join(str(datos.get("sobre_que") or "").split()),
        "confianza": max(0.0, min(1.0, confianza)),
        "pistas": " ".join(str(datos.get("pistas") or "").split()),
        "descripcion": " ".join(str(datos.get("descripcion") or "").split()),
        "sensible": sensibles,
        "cortar": cortar,
        "gancho": gancho,
        "puntaje": puntaje,
        "mejor_tramo": mejor,
        "musica": musica,
        "subtitulos": subtitulos,
        "memes_sugeridos": memes_sugeridos,
    })


def _reloj(v):
    """110 → 70: un «1:10» escrito sin los dos puntos. None si no puede ser."""
    if v is None or v < 100:
        return None
    minutos = int(v // 100)
    resto = v - minutos * 100
    return minutos * 60 + resto if resto < 60 else None


def _tiempos(a):
    """(dónde está, clave) de cada tiempo del análisis, para leerlos y cambiarlos."""
    lugares = [(s, "segundo") for s in a.get("sensible") or []]
    lugares += [(c, k) for c in a.get("cortar") or [] for k in ("desde", "hasta")]
    lugares += [(d, "segundo") for d in a.get("subtitulos") or []]
    lugares += [(d, "segundo") for d in a.get("memes_sugeridos") or []]
    for clave in ("gancho", "mejor_tramo"):
        if isinstance(a.get(clave), dict):
            lugares += [(a[clave], "desde"), (a[clave], "hasta")]
        elif isinstance(a.get(clave), (int, float)):
            lugares.append((a, clave))
    return lugares


def _minutos(v):
    """0.54 → 54, 1.49 → 109: minutos y segundos escritos con un punto.
    None si no puede ser (los «segundos» pasan de 59)."""
    if not isinstance(v, (int, float)) or v < 0 or v >= 60:
        return None
    minutos = int(v)
    segundos = round((v - minutos) * 100, 2)
    return minutos * 60 + segundos if segundos < 60 else None


def _minutos_con_punto(a, duracion):
    """Otro reloj de Gemini (05/10, un Multiclips de 3:44): cortes como
    {0.54, 0.57} y {1.54, 2.48}, minutos con un punto. Tomados como segundos,
    eran cortes de centésimas que no cortaban nada, y la duración máxima se
    llevaba el primer clip entero. Se nota porque un corte (o el gancho) de
    menos de un segundo no tiene sentido. Se arreglan esos rangos; devuelve
    cuántos."""
    if duracion <= 60:
        return 0
    rangos = [c for c in a.get("cortar") or [] if isinstance(c, dict)]
    rangos += [a[k] for k in ("gancho", "mejor_tramo") if isinstance(a.get(k), dict)]
    arreglados = 0
    for r in rangos:
        desde, hasta = r.get("desde"), r.get("hasta")
        if not isinstance(desde, (int, float)) or not isinstance(hasta, (int, float)):
            continue
        if not 0 <= hasta - desde < 1.0:
            continue
        m_desde, m_hasta = _minutos(desde), _minutos(hasta)
        if (m_desde is None or m_hasta is None or m_hasta - m_desde < 1.0
                or m_hasta > duracion + 0.5):
            continue
        r["desde"], r["hasta"] = round(m_desde, 3), round(m_hasta, 3)
        arreglados += 1
    if arreglados:
        from shared import diagnostico
        diagnostico.anotar(f"Gemini dio {arreglados} rango(s) en minutos con punto: corregidos.")
    return arreglados


def _cortes_en_reloj(a, valores, palabras):
    """¿Los cortes están escritos como reloj (1:03–1:40 → 103–140)? Pasaba
    sin avisar si ningún tiempo era imposible y no había palabras para
    corregir (21/12: cortes largos y en otro lado). Tienen que darse las dos:
      · ningún número que un reloj no escribe (75 o 169 son segundos);
      · como reloj, los cortes caen donde casi no se habla, y como segundos
        se llevan bastante charla."""
    if not any(v >= 100 for v in valores):
        return False
    if any(60 <= v < 100 or (v >= 100 and _reloj(v) is None) for v in valores):
        return False

    def habladas(pasar):
        rangos = [(pasar(c["desde"]), pasar(c["hasta"])) for c in a.get("cortar") or []]
        return sum(any(d <= p.get("start", 0) < h for d, h in rangos) for p in palabras)
    como_segundos = habladas(lambda v: v)
    como_reloj = habladas(lambda v: v if v < 100 else _reloj(v))
    return como_segundos >= 8 and como_reloj * 3 <= como_segundos


def corregir_reloj(analisis, duracion, palabras=None):
    """Arregla los tiempos que Gemini escribe como reloj sin los dos puntos.

    En clips de más de un minuto, a veces pone 1:10 como «110» (04/10:
    la corrección de «naiper» en el 110 no se encontraba, porque estaba en
    el 70, y el gancho caía «fuera del clip»). Se nota porque hay tiempos
    imposibles (más que lo que dura el clip) o porque las palabras que
    marca para corregir están donde dice el reloj y no donde dice el número.
    Entonces se pasan todos: 110 → 70, 145.5 → 105.5.
    """
    if not (analisis or {}).get("ok") or not duracion:
        return analisis
    a = json.loads(json.dumps(analisis))
    con_punto = _minutos_con_punto(a, duracion)
    lugares = _tiempos(a)
    valores = [d[k] for d, k in lugares if isinstance(d.get(k), (int, float))]
    imposibles = [v for v in valores if v > duracion + 0.5]
    es_reloj = bool(imposibles) and all(
        _reloj(v) is not None and _reloj(v) <= duracion + 0.5 for v in imposibles)
    if not imposibles and palabras:
        # Sin tiempos imposibles: lo dicen las palabras a corregir.
        texto = [(re.sub(r"\W", "", str(p.get("word", "")).lower()), p.get("start", 0))
                 for p in palabras]
        votos = 0
        for d in a.get("subtitulos") or []:
            primera = re.sub(r"\W", "", str(d.get("escrito", "")).split()[0].lower()) \
                if d.get("escrito") else ""
            dondes = [t for w, t in texto if w and w == primera]
            convertido = _reloj(d.get("segundo"))
            if not dondes or convertido is None:
                continue
            cerca = min(abs(t - d["segundo"]) for t in dondes)
            cerca_reloj = min(abs(t - convertido) for t in dondes)
            votos += 1 if cerca_reloj < 1.5 <= cerca else -1 if cerca < 1.5 else 0
        es_reloj = votos > 0 or (votos == 0 and _cortes_en_reloj(a, valores, palabras))
    if not es_reloj:
        return a if con_punto else analisis
    for d, k in lugares:
        if isinstance(d.get(k), (int, float)) and _reloj(d[k]) is not None:
            d[k] = round(_reloj(d[k]), 3)
    from shared import diagnostico
    diagnostico.anotar(f"Gemini dio los tiempos como reloj: corregidos "
                       f"({', '.join(f'{v:g}' for v in valores[:6])}…)")
    return a


class Reloj:
    """Una línea de avance mientras se espera algo que no avisa (preparar la
    copia, la respuesta de Gemini): «👁️ Mirando el clip · 1:05 · intento 2».
    Va con MARCA_PROGRESO: el launcher la actualiza en el mismo lugar. Así
    un clip largo no parece trabado (06/10)."""

    CADA = 5.0

    def __init__(self, texto, cada=None):
        import threading
        import time
        self._time = time
        self.texto = texto
        self.cada = cada or self.CADA
        self.desde = time.time()
        self._fin = threading.Event()
        self._hilo = threading.Thread(target=self._andar, daemon=True)

    def _linea(self):
        from shared.protocol import MARCA_PROGRESO
        s = int(self._time.time() - self.desde)
        print(f"{MARCA_PROGRESO}👁️ {self.texto} · {s // 60}:{s % 60:02d}", flush=True)

    def _andar(self):
        while not self._fin.wait(self.cada):
            self._linea()

    def __enter__(self):
        self._linea()
        self._hilo.start()
        return self

    def __exit__(self, *a):
        self._fin.set()
        self._hilo.join(timeout=1)
        self._linea()


def analizar(video_path, keys, carpeta_temp=None, _post=None, _get=None,
             _copiar=None, transcripcion="", opciones=None, maximo=None, clips=None,
             avisar=False, memes=None, eleccion=None, respaldo=True, keys_elegida=None):
    """Mira el clip. Devuelve un dict con `ok`; si no, `error` dice por qué.

    Con `ok`: juego, confianza, pistas, descripcion, sensible y modelo. Si
    Gemini se niega a mirarlo (filtro de contenido), `bloqueado` lo dice: eso
    solo ya es un aviso para el preview.
    """
    if not keys and not (eleccion and keys_elegida):
        return {"ok": False, "error": diagnostico.motivo([])}
    _copiar = _copiar or hacer_copia_liviana
    carpeta_temp = carpeta_temp or os.path.dirname(os.path.abspath(video_path))
    copia = os.path.join(carpeta_temp, "vision_" + os.path.splitext(
        os.path.basename(video_path))[0] + ".mp4")
    if avisar:
        with Reloj("Preparando el clip para mirarlo"):
            liviano = _copiar(video_path, copia)
    else:
        liviano = _copiar(video_path, copia)
    if not liviano:
        return {"ok": False, "error": "no se pudo preparar el clip para mirarlo"}
    try:
        with open(liviano, "rb") as f:
            datos = f.read()
    except Exception as e:
        return {"ok": False, "error": f"no se pudo leer la copia ({e})"}
    finally:
        try:
            os.remove(liviano)
        except Exception:
            pass
    if len(datos) > MAXIMO_EN_LINEA:
        return {"ok": False, "error": "el clip es demasiado largo para mirarlo entero"}
    cuerpo = _cuerpo(base64.b64encode(datos).decode("ascii"),
                     prompt_analisis(transcripcion, opciones, maximo, clips, memes))

    def leer(respuesta, modelo):
        bloqueo = (respuesta.get("promptFeedback") or {}).get("blockReason")
        cands = respuesta.get("candidates") or []
        fin = cands[0].get("finishReason") if cands else None
        if bloqueo or fin in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST"):
            return {"ok": True, "bloqueado": bloqueo or fin, "modelo": modelo,
                    "juego": "", "confianza": 0.0, "pistas": "",
                    "descripcion": "", "sensible": []}
        resultado = interpretar(_texto_de(respuesta))
        return None if resultado is None else dict(resultado, ok=True, modelo=modelo)

    # Primero el modelo elegido, solo (con sus keys: las de Gemini o las de
    # Vertex AI); después, si se puede, los de siempre.
    pasadas = []
    if eleccion:
        from pipeline.ia.proveedores import PROVEEDORES
        elegido = dict(cuerpo)
        if eleccion.get("esfuerzo"):
            elegido["generationConfig"] = dict(cuerpo["generationConfig"], thinkingConfig={
                "thinkingLevel": eleccion["esfuerzo"]})
        base = (URL if eleccion.get("proveedor", "gemini") == "gemini"
                else PROVEEDORES[eleccion["proveedor"]]["base"])
        pasadas.append((keys_elegida or keys, elegido, base, [eleccion["modelo"]]))
    if (not eleccion or respaldo) and keys:
        pasadas.append((keys, cuerpo, URL, None))

    def mirar(al_intentar=None):
        errores = []
        for ks, c, base, modelos in pasadas:
            resultado, e = pedir(ks, c, leer, url=base, modelos=modelos, _post=_post,
                                 _get=_get, al_intentar=al_intentar)
            if resultado:
                return resultado, errores + e
            errores += e
        return None, errores

    if not avisar:
        resultado, errores = mirar()
        return resultado or {"ok": False, "error": _motivo(errores)}
    with Reloj("Mirando el clip") as reloj:
        def intento(n):
            reloj.texto = "Mirando el clip" + (f" · intento {n}" if n > 1 else "")
        resultado, errores = mirar(intento)
    return resultado or {"ok": False, "error": _motivo(errores)}


def pedir(keys, cuerpo, leer, orden=None, _post=None, _get=None, timeout=180,
          al_intentar=None, url=URL, modelos=None):
    """Manda `cuerpo` al mejor modelo que tenga cupo. (resultado, errores).

    En el plan gratis el cupo es POR MODELO: que el mejor Flash esté sin cupo
    no quiere decir que los demás lo estén. Por eso se recorre modelo por
    modelo, y cada modelo con todas las keys, antes de bajar al siguiente:
      · 429 (sin cupo) → la misma key con el modelo siguiente sigue sirviendo
      · 404/400 → ese modelo no existe para esa key
      · 401/403 → esa key no sirve para nada
    `leer(respuesta, modelo)` devuelve el resultado, o None si vino sin el
    formato pedido (se prueba el siguiente). `orden(lista)` reordena los
    modelos de cada key (el juez usa primero los baratos). `url` y `modelos`
    sirven para Vertex AI, que habla igual pero no lista modelos.
    """
    import requests
    _post = _post or requests.post
    listas = {}
    for key in keys:
        lista = list(modelos) if modelos else modelos_disponibles(key, _get=_get)
        listas[key] = list(orden(lista) if orden else lista)
    errores, muertas, probados = [], set(), set()
    for rango in range(max((len(l) for l in listas.values()), default=0)):
        for key in keys:
            if key in muertas or rango >= len(listas[key]):
                continue
            modelo = listas[key][rango]
            if (key, modelo) in probados:
                continue
            probados.add((key, modelo))
            n = keys.index(key) + 1
            if al_intentar:
                al_intentar(len(probados))
            try:
                r = _post(f"{url}/models/{modelo}:generateContent",
                          headers=_encabezado(key), json=cuerpo, timeout=timeout)
            except Exception as e:
                diagnostico.anotar(f"Gemini key {n} con {modelo}: sin conexión ({e})")
                errores.append("red")
                muertas.add(key)
                continue
            if r.status_code == 200:
                # F13 (15/11): un 200 que no es JSON, o que no es lo esperado,
                # tiraba el clip; analizar() promete no lanzar nunca.
                try:
                    cuerpo_r = r.json()
                    resultado = leer(cuerpo_r if isinstance(cuerpo_r, dict) else {}, modelo)
                except Exception:
                    resultado = None
                if resultado is not None:
                    diagnostico.anotar(f"Gemini key {n} con {modelo}: respondió")
                    return resultado, errores
                diagnostico.anotar(f"Gemini key {n} con {modelo}: sin el formato pedido")
                errores.append("formato")
                continue
            diagnostico.anotar(f"Gemini key {n} con {modelo}: {r.status_code}")
            errores.append(r.status_code)
            if r.status_code in (401, 403):
                muertas.add(key)
    return None, errores


def _motivo(errores):
    # Sin nombrar a la IA: el detalle queda en youclips.log.
    if not errores:
        diagnostico.anotar("Gemini: ningún modelo para probar")
        return "no se pudo consultar (AJUSTES → IA)"
    return diagnostico.motivo(errores, "Gemini")


# ------------------------------------------------------- el recorte

def ordenar_cortes(cortes, duracion):
    """Los cortes que se sostienen: dentro del clip, sin superponerse, de al
    menos CORTE_MINIMO, y sin dejar un clip de menos de
    DURACION_MINIMA_RECORTADO. Lista vacía si no queda nada que valga."""
    if not duracion:
        return []
    limpios = []
    for c in sorted(cortes or [], key=lambda c: c["desde"]):
        desde = max(0.0, c["desde"])
        hasta = min(float(duracion), c["hasta"])
        if hasta - desde < CORTE_MINIMO:
            continue
        if limpios and desde <= limpios[-1]["hasta"]:
            limpios[-1]["hasta"] = max(limpios[-1]["hasta"], hasta)
            continue
        limpios.append({"desde": desde, "hasta": hasta, "motivo": c.get("motivo", "")})
    cortado = sum(c["hasta"] - c["desde"] for c in limpios)
    if duracion - cortado < DURACION_MINIMA_RECORTADO:
        return []
    return limpios


# ------------------------------------------------------ para los títulos

def texto_para_seo(analisis):
    """Lo que el pedido de títulos tiene que saber de lo que se ve.

    El tipo de clip va primero: sin eso, en una reacción a un tráiler la IA
    escribió "Palworld reacciona al tráiler", como si reaccionara el juego.
    """
    a = analisis or {}
    descripcion = a.get("descripcion", "")
    tipo = a.get("tipo", "")
    if tipo == "reaccion":
        sobre = a.get("sobre_que") or "un video"
        encabezado = (f"Es una REACCIÓN: el streamer mira y comenta {sobre}; no "
                      f"está jugando. Escribí los títulos desde el que reacciona "
                      f"(\"reacciono a…\", \"mi reacción al…\"), nunca como si "
                      f"reaccionara el juego.")
    elif tipo == "charla":
        encabezado = ("Es una CHARLA: el streamer habla con la cámara o con el "
                      "chat, y el juego no es lo central. El título tiene que "
                      "ser sobre lo que dice.")
    else:
        encabezado = ""
    return " ".join(p for p in (encabezado, descripcion) if p)


# ------------------------------------------------------------ el juego

_GENERICAS = {"the", "of", "and", "game", "edition", "remastered", "remake",
              "call", "duty", "grand", "theft", "auto"}


def _palabras(nombre):
    return {p for p in re.findall(r"[a-z0-9]+", str(nombre or "").lower())
            if len(p) >= 4 and p not in _GENERICAS}


def coincide(fijado, detectado, alias=None):
    """Si el juego visto es el fijado, aunque esté escrito distinto.

    "COD MW4 WARZONE" y "Call of Duty: Warzone" son el mismo (comparten
    "warzone"); "Stumble Guys" y "Battlefield 6" no.
    """
    if not fijado or not detectado:
        return True
    a = " ".join(re.findall(r"[a-z0-9]+", fijado.lower()))
    b = " ".join(re.findall(r"[a-z0-9]+", detectado.lower()))
    if not a or not b or a in b or b in a:
        return True
    for escrito, oficial in (alias or {}).items():
        if escrito.lower() == fijado.lower() and oficial.lower() == detectado.lower():
            return True
    if difflib.SequenceMatcher(None, a, b).ratio() >= 0.75:
        return True
    return bool(_palabras(a) & _palabras(b))


# Las sagas y cómo se las abrevia. Gemini distingue una saga de otra, pero
# no una entrega de otra: la beta del Call of Duty nuevo la vio como Cold
# War, porque no la conoce. Dentro de la misma saga manda lo que fijó el usuario.
SAGAS = {
    "call of duty": ("cod", "warzone", "black ops", "modern warfare"),
    "battlefield": ("bf",),
    "grand theft auto": ("gta",),
    "counter strike": ("cs", "csgo", "cs2"),
    "rainbow six": ("r6",),
    "apex legends": ("apex",),
    "assassin s creed": (),
    "resident evil": ("re",),
    "the legend of zelda": ("zelda",),
    "halo": (), "fortnite": (), "minecraft": (), "valorant": (),
    "overwatch": ("ow",), "far cry": (), "gears of war": (),
}


def _normal(nombre):
    """Minúsculas, sin signos, y las letras separadas de los números: así
    "BF6" es "bf 6" y la sigla se encuentra."""
    return " ".join(re.findall(r"[a-z]+|[0-9]+", str(nombre or "").lower()))


def saga_de(nombre):
    """La saga de un nombre de juego ("COD MW4 WARZONE" → "call of duty"),
    o "" si no es una conocida."""
    texto = f" {_normal(nombre)} "
    for saga, siglas in SAGAS.items():
        if any(f" {_normal(x)} " in texto for x in (saga,) + siglas):
            return saga
    return ""


def misma_saga(fijado, analisis):
    """Si lo que vio Gemini es de la misma saga que lo fijado."""
    a = analisis or {}
    vista = saga_de(a.get("saga")) or saga_de(a.get("juego")) or _normal(a.get("saga"))
    if not fijado or not vista:
        return False
    propia = saga_de(fijado)
    if propia:
        return propia == vista
    return len(vista) >= 4 and f" {vista} " in f" {_normal(fijado)} "


def elegir_entre(nombres, visto):
    """Cuál de los nombres de un .exe es el que vio Gemini, o "".

    Primero el mismo nombre escrito igual (sin signos ni mayúsculas); después
    uno contenido en lo que vio ("Battlefield 6 REDSEC Battle Royale"), el
    más largo; después uno casi igual. Si vio otra entrega que no está entre
    los nombres ("Cold War" entre Warzone y Black Ops 7), ninguno: queda el
    de la última vez, que es mejor que adivinar por parecido.
    """
    if not nombres or not visto:
        return ""
    v = _normal(visto)
    for n in nombres:
        if _normal(n) == v:
            return n
    contenidos = [n for n in nombres if f" {_normal(n)} " in f" {v} "]
    if contenidos:
        return max(contenidos, key=lambda n: len(_normal(n)))
    parecidos = [(difflib.SequenceMatcher(None, _normal(n), v).ratio(), n) for n in nombres]
    mejor = max(parecidos)
    return mejor[1] if mejor[0] >= 0.85 else ""


def decidir_juego(fijado, analisis, alias=None, detectado=None):
    """(juego para los títulos, cambió). Cambia solo con confianza, y nunca
    dentro de la misma saga.

    Con `detectado` (el juego que estaba abierto en la PC del juego, de
    pipeline.deteccion) manda eso: si tiene varios nombres, va el que vio
    Gemini; si Gemini no eligió ninguno, el fijado. Nunca "cambia": que
    Gemini vea otra cosa lo avisa el preview.
    """
    if detectado:
        elegido = elegir_entre(detectado.get("nombres"),
                               (analisis or {}).get("juego") if (analisis or {}).get("ok") else "")
        return elegido or fijado, False
    if not analisis or not analisis.get("ok") or not analisis.get("juego"):
        return fijado, False
    if coincide(fijado, analisis["juego"], alias) or misma_saga(fijado, analisis):
        return fijado, False
    if analisis.get("confianza", 0) >= CONFIANZA_PARA_CAMBIAR:
        return analisis["juego"], True
    return fijado, False
