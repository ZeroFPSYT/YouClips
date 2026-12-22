# -*- coding: utf-8 -*-
"""Lanzamiento de uploaders como subprocesos.

Contrato: codigo de salida 0 = exito, cualquier otro = fallo.
Corrige D-04: usa sys.executable en vez de "python" hardcodeado, asi respeta
el entorno virtual o la version de Python con la que se lanzo el bot.
"""
import os
import json
import subprocess

from shared.paths import BASE_DIR, CONFIG_FILE, python_con_consola, SIN_VENTANA, es_chrome


def chrome_configurado():
    """Ruta del Chrome que eligio Ajustes, o None si no hay o no existe.

    El login de TikTok abre el binario de `chrome_path` y escribe la sesion
    en PerfilChrome. Si despues el uploader deja que Selenium elija el Chrome
    que encuentre, en una PC con mas de un Chrome instalado la sesion queda
    guardada por uno y buscada por otro: TikTok pide login de nuevo.

    Se lee el archivo directo en vez de pasar por pipeline.config: al
    uploader solo le hace falta esta clave, y cargar_configuracion ademas
    mezcla las API keys del .env e imprime, dos cosas que aca sobran.
    """
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            ruta = json.load(f).get("chrome_path", "")
    except Exception:
        return None
    return ruta if es_chrome(ruta) else None


def lanzar(modulo, video_path):
    """Ejecuta un uploader y devuelve su codigo de salida."""
    # SIN_VENTANA esconde la consola, no los flujos: el uploader hereda el
    # stdout del bot igual, asi que sus mensajes siguen llegando al log.
    # F17 (15/11): sin tope, un uploader trabado dejaba al scheduler colgado
    # para siempre. La subida por navegador espera a que publiques: dos
    # horas alcanzan de sobra.
    try:
        return subprocess.call(
            [python_con_consola(), "-m", modulo, video_path],
            cwd=BASE_DIR,
            creationflags=SIN_VENTANA,
            timeout=TOPE_UPLOADER,
        )
    except subprocess.TimeoutExpired:
        print(f"⚠️ {modulo} no terminó en {TOPE_UPLOADER // 60} min: lo corto.")
        return 1


TOPE_UPLOADER = 2 * 3600
