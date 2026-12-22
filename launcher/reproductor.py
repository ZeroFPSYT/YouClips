# -*- coding: utf-8 -*-
"""El VLC del preview y de Select, de los mismos bits que Python.

Python de 64 bits solo puede usar el VLC de 64 (en «Program Files») y el de
32 solo el de 32 (en «Program Files (x86)»). Antes se agregaban las dos
carpetas al PATH, primero la de 32: en la PC con Windows 10 (10/10)
no se veían los clips y salía «Abrir en el reproductor».

  · preparar(): antes de `import vlc`, le dice a python-vlc cuál usar.
  · python -m launcher.reproductor: lo revisa INSTALAR.bat.
    Sale con 0 si anda, FALTA_VLC si no hay VLC de estos bits (el .bat lo
    instala), FALTA_MODULO si falta python-vlc y NO_ARRANCA si está todo
    pero no arranca.
"""
import os
import struct
import sys

FALTA_VLC, FALTA_MODULO, NO_ARRANCA = 10, 20, 30


def bits_python():
    return struct.calcsize("P") * 8


def carpetas(entorno=None):
    """{bits: carpeta donde va VLC} en este Windows."""
    entorno = os.environ if entorno is None else entorno
    # Un Python de 32 bits ve «ProgramFiles» como la carpeta (x86): la de
    # 64 está en ProgramW6432.
    p64 = entorno.get("ProgramW6432") or r"C:\Program Files"
    p32 = entorno.get("ProgramFiles(x86)") or entorno.get("ProgramFiles") or r"C:\Program Files"
    return {64: os.path.join(p64, "VideoLAN", "VLC"), 32: os.path.join(p32, "VideoLAN", "VLC")}


def hay_vlc_en(carpeta, _existe=os.path.exists):
    return bool(carpeta) and _existe(os.path.join(carpeta, "libvlc.dll"))


def carpeta_vlc(bits=None, entorno=None, _existe=os.path.exists):
    """La carpeta del VLC que puede usar este Python, o ""."""
    carpeta = carpetas(entorno)[bits or bits_python()]
    return carpeta if hay_vlc_en(carpeta, _existe) else ""


def preparar():
    """Apunta python-vlc al VLC de los mismos bits. Devuelve la carpeta o ""."""
    if not sys.platform.startswith("win"):
        return ""
    carpeta = carpeta_vlc()
    if not carpeta:
        return ""
    os.environ["PYTHON_VLC_LIB_PATH"] = os.path.join(carpeta, "libvlc.dll")
    os.environ["PYTHON_VLC_MODULE_PATH"] = os.path.join(carpeta, "plugins")
    os.environ["PATH"] = carpeta + os.pathsep + os.environ.get("PATH", "")
    try:
        os.add_dll_directory(carpeta)        # libvlccore.dll, al lado
    except (AttributeError, OSError):
        pass
    return carpeta


def probar():
    """(código, texto): si este Python puede mostrar video con VLC."""
    bits = bits_python()
    carpeta = preparar() if sys.platform.startswith("win") else ""
    if sys.platform.startswith("win") and not carpeta:
        otro = 32 if bits == 64 else 64
        extra = (f" Hay uno de {otro} bits, pero este Python no lo puede usar."
                 if hay_vlc_en(carpetas()[otro]) else "")
        return FALTA_VLC, f"No hay VLC de {bits} bits.{extra}"
    try:
        import vlc
    except ImportError:
        return FALTA_MODULO, "Falta el módulo python-vlc."
    except Exception as e:
        return NO_ARRANCA, f"python-vlc no pudo cargar VLC: {e}"
    try:
        instancia = vlc.Instance("--quiet")
        if instancia is None:
            return NO_ARRANCA, "VLC no arrancó (Instance vacía)."
        instancia.media_player_new().release()
        instancia.release()
    except Exception as e:
        return NO_ARRANCA, f"VLC no arrancó: {e}"
    return 0, f"VLC de {bits} bits anda" + (f" ({carpeta})" if carpeta else "") + "."


def main():
    print(f"Python de {bits_python()} bits: {sys.executable}")
    codigo, texto = probar()
    print(("[OK]    " if codigo == 0 else "[FALTA] ") + texto)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
