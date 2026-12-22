# -*- coding: utf-8 -*-
"""Modo prueba: el bot hace todo igual y no publica nada.

Graba, recorta, arma los titulos y abre la verificacion como siempre. Cuando
llega la hora de subir, en vez de llamar al uploader dice que se habria
subido y con que titulo, y guarda el clip en Prueba/ con todo lo que lo
acompana. Sirve para probar cambios sin gastar la cuota de YouTube ni
publicar clips de prueba.

Lo que NO toca, a proposito:
  · stats_log.json: PRODUCCION y la memoria del SEO leen de ahi. Un clip que
    nunca se publico no tiene vistas, y el SEO aprenderia de un fantasma.
  · history.json: el cupo diario y la frecuencia son de subidas reales. Una
    prueba no gasta una subida del dia ni hace esperar a la siguiente.

El interruptor se lee del config.json en el momento en que se decide, no del
que el bot recarga cada diez segundos: prenderlo tiene que valer para el clip
que esta por subirse, no para el siguiente.
"""
import os
import json
import time
import shutil
from datetime import datetime

from shared.paths import CONFIG_FILE, CARPETA_PRUEBA
from shared.protocol import (
    ruta_metadata, ruta_render_info, ruta_upload_status, ruta_postergado,
    ruta_decision, ruta_hermana,
)

SUF_PRUEBA = "_PRUEBA.json"

# Lo que viaja con el clip a Prueba/ (se puede mirar despues) y lo que se
# borra (es estado de la cola, que en Prueba/ ya no significa nada).
_SE_LLEVA = (ruta_metadata, ruta_render_info)
_SE_BORRA = (ruta_upload_status, ruta_postergado, ruta_decision)


# Lo último que se leyó bien de cada config.json.
_ULTIMO = {}


def activo(ruta_config=None):
    """True si el modo prueba esta prendido en el config.json.

    Si no se puede leer, nunca «apagado»: el launcher lo reemplaza al guardar
    y en ese instante Windows no deja abrirlo (22/12: leía apagado un modo
    prueba prendido, y el clip se publicaba). Se reintenta, después vale lo
    último que se leyó bien y, si no hay, prendido: un clip que va a Prueba
    se recupera; uno publicado, no. Sin archivo (recién instalado), apagado.
    """
    ruta = ruta_config or CONFIG_FILE
    for intento in range(5):
        try:
            # utf-8-sig, como pipeline/config.py: con el archivo guardado «con
            # BOM» esto fallaba siempre, el modo prueba se leía apagado y un
            # clip aprobado «en prueba» se publicaba de verdad.
            with open(ruta, encoding="utf-8-sig") as f:
                _ULTIMO[ruta] = bool(json.load(f).get("modo_prueba", False))
            return _ULTIMO[ruta]
        except FileNotFoundError:
            return _ULTIMO.get(ruta, False)
        except Exception:
            if intento < 4:
                time.sleep(0.05)
    return _ULTIMO.get(ruta, True)


def leer_titulos(video_path):
    """Los titulos que se habrian subido, del _METADATA.txt."""
    datos = {}
    try:
        with open(ruta_metadata(video_path), encoding="utf-8") as f:
            for linea in f:
                if ":" in linea:
                    clave, valor = linea.split(":", 1)
                    datos[clave.strip()] = valor.strip()
    except Exception:
        pass
    return datos


def simular(plataforma, video_path):
    """Hace de uploader: avisa que se habria subido y devuelve exito (0)."""
    meta = leer_titulos(video_path)
    clave = "TITULO_YT" if plataforma == "YouTube" else "TITULO_TT"
    titulo = meta.get(clave) or "(sin título)"
    print(f"🧪 MODO PRUEBA: no se sube a {plataforma}. Se habría subido como:")
    print(f"   «{titulo}»")
    return 0


def _destino_libre(carpeta, nombre):
    """Una ruta en `carpeta` que no pise un clip de una prueba anterior."""
    base, ext = os.path.splitext(nombre)
    ruta = os.path.join(carpeta, nombre)
    n = 2
    while os.path.exists(ruta):
        ruta = os.path.join(carpeta, f"{base}_{n}{ext}")
        n += 1
    return ruta


def archivar(video_path, plataformas, carpeta=None, ahora=None):
    """Guarda el clip en Prueba/ con sus archivos y un resumen de la prueba.

    `plataformas` es lo que se habria hecho: {"YouTube": "🧪", ...}, o vacio
    si el clip se descarto. Devuelve la ruta nueva del video.
    """
    carpeta = carpeta or CARPETA_PRUEBA
    os.makedirs(carpeta, exist_ok=True)
    meta = leer_titulos(video_path)

    destino = _destino_libre(carpeta, os.path.basename(video_path))
    shutil.move(video_path, destino)
    for ruta_de in _SE_LLEVA:
        origen = ruta_de(video_path)
        if os.path.exists(origen):
            shutil.move(origen, ruta_de(destino))
    for ruta_de in _SE_BORRA:
        ruta = ruta_de(video_path)
        if os.path.exists(ruta):
            try:
                os.remove(ruta)
            except Exception:
                pass

    resumen = {
        "fecha": (ahora or datetime.now()).strftime("%Y-%m-%d %H:%M"),
        "plataformas": plataformas,
        "titulo_yt": meta.get("TITULO_YT", "") if "YouTube" in plataformas else "",
        "titulo_tt": meta.get("TITULO_TT", "") if "TikTok" in plataformas else "",
    }
    try:
        with open(ruta_hermana(destino, SUF_PRUEBA), "w", encoding="utf-8") as f:
            json.dump(resumen, f, indent=2, ensure_ascii=False)
    except Exception:
        pass
    return destino
