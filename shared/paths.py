# -*- coding: utf-8 -*-
"""Unica definicion de rutas del proyecto (corrige D-02).

Todo el resto del codigo importa de aca. Hay dos raices:

  · BASE_DIR, la carpeta del programa: el codigo, las skins (Temas) y el
    script de OBS. Se resuelve desde este archivo, asi que funciona lanzado
    desde cualquier carpeta.
  · DATOS_DIR, Documentos\\YouClips: todo lo del usuario (grabaciones,
    clips, ajustes, estadisticas). Vive fuera del programa para que el .exe
    se pueda instalar en Archivos de programa y actualizar sin tocar nada
    tuyo. Hasta el 10/10 estaba en la carpeta del programa; las PCs de
    antes se mudaron con una ventana que ya no existe (está en el historial).

La variable de entorno YOUCLIPS_DATOS cambia DATOS_DIR (las pruebas la usan
para no tocar tus datos).
"""
import os
import sys

# shared/ cuelga de la raiz del programa
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def documentos():
    """La carpeta Documentos de este usuario.

    En Windows se le pregunta al sistema y no se arma a mano: con OneDrive,
    o si la moviste a otro disco, Documentos no esta en C:\\Users\\vos.
    """
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                            ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

            # FOLDERID_Documents
            carpeta = GUID(0xFDD39AD0, 0x238F, 0x46AF,
                           (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
            ruta = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(
                    ctypes.byref(carpeta), 0, None, ctypes.byref(ruta)) == 0:
                valor = ruta.value
                ctypes.windll.ole32.CoTaskMemFree(ruta)
                if valor:
                    return valor
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


DATOS_DIR = os.environ.get("YOUCLIPS_DATOS") or os.path.join(documentos(), "YouClips")

# --- Lo que graba OBS: el agente vigila esta carpeta ---
CARPETA_GRABACIONES = os.path.join(DATOS_DIR, "Grabaciones")

# --- Clips ---
CLIPS_DIR = os.path.join(DATOS_DIR, "Clips")
CARPETA_SALIDA = os.path.join(CLIPS_DIR, "Listos")           # listos para subir
CARPETA_PROCESADOS = os.path.join(CLIPS_DIR, "Originales")   # originales ya usados
CARPETA_SUBIDOS = os.path.join(CLIPS_DIR, "Publicados")      # destino final
CARPETA_PRUEBA = os.path.join(CLIPS_DIR, "Prueba")           # lo del modo prueba
CARPETA_MULTICLIPS = os.path.join(CLIPS_DIR, "Multiclips")   # los que esperan a otros
CARPETA_PAPELERA = os.path.join(CLIPS_DIR, "Papelera")       # descartados guardando

# --- Biblioteca ---
BIBLIOTECA_DIR = os.path.join(DATOS_DIR, "Biblioteca")
CARPETA_MEMES = os.path.join(BIBLIOTECA_DIR, "Memes")
CARPETA_MUSICA = os.path.join(BIBLIOTECA_DIR, "Musica")
MUSIC_SHOOTER = os.path.join(CARPETA_MUSICA, "Frenetica")
MUSIC_CHARLA = os.path.join(CARPETA_MUSICA, "Relax")
MUSIC_AVENTURA = os.path.join(CARPETA_MUSICA, "Aventura")

# --- Ajustes ---
AJUSTES_DIR = os.path.join(DATOS_DIR, "Ajustes")
CONFIG_FILE = os.path.join(AJUSTES_DIR, "config.json")
ENV_FILE = os.path.join(AJUSTES_DIR, ".env")
CLAVES_ESTADO_FILE = os.path.join(AJUSTES_DIR, "claves_estado.json")
CONTEXTO_FILE = os.path.join(AJUSTES_DIR, "contexto_juego.json")
JUEGOS_EXE_FILE = os.path.join(AJUSTES_DIR, "juegos_exe.json")
HISTORIAL_JUEGOS_FILE = os.path.join(AJUSTES_DIR, "historial_juegos.json")

# --- Estadisticas ---
ESTADISTICAS_DIR = os.path.join(DATOS_DIR, "Estadisticas")
HISTORY_FILE = os.path.join(ESTADISTICAS_DIR, "history.json")
STATS_FILE = os.path.join(ESTADISTICAS_DIR, "stats_log.json")
ANALITICA_FILE = os.path.join(ESTADISTICAS_DIR, "analitica.json")
JUEZ_FILE = os.path.join(ESTADISTICAS_DIR, "juez.json")
SOMBRA_FILE = os.path.join(ESTADISTICAS_DIR, "sombra.json")
SEO_PLATAFORMAS_FILE = os.path.join(ESTADISTICAS_DIR, "seo_plataformas.json")
SEO_TENDENCIAS_FILE = os.path.join(ESTADISTICAS_DIR, "seo_tendencias.json")

# --- Del sistema: nada para tocar a mano ---
SISTEMA_DIR = os.path.join(DATOS_DIR, "Sistema")
CARPETA_TEMP = os.path.join(SISTEMA_DIR, "Temp")              # temporales del render
TEMP_DIR = CARPETA_TEMP                                       # alias usado por el launcher


def _perfil_chrome(sistema=SISTEMA_DIR, entorno=None, windows=None):
    """Dónde va el perfil de Chrome con la sesión de TikTok (y la de Google,
    si se sube a YouTube por el navegador).

    En Windows, en %LOCALAPPDATA%\\YouClips: Documentos es lo que OneDrive
    sincroniza y lo que entra en las copias de seguridad, y ahí las sesiones
    viajaban a la nube. El que ya estaba en Documentos se muda solo la primera
    vez; si no se puede (Chrome abierto, o Documentos en otro disco) sigue
    donde estaba, y la sesión no se pierde. Con YOUCLIPS_DATOS (las pruebas),
    todo queda en esa carpeta.
    """
    entorno = os.environ if entorno is None else entorno
    windows = os.name == "nt" if windows is None else windows
    viejo = os.path.join(sistema, "PerfilChrome")
    local = entorno.get("LOCALAPPDATA")
    if not windows or not local or entorno.get("YOUCLIPS_DATOS"):
        return viejo
    nuevo = os.path.join(local, "YouClips", "PerfilChrome")
    if os.path.isdir(viejo) and not os.path.exists(nuevo):
        try:
            os.makedirs(os.path.dirname(nuevo), exist_ok=True)
            os.replace(viejo, nuevo)
        except OSError:
            return viejo
    return nuevo


PERFIL_CHROME = _perfil_chrome()                              # la sesion de TikTok

# --- Registros ---
REGISTROS_DIR = os.path.join(DATOS_DIR, "Registros")

# --- Skins del launcher y del widget: vienen con el programa ---
# Una carpeta por skin, descubiertas al vuelo. Las del widget van en
# Temas/Widget: son independientes, cambiar una no cambia la otra.
TEMAS_DIR = os.path.join(BASE_DIR, "Temas")
TEMAS_LAUNCHER_DIR = os.path.join(TEMAS_DIR, "Launcher")
TEMAS_WIDGET_DIR = os.path.join(TEMAS_DIR, "Widget")

# --- Prioridad baja para FFmpeg (Windows) ---
IDLE_PRIORITY_CLASS = 0x00000040 if sys.platform == 'win32' else 0

# --- Sin ventana de consola: CREATE_NO_WINDOW (Windows) ---
# El bot corre sin consola propia, asi que cada programa de consola que lance
# (ffmpeg, ffprobe, los uploaders) abre su propia ventana negra si no lleva
# esta bandera. Se combina con la prioridad: creationflags acepta un OR.
SIN_VENTANA = 0x08000000 if sys.platform == 'win32' else 0

# Musica/Aventura no se crea sola: la musica la decide el tipo de clip
# (pipeline/edicion.py) y esa carpeta se creaba para no leerse nunca. Si la
# queres para la musica de reserva, creala a mano.
CARPETAS_REQUERIDAS = [
    CARPETA_GRABACIONES, CARPETA_SALIDA, CARPETA_PROCESADOS, CARPETA_SUBIDOS,
    CARPETA_TEMP, MUSIC_SHOOTER, MUSIC_CHARLA, CARPETA_MEMES, AJUSTES_DIR,
    ESTADISTICAS_DIR, REGISTROS_DIR,
]


def python_con_consola():
    """Devuelve el interprete que SI tiene stdout.

    Cuando el launcher se abre con doble clic sobre el .pyw, Windows lo corre
    con pythonw.exe, que no tiene flujos estandar. Si lanzamos el bot con ese
    mismo ejecutable, pipeline/agente.py revienta al leer
    sys.stdout.encoding, y el launcher nunca recibe una sola linea de salida.

    Por eso el bot (que se comunica por stdout) necesita python.exe, mientras
    que el widget (interfaz grafica pura) se queda con pythonw.exe para no
    abrir una consola negra al lado.
    """
    exe = sys.executable
    if os.name == 'nt' and os.path.basename(exe).lower() == 'pythonw.exe':
        candidato = os.path.join(os.path.dirname(exe), 'python.exe')
        if os.path.exists(candidato):
            return candidato
    return exe


def python_sin_consola():
    """Interprete para procesos graficos: pythonw.exe si existe."""
    exe = sys.executable
    if os.name == 'nt' and os.path.basename(exe).lower() == 'python.exe':
        candidato = os.path.join(os.path.dirname(exe), 'pythonw.exe')
        if os.path.exists(candidato):
            return candidato
    return exe


_PROGRAMAS = {}


def programa(nombre):
    """La ruta completa de ffmpeg o ffprobe: el de la carpeta del programa
    (donde INSTALAR.bat lo acepta) o el del PATH.

    Llamándolo por el nombre, Windows busca primero en la carpeta desde la
    que se abrió YouClips, sea cual sea: un `ffmpeg.exe` dejado ahí corría
    en lugar del de verdad. Las entradas del PATH que no son una ruta
    completa («.») se saltean por lo mismo. Si no aparece queda el nombre
    solo, y falla como antes: «no se encuentra ffmpeg».
    """
    if nombre in _PROGRAMAS:
        return _PROGRAMAS[nombre]
    archivo = nombre + (".exe" if os.name == "nt" else "")
    for carpeta in [BASE_DIR] + os.environ.get("PATH", "").split(os.pathsep):
        ruta = os.path.join(carpeta, archivo)
        if os.path.isabs(ruta) and os.path.isfile(ruta) and os.access(ruta, os.X_OK):
            _PROGRAMAS[nombre] = ruta
            return ruta
    return nombre


def de_windows(*partes):
    """La ruta completa de un programa de Windows (taskkill, powershell…).
    Llamado por el nombre, Windows busca antes en la carpeta actual, como
    con ffmpeg (ver `programa`). Fuera de Windows, el nombre solo."""
    if os.name != "nt":
        return os.path.splitext(partes[-1])[0]
    ruta = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", *partes)
    return ruta if os.path.isfile(ruta) else partes[-1]


POWERSHELL = ("System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def es_chrome(ruta):
    """True si esa ruta es un Chrome que se puede abrir. En Windows tiene que
    llamarse chrome.exe: la ruta sale de config.json, y con cualquier otro
    programa anotado ahí el bot lo abría con tu sesión al subir."""
    if not ruta or not os.path.isfile(ruta):
        return False
    return os.name != "nt" or os.path.basename(ruta).lower() == "chrome.exe"


ICONO = os.path.join(BASE_DIR, "YouClips.ico")


def asegurar_carpetas():
    """Crea las carpetas de trabajo si no existen."""
    for d in CARPETAS_REQUERIDAS:
        if not os.path.exists(d):
            os.makedirs(d)
    # El .env nace vacío: las claves las va sumando AJUSTES → IA, nadie
    # tiene que editarlo a mano (11/11).
    if os.path.isdir(os.path.dirname(ENV_FILE)) and not os.path.exists(ENV_FILE):
        try:
            open(ENV_FILE, "a", encoding="utf-8").close()
        except OSError:
            pass
