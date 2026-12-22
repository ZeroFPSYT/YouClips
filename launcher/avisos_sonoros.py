# -*- coding: utf-8 -*-
"""Las voces de aviso: «Clips a procesar» (Select) y «La vista previa está
lista» (el preview). Son fijas, no se eligen: las graba el usuario y van en
launcher/sonidos/ (ver el LEEME.txt de esa carpeta). Si falta el archivo,
suena el aviso de Windows."""
import os
import sys

CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sonidos")
SELECT = "clips_a_procesar.wav"
PREVIEW = "vista_previa_lista.wav"


def ruta(nombre):
    return os.path.join(CARPETA, nombre)


def sonar(nombre):
    """Sin esperar a que termine. Nunca falla: un aviso no corta nada."""
    try:
        if sys.platform.startswith("win"):
            import winsound
            archivo = ruta(nombre)
            if os.path.isfile(archivo):
                winsound.PlaySound(archivo, winsound.SND_FILENAME | winsound.SND_ASYNC
                                   | winsound.SND_NODEFAULT)
            else:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            return
        from PySide6.QtWidgets import QApplication
        QApplication.beep()
    except Exception:
        pass
