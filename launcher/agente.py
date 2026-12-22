# -*- coding: utf-8 -*-
"""Lanzamiento, lectura y detencion del agente (pipeline/agente.py).

Usa el mismo interprete que abrio el launcher (sys.executable), asi respeta
el entorno virtual si lo hay.
"""
import os
import sys
import threading
import subprocess

from shared.paths import BASE_DIR, python_con_consola, de_windows
from shared.version import NOMBRE_COMPLETO

# El launcher no tiene consola (corre con pythonw.exe). Sin esta bandera,
# Windows le crea una ventana propia a cada programa de consola que lancemos
# y la cierra enseguida: es el parpadeo molesto al detener el bot.
SIN_VENTANA = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

class BotController:
    def __init__(self, message_queue, stop_event):
        self.message_queue = message_queue
        self.stop_event = stop_event
        self.process = None
        # kill_now se puede llamar desde dos hilos a la vez: el de la interfaz
        # cuando tocas DETENER, y el lector cuando el proceso muere solo.
        self._kill_lock = threading.Lock()

    def kill_now(self):
        """Mata el bot y todo su arbol. Puede tardar; no llamar desde la interfaz.

        Usa taskkill /T y no proc.terminate() porque hay que llevarse tambien
        los hijos: si el bot esta renderizando, ffmpeg queda huerfano.
        """
        with self._kill_lock:
            proc = self.process
            self.process = None

        if not proc:
            return

        self.stop_event.set()

        try:
            subprocess.call(
                [de_windows('System32', 'taskkill.exe'), '/F', '/T', '/PID', str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=SIN_VENTANA,   # sin esto, parpadea una consola
            )
        except Exception:
            # Si taskkill no esta disponible (o no es Windows), al menos
            # terminar el proceso principal.
            try:
                proc.terminate()
            except Exception:
                pass

        # Cerrar la tuberia despierta al hilo lector, que si no queda
        # bloqueado en readline() hasta que el sistema operativo la cierre.
        try:
            if proc.stdout:
                proc.stdout.close()
        except Exception:
            pass

    def detener_y_esperar(self, timeout=10):
        """Detiene el bot y no vuelve hasta que murio, o hasta que vence el plazo.

        Para cerrar la ventana NO sirve el hilo suelto que usa el boton DETENER.
        Ese hilo es daemon: el proceso del launcher se va apenas termina de
        cerrar, taskkill se queda a mitad de camino recorriendo el arbol, y el
        bot y su ffmpeg le sobreviven. Quedan dando vueltas renderizando o
        subiendo, sin nadie leyendo su salida y sin forma de pararlos desde la
        interfaz, que ya no existe.

        Por eso aca se espera de verdad. Congela la ventana un instante, pero
        la ventana se esta yendo igual.

        Devuelve True si el bot ya no esta corriendo.
        """
        proc = self.process
        self.kill_now()
        if proc is None:
            return True
        try:
            proc.wait(timeout=timeout)
            return True
        except Exception:
            return False

    def run(self):
        try:
            self.message_queue.put(("STATUS", "🚀 INICIANDO SUITE..."))
            self.message_queue.put(("LOG", f"--- {NOMBRE_COMPLETO} ---"))

            script_path = os.path.join(BASE_DIR, "pipeline", "agente.py")
            if not os.path.exists(script_path):
                self.message_queue.put(("LOG", f"❌ ERROR: No encuentro {script_path}"))
                return

            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
            creation_flags = SIN_VENTANA

            self.process = subprocess.Popen(
                [python_con_consola(), "-u", "-m", "pipeline.agente"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                startupinfo=startupinfo,
                creationflags=creation_flags,
                cwd=BASE_DIR
            )

            self.message_queue.put(("STATUS", "🟢 SISTEMA VIGILANDO"))

            while True:
                if self.stop_event.is_set():
                    break
                proc = self.process
                if proc is None:
                    break
                try:
                    line = proc.stdout.readline()
                except Exception:
                    break
                if not line and proc.poll() is not None:
                    break
                if line:
                    self.message_queue.put(("LOG", line.strip()))

        except Exception as e:
            self.message_queue.put(("LOG", f"Error interno: {e}"))
        finally:
            self.kill_now()
