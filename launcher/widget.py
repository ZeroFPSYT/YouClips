# -*- coding: utf-8 -*-
"""El widget flotante, atado al launcher.

Al minimizar aparece un panelito arriba de todo con el estado del bot, y al
restaurarlo se esconde. El widget es un proceso aparte (`widget/flotante.py`)
y los controles de APARIENCIA se piden por nombre al registro. El protocolo
son tres archivos JSON:

    widget_state.json  el launcher escribe el estado del bot, el widget lee
    widget_cmd.json    ordenes del launcher al widget ("show" / "hide")
    widget_event.json  avisos del widget al launcher ("restore")
"""
import os
import re
import sys
import json
import subprocess

from PySide6.QtCore import QTimer

from shared.paths import BASE_DIR, SISTEMA_DIR, REGISTROS_DIR, python_sin_consola

ARCHIVO_ESTADO = "widget_state.json"
ARCHIVO_ORDEN = "widget_cmd.json"
ARCHIVO_EVENTO = "widget_event.json"
ARCHIVO_ERROR = "widget_error.log"
# Los tres archivos del protocolo van en Documentos\YouClips\Sistema; el
# error, con los demás registros.
CARPETA = SISTEMA_DIR

# Cuanto espera el launcher antes de dejar que aparezca el widget. Sin esto,
# una ventana que arranca minimizada lo lanza antes de terminar de armarse.
ESPERA_DE_ARRANQUE = 1500
# Cada cuanto se mira si el widget pidio algo. El widget mira sus ordenes cada
# 250 ms: mas lento de un lado que del otro se nota al restaurar.
LATIDO = 250


def etapa_y_avance(linea):
    """De una línea de avance de la consola, lo que muestra el widget:
    «🔥 Renderizando ▓▓▓░░ 45 %» → ("🔥 Renderizando", 45);
    «👁️ Mirando el clip · 1:05» → ("👁️ Mirando el clip", -1)."""
    texto = str(linea or "")
    m = re.search(r"(\d{1,3})\s*%", texto)
    avance = min(100, int(m.group(1))) if m else -1
    etapa = re.split(r"[▓░·]", texto, maxsplit=1)[0].strip()
    return etapa, avance


class PuenteWidget:
    """Lo que el launcher nuevo necesita para hablar con el widget."""

    def __init__(self, ventana):
        self.ventana = ventana
        self.proc = None
        self._salida = None
        # Hasta que no pase la espera de arranque, minimizar no lo despierta.
        self.listo = False
        QTimer.singleShot(ESPERA_DE_ARRANQUE, self._habilitar)

        self._latido = QTimer(ventana)
        self._latido.timeout.connect(self._revisar_eventos)
        self._latido.start(LATIDO)

    def _habilitar(self):
        self.listo = True

    # ------------------------------------------------------------- la ventana

    def al_minimizar(self):
        if not self.listo or not self._encendido():
            return
        # El respiro es para que Windows termine de minimizar: si el widget
        # aparece en el medio de la animacion, queda atras de la ventana.
        QTimer.singleShot(200, self.mostrar)

    def al_restaurar(self):
        self.esconder()

    def _encendido(self):
        """Lo que diga el interruptor de APARIENCIA, en vivo."""
        return bool(self.ventana.registro.valor("widget_enabled", True))

    # -------------------------------------------------------------- el widget

    def mostrar(self):
        """Muestra el widget. Si el proceso ya vive, alcanza con avisarle.

        Relanzarlo cada vez tarda y compite con la orden anterior, que el
        widget que se muere podria no haber llegado a leer.
        """
        # El widget lee el modo, el tamano y la opacidad del config.json, asi
        # que lo que este puesto en APARIENCIA tiene que estar en el disco
        # antes de que arranque.
        self.ventana.registro.volcar(self.ventana.config)
        try:
            self.ventana._guardar_config(self.ventana.config)
        except Exception:
            pass
        self.escribir_estado()

        if self.proc is not None and self.proc.poll() is None:
            self._ordenar("show")
            return

        self.proc = None
        self._limpiar_orden_pendiente()

        guion = os.path.join(BASE_DIR, "widget", "flotante.py")
        if not os.path.exists(guion):
            self.ventana.log(f"❌ No se encuentra {os.path.basename(guion)}")
            return

        # Corre con pythonw.exe para no abrir una consola al lado. La
        # contrapartida es que si revienta al arrancar no se ve NADA, asi que
        # su salida se guarda y se revisa a los dos segundos.
        try:
            os.makedirs(REGISTROS_DIR, exist_ok=True)
            self._salida = open(os.path.join(REGISTROS_DIR, ARCHIVO_ERROR), "w",
                                encoding="utf-8", errors="replace")
            self.proc = subprocess.Popen(
                [python_sin_consola(), "-m", "widget.flotante"],
                cwd=BASE_DIR,
                stdout=self._salida,
                stderr=subprocess.STDOUT,
                # Si no hubiera pythonw.exe y cayera en python.exe, sin esta
                # bandera aparece una ventana negra al lado del widget.
                creationflags=(subprocess.CREATE_NO_WINDOW
                               if sys.platform == "win32" else 0),
            )
        except Exception as e:
            self.ventana.log(f"❌ No se pudo abrir el widget: {e}")
            self.proc = None
            return
        QTimer.singleShot(2000, self._revisar_que_viva)

    def _revisar_que_viva(self):
        """Si el widget murio al arrancar, decirlo en vez de callarlo."""
        if self.proc is None:
            return
        codigo = self.proc.poll()
        if codigo is None:
            return
        try:
            self._salida.close()
        except Exception:
            pass
        self.ventana.log(f"❌ El widget se cerró al arrancar (código {codigo}).")
        try:
            with open(os.path.join(REGISTROS_DIR, ARCHIVO_ERROR),
                      encoding="utf-8", errors="replace") as f:
                lineas = [l.strip() for l in f if l.strip()]
            if lineas:
                self.ventana.log(f"   {lineas[-1][:200]}")
        except Exception:
            pass
        self.ventana.log(f"   Detalle completo en {ARCHIVO_ERROR}")
        self.proc = None

    def esconder(self):
        """Lo esconde sin matarlo: volver a mostrarlo es instantaneo."""
        if self.proc is not None and self.proc.poll() is None:
            self._ordenar("hide")

    def cerrar(self):
        """Al cerrar el launcher se va el widget. Es su ventana, no vive sola."""
        self._latido.stop()
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except Exception:
                pass
        self.proc = None
        try:
            if self._salida is not None:
                self._salida.close()
        except Exception:
            pass

    # ------------------------------------------------------------ el protocolo

    def escribir_estado(self):
        """El estado del bot, para que el widget lo dibuje."""
        self._escribir(ARCHIVO_ESTADO, self.ventana.bot_state)

    def _ordenar(self, orden):
        self._escribir(ARCHIVO_ORDEN, {"cmd": orden})

    @staticmethod
    def _escribir(nombre, datos):
        """Siempre por archivo temporal: el que lee del otro lado no puede
        encontrarse un JSON a medio escribir."""
        try:
            os.makedirs(CARPETA, exist_ok=True)
            ruta = os.path.join(CARPETA, nombre)
            tmp = ruta + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(datos, f)
            os.replace(tmp, ruta)
        except Exception:
            pass

    @staticmethod
    def _limpiar_orden_pendiente():
        """Borra una orden que el widget anterior no llego a leer.

        El widget mira sus ordenes cada 250 ms. Si al restaurar se escribe
        "hide" y volves a minimizar antes de que la lea, ese widget muere sin
        consumirla y el archivo queda. El widget nuevo la encuentra al
        arrancar y se esconde solo: por eso a veces habia que minimizar dos
        veces para verlo.
        """
        for nombre in (ARCHIVO_ORDEN, ARCHIVO_ORDEN + ".reading"):
            ruta = os.path.join(CARPETA, nombre)
            if os.path.exists(ruta):
                try:
                    os.remove(ruta)
                except Exception:
                    pass

    def _revisar_eventos(self):
        """Lo unico que el widget pide: que lo devuelvan a la ventana grande."""
        ruta = os.path.join(CARPETA, ARCHIVO_EVENTO)
        leyendo = ruta + ".reading"
        try:
            if not os.path.exists(ruta):
                return
            # Se renombra antes de leer: asi el widget puede escribir el
            # siguiente evento sin pisar el que todavia no se proceso.
            os.replace(ruta, leyendo)
            with open(leyendo, encoding="utf-8") as f:
                evento = json.load(f)
            os.remove(leyendo)
            if evento.get("event") == "restore":
                self.ventana.restaurar_desde_widget()
        except Exception:
            pass
