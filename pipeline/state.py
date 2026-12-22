# -*- coding: utf-8 -*-
"""Estado persistente del pipeline: history, stats y estado de subida por video."""
import os
import json
import time
import threading
from datetime import datetime

from shared.paths import HISTORY_FILE, STATS_FILE

# Lock para acceso seguro a history.json desde multiples hilos
history_lock = threading.RLock()


def escribir_json(ruta, datos, **opciones):
    """Escribe el JSON entero en un temporal y recien ahi reemplaza el
    archivo. Antes se vaciaba y se escribia encima: si el bot se cortaba en
    ese momento (DETENER, cerrar el launcher), el archivo quedaba a medias,
    y el siguiente clip que se registraba lo pisaba con una lista de uno:
    se perdia todo el historial de subidas.

    En Windows, reemplazar falla si otro proceso tiene el archivo abierto
    justo en ese instante (el launcher leyendolo): se reintenta un poco.
    """
    tmp = ruta + ".tmp"
    carpeta = os.path.dirname(ruta)
    if carpeta:
        # Los datos viven en Documentos\YouClips: la primera vez, la carpeta
        # de cada grupo puede no estar todavia.
        os.makedirs(carpeta, exist_ok=True)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(datos, f, **opciones)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    for intento in range(10):
        try:
            os.replace(tmp, ruta)
            return
        except PermissionError:
            if intento == 9:
                raise
            time.sleep(0.1)

def get_history_status():
    hoy = datetime.now().strftime("%Y-%m-%d")
    default = {"fecha": hoy, "subidos": 0, "ultimo_ts": 0, "used_songs": []}
    with history_lock:
        if not os.path.exists(HISTORY_FILE): return default
        try:
            # En UTF-8, que es como lo escribe el uploader de YouTube con el
            # título adentro. Sin decirlo, Windows lo leía en cp1252: un
            # título con «Á» o ciertos emojis daba error, el historial se
            # tomaba por vacío y el tope de videos por día dejaba de valer.
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("no es un diccionario")
            if data.get("fecha") != hoy: # Reset diario
                data["fecha"] = hoy
                data["subidos"] = 0
                data["ultimo_ts"] = 0
            return data
        except Exception as e:
            # F3 (15/11): antes se tomaba por vacío y la próxima escritura lo
            # pisaba (contador, canciones usadas, IDs de YouTube). Se aparta
            # para no perderlo, y este ciclo no sube.
            apartado = _apartar_historial(e)
            return dict(default, ilegible=apartado or True)


def _apartar_historial(error):
    destino = f"{HISTORY_FILE}.ilegible-{datetime.now():%Y%m%d-%H%M%S}"
    try:
        os.replace(HISTORY_FILE, destino)
    except OSError:
        return ""
    print(f"⚠️ history.json no se pudo leer ({type(error).__name__}): lo aparté como "
          f"{os.path.basename(destino)} y empiezo uno nuevo.")
    return destino

def update_history(nuevo_ts=None):
    with history_lock:
        data = get_history_status()
        data["subidos"] += 1
        if nuevo_ts: data["ultimo_ts"] = nuevo_ts
        escribir_json(HISTORY_FILE, data)


def anotar_cancion(nombre, recordar=20):
    """Suma la cancion a las ultimas usadas, leyendo y escribiendo de un
    tiron: el uploader de YouTube escribe el mismo archivo desde otro
    proceso, y con una lectura vieja se le pisaba lo que habia anotado."""
    with history_lock:
        data = get_history_status()
        data["used_songs"] = (list(data.get("used_songs", [])) + [nombre])[-recordar:]
        escribir_json(HISTORY_FILE, data)

def get_upload_status(video_path):
    """Lee el estado de subida por plataforma para un video."""
    status_file = os.path.splitext(video_path)[0] + "_UPLOAD_STATUS.json"
    if os.path.exists(status_file):
        try:
            with open(status_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception: pass
    return {}

def save_upload_status(video_path, status):
    """Guarda el estado de subida por plataforma."""
    status_file = os.path.splitext(video_path)[0] + "_UPLOAD_STATUS.json"
    escribir_json(status_file, status)

def clean_upload_status(video_path):
    """Elimina el archivo de estado de subida."""
    status_file = os.path.splitext(video_path)[0] + "_UPLOAD_STATUS.json"
    if os.path.exists(status_file):
        try: os.remove(status_file)
        except Exception: pass

def save_render_info(video_path, font_name, music_name, juego, categoria,
                     version_seo="0", modelo_seo="", extra=None):
    """Guarda info del render junto al video para usarla al completar subida.

    `version_seo` es la version del prompt que escribio los titulos ("0" si
    salieron genericos, sin IA): viaja al registro y de ahi a la analitica,
    para poder comparar como anduvo cada version.
    """
    info_file = os.path.splitext(video_path)[0] + "_RENDER_INFO.json"
    info = {
        "font": font_name,
        "music": music_name if music_name else "Sin música",
        "juego": juego,
        "categoria": categoria,
        "version_seo": version_seo,
        # Que modelo de Groq escribio los titulos ("" si salieron genericos).
        "modelo_seo": modelo_seo,
        "render_time": datetime.now().strftime("%Y-%m-%d %H:%M")
    }
    # Lo que necesita el preview: el juego fijado y el visto, los avisos de
    # Gemini y la transcripción (para rehacer los títulos con otro juego).
    info.update(extra or {})
    try:
        # Primero el texto y después el archivo: si algo no se puede guardar,
        # no queda un archivo vacío o a medias.
        texto = json.dumps(info, ensure_ascii=False)
        with open(info_file, 'w', encoding='utf-8') as f:
            f.write(texto)
    except Exception as e:
        # Antes se callaba: el clip quedaba sin registro y el preview, sin
        # ediciones ni avisos, sin que nadie supiera por qué.
        import traceback
        from shared import diagnostico
        print(f"⚠️ No se pudo guardar el registro del clip ({type(e).__name__}: {e}). "
              f"El detalle quedó en youclips.log.")
        diagnostico.anotar(f"save_render_info {os.path.basename(video_path)}:\n"
                           + traceback.format_exc())

def motivo_de_revision(video_path):
    """Por qué este clip no puede salir sin que alguien lo mire, o "".

    Lo dice lo que vio Gemini al mirarlo (queda en el registro del clip): que
    se negó por el contenido, o que encontró algo privado o sensible. Esos
    avisos solo se mostraban en la ventana de revisión: con la revisión
    apagada, el clip se publicaba igual.

    Si Gemini no lo miró (sin clave, sin cupo o con error), también: nadie
    sabe qué hay en el clip (F15, 19/11).
    """
    try:
        with open(os.path.splitext(video_path)[0] + "_RENDER_INFO.json",
                  encoding="utf-8") as f:
            info = json.load(f)
        vision = info.get("vision") or {}
    except Exception:
        # Sin su registro no se sabe qué vio Gemini: se revisa (22/12: salía
        # sin preguntar si la revisión estaba apagada).
        return "falta el registro de lo que se vio"
    if not isinstance(vision, dict):
        return ""
    # Sin «vision» anotada es un clip de antes de que se anotara: no se sabe.
    if "vision" in info and not vision.get("ok"):
        return "Gemini no pudo mirarlo"
    if vision.get("sensible"):
        return "puede verse algo privado o sensible"
    if vision.get("bloqueado"):
        return "no se pudo mirar por su contenido"
    return ""


def log_video_record(video_path, platforms, upload_mode):
    """Registra un video completado en stats_log.json."""
    # Leer info del render
    info_file = os.path.splitext(video_path)[0] + "_RENDER_INFO.json"
    render_info = {}
    if os.path.exists(info_file):
        try:
            with open(info_file, 'r', encoding='utf-8') as f:
                render_info = json.load(f)
        except Exception: pass
    
    # Leer título del metadata
    meta_file = os.path.splitext(video_path)[0] + "_METADATA.txt"
    titulo = os.path.basename(video_path)
    elegidos = {}
    if os.path.exists(meta_file):
        try:
            with open(meta_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.startswith("TITULO_YT:"):
                        titulo = line.split(":", 1)[1].strip()
                    # Cual de los dos titulos se subio, si habia dos.
                    elif line.startswith("ELEGIDO_YT:"):
                        elegidos["yt"] = line.split(":", 1)[1].strip()
                    elif line.startswith("ELEGIDO_TT:"):
                        elegidos["tt"] = line.split(":", 1)[1].strip()
        except Exception: pass
    
    record = {
        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "titulo": titulo,
        "archivo": os.path.basename(video_path),
        "juego": render_info.get("juego", "Desconocido"),
        "categoria": render_info.get("categoria", ""),
        "fuente": render_info.get("font", ""),
        "musica": render_info.get("music", "Sin música"),
        # Los clips de antes de que existiera esto no tienen version: "".
        "version_seo": render_info.get("version_seo", ""),
        "modelo_seo": render_info.get("modelo_seo", ""),
        "titulo_elegido": elegidos,
        "plataformas": platforms,
        "modo": upload_mode,
    }
    # Para aprender qué ediciones funcionan (pipeline/aprendizaje.py): lo
    # editado y los 👍/👎 del preview, para cruzar con las vistas.
    try:
        from pipeline import aprendizaje
        record["edicion"] = aprendizaje.resumen(render_info)
        record["juicios"] = aprendizaje.juicios(os.path.basename(video_path))
    except Exception:
        pass
    
    # Append al log
    with history_lock:
        records = []
        if os.path.exists(STATS_FILE):
            try:
                with open(STATS_FILE, 'r', encoding='utf-8') as f:
                    records = json.load(f)
                if not isinstance(records, list):
                    raise ValueError("no es una lista")
            except Exception as e:
                # Antes se seguia con la lista vacia y se pisaba el archivo:
                # todo el historial perdido por un archivo a medias. Ahora
                # se aparta (se puede recuperar a mano) y se empieza otro.
                apartado = STATS_FILE.replace(
                    ".json", f".roto-{datetime.now():%Y%m%d-%H%M%S}.json")
                try:
                    os.replace(STATS_FILE, apartado)
                    print(f"⚠️ El registro de subidas no se podía leer ({e}). Lo guardé "
                          f"aparte como {os.path.basename(apartado)} y empiezo uno nuevo.")
                except OSError:
                    print(f"⚠️ El registro de subidas no se puede leer ni apartar ({e}): "
                          f"no anoto este clip para no borrarlo.")
                    return
                records = []
        records.append(record)
        escribir_json(STATS_FILE, records, indent=2, ensure_ascii=False)
    
    # Limpiar render info
    if os.path.exists(info_file):
        try: os.remove(info_file)
        except Exception: pass
