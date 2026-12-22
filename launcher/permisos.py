# -*- coding: utf-8 -*-
"""Que las otras cuentas de la PC no puedan cambiar el programa.

En una carpeta creada directo en un disco (C:\\YouClips), Windows deja que
cualquier usuario de la PC modifique lo de adentro: podía cambiar el código,
que después corre con tu cuenta, tus claves y tus sesiones (22/12). Lo corre
INSTALAR.bat. Las demás cuentas lo pueden seguir leyendo.

En tu carpeta de usuario y en Archivos de programa no hace falta. En la raíz
de un disco no se toca nada: serían los permisos del disco entero.

Correr:  python -m launcher.permisos
"""
import os
import re
import subprocess
import sys

from shared.paths import BASE_DIR, SIN_VENTANA, de_windows

CERRADA, NO_HACE_FALTA, NO_SE_PUDO = "cerrada", "no hace falta", "no se pudo"
# «Usuarios autentificados»: todas las cuentas. Por número: el nombre cambia
# con el idioma de Windows.
TODOS = "*S-1-5-11"


def hace_falta(carpeta, entorno=None):
    entorno = os.environ if entorno is None else entorno
    carpeta = os.path.normcase(os.path.abspath(carpeta))
    if os.path.dirname(carpeta) == carpeta or carpeta.startswith("\\\\"):
        return False
    for clave in ("USERPROFILE", "ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        segura = entorno.get(clave)
        if segura and (carpeta + os.sep).startswith(
                os.path.normcase(os.path.abspath(segura)).rstrip(os.sep) + os.sep):
            return False
    return True


def _correr(*orden):
    return subprocess.run(orden, capture_output=True, text=True, errors="replace",
                          timeout=120, creationflags=SIN_VENTANA)


def cerrar(carpeta=BASE_DIR, _correr=_correr):
    """Primero te da el control a vos y recién después se lo saca a los demás:
    si algo falla en el medio, no te quedás afuera."""
    if not hace_falta(carpeta):
        return NO_HACE_FALTA
    icacls = de_windows("System32", "icacls.exe")
    try:
        yo = re.search(r"S-1-[\d-]+", _correr(de_windows("System32", "whoami.exe"),
                                             "/user", "/fo", "csv", "/nh").stdout or "")
        if not yo:
            return NO_SE_PUDO
        for orden in (("/grant", f"*{yo.group(0)}:(OI)(CI)F"), ("/inheritance:d",),
                      ("/remove:g", TODOS)):
            if _correr(icacls, carpeta, *orden).returncode != 0:
                return NO_SE_PUDO
    except Exception:
        return NO_SE_PUDO
    return CERRADA


if __name__ == "__main__":
    sys.exit(1 if os.name == "nt" and cerrar() == NO_SE_PUDO else 0)
