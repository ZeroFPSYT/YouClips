# -*- coding: utf-8 -*-
"""Utilidades sueltas del pipeline."""
import os
import re
import json
import time
import random

from shared.paths import CONTEXTO_FILE


def esperar_archivo_estable(path, espera_sin_cambios=60, intervalo=2):
    """Espera a que el archivo deje de crecer. True si quedo estable y con peso.

    El plazo cuenta tiempo SIN CAMBIOS, no tiempo total: mientras el archivo
    siga creciendo se espera lo que haga falta, porque OBS puede tardar en
    cerrar una grabacion larga. Lo que ya no puede pasar es esperar para
    siempre a uno que se quedo en 0 bytes, que es como termina un render
    interrumpido: sin esto, el scheduler se congelaba en el primero que
    encontraba y no volvia a subir nada.

    Devuelve False si el archivo desaparece mientras se lo espera o si vence
    el plazo sin que se estabilice.
    """
    prev = -1
    limite = time.time() + espera_sin_cambios
    while True:
        try:
            actual = os.path.getsize(path)
        except OSError:
            return False
        if actual != prev:
            prev = actual
            limite = time.time() + espera_sin_cambios
        elif actual > 0:
            return True
        if time.time() >= limite:
            return False
        time.sleep(intervalo)


# Lo que Windows no acepta en un nombre de archivo. Los dos puntos son los
# peores: no dan error, crean un «flujo alternativo» escondido dentro de otro
# archivo. «Call_of_Duty:_Warzone_123.mp4» quedaba como un archivo
# «Call_of_Duty» sin extensión, el scheduler no lo veía y el clip no salía.
_PROHIBIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVADOS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
               *(f"LPT{i}" for i in range(1, 10))}


def nombre_de_archivo(juego):
    """El nombre del juego, apto para un archivo en Windows:
    «Call of Duty: Warzone» → «Call_of_Duty_Warzone»."""
    texto = _PROHIBIDOS.sub(" ", str(juego or ""))
    texto = re.sub(r"\s+", "_", texto.strip()).strip("._")
    if not texto or texto.upper() in _RESERVADOS:
        return "Gaming"
    return texto


def leer_contexto_juego():
    default = {"juego": "Gaming", "categoria": "Charla"}
    try:
        if os.path.exists(CONTEXTO_FILE):
            with open(CONTEXTO_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception: pass
    return default

def parse_frecuencia(freq_str):
    """Convierte el string del config en segundos"""
    try:
        if "Random" in freq_str:
            # Extraer numeros "Random (15-45)"
            nums = re.findall(r'\d+', freq_str)
            if len(nums) >= 2:
                mn, mx = int(nums[0]), int(nums[1])
                return random.randint(mn * 60, mx * 60)
        elif "Fijo" in freq_str:
            num = int(re.search(r'\d+', freq_str).group())
            return num * 60
    except Exception: pass
    return 1800 # 30 min default
