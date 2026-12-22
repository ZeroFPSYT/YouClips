# -*- coding: utf-8 -*-
"""La limpieza de AJUSTES → SISTEMA → MANTENIMIENTO.

Borra lo que tenga más de N días en las carpetas que se eligieron. Corre
sola una vez por día al abrir el launcher, o cuando se aprieta «Borrar
ahora». Un clip de Publicados se va con sus archivos acompañantes (título,
registro del render, estado de subida), aunque alguno sea más nuevo.
"""
import os
import time
from datetime import date

from shared.paths import (CARPETA_TEMP, CARPETA_SUBIDOS, CARPETA_PROCESADOS,
                          CARPETA_SALIDA)
from shared.protocol import hermanos

NADA = "Nada"
TEMPORALES = "Temporales"
# Hasta el 10/10 decía «Subidos y temporales», como se llamaba la carpeta.
SUBIDOS = "Publicados y temporales"
TODOS = "Todos los archivos"
OPCIONES = [NADA, TEMPORALES, SUBIDOS, TODOS]

VIDEOS = (".mp4", ".mkv", ".mov", ".avi", ".flv", ".ts")


def carpetas(que, rutas=None):
    """Las carpetas que borra cada opción, de la más inofensiva a la que no."""
    temp, subidos, procesados = rutas or (CARPETA_TEMP, CARPETA_SUBIDOS, CARPETA_PROCESADOS)
    return {TEMPORALES: [temp],
            SUBIDOS: [temp, subidos],
            TODOS: [temp, subidos, procesados]}.get(que, [])


def _viejos(carpeta, corte):
    """Los archivos de la carpeta (sin entrar en subcarpetas) anteriores al corte."""
    try:
        entradas = list(os.scandir(carpeta))
    except OSError:
        return []
    viejos = []
    for e in entradas:
        try:
            if e.is_file() and e.stat().st_mtime < corte:
                viejos.append(e.path)
        except OSError:
            pass
    return viejos


def originales_en_uso(listos=None):
    """Los originales de los clips que todavía esperan en Listos: «Deshacer»
    los necesita (F6, 15/11: la limpieza «Todos» los borraba por viejos)."""
    import json
    usados = set()
    try:
        nombres = os.listdir(listos or CARPETA_SALIDA)
    except OSError:
        return usados
    for n in nombres:
        if not n.endswith("_RENDER_INFO.json"):
            continue
        try:
            with open(os.path.join(listos or CARPETA_SALIDA, n), encoding="utf-8") as f:
                original = ((json.load(f) or {}).get("edicion") or {}).get("original")
        except Exception:
            continue
        if original:
            usados.add(os.path.normcase(os.path.abspath(original)))
    return usados


def limpiar(que, dias, ahora=None, rutas=None, listos=None):
    """Borra y devuelve (archivos borrados, bytes liberados, no se pudieron).

    Un archivo en uso (Windows no deja borrarlo) se saltea: queda para la
    próxima. Un original que un clip de Listos todavía necesita, también.
    """
    corte = (ahora or time.time()) - max(1, int(dias)) * 86400
    en_uso = originales_en_uso(listos)
    borrar = []
    for carpeta in carpetas(que, rutas):
        for ruta in _viejos(carpeta, corte):
            if os.path.normcase(os.path.abspath(ruta)) in en_uso:
                continue
            borrar.append(ruta)
            if ruta.lower().endswith(VIDEOS):
                borrar.extend(h for h in hermanos(ruta) if os.path.exists(h))
    cuantos, liberado, fallidos = 0, 0, 0
    for ruta in dict.fromkeys(borrar):
        try:
            peso = os.path.getsize(ruta)
            os.remove(ruta)
        except FileNotFoundError:
            continue
        except OSError:
            fallidos += 1
            continue
        cuantos += 1
        liberado += peso
    return cuantos, liberado, fallidos


def toca_hoy(config, hoy=None):
    """True si hay algo elegido y hoy todavía no se limpió."""
    if config.get("limpieza_que", NADA) not in OPCIONES[1:]:
        return False
    return config.get("limpieza_ultima") != (hoy or date.today().isoformat())


def resumen(cuantos, liberado, fallidos=0):
    """El texto para la consola y la tarjeta."""
    if not cuantos and not fallidos:
        return "no había nada para borrar"
    mb = liberado / (1024 * 1024)
    tamano = f"{mb / 1024:.1f} GB" if mb >= 1024 else f"{mb:.0f} MB"
    texto = f"{cuantos} archivo{'s' if cuantos != 1 else ''} borrado{'s' if cuantos != 1 else ''}, {tamano} liberados"
    if fallidos:
        texto += f" ({fallidos} en uso, quedan para la próxima)"
    return texto
