# -*- coding: utf-8 -*-
"""Las skins del widget flotante (decisión del usuario, 10/10).

Dos clases:
  · «Clásico»: el widget de siempre, dibujado entero por el código. No
    tiene carpeta: viene adentro del programa y es al que se vuelve si algo
    falla.
  · Con arte: una carpeta en Temas/Widget con su skin.json y dos imágenes
    con fondo transparente, la normal y la de «trabajando» (mientras el bot
    renderiza o sube). El arte trae los aros vacíos; el widget pinta adentro
    el relleno (según el color elegido), los arcos de avance, los íconos y
    los textos. skin.json dice dónde está cada esfera, en píxeles de la
    imagen: [x del centro, y del centro, radio del hueco].

    {"nombre": "Dragón",
     "arte": {"normal": "normal.png", "trabajando": "trabajando.png"},
     "esferas": {"centro": [374.6, 355, 140], "arriba_der": [...],
                 "abajo_izq": [...], "abajo_der": [...]},
     "anchos": {"Pequeño": 180, "Mediano": 240, "Grande": 300}}

Las esferas chicas, en orden: arriba a la derecha va la CPU (o «Hoy»),
abajo a la izquierda la GPU (o la cola) y abajo a la derecha la RAM (o el
render), como en el Clásico.

Sin Qt: lo usan el widget, que es otro proceso, y APARIENCIA.
"""
import os
import json

from shared.paths import TEMAS_WIDGET_DIR

CLASICO = "Clasico"
ARCHIVO = "skin.json"
ESFERAS = ("centro", "arriba_der", "abajo_izq", "abajo_der")
ANCHOS = {"Pequeño": 180, "Mediano": 240, "Grande": 300}


def clasico(problemas=None):
    return {"carpeta": CLASICO, "nombre": "Clásico", "tipo": "clasico",
            "autor": "YouClips", "descripcion": "El de siempre, dibujado por el programa.",
            "problemas": list(problemas or [])}


def _numeros(dato):
    try:
        x, y, r = (float(v) for v in dato)
    except (TypeError, ValueError):
        return None
    return (x, y, r) if r > 0 else None


def cargar(carpeta, temas_dir=None):
    """La skin pedida. Siempre devuelve una usable: si la carpeta falta o el
    skin.json está mal, el Clásico con el motivo en `problemas`."""
    if not carpeta or carpeta == CLASICO:
        return clasico()
    base = os.path.join(temas_dir or TEMAS_WIDGET_DIR, carpeta)
    try:
        with open(os.path.join(base, ARCHIVO), encoding="utf-8-sig") as f:
            datos = json.load(f)
    except FileNotFoundError:
        return clasico([f"no se encontró {carpeta}/{ARCHIVO}: se usa el Clásico"])
    except Exception as e:
        return clasico([f"{carpeta}/{ARCHIVO} ilegible ({e}): se usa el Clásico"])
    if not isinstance(datos, dict):
        return clasico([f"{carpeta}/{ARCHIVO} no es un objeto: se usa el Clásico"])

    arte = datos.get("arte") or {}
    # Solo el nombre del archivo: una skin no apunta afuera de su carpeta.
    normal = os.path.join(base, os.path.basename(str(arte.get("normal") or "")))
    if not arte.get("normal") or not os.path.isfile(normal):
        return clasico([f"{carpeta}: falta la imagen normal: se usa el Clásico"])
    trabajando = os.path.join(base, os.path.basename(str(arte.get("trabajando") or "")))
    problemas = []
    if not arte.get("trabajando") or not os.path.isfile(trabajando):
        trabajando = normal
        problemas.append("sin imagen de «trabajando»: se usa la normal")

    esferas = {}
    for nombre in ESFERAS:
        valor = _numeros((datos.get("esferas") or {}).get(nombre))
        if valor is None:
            return clasico([f"{carpeta}: falta la esfera «{nombre}»: se usa el Clásico"])
        esferas[nombre] = valor

    anchos = dict(ANCHOS)
    for nombre, valor in (datos.get("anchos") or {}).items():
        if nombre in anchos and isinstance(valor, (int, float)) and 100 <= valor <= 800:
            anchos[nombre] = int(valor)

    return {"carpeta": carpeta, "nombre": str(datos.get("nombre") or carpeta),
            "tipo": "arte", "autor": str(datos.get("autor") or ""),
            "descripcion": str(datos.get("descripcion") or ""),
            "normal": normal, "trabajando": trabajando,
            "esferas": esferas, "anchos": anchos, "problemas": problemas}


def listar(temas_dir=None):
    """[{carpeta, nombre}]: el Clásico primero y después las carpetas."""
    salida = [{"carpeta": CLASICO, "nombre": "Clásico"}]
    base = temas_dir or TEMAS_WIDGET_DIR
    try:
        carpetas = sorted(os.listdir(base), key=str.lower)
    except OSError:
        return salida
    for carpeta in carpetas:
        if os.path.isfile(os.path.join(base, carpeta, ARCHIVO)):
            skin = cargar(carpeta, temas_dir=base)
            if skin["tipo"] == "arte":
                salida.append({"carpeta": carpeta, "nombre": skin["nombre"]})
    return salida
