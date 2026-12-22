# -*- coding: utf-8 -*-
"""Transcripcion con Groq Whisper v3 (timestamps por palabra)."""
import os
import requests

from pipeline.config import GLOBAL_CONFIG, get_current_api_key
from shared import diagnostico

# Por qué falló la última transcripción ("" si anduvo). La lee el watcher
# para decir en la consola por qué el clip salió con títulos genéricos.
ULTIMO_FALLO = ""


def _motivo(errores):
    # Sin nombrar a la IA: el detalle queda en youclips.log.
    if 413 in errores:
        diagnostico.anotar(f"Whisper (Groq): audio demasiado grande. Errores: {errores}")
        return "el audio es demasiado largo"
    return diagnostico.motivo(errores, "Whisper (Groq)")


def transcribir_audio(audio_path):
    global ULTIMO_FALLO
    ULTIMO_FALLO = ""
    if not audio_path or not os.path.exists(audio_path):
        ULTIMO_FALLO = "no hay audio para transcribir"
        return None
    print("🎧 YouClips está escuchando el audio...")
    keys = GLOBAL_CONFIG.get("api_keys_groq", [])
    if not keys:
        ULTIMO_FALLO = _motivo([])
        print(f"❌ Transcripción: {ULTIMO_FALLO}.")
        return None

    errores = []
    for i in range(len(keys)):
        key = get_current_api_key(i)
        try:
            with open(audio_path, "rb") as f:
                res = requests.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions", 
                    headers={"Authorization": f"Bearer {key}"}, 
                    files={"file": ("audio.mp3", f, "audio/mpeg")}, 
                    data={"model": "whisper-large-v3", "response_format": "verbose_json", "timestamp_granularities[]": "word", "language": "es"},
                    timeout=120,
                )
                if res.status_code == 200:
                    try:
                        datos = res.json()
                    except ValueError:
                        datos = None
                    if isinstance(datos, dict):
                        diagnostico.anotar(f"Whisper (Groq) key {i + 1}: respondió")
                        return datos
                    # F13: un 200 que no es lo esperado cuenta como fallo.
                    errores.append("formato")
                    diagnostico.anotar(f"Whisper (Groq) key {i + 1}: 200 sin el formato esperado")
                    continue
                errores.append(res.status_code)
                diagnostico.anotar(f"Whisper (Groq) key {i + 1}: {res.status_code} "
                                   f"{str(getattr(res, 'text', ''))[:200]}")
        except Exception as e:
            diagnostico.anotar(f"Whisper (Groq) key {i + 1}: sin conexión ({e})")
            errores.append("red")
    ULTIMO_FALLO = _motivo(errores)
    print(f"❌ Transcripción: {ULTIMO_FALLO}.")
    return None
