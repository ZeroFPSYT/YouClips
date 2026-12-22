# -*- coding: utf-8 -*-
"""El agente de YouClips: punto de entrada del pipeline.

Lo lanza el launcher con `python -u -m pipeline.agente`. Arranca los hilos:
  · watchdog  -> detecta clips nuevos y los renderiza  (pipeline/watcher.py)
  · scheduler -> decide cuando y a donde subirlos      (pipeline/scheduler.py)

Toda la logica vive en el resto de pipeline/. Este archivo solo ensambla.
"""
import os
import sys

# 1. FORZAR UTF-8 PRIMERO (Vital para evitar crash por emojis o acentos)
# `sys.stdout` puede ser None si alguien lanza esto con pythonw.exe.
if sys.stdout is not None and sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

# La raiz del proyecto tiene que estar en sys.path para importar los paquetes
# aunque el agente se lance desde otra carpeta (pipeline/ cuelga de ella).
_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _RAIZ not in sys.path:
    sys.path.insert(0, _RAIZ)

import time
import threading

from watchdog.observers import Observer

from shared.paths import CARPETA_GRABACIONES, asegurar_carpetas
from shared import diagnostico
from shared.version import NOMBRE_COMPLETO
from pipeline.recursos import PSUTIL_AVAILABLE
from pipeline.watcher import EditorV011
from pipeline.scheduler import scheduler_loop
from pipeline import claves


# Cada cuanto se vuelve a revisar la carpeta, en segundos. Es una red de
# seguridad: watchdog pierde eventos de vez en cuando (unidades de red,
# movimientos rapidos, archivos que se escriben muy despacio).
REBARRIDO = 300


def vigilar_pendientes(editor):
    """Procesa lo que ya estaba en la carpeta y repasa cada tanto.

    Corre en su propio hilo porque pre_procesar bloquea hasta terminar el
    render. Un solo hilo y en orden: no queremos dos renders a la vez.
    """
    try:
        editor.barrer_carpeta()
    except Exception as e:
        print(f"⚠️ Error en el barrido inicial: {e}")

    while True:
        time.sleep(REBARRIDO)
        try:
            editor.barrer_carpeta(silencioso=True)
        except Exception as e:
            print(f"⚠️ Error revisando la carpeta: {e}")


def main():
    # Lo que se imprime también queda en youclips.log, con el detalle
    # técnico que la consola no muestra (shared/diagnostico.py).
    diagnostico.instalar()
    diagnostico.anotar(f"—— {NOMBRE_COMPLETO} iniciado ——")
    # El SEO busca en YouTube los títulos que andan hoy: solo desde el bot.
    from pipeline.seo import tendencias
    tendencias.BUSCAR = True

    # Crear carpetas necesarias
    asegurar_carpetas()

    # Iniciar Detector de Archivos (Hilo 1)
    editor = EditorV011()
    obs = Observer()
    obs.schedule(editor, CARPETA_GRABACIONES, recursive=False)
    obs.start()

    # Recuperar los clips que ya estaban (Hilo 3)
    # watchdog solo avisa de archivos nuevos: sin esto, lo grabado con el bot
    # apagado quedaba ignorado para siempre.
    threading.Thread(target=vigilar_pendientes, args=(editor,),
                     daemon=True).start()

    # Iniciar Scheduler de Subida (Hilo 2 - Main)
    # Ejecutamos el scheduler en un hilo daemon para que al cerrar la consola mueran ambos
    threading.Thread(target=scheduler_loop, daemon=True).start()

    print(f"🤖 {NOMBRE_COMPLETO} en marcha")
    print(f"   · Grabaciones: {CARPETA_GRABACIONES}")
    print(f"   · Control de CPU: {'activo' if PSUTIL_AVAILABLE else 'apagado (falta psutil)'}")
    print(f"   · Repaso de la carpeta: cada {REBARRIDO // 60} min")
    print(claves.linea_de_estado())

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        obs.stop()


if __name__ == "__main__":
    from shared.certificados import usar_certificados_de_windows
    usar_certificados_de_windows()
    main()
