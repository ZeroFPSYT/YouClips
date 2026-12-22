# -*- coding: utf-8 -*-
"""Vista previa de una skin: la que trae, o la que generamos nosotros.

El orden es siempre el mismo:

1. Si la skin trae su propia imagen (`preview.gif` o `preview.png`), se usa
   esa. Es la del autor y manda.
2. Si no, se dibuja el launcher con esa skin y se lo captura.

El segundo camino existe porque el primero tiene dos agujeros. Una skin de
cinco lineas que cambia cuatro colores no va a traer imagen, y tiene que
mostrar algo igual. Y una imagen hecha a mano envejece: si manana se agrega
una pestana, todos los PNG que anden dando vueltas siguen mostrando el
launcher viejo. Lo generado se dibuja con el codigo de hoy, asi que no puede
quedar desactualizado.

Qt dibuja una ventana a una imagen sin mostrarla, asi que la vista previa es
el launcher de verdad: misma disposicion, mismas fuentes, mismos colores. No
es un esquema aproximado.
"""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QPainter, QColor

ARCHIVOS_PROPIOS = ("preview.gif", "preview.png")
SEPARACION_HOJA = 16


def archivo_propio(skin):
    """La imagen que trae la skin, o None. El .gif gana: muestra mas."""
    if not skin.carpeta:
        return None
    for nombre in ARCHIVOS_PROPIOS:
        ruta = os.path.join(skin.carpeta, nombre)
        if os.path.isfile(ruta):
            return ruta
    return None


def _ventana_muda(skin, config):
    """Una ventana solo para dibujar: sin latido, sin bot, sin tocar nada."""
    from launcher.ventana import VentanaLauncher
    return VentanaLauncher(skin, dict(config), lambda c: None, modo_preview=True)


def render(skin, config, pestana=0, ancho=None):
    """Dibuja el launcher con esa skin y devuelve la imagen.

    `pestana` elige cual mostrar. `ancho` la escala manteniendo proporcion.
    """
    ventana = _ventana_muda(skin, config)
    try:
        if 0 <= pestana < ventana.tabs.count():
            ventana.tabs.setCurrentIndex(pestana)
        pixmap = ventana.grab()
    finally:
        ventana.close()
        ventana.deleteLater()

    if ancho and pixmap.width() and ancho != pixmap.width():
        pixmap = pixmap.scaledToWidth(ancho, Qt.SmoothTransformation)
    return pixmap


def hoja_de_contacto(skin, config, ancho_pestana=460):
    """Las cuatro pestanas en una sola imagen, una al lado de la otra.

    Es la respuesta al "un gif mostrando todas las pestanas" sin depender de
    una libreria para codificar GIF animado: misma informacion, imagen quieta,
    y se ve en cualquier lado.
    """
    ventana = _ventana_muda(skin, config)
    try:
        cuantas = ventana.tabs.count()
        tomas = []
        for i in range(cuantas):
            ventana.tabs.setCurrentIndex(i)
            pm = ventana.grab()
            if ancho_pestana and pm.width():
                pm = pm.scaledToWidth(ancho_pestana, Qt.SmoothTransformation)
            tomas.append(pm)
    finally:
        ventana.close()
        ventana.deleteLater()

    if not tomas:
        return QPixmap()

    alto = max(pm.height() for pm in tomas)
    ancho = sum(pm.width() for pm in tomas) + SEPARACION_HOJA * (len(tomas) - 1)

    hoja = QPixmap(ancho, alto)
    hoja.fill(QColor(skin.colores["bg_primary"]))
    pintor = QPainter(hoja)
    x = 0
    for pm in tomas:
        pintor.drawPixmap(x, 0, pm)
        x += pm.width() + SEPARACION_HOJA
    pintor.end()
    return hoja


def guardar(skin, config, ruta=None):
    """Genera la hoja de contacto y la deja como preview.png de la skin.

    Es lo que hace el boton "Generar vista previa": el autor de la skin
    aprieta una vez y tiene su imagen, sacada del launcher de verdad, sin
    abrir un grabador de pantalla.
    """
    if not skin.carpeta:
        return None
    destino = ruta or os.path.join(skin.carpeta, "preview.png")
    hoja = hoja_de_contacto(skin, config)
    if hoja.isNull():
        return None
    return destino if hoja.save(destino, "PNG") else None


def para_mostrar(skin, config, ancho=None):
    """Que hay que mostrar en el selector.

    Devuelve ("archivo", ruta) si la skin trae la suya —el que muestra decide
    si es un GIF animado o una imagen quieta— o ("render", pixmap) si la
    generamos. Nunca devuelve nada vacio: si el render falla, cae a una
    miniatura esquematica hecha con la paleta, que siempre se puede dibujar.
    """
    propio = archivo_propio(skin)
    if propio:
        return ("archivo", propio)
    try:
        return ("render", render(skin, config, ancho=ancho))
    except Exception:
        return ("render", esquema(skin, ancho or 360))


def esquema(skin, ancho=360):
    """El ultimo recurso: el launcher sugerido con cuatro rectangulos.

    No se parece tanto como el render, pero se dibuja siempre y con cualquier
    skin, asi que el selector nunca se queda con un hueco.

    Dibuja color Y forma. Mientras la forma estuvo escrita a mano, un esquema
    de colores alcanzaba; ahora una skin puede cambiar solo las esquinas y los
    grosores, y si el esquema no los mostrara, dos skins bien distintas
    tendrian la misma miniatura.
    """
    c = skin.colores
    g = skin.geometria
    alto = int(ancho * 740 / 920)
    escala = ancho / 920.0

    pm = QPixmap(ancho, alto)
    pm.fill(QColor(c["bg_primary"]))

    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)

    def medida(clave, minimo=1):
        return max(minimo, int(round(g[clave] * escala)))

    radio = medida("radio_tarjeta", 0)
    margen = medida("margen_tarjeta", 2)
    hueco = medida("espaciado", 2)

    alto_barra = medida("alto_barra", 4)
    p.fillRect(0, 0, ancho, alto_barra, QColor(c["bg_barra"]))

    y = alto_barra
    # La cabecera, si la skin la pidio. Sin esto la miniatura de una skin con
    # franja de arte seria identica a la de una sin franja.
    if g["alto_cabecera"] > 0:
        alto_cabecera = medida("alto_cabecera", 3)
        p.fillRect(0, y, ancho, alto_cabecera, QColor(c["bg_secondary"]))
        if "cabecera" in skin.imagenes:
            arte = QPixmap(skin.imagenes["cabecera"]["ruta"])
            if not arte.isNull():
                p.drawPixmap(0, y, ancho, alto_cabecera, arte)
        y += alto_cabecera

    alto_pestanas = max(5, int(alto * 0.062))
    grosor = medida("grosor_acento", 1)
    p.fillRect(0, y + alto_pestanas - grosor, ancho // 4, grosor,
               QColor(c["tab_active_border"]))

    y += alto_pestanas + hueco
    ancho_util = ancho - margen * 2

    def bloque(alto_bloque, color, x=margen, w=None):
        p.setBrush(QColor(color))
        p.drawRoundedRect(x, y, w or ancho_util, alto_bloque, radio, radio)

    alto_tarjeta = int(alto * 0.13)
    bloque(alto_tarjeta, c["bg_secondary"])
    y += alto_tarjeta + hueco

    alto_boton = int(alto * 0.07)
    mitad = (ancho_util - hueco) // 2
    radio_boton = medida("radio_boton", 0)
    p.setBrush(QColor(c["accent_ok"]))
    p.drawRoundedRect(margen, y, mitad, alto_boton, radio_boton, radio_boton)
    p.setBrush(QColor(c["accent_danger"]))
    p.drawRoundedRect(margen + mitad + hueco, y, mitad, alto_boton,
                      radio_boton, radio_boton)
    y += alto_boton + hueco

    bloque(max(1, alto - y - margen), c["card_bg"])
    p.end()
    return pm
