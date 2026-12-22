# -*- coding: utf-8 -*-
"""Ventanas al frente en Windows, sin pelearse con el sistema.

Windows no deja que un programa se ponga adelante solo si no es el que el
usuario acaba de tocar: la ventana aparece, pero detrás de lo que haya
abierto. Pasaba al volver de la bandeja y con doble clic en el widget (que es
otro proceso). Tres herramientas:

  · traer_al_frente: la sube por encima de todo un instante y la suelta, y
    pide el foco. Queda adelante como cualquier programa recién abierto,
    NO "siempre visible": la próxima ventana que abras la tapa normal.
  · mantener_arriba: para el widget, que sí es "siempre visible". Windows a
    veces le saca esa marca cuando el Explorador o el navegador se activan;
    se la vuelve a poner sin robar el foco ni moverlo.
  · ceder_el_frente: el proceso que el usuario tocó (el widget) le da permiso
    a los demás para ponerse adelante.

Fuera de Windows no hacen nada. `_user32` es para las pruebas.
"""
import sys
import ctypes

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
ASFW_ANY = -1

_cargado = None


def _user32():
    """user32 con los tipos puestos: un HWND es un puntero, y pasarlo como
    int suelto en Windows de 64 bits puede llegar cortado."""
    global _cargado
    if _cargado is None:
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u.SetWindowPos.restype = ctypes.c_int
        u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        u.AllowSetForegroundWindow.argtypes = [ctypes.c_uint]
        _cargado = u
    return _cargado


def _en_windows(plataforma):
    return (plataforma or sys.platform) == "win32"


def traer_al_frente(hwnd, _user32_=None, plataforma=None):
    """Adelante de todo, una vez. No la deja fija arriba."""
    if not hwnd or (_user32_ is None and not _en_windows(plataforma)):
        return False
    try:
        u = _user32_ or _user32()
        banderas = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
        u.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, banderas)
        u.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, banderas)
        u.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def mantener_arriba(hwnd, _user32_=None, plataforma=None):
    """Vuelve a marcarla "siempre visible", sin foco ni movimiento."""
    if not hwnd or (_user32_ is None and not _en_windows(plataforma)):
        return False
    try:
        u = _user32_ or _user32()
        u.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                       SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        return True
    except Exception:
        return False


def ceder_el_frente(_user32_=None, plataforma=None):
    """Este proceso es el que tocó el usuario: deja que otro pase adelante."""
    if _user32_ is None and not _en_windows(plataforma):
        return False
    try:
        u = _user32_ or _user32()
        u.AllowSetForegroundWindow(ASFW_ANY & 0xFFFFFFFF)
        return True
    except Exception:
        return False
