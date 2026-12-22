# -*- coding: utf-8 -*-
"""Las medidas de armado, sacadas de la skin.

Los margenes y la separacion entre tarjetas estaban escritos a mano en cada
pestana. Eso significaba que una skin podia cambiar los colores y las esquinas
pero la interfaz seguia igual de apretada o de aireada: la densidad es una
decision de diseno tan grande como el color, y en los temas de Afterburner es
lo primero que se nota.

Aca vive el unico lugar donde se decide, leyendo la skin.
"""
from PySide6.QtWidgets import QFrame, QVBoxLayout

from launcher.controles import ToggleSwitch


def margen(skin):
    return skin.geometria["margen_tarjeta"]


def separacion(skin):
    return skin.geometria["espaciado"]


def raiz(layout, skin):
    """Los margenes de la pestana entera y cuanto se separan sus bloques."""
    m = margen(skin)
    layout.setContentsMargins(m + 1, m - 1, m + 1, m + 1)
    layout.setSpacing(separacion(skin))
    return layout


def tarjeta(padre, skin, fondo=None, apretado=0):
    """Una tarjeta con la densidad que pida la skin.

    `apretado` descuenta separacion interna: las tarjetas de numeros sueltos
    no quieren el mismo aire que una con cinco controles adentro.
    """
    f = QFrame(padre)
    if fondo:
        f.setStyleSheet(f"QFrame {{ background-color: {fondo}; }}")
    lay = QVBoxLayout(f)
    m = margen(skin)
    lay.setContentsMargins(m, m - 2, m, m - 2)
    lay.setSpacing(max(0, separacion(skin) - 2 - apretado))
    return f, lay


def interruptor(padre, skin, texto=""):
    """Un switch pintado con la skin.

    El widget es el mismo que usa el launcher viejo. Lo que cambia es que aca
    se le pasan los colores: sin esto, una skin podia cambiar la interfaz
    entera y los interruptores de AJUSTES seguian celestes.
    """
    c = skin.colores
    return ToggleSwitch(parent=padre, text=texto, colores={
        "encendido": c["accent_primary"],
        "apagado": c["bg_tertiary"],
        # La perilla va ENCIMA del acento cuando esta encendido, asi que el
        # color correcto es el del texto sobre acento y no el de la perilla del
        # slider: con una skin de acento dorado, dorado sobre dorado no se ve.
        "perilla": c["text_on_accent"],
        "texto": c["text_primary"],
    })
