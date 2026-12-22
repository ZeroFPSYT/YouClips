# -*- coding: utf-8 -*-
"""Nombres y formato de los archivos de IPC entre los tres procesos.

Centralizar esto evita que un cambio de sufijo en un proceso rompa al otro
en silencio.
"""
import os

# --- Marcadores que el bot imprime por stdout y el launcher parsea ---
MARCA_PREVIEW = "PREVIEW_REQUEST:"
# Multiclips: los clips en espera, para que el usuario elija en la ventana Select.
MARCA_SELECT = "SELECT_REQUEST:"
MARCA_STATUS = "[STATUS]"
MARCA_VIDEO = "[VIDEO]"
MARCA_FONT = "[FONT]"
MARCA_MUSIC = "[MUSIC]"
MARCA_GAME = "[GAME]"
MARCA_MODE = "[MODE]"
# Contadores para el widget: videos de hoy, cola pendiente y las marcas
# de tiempo de la ultima y la proxima subida, en JSON.
MARCA_STATS = "[STATS]"
# El avance de un render: el launcher lo muestra en una sola línea, que se
# actualiza («🔥 Renderizando ▓▓▓▓░░░░░░ 40 %»). Empieza con «[»: no va al
# registro.
MARCA_PROGRESO = "[PROGRESS]"

# --- Sufijos de archivos por video ---
SUF_METADATA = "_METADATA.txt"
SUF_DECISION = "_UPLOAD_DECISION.json"
SUF_RENDER_INFO = "_RENDER_INFO.json"
SUF_UPLOAD_STATUS = "_UPLOAD_STATUS.json"
SUF_POSTERGADO = "_POSTERGADO.json"

def sin_etiquetas(valor):
    """Lo mismo, sin «<» ni «>» en ningún texto (también adentro de listas y
    diccionarios).

    Qt muestra como HTML cualquier texto que parezca tener etiquetas, y lo
    que escribe una IA sobre un clip puede traer texto ajeno: el chat del
    juego, el nombre de otro jugador, una página abierta. Una etiqueta de
    imagen que apunte a otra PC hace que Windows se presente ante ella con
    tu usuario. Sin esos dos signos no hay etiqueta posible.
    """
    if isinstance(valor, str):
        return valor.replace("<", "").replace(">", "")
    if isinstance(valor, dict):
        return {k: sin_etiquetas(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return type(valor)(sin_etiquetas(v) for v in valor)
    return valor


VIDEOS = (".mp4", ".mkv", ".mov", ".avi", ".webm")


def es_video(ruta):
    """True si esa ruta es un archivo de video que existe."""
    return (isinstance(ruta, str) and ruta.lower().endswith(VIDEOS)
            and os.path.isfile(ruta))


def ruta_hermana(video_path, sufijo):
    """Devuelve la ruta del archivo hermano de un video.

    Cambia la extension por el sufijo. Solo la del final: con `replace` una
    carpeta llamada «clips.mp4» tambien cambiaba y el hermano quedaba en
    otro lado.
    """
    return os.path.splitext(video_path)[0] + sufijo


def ruta_metadata(video_path):
    return ruta_hermana(video_path, SUF_METADATA)


def ruta_decision(video_path):
    return ruta_hermana(video_path, SUF_DECISION)


def ruta_render_info(video_path):
    return ruta_hermana(video_path, SUF_RENDER_INFO)


def ruta_upload_status(video_path):
    return ruta_hermana(video_path, SUF_UPLOAD_STATUS)


def ruta_postergado(video_path):
    return ruta_hermana(video_path, SUF_POSTERGADO)


def hermanos(video_path):
    """Todos los archivos que acompanan a un video renderizado."""
    return [ruta_metadata(video_path), ruta_render_info(video_path),
            ruta_upload_status(video_path), ruta_postergado(video_path),
            ruta_decision(video_path)]
