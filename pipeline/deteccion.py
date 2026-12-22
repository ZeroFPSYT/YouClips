# -*- coding: utf-8 -*-
"""Qué juego estaba abierto cuando se grabó cada clip.

El usuario juega en una PC y graba y transmite en otra. En la del juego corre un
script de OBS (obs/youclips_juego.lua) que mira qué programa está al frente;
el launcher lo lee por el WebSocket de OBS (launcher/vigia.py) y anota acá
un historial con la hora de ESTA PC. Cuando el bot procesa un clip, horas
después si hace falta, busca en el historial qué juego había mientras se
grababa: así un clip en cola no toma el juego que se fijó después.

Qué es un juego lo dice la librería: los .exe conocidos, cada uno con uno o
más nombres (cod.exe abre Warzone y Black Ops; bf6.exe, Battlefield 6 y
RedSec). Si tiene varios, Gemini elige entre esos mirando el clip. Lo que no
está en la librería no cuenta: el navegador, Discord o el Explorador no
cambian el juego. Un .exe desconocido en pantalla completa puede ser un juego
nuevo: el launcher pregunta.

Sin interfaz: todo se puede probar con archivos temporales.
"""
import os
import re
import json
import time
import subprocess

from shared.paths import (programa, BASE_DIR, IDLE_PRIORITY_CLASS, SIN_VENTANA, JUEGOS_EXE_FILE,
                          HISTORIAL_JUEGOS_FILE)

ARCHIVO_LIBRERIA = JUEGOS_EXE_FILE
ARCHIVO_HISTORIAL = HISTORIAL_JUEGOS_FILE

# La fuente de OBS donde el script deja lo que ve. El mismo nombre está en
# obs/youclips_juego.lua: si se cambia acá, cambiarlo allá.
FUENTE_OBS = "YouClips · juego"

# Dos lecturas del mismo programa separadas por más que esto son dos tramos:
# en el medio el launcher estuvo cerrado o sin conexión, y no se sabe qué hubo.
HUECO = 30
# Cuánto historial se guarda.
DIAS_DE_HISTORIAL = 3
# Un juego cuenta para un clip si estuvo al frente al menos esta parte del
# clip: si solo asomó unos segundos, el clip es de otra cosa (una reacción).
PARTE_MINIMA = 0.25

# CATEGORIAS la lee launcher/tabs/deteccion.py (deteccion.CATEGORIAS).
from pipeline.generos import GENEROS as CATEGORIAS, normalizar as _genero  # noqa: F401

# Los de fábrica: verificados uno por uno. Los nombres son los oficiales; el usuario
# los cambia o agrega los suyos en AJUSTES. «categoria» guarda el género
# (pipeline/generos.py); se llama así por los archivos de antes.
DE_FABRICA = {
    "bf6.exe": {"nombres": ["Battlefield 6", "Battlefield 6 RedSec"],
                "categoria": "Shooter"},
    "cod.exe": {"nombres": ["Call of Duty: Warzone", "Call of Duty: Black Ops 7",
                            "Call of Duty: Black Ops 6"],
                "categoria": "Shooter"},
    "palworld-win64-shipping.exe": {"nombres": ["Palworld"], "categoria": "Supervivencia"},
    "stumble-guys.exe": {"nombres": ["Stumble Guys"], "categoria": "Party"},
    "metro.exe": {"nombres": ["Metro 2033 Redux", "Metro: Last Light Redux"],
                  "categoria": "Shooter"},
    "cs2.exe": {"nombres": ["Counter-Strike 2"], "categoria": "Shooter"},
    "valorant-win64-shipping.exe": {"nombres": ["Valorant"], "categoria": "Shooter"},
    "fortniteclient-win64-shipping.exe": {"nombres": ["Fortnite"], "categoria": "Battle royale"},
    "r5apex.exe": {"nombres": ["Apex Legends"], "categoria": "Battle royale"},
    "r5apex_dx12.exe": {"nombres": ["Apex Legends"], "categoria": "Battle royale"},
    "gta5.exe": {"nombres": ["Grand Theft Auto V"], "categoria": "Mundo abierto"},
    "gta5_enhanced.exe": {"nombres": ["Grand Theft Auto V"], "categoria": "Mundo abierto"},
}

# Programas que nunca son el juego, aunque estén al frente o en pantalla
# completa: no se preguntan.
IGNORADOS_SIEMPRE = {
    "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "opera_gx.exe",
    "brave.exe", "vivaldi.exe", "discord.exe", "explorer.exe", "obs64.exe",
    "obs32.exe", "steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe",
    "battle.net.exe", "eadesktop.exe", "ealauncher.exe", "ubisoftconnect.exe",
    "spotify.exe", "whatsapp.exe", "telegram.exe", "code.exe", "notepad.exe",
    "taskmgr.exe", "applicationframehost.exe", "searchhost.exe",
    "shellexperiencehost.exe", "startmenuexperiencehost.exe", "lockapp.exe",
    "textinputhost.exe", "nvidia overlay.exe", "nvidia app.exe", "vlc.exe",
    "mpc-hc64.exe", "pythonw.exe", "python.exe", "windowsterminal.exe",
    "cmd.exe", "powershell.exe", "systemsettings.exe", "gamebar.exe",
}


def normalizar_exe(nombre):
    """"C:\\Juegos\\BF6.exe" → "bf6.exe"."""
    return os.path.basename(str(nombre or "").replace("\\", "/")).strip().lower()


def nombre_sugerido(titulo, exe=""):
    """El nombre para ofrecer a partir del título de la ventana."""
    limpio = re.sub(r"[™®©]", "", str(titulo or "")).strip()
    limpio = " ".join(limpio.split())
    if limpio:
        return limpio
    base = os.path.splitext(normalizar_exe(exe))[0]
    base = re.sub(r"(-win64-shipping|_client_game|-shipping)$", "", base)
    return base.replace("-", " ").replace("_", " ").title()


# ---------------------------------------------------------------- librería

def _leer_json(ruta):
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except Exception:
        return {}


def _guardar_json(ruta, datos):
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=2, ensure_ascii=False)
    os.replace(tmp, ruta)


def _limpiar_nombres(nombres):
    vistos, salida = set(), []
    for n in nombres or []:
        # Sin «<» ni «>»: el nombre puede venir del título de una ventana de
        # otra PC y se muestra en carteles que los leerían como etiquetas.
        n = " ".join(str(n).replace("<", "").replace(">", "").split())
        if n and n.lower() not in vistos:
            vistos.add(n.lower())
            salida.append(n)
    return salida


def libreria(ruta=None):
    """Los .exe que son juegos: los de fábrica más los del usuario.

    {exe: {"nombres", "categoria", "ultimo", "de_fabrica"}}
    """
    datos = _leer_json(ruta or ARCHIVO_LIBRERIA)
    quitados = {normalizar_exe(e) for e in datos.get("quitados") or []}
    lib = {}
    for exe, info in DE_FABRICA.items():
        if exe not in quitados:
            lib[exe] = {"nombres": list(info["nombres"]),
                        "categoria": info["categoria"], "ultimo": "",
                        "de_fabrica": True}
    for exe, info in (datos.get("exes") or {}).items():
        if not isinstance(info, dict):
            continue
        exe = normalizar_exe(exe)
        nombres = _limpiar_nombres(info.get("nombres"))
        previo = lib.get(exe, {})
        lib[exe] = {"nombres": nombres or previo.get("nombres", []),
                    "categoria": _genero(info.get("categoria") or previo.get("categoria", "Shooter")),
                    "ultimo": info.get("ultimo", ""),
                    "de_fabrica": False}
    return {e: i for e, i in lib.items() if i["nombres"]}


def ignorados(ruta=None):
    """Los que el usuario dijo que no son juegos."""
    return [normalizar_exe(e) for e in _leer_json(ruta or ARCHIVO_LIBRERIA).get("ignorados") or []]


def agregar(exe, nombres, categoria="Shooter", ruta=None):
    """Agrega o reemplaza un .exe. Deja de estar ignorado si lo estaba."""
    ruta = ruta or ARCHIVO_LIBRERIA
    exe = normalizar_exe(exe)
    nombres = _limpiar_nombres(nombres)
    if not exe or not nombres:
        return False
    datos = _leer_json(ruta)
    exes = datos.setdefault("exes", {})
    previo = exes.get(exe) or {}
    exes[exe] = {"nombres": nombres,
                 "categoria": _genero(categoria),
                 "ultimo": previo.get("ultimo") if previo.get("ultimo") in nombres else ""}
    datos["ignorados"] = [e for e in datos.get("ignorados") or []
                          if normalizar_exe(e) != exe]
    datos["quitados"] = [e for e in datos.get("quitados") or []
                         if normalizar_exe(e) != exe]
    _guardar_json(ruta, datos)
    return True


def quitar(exe, ruta=None):
    """Lo saca de la librería. Uno de fábrica queda anotado como quitado."""
    ruta = ruta or ARCHIVO_LIBRERIA
    exe = normalizar_exe(exe)
    datos = _leer_json(ruta)
    (datos.get("exes") or {}).pop(exe, None)
    if exe in DE_FABRICA:
        quitados = datos.setdefault("quitados", [])
        if exe not in quitados:
            quitados.append(exe)
    _guardar_json(ruta, datos)


def ignorar(exe, ruta=None):
    ruta = ruta or ARCHIVO_LIBRERIA
    exe = normalizar_exe(exe)
    datos = _leer_json(ruta)
    lista = datos.setdefault("ignorados", [])
    if exe and exe not in lista:
        lista.append(exe)
    _guardar_json(ruta, datos)


def dejar_de_ignorar(exe, ruta=None):
    ruta = ruta or ARCHIVO_LIBRERIA
    exe = normalizar_exe(exe)
    datos = _leer_json(ruta)
    datos["ignorados"] = [e for e in datos.get("ignorados") or []
                          if normalizar_exe(e) != exe]
    _guardar_json(ruta, datos)


def anotar_ultimo(exe, nombre, ruta=None):
    """El nombre que se usó por última vez con ese .exe: es el que se fija
    cuando aparece, y el que queda si Gemini no está seguro."""
    ruta = ruta or ARCHIVO_LIBRERIA
    exe = normalizar_exe(exe)
    info = libreria(ruta).get(exe)
    if not info or nombre not in info["nombres"]:
        return
    datos = _leer_json(ruta)
    exes = datos.setdefault("exes", {})
    propio = exes.setdefault(exe, {"nombres": info["nombres"],
                                   "categoria": info["categoria"]})
    propio["ultimo"] = nombre
    _guardar_json(ruta, datos)


def preferido(info):
    if not info:
        return ""
    return info["ultimo"] if info.get("ultimo") in info["nombres"] else info["nombres"][0]


def clasificar(lectura, lib, ignorados_propios=()):
    """Qué es lo que está al frente en la PC del juego.

    Devuelve ("juego", exe, info), ("nuevo", exe, None) si es un desconocido
    en pantalla completa, o ("nada", exe, None).
    """
    exe = normalizar_exe((lectura or {}).get("exe"))
    if not exe:
        return "nada", "", None
    if exe in lib:
        return "juego", exe, lib[exe]
    if exe in IGNORADOS_SIEMPRE or exe in set(ignorados_propios):
        return "nada", exe, None
    if (lectura or {}).get("completa"):
        return "nuevo", exe, None
    return "nada", exe, None


# --------------------------------------------------------------- historial

def leer_historial(ruta=None):
    tramos = _leer_json(ruta or ARCHIVO_HISTORIAL).get("tramos") or []
    return [t for t in tramos if isinstance(t, dict) and "desde" in t and "hasta" in t]


def anotar(lectura, ahora=None, ruta=None):
    """Suma una lectura al historial. Un mismo programa seguido alarga su
    tramo; un cambio, o un hueco sin lecturas, empieza otro."""
    ruta = ruta or ARCHIVO_HISTORIAL
    ahora = time.time() if ahora is None else ahora
    exe = normalizar_exe((lectura or {}).get("exe"))
    if not exe:
        return
    tramos = leer_historial(ruta)
    ultimo = tramos[-1] if tramos else None
    if ultimo and ultimo.get("exe") == exe and 0 <= ahora - ultimo["hasta"] <= HUECO:
        ultimo["hasta"] = ahora
        ultimo["titulo"] = lectura.get("titulo") or ultimo.get("titulo", "")
    else:
        tramos.append({"exe": exe, "titulo": lectura.get("titulo", ""),
                       "completa": bool(lectura.get("completa")),
                       "desde": ahora, "hasta": ahora})
    limite = ahora - DIAS_DE_HISTORIAL * 86400
    tramos = [t for t in tramos if t["hasta"] >= limite]
    _guardar_json(ruta, {"tramos": tramos})


def juego_entre(inicio, fin, tramos, lib):
    """El juego que más estuvo al frente entre `inicio` y `fin`, o None.

    Devuelve el info de la librería más "exe" y "segundos". Solo cuenta si
    ocupó al menos PARTE_MINIMA del intervalo.
    """
    if fin <= inicio:
        return None
    tiempos = {}
    for t in tramos:
        exe = normalizar_exe(t.get("exe"))
        if exe not in lib:
            continue
        # Un tramo de una sola lectura dura lo que tarda la siguiente.
        hasta = max(t["hasta"], t["desde"] + 3)
        encima = min(fin, hasta) - max(inicio, t["desde"])
        if encima > 0:
            tiempos[exe] = tiempos.get(exe, 0) + encima
    if not tiempos:
        return None
    exe = max(tiempos, key=tiempos.get)
    if tiempos[exe] < PARTE_MINIMA * (fin - inicio):
        return None
    return dict(lib[exe], exe=exe, segundos=round(tiempos[exe], 1))


def duracion_de(video_path):
    try:
        r = subprocess.run(
            [programa("ffprobe"), "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", os.path.abspath(video_path)],
            capture_output=True, text=True, cwd=BASE_DIR,
            creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
        return float(r.stdout.strip())
    except Exception:
        return None


def juego_del_clip(video_path, duracion=None, ruta_historial=None,
                   ruta_libreria=None):
    """El juego que había mientras se grababa este clip, o None.

    El archivo termina de escribirse cuando termina la grabación: su fecha
    de modificación es el final, y el comienzo es eso menos lo que dura.
    """
    tramos = leer_historial(ruta_historial)
    if not tramos:
        return None
    try:
        fin = os.path.getmtime(video_path)
    except OSError:
        return None
    duracion = duracion if duracion else duracion_de(video_path)
    if not duracion:
        return None
    return juego_entre(fin - duracion, fin, tramos, libreria(ruta_libreria))
