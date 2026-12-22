# -*- coding: utf-8 -*-
"""Configuracion del pipeline.

DIFERENCIA IMPORTANTE CON EL ORIGINAL:
en bot_clips.py, GLOBAL_CONFIG se REASIGNABA (`GLOBAL_CONFIG = cargar_configuracion()`).
Eso funcionaba con un solo archivo, pero al repartir el codigo en modulos un
rebind solo cambia el nombre en ESTE modulo: los demas seguirian viendo el dict
viejo. Por eso `recargar()` muta el mismo dict en su lugar (clear + update).
La identidad del objeto nunca cambia, asi que todos los modulos ven siempre los
valores actuales. El comportamiento observable es identico.
"""
import os
import json

from shared.paths import CONFIG_FILE, ENV_FILE
from pipeline import claves

DEFAULT_CONFIG = {
    "api_keys_groq": [],
    "frecuencia_subida": "Random (15-45)",
    "volumen_musica_shooter": 0.07,
    "volumen_musica_charla": 0.05,
    "volumen_video": 1.0,
    "fuentes": [["Impacted 2.0", 70], ["Arial Black", 100]],
    "fuente_modo": "Rotar",
    "fuente_fija": "Impacted 2.0",
    "subtitle_offset": 0.20,
    "subtitle_max_duration": 4.0,
    "karaoke_mode": "Oración",
    "extensiones_validas": [".mkv", ".mp4", ".mov", ".avi"],
    "palabras_prohibidas": {},
    # Toggles de contenido
    "subtitulos_enabled": True,
    "musica_enabled": True,
    "censura_enabled": True,
    "modo_pista_audio": "2",
    # A/B Testing
    "ab_titulos_enabled": False,
    # Triggers condicionales
    "min_palabras_ia": 5,
    "subs_solo_si_voz": True,
    # Verificación pre-subida. Prendida mientras no se apague en AJUSTES,
    # que es como se ve el interruptor ahí: con «False» acá, una instalación
    # nueva mostraba la revisión prendida y el bot publicaba sin preguntar.
    "verificar_antes_de_subir": True,
    # Gemini mira el clip antes de los títulos (si hay key)
    "vision_enabled": True,
    # La IP de la PC donde se juega (AJUSTES → DETECCIÓN DEL JUEGO). Vacía,
    # no se detecta nada y el juego se fija a mano como siempre.
    "deteccion_ip": "",
    # Fase 3 (pipeline/edicion.py): lo que propone Gemini se aplica al clip.
    # El usuario lo aprobó el 01/10; cada uno se apaga en AJUSTES → EDITOR.
    "editor_recorte": True,
    "editor_subtitulos": True,
    "editor_musica": True,
    # La música baja sola cuando se habla, y entra y sale suave.
    "musica_baja_al_hablar": True,
    "musica_fundido": True,
    "memes_enabled": True,
    "memes_sugeridos": True,
    # SEO: los títulos de Shorts del juego que andan hoy en YouTube.
    "seo_tendencias": True,
    "memes_estilo": "Recuadro",
    # {juego: género} (pipeline/generos.py). Las listas juegos_shooter y
    # juegos_aventura se siguen escribiendo para las estadísticas.
    "generos_juegos": {},
    # Limpieza
    "dias_limpieza": 7
}


# Claves que config.json puede traer y que se ignoran a proposito: el valor
# que quedo ahi no vale. Casi todas las movia el launcher viejo (clipbot/,
# borrado el 10/10).
CLAVES_IGNORADAS = {
    # Es logica interna, fija en pipeline.watcher.DURACION_MINIMA: descarta
    # grabaciones rotas o demasiado cortas. Con la barra del launcher viejo
    # (0 a 60, y se movia con la rueda del mouse) llego a quedar en 60 y el
    # bot descartaba clips buenos de 57 segundos.
    "duracion_minima",
    # La musica la decide el tipo de clip (pipeline/edicion.py); el bot nunca
    # la leyo, era un interruptor del launcher viejo.
    "silenciar_aventura",
    # La fecha de la limpieza automatica del launcher viejo. La de ahora
    # (PRODUCCION → Limpieza) no la usa.
    "ultima_limpieza",
    # La guarda el launcher, pero lo que vale es el numero de videos por dia:
    # el perfil se recalcula de el al abrir (launcher/tabs/ajustes.py).
    "perfil_creador",
}

# Cantidad de API keys anunciada la ultima vez (-1 = todavia no se anuncio).
_ultimas_keys = -1


# La última lectura buena de config.json (F4, 15/11): si una lectura falla
# —por ejemplo, justo mientras el launcher lo reemplaza—, se sigue con esta y
# no con los valores de fábrica (modo «TODO», 99 videos por día).
_ULTIMA_BUENA = {}


def cargar_configuracion():
    global _ULTIMA_BUENA
    config = DEFAULT_CONFIG.copy()
    try:
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r', encoding='utf-8-sig') as f:
                datos = json.load(f)
            if not isinstance(datos, dict):
                raise ValueError("config.json no es un diccionario")
            _ULTIMA_BUENA = dict(datos)
    except Exception:
        datos = dict(_ULTIMA_BUENA)
    else:
        datos = datos if os.path.exists(CONFIG_FILE) else {}
    config.update(datos)
    # Convertir listas a tuplas si es necesario
    if "fuentes" in datos: config["fuentes"] = [tuple(f) for f in datos["fuentes"]]
    if "extensiones_validas" in config: config["extensiones_validas"] = tuple(config["extensiones_validas"])
    for clave in CLAVES_IGNORADAS:
        config.pop(clave, None)

    # Leer API keys desde .env (prioridad sobre config.json)
    env_file = ENV_FILE
    if os.path.exists(env_file):
        try:
            env_keys = claves.leer("groq", env_file)
            if env_keys:
                config["api_keys_groq"] = env_keys
                # Solo avisar cuando CAMBIA la cantidad. El scheduler llama a
                # recargar() cada 10 segundos, asi que este print salia 6 veces
                # por minuto y tapaba todo lo demas en la consola.
                global _ultimas_keys
                if len(env_keys) != _ultimas_keys:
                    from shared import diagnostico
                    diagnostico.anotar(f"{len(env_keys)} keys de Groq cargadas desde .env")
                    _ultimas_keys = len(env_keys)
        except Exception as e:
            print(f"⚠️ Error leyendo .env: {e}")

    return config

GLOBAL_CONFIG = cargar_configuracion()


def recargar():
    """Relee config.json y actualiza GLOBAL_CONFIG EN SU LUGAR."""
    nueva = cargar_configuracion()
    GLOBAL_CONFIG.clear()
    GLOBAL_CONFIG.update(nueva)
    return GLOBAL_CONFIG


def get_current_api_key(index):
    keys = GLOBAL_CONFIG.get("api_keys_groq", [])
    if not keys: return ""
    return keys[index % len(keys)]


def uploader_yt_modulo():
    """Decide que uploader de YouTube usar segun el flag de Ajustes.
    True  -> pipeline.uploaders.youtube_api (API v3)
    False -> pipeline.uploaders.youtube_selenium (asistido, comportamiento original)
    """
    if GLOBAL_CONFIG.get("youtube_api_enabled", False):
        return "pipeline.uploaders.youtube_api"
    return "pipeline.uploaders.youtube_selenium"
