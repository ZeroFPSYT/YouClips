# -*- coding: utf-8 -*-
"""Extraccion de la pista de audio del clip original."""
import os
import subprocess

from shared.paths import programa, BASE_DIR, IDLE_PRIORITY_CLASS, SIN_VENTANA
from pipeline.config import GLOBAL_CONFIG

# Por debajo de esto una pista se considera muda (dBFS del pico).
UMBRAL_SILENCIO_DB = -50.0

# La pista de la que salió el audio del último clip ("0:a:1" si es la del
# micrófono). La usa el render para que la música baje cuando se habla: con
# la pista mezclada bajaría también con cada disparo.
ULTIMA_PISTA = ""


def volumen_maximo(abs_video, pista):
    """El pico de volumen de una pista, en dB, o None si no se pudo medir."""
    try:
        res = subprocess.run(
            [programa("ffmpeg"), "-v", "info", "-i", abs_video, "-map", pista, "-vn",
             "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, cwd=BASE_DIR,
            creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
        for linea in (res.stderr or "").splitlines():
            if "max_volume:" in linea:
                return float(linea.split("max_volume:")[1].split("dB")[0])
    except Exception:
        pass
    return None


def extraer_audio_inteligente(video_path, output_audio_path):
    print("🔊 Analizando pistas de audio...")
    abs_video = os.path.abspath(video_path)
    if os.path.exists(output_audio_path): os.remove(output_audio_path)
    
    # Pista configurable: "1" = mezclada, "2" = solo mic (si existe)
    modo_pista = GLOBAL_CONFIG.get("modo_pista_audio", "2")
    target_map = "0:a:0"
    
    if modo_pista == "2":
        try:
            res = subprocess.run(
                [programa("ffprobe"), "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", abs_video],
                capture_output=True, text=True, cwd=BASE_DIR,
                creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA
            )
            tracks = [x for x in res.stdout.strip().split('\n') if x]
            if len(tracks) >= 2:
                target_map = "0:a:1"
                print("🎙️ Usando pista: Solo micrófono")
                # Una pista de micrófono muda (el micrófono no estaba
                # asignado en OBS) daba un clip sin subtítulos y con títulos
                # genéricos, sin ningún aviso. Se usa la mezclada.
                pico = volumen_maximo(abs_video, target_map)
                if pico is not None and pico < UMBRAL_SILENCIO_DB:
                    print(f"⚠️ La pista del micrófono está muda ({pico:.0f} dB): "
                          f"¿el micrófono estaba asignado a esa pista en OBS? "
                          f"Uso la pista mezclada.")
                    target_map = "0:a:0"
            else:
                print("🎙️ Solo hay una pista, usando mezclada")
        except Exception: pass
    else:
        print("🎙️ Usando pista: Juego + Micrófono")

    global ULTIMA_PISTA
    ULTIMA_PISTA = target_map
    try:
        subprocess.run(
            [programa("ffmpeg"), "-y", "-v", "error", "-i", abs_video, "-map", target_map, "-vn", "-acodec", "libmp3lame", "-q:a", "4", output_audio_path], 
            check=True, cwd=BASE_DIR, capture_output=True, text=True,
            creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA
        )
        return output_audio_path
    except subprocess.CalledProcessError as e:
        detalle = (e.stderr or "").strip().splitlines()[-1:] or ["sin detalle"]
        print(f"❌ No se pudo sacar el audio del clip: {detalle[0][:160]}")
        return None
    except Exception as e:
        print(f"❌ No se pudo sacar el audio del clip: {e}")
        return None
