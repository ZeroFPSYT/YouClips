# -*- coding: utf-8 -*-
"""Lo que YouTube sabe de tus clips, traido y guardado.

Dos APIs distintas, una sola salida:

  · Data API      vistas, likes y comentarios de hoy, y la lista de subidas
                  del canal, que es de donde salen los IDs.
  · Analytics API retencion, impresiones, CTR, suscriptores ganados y la
                  serie diaria de vistas, que es la unica forma de saber
                  cuantas tenia un clip a los siete dias.

Todo termina en `analitica.json`. La pestana PRODUCCION lee ESE archivo y
nunca la red: abre instantaneo, funciona sin conexion, y las llamadas ocurren
solo cuando alguien aprieta Actualizar.

Sobre los IDs: el bot solo anota el video_id cuando sube por API, asi que los
clips subidos con el navegador no tendrian con que pedir nada. Por eso no se
confia en lo anotado: se le pide a YouTube la lista de subidas del canal y se
cruza contra el log por titulo y fecha. Asi entran tambien los viejos.

Los Shorts del canal que no estan en el log (otra PC, o subidos a mano)
entran igual (04/10: en la otra PC, PRODUCCION quedaba vacia con la
misma cuenta): sus numeros son de YouTube, y el juego se saca del titulo.
"""
import os
import json
from datetime import datetime, timedelta

from shared.paths import ANALITICA_FILE

ARCHIVO = ANALITICA_FILE
FORMATO_DIA = "%Y-%m-%d"

# Cuantos IDs entran en una llamada. Es el maximo que acepta la Data API, y
# usarlo entero es lo que hace que refrescar 200 clips cueste 4 unidades.
POR_TANDA = 50

# Los datos de Analytics llegan con 48 a 72 horas de atraso. Se pide hasta
# anteayer y se anota la fecha de corte, para poder decirla en pantalla en
# vez de dejar creer que el clip de hoy no tuvo vistas.
DIAS_DE_ATRASO = 3

# Cuanto para atras se pide la serie diaria la primera vez.
DIAS_DE_HISTORIA = 400

METRICAS = ("views", "likes", "comments", "averageViewPercentage",
            "subscribersGained")


def log(msg):
    print(msg, flush=True)


# ---------------------------------------------------------------- el archivo

def leer(ruta=None):
    """Lo guardado. Nunca revienta: sin archivo, el tablero muestra vacio."""
    try:
        with open(ruta or ARCHIVO, encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except Exception:
        return {}


def guardar(datos, ruta=None):
    destino = ruta or ARCHIVO
    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    tmp = destino + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False)
    os.replace(tmp, destino)


def corte(hoy=None):
    """El ultimo dia del que YouTube ya tiene las cuentas cerradas."""
    hoy = (hoy or datetime.now()).date()
    return hoy - timedelta(days=DIAS_DE_ATRASO)


# ------------------------------------------------------------------ los IDs

def _normalizar(texto):
    """Para comparar titulos: sin mayusculas, sin espacios de mas."""
    return " ".join(str(texto or "").lower().split())


def cruzar(subidas, registros, margen_dias=2):
    """Empareja cada video del canal con su renglon del log.

    Se cruza por titulo y, si hay repetidos —y los hay: el bot reusa titulos—
    se queda con el que tenga la fecha mas cerca. El margen existe porque el
    log anota cuando se subio y YouTube cuando termino de procesar, y entre
    una cosa y la otra puede pasar un rato o cambiar el dia.
    """
    por_titulo = {}
    for r in registros:
        por_titulo.setdefault(_normalizar(r.get("titulo")), []).append(r)

    salida = {}
    for video in subidas:
        candidatos = por_titulo.get(_normalizar(video.get("titulo")), [])
        if not candidatos:
            continue
        publicado = _fecha(video.get("publicado"))
        mejor, distancia = None, None
        for r in candidatos:
            f = _fecha(r.get("fecha"))
            if f is None or publicado is None:
                continue
            dias = abs((f.date() - publicado.date()).days)
            if dias <= margen_dias and (distancia is None or dias < distancia):
                mejor, distancia = r, dias
        if mejor is None:
            continue
        salida[video["id"]] = {
            "titulo": video.get("titulo", ""),
            "publicado": publicado.strftime(FORMATO_DIA),
            "juego": mejor.get("juego", ""),
            "categoria": mejor.get("categoria", ""),
            # Que version del prompt escribio el titulo: para poder comparar.
            "version_seo": mejor.get("version_seo", ""),
            "modelo_seo": mejor.get("modelo_seo", ""),
            # Si habia titulo A y B, cual se subio.
            "titulo_elegido": mejor.get("titulo_elegido", {}),
            # Lo editado y los 👍/👎 (pipeline/aprendizaje.py): con las
            # vistas, para ver qué ediciones funcionan.
            "edicion": mejor.get("edicion", {}),
            "juicios": mejor.get("juicios", {}),
        }
    return salida


# Lo que dura como mucho un Short: lo mas largo del canal no entra.
DURACION_SHORT = 180
# Hashtags que no dicen el juego.
HASHTAGS_GENERICOS = {"shorts", "short", "gaming", "gamer", "viral", "fyp", "parati",
                      "foryou", "clips", "clip", "gameplay", "videojuegos", "juegos"}


def _comparable(texto):
    import unicodedata
    texto = unicodedata.normalize("NFD", str(texto or "").lower())
    return "".join(c for c in texto if c.isalnum())


def juego_del_titulo(titulo, conocidos=()):
    """El juego de un clip que no esta en el log, por su titulo: el nombre
    conocido mas largo que aparezca, o el primer hashtag que no sea generico."""
    plano = _comparable(titulo)
    for nombre in sorted({n for n in conocidos if n}, key=lambda n: -len(_comparable(n))):
        if len(_comparable(nombre)) >= 3 and _comparable(nombre) in plano:
            return nombre
    import re
    for tag in re.findall(r"#(\w+)", str(titulo or "")):
        if tag.lower() not in HASHTAGS_GENERICOS:
            return tag
    return ""


def solo_de_youtube(subidas, emparejados, conocidos=()):
    """Los videos del canal que no estan en el log, con lo que se sabe de
    ellos sin el bot."""
    salida = {}
    for video in subidas:
        if video["id"] in emparejados:
            continue
        publicado = _fecha(video.get("publicado"))
        salida[video["id"]] = {
            "titulo": video.get("titulo", ""),
            "publicado": publicado.strftime(FORMATO_DIA) if publicado else "",
            "juego": juego_del_titulo(video.get("titulo"), conocidos),
            "categoria": "", "origen": "youtube"}
    return salida


def _segundos_iso(duracion):
    """«PT1M5S» → 65."""
    import re
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", str(duracion or ""))
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def _fecha(texto):
    for formato in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M", FORMATO_DIA):
        try:
            return datetime.strptime(str(texto)[:len(
                datetime.now().strftime(formato))], formato)
        except Exception:
            continue
    return None


def subidas_del_canal(youtube, tope=500):
    """Todos los videos del canal: id, titulo y cuando se publicaron.

    Sale de la lista de subidas, que es una playlist que YouTube mantiene
    sola. Es de donde se recuperan los IDs de los clips que se subieron con
    el navegador y que el bot nunca anoto.
    """
    canales = youtube.channels().list(part="contentDetails", mine=True).execute()
    items = canales.get("items") or []
    if not items:
        return []
    lista = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]

    salida, pagina = [], None
    while len(salida) < tope:
        r = youtube.playlistItems().list(
            part="snippet,contentDetails", playlistId=lista,
            maxResults=POR_TANDA, pageToken=pagina).execute()
        for it in r.get("items", []):
            salida.append({
                "id": it["contentDetails"]["videoId"],
                "titulo": it["snippet"].get("title", ""),
                "publicado": (it["contentDetails"].get("videoPublishedAt")
                              or it["snippet"].get("publishedAt", "")),
            })
        pagina = r.get("nextPageToken")
        if not pagina:
            break
    return salida


# ------------------------------------------------------------- los numeros

def estadisticas(youtube, ids):
    """Vistas, likes y comentarios de hoy, de a cincuenta por llamada."""
    salida = {}
    ids = list(ids)
    for i in range(0, len(ids), POR_TANDA):
        tanda = ids[i:i + POR_TANDA]
        # contentDetails viene en la misma llamada, sin costo extra: la
        # duracion dice si es un Short.
        r = youtube.videos().list(part="statistics,contentDetails",
                                  id=",".join(tanda)).execute()
        for it in r.get("items", []):
            s = it.get("statistics", {})
            salida[it["id"]] = {
                "vistas": int(s.get("viewCount") or 0),
                "likes": int(s.get("likeCount") or 0),
                "comentarios": int(s.get("commentCount") or 0),
                "duracion": _segundos_iso((it.get("contentDetails") or {}).get("duration")),
            }
    return salida


def _consultar(analytics, **kw):
    return analytics.reports().query(ids="channel==MINE", **kw).execute()


def por_video(analytics, desde, hasta, ids):
    """Retencion, suscriptores e impresiones por video.

    Las impresiones y el CTR se piden aparte: son metricas nuevas y no estan
    en todas las cuentas. Si esa llamada falla, el resto igual llega.
    """
    salida = {}
    ids = list(ids)
    for i in range(0, len(ids), POR_TANDA):
        tanda = ids[i:i + POR_TANDA]
        filtro = "video==" + ",".join(tanda)
        try:
            r = _consultar(analytics, startDate=desde, endDate=hasta,
                           metrics=",".join(METRICAS), dimensions="video",
                           filters=filtro, maxResults=POR_TANDA)
        except Exception as e:
            log(f"⚠️ Analytics no respondió para una tanda: {e}")
            continue
        columnas = [c["name"] for c in r.get("columnHeaders", [])]
        for fila in r.get("rows", []):
            d = dict(zip(columnas, fila))
            salida[d["video"]] = {
                "retencion": (round(d["averageViewPercentage"] / 100.0, 3)
                              if d.get("averageViewPercentage") is not None
                              else None),
                "suscriptores": int(d.get("subscribersGained") or 0),
            }

        # Impresiones y CTR, en su propia llamada y con su propio perdon.
        try:
            r2 = _consultar(
                analytics, startDate=desde, endDate=hasta,
                metrics="videoThumbnailImpressions,videoThumbnailImpressionsClickRate",
                dimensions="video", filters=filtro, maxResults=POR_TANDA)
            cols2 = [c["name"] for c in r2.get("columnHeaders", [])]
            for fila in r2.get("rows", []):
                d = dict(zip(cols2, fila))
                salida.setdefault(d["video"], {}).update({
                    "impresiones": int(d.get("videoThumbnailImpressions") or 0),
                    "ctr": (round(d["videoThumbnailImpressionsClickRate"] / 100.0, 4)
                            if d.get("videoThumbnailImpressionsClickRate") is not None
                            else None),
                })
        except Exception:
            # Cuentas donde la metrica todavia no existe: se sigue sin ella.
            pass
    return salida


def serie_diaria(analytics, desde, hasta, ids):
    """Vistas dia por dia. Es lo que permite comparar a la misma edad.

    Sin esto no hay forma de saber cuantas vistas tenia un clip en su primera
    semana: el total de hoy no lo dice.
    """
    salida = {}
    ids = list(ids)
    for i in range(0, len(ids), POR_TANDA):
        tanda = ids[i:i + POR_TANDA]
        try:
            r = _consultar(analytics, startDate=desde, endDate=hasta,
                           metrics="views", dimensions="video,day",
                           filters="video==" + ",".join(tanda),
                           maxResults=10000)
        except Exception as e:
            log(f"⚠️ Analytics no dio la serie diaria de una tanda: {e}")
            continue
        columnas = [c["name"] for c in r.get("columnHeaders", [])]
        for fila in r.get("rows", []):
            d = dict(zip(columnas, fila))
            salida.setdefault(d["video"], {})[d["day"]] = int(d.get("views") or 0)
    return salida


# ------------------------------------------------------------- todo junto

def actualizar(youtube, analytics, registros, hoy=None, ruta=None, conocidos=()):
    """Trae todo y lo guarda. Devuelve el archivo nuevo.

    Lo que ya estaba no se tira: la serie diaria vieja se conserva y se le
    suman los dias nuevos. Asi una cuenta con mil videos no vuelve a pedir
    cuatrocientos dias cada vez.
    """
    previo = leer(ruta)
    videos = dict(previo.get("videos") or {})

    log("📥 Pidiendo la lista de subidas del canal…")
    subidas = subidas_del_canal(youtube)
    emparejados = cruzar(subidas, registros)
    log(f"   {len(subidas)} en el canal · {len(emparejados)} cruzados con el log")

    for vid, datos in emparejados.items():
        videos.setdefault(vid, {}).update(datos)
    # Los del canal que no están en el log entran igual. Lo que ya se sabía
    # de ellos (de un log de otra vez) no se pisa.
    conocidos = set(conocidos) | {r.get("juego") for r in registros} | {
        v.get("juego") for v in videos.values()}
    sueltos = solo_de_youtube(subidas, emparejados, conocidos)
    for vid, datos in sueltos.items():
        if vid not in videos:
            videos[vid] = datos
    log(f"   {len(sueltos)} sin registro en esta PC: entran con lo que sabe YouTube")
    if not videos:
        log("   No hay ningún clip que cruzar todavía.")
        return {"actualizado": _ahora(hoy), "corte": corte(hoy).strftime(FORMATO_DIA),
                "videos": {}}

    ids = list(videos)
    log(f"📊 Pidiendo vistas, likes y comentarios de {len(ids)} clips…")
    for vid, s in estadisticas(youtube, ids).items():
        videos.setdefault(vid, {}).update(s)
    # Lo que no es un Short (un video largo del canal) y no está en el log, afuera.
    for vid in [v for v, d in videos.items() if d.get("origen") == "youtube"
                and (d.get("duracion") or 0) > DURACION_SHORT]:
        del videos[vid]
    ids = list(videos)

    hasta = corte(hoy).strftime(FORMATO_DIA)
    desde = ((hoy or datetime.now()).date()
             - timedelta(days=DIAS_DE_HISTORIA)).strftime(FORMATO_DIA)

    log("📈 Pidiendo retención e impresiones…")
    for vid, s in por_video(analytics, desde, hasta, ids).items():
        videos.setdefault(vid, {}).update(s)

    log("📅 Pidiendo la serie diaria…")
    for vid, dias in serie_diaria(analytics, desde, hasta, ids).items():
        serie = dict(videos.get(vid, {}).get("por_dia") or {})
        serie.update(dias)
        videos.setdefault(vid, {})["por_dia"] = serie

    datos = {"actualizado": _ahora(hoy), "corte": hasta, "videos": videos}
    guardar(datos, ruta)
    log(f"✅ Listo: {len(videos)} clips, datos hasta el {hasta}.")
    return datos


def _ahora(hoy=None):
    return (hoy or datetime.now()).strftime("%Y-%m-%d %H:%M")
