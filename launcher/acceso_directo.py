# -*- coding: utf-8 -*-
"""El acceso directo «YouClips», con su ícono (11/11).

Windows no deja ponerle ícono a un .pyw: siempre muestra el de Python. Un
acceso directo sí. INSTALAR.bat lo crea siempre en la carpeta del programa
y pregunta por el escritorio y la barra de tareas. Windows no deja que un
programa se fije solo en la barra: se pone en el menú Inicio y se abre la
carpeta, para fijarlo con clic derecho.

Correr:  python -m launcher.acceso_directo [--escritorio] [--barra]
"""
import os
import sys
import subprocess

from shared.paths import BASE_DIR, ICONO, POWERSHELL, de_windows

NOMBRE = "YouClips.lnk"


def pythonw():
    """El Python sin consola, al lado del que corre esto."""
    carpeta = os.path.dirname(sys.executable)
    candidato = os.path.join(carpeta, "pythonw.exe")
    return candidato if os.path.exists(candidato) else sys.executable


def escritorio():
    """El escritorio de verdad (con OneDrive no es ~/Desktop)."""
    try:
        r = subprocess.run(
            [de_windows(*POWERSHELL), "-NoProfile", "-Command",
             "[Environment]::GetFolderPath('Desktop')"],
            capture_output=True, text=True, timeout=20)
        ruta = r.stdout.strip()
        if ruta and os.path.isdir(ruta):
            return ruta
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def menu_inicio():
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                        "Microsoft", "Windows", "Start Menu", "Programs")


def _comillas(texto):
    """Entre comillas simples de PowerShell. Para PowerShell las comillas
    «tipográficas» (‘ ’ ‚ ‛) también cierran el texto: una carpeta de
    OneDrive de «O’Brien» cortaba el script. Se duplican todas."""
    texto = str(texto)
    for comilla in "'\u2018\u2019\u201a\u201b":
        texto = texto.replace(comilla, comilla * 2)
    return "'" + texto + "'"


def script_powershell(destino, programa, argumento, carpeta, icono):
    """Lo que le pide a Windows que cree el acceso directo."""
    return "; ".join([
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _comillas(destino) + ")",
        "$s.TargetPath = " + _comillas(programa),
        "$s.Arguments = " + _comillas(f'"{argumento}"'),
        "$s.WorkingDirectory = " + _comillas(carpeta),
        "$s.IconLocation = " + _comillas(icono),
        "$s.Description = 'YouClips'",
        "$s.Save()",
    ])


def crear(carpetas=None, _correr=subprocess.run):
    """Crea el acceso directo en cada carpeta. Devuelve las que se crearon."""
    carpetas = carpetas or [BASE_DIR]
    hechas = []
    for carpeta in carpetas:
        destino = os.path.join(carpeta, NOMBRE)
        script = script_powershell(destino, pythonw(),
                                   os.path.join(BASE_DIR, "YouClips.pyw"),
                                   BASE_DIR, ICONO)
        try:
            r = _correr([de_windows(*POWERSHELL), "-NoProfile", "-Command", script],
                        capture_output=True, text=True, timeout=30)
            if r.returncode == 0:
                hechas.append(destino)
        except Exception:
            pass
    return hechas


def carpetas_pedidas(argumentos):
    carpetas = [BASE_DIR]
    if "--escritorio" in argumentos:
        carpetas.append(escritorio())
    if "--barra" in argumentos:
        carpetas.append(menu_inicio())
    return carpetas


if __name__ == "__main__":
    if os.name != "nt":
        print("  El acceso directo es solo para Windows.")
        sys.exit(0)
    hechas = crear(carpetas_pedidas(sys.argv[1:]))
    if "--barra" in sys.argv[1:] and os.path.join(menu_inicio(), NOMBRE) in hechas:
        # Windows no deja fijarlo solo: se abre donde está, con el aviso.
        subprocess.run([de_windows("explorer.exe"), "/select,", os.path.join(menu_inicio(), NOMBRE)])
    sys.exit(0 if hechas else 1)
