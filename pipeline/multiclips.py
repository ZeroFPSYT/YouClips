# -*- coding: utf-8 -*-
"""Multiclips: varios clips unidos en un solo video.

Decisión del usuario (05/10): los clips se unen enteros, en el orden en que
llegaron, y el video unido entra al recorrido normal de un clip
(pipeline/watcher.flujo): Whisper y Gemini lo miran una sola vez, y hacen
los recortes, el gancho, los subtítulos, los memes, la música y el Ending
como con cualquier clip. Si el unido pasa la duración elegida, Gemini se
queda con lo más intenso; lo que siga sobrando sale del principio.

Antes de unir, el usuario elige cuáles entran y en qué orden en la ventana Select
del launcher (launcher/select.py): ahí los ve y destilda el que no va. El
que no entra se descarta (a Multiclips/Descartados, no se borra) o queda
apartado para después: entra en un próximo Select con clips de su juego, o
sale solo si en ESPERA_MAXIMA no llega ninguno.

Cuándo se abre Select (lo primero que pase):
  · hay tantos clips como admite la duración (CLIPS_POR_DURACION);
  · pasaron ESPERA_MAXIMA segundos sin un clip nuevo y hay más de uno.
Con un solo clip, sale normal. Si se apaga Multiclips, todo lo que espera
sale de a uno.

Mientras esperan, los clips están en Multiclips/ (el bot no los toma de
nuevo); al unirse pasan a Procesados.

Sin interfaz: todo se puede probar con datos de mentira.
"""
import os
import json
import time
from collections import Counter

from shared.paths import programa, BASE_DIR, CARPETA_MULTICLIPS

CARPETA = CARPETA_MULTICLIPS
ARCHIVO_ESPERA = "espera.json"
# El pedido a la ventana Select y la respuesta (los escribe cada lado).
ARCHIVO_PEDIDO = "select.json"
ARCHIVO_RESPUESTA = "select_respuesta.json"
# Lo que esperaba cuando el usuario canceló Select: sobrevive a cerrar el launcher.
ARCHIVO_CANCELADO = "cancelado.json"
DESCARTADOS = "Descartados"

# Cuántos clips, según la duración elegida (decisión del usuario, 03/10 y 05/10):
# 3 minutos, 4 clips; 2 minutos, 3; 1 minuto, 2.
CLIPS_POR_DURACION = {180: 4, 120: 3, 60: 2}

ESPERA_MAXIMA = 20 * 60


def maximo_clips(tope):
    """Cuántos clips se juntan con la duración elegida (en segundos)."""
    return CLIPS_POR_DURACION.get(int(tope or 0), 4)


def prendido(cfg):
    return bool((cfg or {}).get("multiclips_enabled", False))


def carpeta_descartados(carpeta=None):
    return os.path.join(carpeta or CARPETA, DESCARTADOS)


# ------------------------------------------------------------- la espera

def _ruta(nombre, carpeta=None):
    return os.path.join(carpeta or CARPETA, nombre)


def _de_antes(c):
    """Una anotación de la versión anterior (04/10), la del mejor tramo: su
    original ya está en Procesados y no espera nada."""
    return "inicio" in c or "puntaje" in c


def _leer_todo(carpeta=None):
    try:
        with open(_ruta(ARCHIVO_ESPERA, carpeta), encoding="utf-8") as f:
            datos = json.load(f)
        return [c for c in datos if isinstance(c, dict)] if isinstance(datos, list) else []
    except Exception:
        return []


def leer(carpeta=None):
    return [c for c in _leer_todo(carpeta) if not _de_antes(c)]


def olvidar_los_de_antes(carpeta=None):
    """Saca de la espera las anotaciones de la versión anterior. Los archivos
    no se tocan. Devuelve cuántas había."""
    todo = _leer_todo(carpeta)
    viejas = [c for c in todo if _de_antes(c)]
    if viejas:
        _escribir([c for c in todo if not _de_antes(c)], carpeta)
    return len(viejas)


def _escribir(clips, carpeta=None):
    from pipeline.state import escribir_json
    os.makedirs(carpeta or CARPETA, exist_ok=True)
    escribir_json(_ruta(ARCHIVO_ESPERA, carpeta), clips, indent=2, ensure_ascii=False)


def agregar(clip, carpeta=None):
    """Suma un clip a la espera: {original, juego, duracion, llegada}."""
    clips = [c for c in leer(carpeta) if c.get("original") != clip.get("original")]
    clips.append(clip)
    _escribir(clips, carpeta)


def quitar(originales, carpeta=None):
    originales = set(originales)
    _escribir([c for c in leer(carpeta) if c.get("original") not in originales], carpeta)


def apartar(originales, ahora=None, carpeta=None):
    """Los que el usuario dejó para después: esperan a otros clips de su juego."""
    originales, ahora = set(originales), ahora or time.time()
    clips = leer(carpeta)
    for c in clips:
        if c.get("original") in originales:
            c["apartado"] = ahora
    _escribir(clips, carpeta)


def _por_llegada(clips):
    return sorted(clips, key=lambda c: c.get("llegada", 0))


def siguiente(clips, cuantos, ahora=None):
    """El próximo grupo para Select: (clips, razón), o ([], "") si todavía no.

    Los apartados no cuentan para abrirlo, pero entran (primero, que son más
    viejos) si en el grupo hay clips de su juego.
    """
    ahora = ahora or time.time()
    nuevos = _por_llegada([c for c in clips if not c.get("apartado")])
    if not nuevos:
        return [], ""
    if len(nuevos) >= cuantos:
        razon = f"{cuantos} clips"
    elif ahora - nuevos[-1].get("llegada", 0) >= ESPERA_MAXIMA:
        razon = f"{ESPERA_MAXIMA // 60} minutos sin clips nuevos"
    else:
        return [], ""
    juegos = {c.get("juego") for c in nuevos[:cuantos] if c.get("juego")}
    apartados = [c for c in clips if c.get("apartado") and c.get("juego") in juegos]
    return _por_llegada(apartados + nuevos)[:cuantos], razon


def solos(clips, ahora=None):
    """Los apartados que ya no esperan más: pasaron ESPERA_MAXIMA desde que
    se apartaron y no hay ningún clip nuevo de su juego."""
    ahora = ahora or time.time()
    juegos_nuevos = {c.get("juego") for c in clips if not c.get("apartado") and c.get("juego")}
    return [c for c in _por_llegada(clips)
            if c.get("apartado") and ahora - c["apartado"] >= ESPERA_MAXIMA
            and not (c.get("juego") and c.get("juego") in juegos_nuevos)]


def juego_del_grupo(clips):
    juegos = Counter(c.get("juego") for c in clips if c.get("juego"))
    return juegos.most_common(1)[0][0] if juegos else ""


def texto_para_seo(clips):
    """Para los títulos: que es una recopilación."""
    juego = juego_del_grupo(clips)
    return (f"Es una RECOPILACIÓN de {len(clips)} jugadas"
            + (f" de {juego}" if juego else "")
            + ". El título tiene que decirlo (por ejemplo «4 jugadas en "
            + (juego or "el juego") + "»).")


# --------------------------------------------------------- Select (pedido)

def pedir(clips, razon, cuantos, carpeta=None):
    """Deja el pedido para la ventana Select. Devuelve su id."""
    from pipeline.state import escribir_json
    os.makedirs(carpeta or CARPETA, exist_ok=True)
    try:
        os.remove(_ruta(ARCHIVO_RESPUESTA, carpeta))
    except OSError:
        pass
    pedido = {"id": f"{int(time.time() * 1000)}", "razon": razon, "cuantos": cuantos,
              "clips": [{k: c.get(k) for k in ("original", "juego", "duracion", "llegada")}
                        for c in clips]}
    escribir_json(_ruta(ARCHIVO_PEDIDO, carpeta), pedido, indent=2, ensure_ascii=False)
    return pedido["id"]


def leer_pedido(carpeta=None):
    try:
        with open(_ruta(ARCHIVO_PEDIDO, carpeta), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and d.get("clips") else None
    except Exception:
        return None


def retirar_pedido(carpeta=None):
    """Sin pedido, la ventana Select se cierra sola."""
    for nombre in (ARCHIVO_PEDIDO, ARCHIVO_RESPUESTA):
        try:
            os.remove(_ruta(nombre, carpeta))
        except OSError:
            pass


def responder(id_pedido, accion, entran=(), apartar=(), descartar=(), carpeta=None):
    """Lo escribe el launcher: accion "procesar" o "cancelar"."""
    from pipeline.state import escribir_json
    escribir_json(_ruta(ARCHIVO_RESPUESTA, carpeta),
                  {"id": id_pedido, "accion": accion, "entran": list(entran),
                   "apartar": list(apartar), "descartar": list(descartar)},
                  indent=2, ensure_ascii=False)


def leer_respuesta(id_pedido, carpeta=None):
    """La respuesta a ese pedido, o None si todavía no hay."""
    try:
        with open(_ruta(ARCHIVO_RESPUESTA, carpeta), encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return None
    if not isinstance(d, dict) or d.get("id") != id_pedido:
        return None
    if d.get("accion") not in ("procesar", "cancelar"):
        d["accion"] = "cancelar"
    return d


def guardar_cancelado(originales, cuando, carpeta=None):
    from pipeline.state import escribir_json
    os.makedirs(carpeta or CARPETA, exist_ok=True)
    escribir_json(_ruta(ARCHIVO_CANCELADO, carpeta),
                  {"originales": sorted(originales), "cuando": cuando}, indent=2,
                  ensure_ascii=False)


def leer_cancelado(carpeta=None):
    """(originales, cuando) del último Select cancelado, o (vacío, 0)."""
    try:
        with open(_ruta(ARCHIVO_CANCELADO, carpeta), encoding="utf-8") as f:
            d = json.load(f)
        return frozenset(d.get("originales") or []), float(d.get("cuando") or 0)
    except Exception:
        return frozenset(), 0.0


# ------------------------------------------------------------- el montaje

def cuadros_de(ruta, por_defecto=60):
    """Los cuadros por segundo del clip (para que todos vayan iguales)."""
    import subprocess
    from shared.paths import IDLE_PRIORITY_CLASS, SIN_VENTANA
    try:
        r = subprocess.run([programa("ffprobe"), "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0",
                            os.path.abspath(ruta)], capture_output=True, text=True,
                           cwd=BASE_DIR, creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
        num, den = r.stdout.strip().split("/")
        fps = float(num) / float(den)
        return int(round(fps)) if 10 <= fps <= 240 else por_defecto
    except Exception:
        return por_defecto


def pistas_de(ruta, por_defecto=1):
    """Cuántas pistas de audio tiene el clip (OBS graba varias: todo, el
    micrófono, el juego). Se conservan todas al unir."""
    import subprocess
    from shared.paths import IDLE_PRIORITY_CLASS, SIN_VENTANA
    try:
        r = subprocess.run([programa("ffprobe"), "-v", "error", "-select_streams", "a",
                            "-show_entries", "stream=index", "-of", "csv=p=0",
                            os.path.abspath(ruta)], capture_output=True, text=True,
                           cwd=BASE_DIR, creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
        cuantas = len([l for l in r.stdout.splitlines() if l.strip()])
        return cuantas or por_defecto
    except Exception:
        return por_defecto


def unir(clips, salida, tamano, fps=60, pistas=1):
    """El ffmpeg que une los clips enteros, uno detrás de otro, en bruto.

    Sin transiciones ni nada: lo demás lo pone el recorrido normal, que trata
    al resultado como un clip más. Se conservan las `pistas` de audio, así
    sigue sabiendo cuál es el micrófono. Un clip sin sonido, o con el sonido
    cortado, trae en `sonido` lo que dijo render.revisar_sonido y se completa
    con silencio: uno solo así hacía fallar la unión entera (21/12).
    Devuelve (comando, duración).
    """
    from pipeline.media.render import _AUDIO_COMUN, filtro_de_sonido
    ancho, alto = tamano
    cmd = [programa("ffmpeg"), "-y", "-v", "error"]
    for c in clips:
        cmd.extend(["-i", c["original"]])
    comun_v = (f"scale={ancho}:{alto}:force_original_aspect_ratio=decrease:"
               f"force_divisible_by=2,pad={ancho}:{alto}:(ow-iw)/2:(oh-ih)/2,"
               f"fps={fps},setsar=1,format=yuv420p")
    filtros, entradas = [], []
    for i, clip in enumerate(clips):
        filtros.append(f"[{i}:v]setpts=PTS-STARTPTS,{comun_v}[c{i}v]")
        entradas.append(f"[c{i}v]")
        for p in range(pistas):
            entrada = f"[{i}:a:{p}]"
            arreglo, largo = (clip.get("sonido") or ("", 0.0))[:2]
            entrada = (filtro_de_sonido(entrada, arreglo, largo) + "," if arreglo
                       else f"{entrada}asetpts=PTS-STARTPTS,")
            filtros.append(f"{entrada}{_AUDIO_COMUN}[c{i}a{p}]")
            entradas.append(f"[c{i}a{p}]")
    salidas = "[vunido]" + "".join(f"[aunido{p}]" for p in range(pistas))
    filtros.append(f"{''.join(entradas)}concat=n={len(clips)}:v=1:a={pistas}{salidas}")
    cmd.extend(["-filter_complex", ";".join(filtros), "-map", "[vunido]"])
    for p in range(pistas):
        cmd.extend(["-map", f"[aunido{p}]"])
    # Casi sin pérdida: el recorrido normal lo vuelve a comprimir.
    cmd.extend(["-c:v", "libx264", "-preset", "fast", "-crf", "16",
                "-c:a", "aac", "-b:a", "192k", os.path.abspath(salida)])
    return cmd, round(sum(float(c.get("duracion") or 0) for c in clips), 3)
