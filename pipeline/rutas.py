# -*- coding: utf-8 -*-
"""Carpetas que el usuario puede cambiar.

`shared/paths.py` guarda los valores de fabrica y NO lee configuracion: es
solo constantes, sin logica ni estado, y por eso los tres procesos pueden
compartirlo sin pisarse. Cuando una carpeta pasa a ser elegible, el que
decide es este modulo, que si mira GLOBAL_CONFIG.

Por ahora solo la musica. Las carpetas de trabajo (salida, procesados,
subidos) siguen fijas bajo la carpeta del proyecto: volverlas elegibles son
29 puntos repartidos en cuatro archivos del pipeline, y eso merece su propio
cambio y sus propias pruebas, no venir de arrastre con una pestana nueva.
"""
import os
import unicodedata

from shared.paths import MUSIC_SHOOTER, MUSIC_CHARLA, MUSIC_AVENTURA
from pipeline.config import GLOBAL_CONFIG

# La carpeta elegida es la RAIZ; adentro se mantienen las tres subcarpetas por
# categoria, que es como ya estaba organizada la musica.
SUBCARPETAS = {
    "Shooter": "Frenetica",
    "Charla": "Relax",
    "Aventura": "Aventura",
}

DE_FABRICA = {
    "Shooter": MUSIC_SHOOTER,
    "Charla": MUSIC_CHARLA,
    "Aventura": MUSIC_AVENTURA,
}


def _sin_acentos(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.strip().lower())
                   if not unicodedata.combining(c))


def _adentro(raiz, nombre):
    """La subcarpeta `nombre` de la raíz elegida. Si no está con ese nombre
    exacto: la que se llama igual con acento («Frenética»), o la misma raíz
    si lo que se eligió en AJUSTES fue directamente esa carpeta (buscaba en
    Frenetica\\Frenetica y el clip salía sin música, 21/12)."""
    exacta = os.path.join(raiz, nombre)
    if os.path.isdir(exacta):
        return exacta
    buscada = _sin_acentos(nombre)
    try:
        for otra in sorted(os.listdir(raiz)):
            if _sin_acentos(otra) == buscada and os.path.isdir(os.path.join(raiz, otra)):
                return os.path.join(raiz, otra)
    except OSError:
        return exacta
    suya = os.path.basename(os.path.normpath(raiz))
    if _sin_acentos(suya) == buscada:
        return raiz
    if _sin_acentos(suya) in {_sin_acentos(n) for n in SUBCARPETAS.values()}:
        # Eligió la carpeta de otro estilo: la de este está al lado.
        return os.path.join(os.path.dirname(os.path.normpath(raiz)), nombre)
    return exacta


def musica(categoria):
    """Carpeta de musica para esa categoria.

    Si el usuario eligio una raiz y existe, se usa su subcarpeta. Si no
    eligio, o si la ruta que eligio ya no esta (un disco externo que no
    conecto), se vuelve a la de fabrica en vez de devolver algo que no
    existe: el render sigue, sin musica, en lugar de fallar.
    """
    raiz = (GLOBAL_CONFIG.get("carpeta_musica") or "").strip()
    if raiz and os.path.isdir(raiz):
        return _adentro(raiz, SUBCARPETAS.get(categoria, "Relax"))
    return DE_FABRICA.get(categoria, MUSIC_CHARLA)
