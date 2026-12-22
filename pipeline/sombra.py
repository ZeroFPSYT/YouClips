# -*- coding: utf-8 -*-
"""El registro de aciertos de recorte, música y subtítulos.

Empezó en la fase 2, cuando solo se proponían. Desde la fase 3 se aplican
(pipeline/edicion.py), y el 👍/👎 del preview sigue quedando anotado acá como
registro: no decide nada solo.

sombra.json guarda, por clip y por tipo, la propuesta y el veredicto. Si el usuario
cambia de opinión en el mismo clip, vale el último.
"""
import os
import json
from datetime import datetime

from shared.paths import SOMBRA_FILE

ARCHIVO = SOMBRA_FILE
TIPOS = ("recorte", "musica", "subtitulos", "memes", "gancho")
NOMBRES = {"recorte": "recorte", "musica": "música", "subtitulos": "subtítulos",
           "memes": "memes", "gancho": "gancho"}


def leer(ruta=None):
    try:
        with open(ruta or ARCHIVO, encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except Exception:
        return {}


def anotar(tipo, clip, propuesta, bien, ruta=None, ahora=None):
    """Guarda si la propuesta estuvo bien. `clip` es el nombre del archivo."""
    ruta = ruta or ARCHIVO
    datos = leer(ruta)
    datos.setdefault(tipo, {})[clip] = {
        "bien": bool(bien),
        "propuesta": propuesta,
        "fecha": (ahora or datetime.now()).strftime("%Y-%m-%d %H:%M"),
    }
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=2, ensure_ascii=False)
    os.replace(tmp, ruta)


def aciertos(ruta=None):
    """{tipo: (bien, total)} de lo que el usuario ya juzgó."""
    datos = leer(ruta)
    salida = {}
    for tipo in TIPOS:
        juzgados = list((datos.get(tipo) or {}).values())
        salida[tipo] = (sum(1 for j in juzgados if j.get("bien")), len(juzgados))
    return salida


def resumen(ruta=None):
    """Una línea para AJUSTES. "" si todavía no se juzgó nada."""
    partes = [f"{NOMBRES[t]} {bien}/{total}"
              for t, (bien, total) in aciertos(ruta).items() if total]
    return ("Aciertos según tus 👍/👎: " + " · ".join(partes)) if partes else ""
