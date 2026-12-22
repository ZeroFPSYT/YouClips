# -*- coding: utf-8 -*-
"""
Uploader de YouTube basado en YouTube Data API v3.
Espejo en interfaz de uploader.py (asistido), pero internamente sube vía API
sin abrir navegador. Recibe la ruta del video por argumento, lee el
_METADATA.txt generado por seo_brain.py, y publica el video en YouTube.

Exit codes:
    0   = subida exitosa
    1   = sin credenciales configuradas
    2   = error de autenticación / refresh token inválido
    3   = error subiendo el video (tras 5 reintentos)
    4   = archivo de video no encontrado / no especificado
"""

import os
import sys

# --- BLINDAJE ANTICRASH PARA CONSOLA WINDOWS (mismo que uploader.py) ---
# Bajo pythonw.exe —que es como corre el launcher— `sys.stdout` vale None, y
# preguntarle el encoding revienta ANTES de que el modulo termine de cargarse.
# Nunca habia molestado porque solo lo importaba el bot, que corre con consola.
if sys.stdout is not None and sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        import codecs
        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

import time
import json
import threading

# --- DEPENDENCIAS DE GOOGLE ---
try:
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from googleapiclient.errors import HttpError, ResumableUploadError
    GOOGLE_LIBS_OK = True
except ImportError:
    GOOGLE_LIBS_OK = False

# --- RUTAS ---
# Centralizadas en shared/paths.py (corrige D-02).
from shared.paths import ENV_FILE, HISTORY_FILE

# Lock para escritura segura en history.json (el mismo patrón en todo el agente)
history_lock = threading.RLock()

# --- CONSTANTES API ---
YOUTUBE_API_SERVICE = "youtube"
YOUTUBE_API_VERSION = "v3"
TOKEN_URI = "https://oauth2.googleapis.com/token"
# Los tres, desde `shared`: la ventana que autoriza pide de ahi mismo, asi no
# pueden quedar desparejos. Un token vale solo para los permisos con los que
# nacio, asi que sumar lectura obliga a autorizar una vez mas —el boton de
# AJUSTES— pero no cambia el client_id ni el client_secret.
from shared.youtube import PERMISOS as SCOPES

# Defaults globales hardcodeados (decididos en planificación Ed6)
CATEGORY_ID = "20"  # Gaming
DEFAULT_LANGUAGE = "es"
PRIVACY_STATUS = "public"
MADE_FOR_KIDS = False
EMBEDDABLE = True
PUBLIC_STATS_VIEWABLE = True
LICENSE = "youtube"
NOTIFY_SUBSCRIBERS = True
CONTAINS_SYNTHETIC_MEDIA = False

# Reintentos
MAX_RETRIES = 5
BACKOFF_BASE = 5  # segundos: 5, 10, 20, 40, 80


def log(msg):
    """Print con flush inmediato para que el launcher capture en tiempo real."""
    print(msg, flush=True)


# ============================================================================
# CARGA DE CREDENCIALES DESDE .env
# ============================================================================

def cargar_credenciales_env():
    """Lee YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN del .env."""
    from pipeline.claves import leer_variable
    return {"client_id": leer_variable("YOUTUBE_CLIENT_ID", ENV_FILE),
            "client_secret": leer_variable("YOUTUBE_CLIENT_SECRET", ENV_FILE),
            "refresh_token": leer_variable("YOUTUBE_REFRESH_TOKEN", ENV_FILE)}


def construir_cliente_youtube(creds_env):
    """Construye el cliente autenticado de YouTube. Refresca el token si hace falta."""
    if not all([creds_env["client_id"], creds_env["client_secret"], creds_env["refresh_token"]]):
        return None

    credentials = Credentials(
        token=None,
        refresh_token=creds_env["refresh_token"],
        token_uri=TOKEN_URI,
        client_id=creds_env["client_id"],
        client_secret=creds_env["client_secret"],
        scopes=SCOPES,
    )

    # Refrescar el access_token (tiene 1 hora de vida)
    try:
        credentials.refresh(Request())
    except Exception as e:
        log(f"❌ Error refrescando token de YouTube: {e}")
        log("   El refresh_token puede estar revocado. Reautoriza desde el Launcher.")
        return None

    return build(YOUTUBE_API_SERVICE, YOUTUBE_API_VERSION, credentials=credentials, cache_discovery=False)


def construir_cliente_analytics(creds_env):
    """El cliente de la Analytics API, que es OTRO servicio con la misma
    credencial. De aca salen la retencion, las impresiones y la serie diaria:
    la Data API solo sabe los totales de hoy."""
    if not all([creds_env["client_id"], creds_env["client_secret"],
                creds_env["refresh_token"]]):
        return None
    credentials = Credentials(
        token=None, refresh_token=creds_env["refresh_token"],
        token_uri=TOKEN_URI, client_id=creds_env["client_id"],
        client_secret=creds_env["client_secret"], scopes=SCOPES,
    )
    try:
        credentials.refresh(Request())
    except Exception as e:
        log(f"❌ Error refrescando token para Analytics: {e}")
        log("   Si el token es viejo no tiene los permisos de lectura:")
        log("   reautorizá desde AJUSTES → Configurar credenciales de YouTube.")
        return None
    return build("youtubeAnalytics", "v2", credentials=credentials,
                 cache_discovery=False)


# ============================================================================
# LECTURA DE METADATA (mismo patrón que uploader.py para mantener compatibilidad)
# ============================================================================

def leer_metadatos(ruta_video):
    """Lee el archivo _METADATA.txt asociado al video."""
    base_name = os.path.splitext(ruta_video)[0]
    txt_path = f"{base_name}_METADATA.txt"

    datos = {
        "TITULO_YT": "Clip Viral #Shorts",
        "DESC_TT": "",
        "TAGS_TT": "",
    }

    if not os.path.exists(txt_path):
        log(f"⚠️ No se encontró {os.path.basename(txt_path)}, usando metadata genérica.")
        return datos

    try:
        with open(txt_path, "r", encoding="utf-8") as f:
            content = f.read()

        for linea in content.split("\n"):
            if ":" not in linea:
                continue
            key, _, val = linea.partition(":")
            key = key.strip()
            val = val.strip()
            if key in datos or key in ("TITULO_TT", "ALT_TITULO_YT", "ALT_TITULO_TT"):
                datos[key] = val
    except Exception as e:
        log(f"⚠️ Error leyendo metadatos: {e}")

    return datos


def parsear_tags_desde_titulo(titulo, tags_extra=""):
    """
    Extrae los hashtags del título de YouTube como tags válidos para la API.
    seo_brain.py inyecta '#Shorts #Juego #Gaming' al final del título; los reusamos
    como tags. Suma tags_extra (string con espacios o comas) si se pasan.
    Respeta el límite de 500 caracteres total.
    """
    tags = []
    seen = set()

    # Hashtags del título
    for tok in titulo.split():
        if tok.startswith("#"):
            tag = tok.lstrip("#").strip(".,!?")
            tag_lower = tag.lower()
            if tag and tag_lower not in seen:
                seen.add(tag_lower)
                tags.append(tag)

    # Tags adicionales si se pasaron
    if tags_extra:
        for raw in tags_extra.replace(",", " ").split():
            tag = raw.lstrip("#").strip(".,!?")
            tag_lower = tag.lower()
            if tag and tag_lower not in seen:
                seen.add(tag_lower)
                tags.append(tag)

    # Tags base si quedó muy pelado
    for fallback in ["gaming", "shorts", "viral"]:
        if fallback not in seen:
            seen.add(fallback)
            tags.append(fallback)

    # Respetar límite de 500 caracteres totales (regla de YouTube)
    final = []
    total = 0
    for t in tags:
        # YouTube cuenta caracteres + 2 por las comillas implícitas si tiene espacios
        cost = len(t) + (2 if " " in t else 0) + 1  # +1 por la coma
        if total + cost > 480:  # margen de seguridad
            break
        final.append(t)
        total += cost

    return final


def construir_descripcion(meta, ruta_video):
    """
    Construye la descripción del video.
    Si seo_brain generó DESC_TT, la usa como base. Si no, usa una genérica.
    Agrega los hashtags al final para mejor descubribilidad en Shorts.
    """
    desc_base = meta.get("DESC_TT", "").strip()
    if not desc_base:
        nombre = os.path.basename(ruta_video).replace("_", " ")
        desc_base = f"Clip de gameplay. {nombre}"

    # Hashtags del título también van al final de la descripción (YouTube los lee)
    titulo = meta.get("TITULO_YT", "")
    hashtags = " ".join([t for t in titulo.split() if t.startswith("#")])

    if hashtags and hashtags not in desc_base:
        return f"{desc_base}\n\n{hashtags}"
    return desc_base


# ============================================================================
# ESCRITURA EN HISTORY (registro de video_id para futuras estadísticas)
# ============================================================================

def ya_subido(archivo_local):
    """El registro de una subida anterior de este mismo archivo, o None."""
    try:
        with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        nombre = os.path.basename(archivo_local)
        for u in reversed((data or {}).get("youtube_uploads") or []):
            if u.get("archivo") == nombre and u.get("video_id"):
                return u
    except Exception:
        pass
    return None


def registrar_subida_en_history(video_id, video_url, archivo_local, titulo):
    """Agrega el video subido bajo la clave 'youtube_uploads' en history.json
    sin tocar las claves existentes (fecha, subidos, ultimo_ts, used_songs)."""
    with history_lock:
        data = {}
        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    raise ValueError("no es un diccionario")
            except Exception as e:
                # F3: no pisar un historial que no se pudo leer.
                log(f"⚠️ history.json no se pudo leer ({e}): el video subió, pero no "
                    f"lo anoto para no pisar el archivo.")
                return

        uploads = data.get("youtube_uploads", [])
        uploads.append({
            "video_id": video_id,
            "url": video_url,
            "archivo": os.path.basename(archivo_local),
            "titulo": titulo,
            "ts": int(time.time()),
            "fecha": time.strftime("%Y-%m-%d %H:%M"),
        })
        # Mantener solo los últimos 200 para no inflar el archivo
        data["youtube_uploads"] = uploads[-200:]

        try:
            # Atómico: el bot escribe el mismo archivo desde otro proceso.
            from pipeline.state import escribir_json
            escribir_json(HISTORY_FILE, data, ensure_ascii=False)
        except Exception as e:
            log(f"⚠️ No se pudo escribir history.json: {e}")


# ============================================================================
# UPLOAD CON REINTENTOS
# ============================================================================

def subir_video_con_reintentos(youtube, ruta_video, body):
    """Sube el video usando upload resumable con reintentos exponenciales.
    Devuelve el response dict de YouTube si tuvo éxito, None si falló tras 5 intentos."""
    media = MediaFileUpload(ruta_video, chunksize=-1, resumable=True, mimetype="video/*")

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
        notifySubscribers=NOTIFY_SUBSCRIBERS,
    )

    for intento in range(1, MAX_RETRIES + 1):
        try:
            log(f"📤 Subiendo a YouTube (intento {intento}/{MAX_RETRIES})...")
            response = None
            last_progress = -1
            while response is None:
                status, response = request.next_chunk()
                if status:
                    pct = int(status.progress() * 100)
                    if pct >= last_progress + 10:  # log cada 10%
                        log(f"   ⏳ Progreso: {pct}%")
                        last_progress = pct
            return response

        except HttpError as e:
            # Errores recuperables: 5xx, 429 (rate limit), 403 con razón transitoria
            status_code = getattr(e.resp, 'status', None)
            if status_code in (500, 502, 503, 504, 429):
                espera = BACKOFF_BASE * (2 ** (intento - 1))
                log(f"⚠️ Error HTTP {status_code} de YouTube. Reintentando en {espera}s...")
                time.sleep(espera)
                continue
            # Errores no recuperables: 400 (bad request), 401 (auth), 403 quota,...
            log(f"❌ Error HTTP no recuperable {status_code}: {e}")
            return None

        except (ResumableUploadError, ConnectionError, TimeoutError, OSError) as e:
            espera = BACKOFF_BASE * (2 ** (intento - 1))
            log(f"⚠️ Error de red/upload: {e}. Reintentando en {espera}s...")
            time.sleep(espera)
            continue

        except Exception as e:
            log(f"❌ Error inesperado: {e}")
            return None

    log(f"❌ Subida fallida tras {MAX_RETRIES} reintentos.")
    return None


# ============================================================================
# FLUJO PRINCIPAL
# ============================================================================

def subir_a_youtube_api():
    log("🚀 Uploader YouTube API v1.0 (Ed6)")

    # 1. Verificar dependencias
    if not GOOGLE_LIBS_OK:
        log("❌ Faltan dependencias. Instala con:")
        log("   pip install google-auth google-auth-oauthlib google-api-python-client")
        return 1

    # 2. Obtener ruta del video por argumento
    if len(sys.argv) < 2:
        log("❌ No se recibió ruta de video por argumento.")
        return 4

    video_path = sys.argv[1]
    if not os.path.exists(video_path):
        log(f"❌ El archivo no existe: {video_path}")
        return 4

    video_abs = os.path.abspath(video_path)
    log(f"🎯 Video: {os.path.basename(video_abs)}")

    # F9 (15/11): si ya se subió (un error después de que YouTube lo aceptó
    # hacía que se reintentara), no se sube dos veces.
    previa = ya_subido(video_abs)
    if previa:
        log(f"✅ Ya estaba subido: {previa.get('url', '')}. No lo subo de nuevo.")
        return 0

    # F10: sin su archivo de títulos no se sube con un título genérico.
    if not os.path.exists(f"{os.path.splitext(video_abs)[0]}_METADATA.txt"):
        log("❌ Falta el archivo de títulos del clip: no lo subo con un título genérico.")
        return 1

    # 3. Cargar credenciales
    creds_env = cargar_credenciales_env()
    if not all([creds_env["client_id"], creds_env["client_secret"], creds_env["refresh_token"]]):
        log("❌ Credenciales de YouTube no configuradas.")
        log("   Abrí el Launcher → Ajustes → YouTube → Configurar credenciales.")
        return 1

    # 4. Construir cliente
    youtube = construir_cliente_youtube(creds_env)
    if not youtube:
        return 2

    # 5. Leer metadata
    meta = leer_metadatos(video_abs)
    titulo = meta.get("TITULO_YT", "Clip Viral #Shorts")[:100]  # max 100 chars
    descripcion = construir_descripcion(meta, video_abs)[:5000]  # max 5000 chars
    tags = parsear_tags_desde_titulo(titulo)

    log(f"   Título: {titulo}")
    log(f"   Tags: {len(tags)} tags ({sum(len(t) for t in tags)} chars)")

    # 6. Armar body de la request (esto es el JSON que recibe YouTube)
    body = {
        "snippet": {
            "title": titulo,
            "description": descripcion,
            "tags": tags,
            "categoryId": CATEGORY_ID,
            "defaultLanguage": DEFAULT_LANGUAGE,
            "defaultAudioLanguage": DEFAULT_LANGUAGE,
        },
        "status": {
            "privacyStatus": PRIVACY_STATUS,
            "selfDeclaredMadeForKids": MADE_FOR_KIDS,
            "embeddable": EMBEDDABLE,
            "publicStatsViewable": PUBLIC_STATS_VIEWABLE,
            "license": LICENSE,
            "containsSyntheticMedia": CONTAINS_SYNTHETIC_MEDIA,
        },
    }

    # 7. Subir con reintentos
    response = subir_video_con_reintentos(youtube, video_abs, body)
    if not response:
        return 3

    # 8. Registrar éxito
    video_id = response.get("id", "")
    video_url = f"https://youtu.be/{video_id}" if video_id else ""

    log(f"✅ Subido: {video_url}")
    # El video ya está en YouTube: pase lo que pase al anotarlo, es un éxito
    # (F9: un error acá hacía que se reintentara y se subiera dos veces).
    try:
        registrar_subida_en_history(video_id, video_url, video_abs, titulo)
    except Exception as e:
        log(f"⚠️ Subió, pero no se pudo anotar en el historial: {e}")

    return 0


if __name__ == "__main__":
    try:
        exit_code = subir_a_youtube_api()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        log("⛔ Subida interrumpida por el usuario.")
        sys.exit(3)
    except Exception as e:
        log(f"❌ Error fatal: {e}")
        sys.exit(3)
