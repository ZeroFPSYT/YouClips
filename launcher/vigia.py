# -*- coding: utf-8 -*-
"""El que pregunta a la PC del juego, cada pocos segundos, qué hay al frente.

Corre en un hilo aparte: una conexión por red que tarda o se corta no puede
congelar la ventana. Lo que ve lo avisa con señales (Qt las pasa al hilo de
la ventana); qué se hace con eso lo decide launcher/deteccion_ui.py.
"""
import threading

from PySide6.QtCore import QObject, Signal

from pipeline import obs_ws, deteccion
from shared import diagnostico

CADA = 3.0            # segundos entre preguntas
REINTENTO = 10.0      # sin conexión, cada cuánto se vuelve a probar
SCRIPT_PARADO = 20.0  # si el script no avanza en este tiempo, está parado


def _emitir(senal, *args):
    # La ventana puede haberse cerrado mientras el hilo esperaba respuesta.
    try:
        senal.emit(*args)
    except RuntimeError:
        pass


class Vigia(QObject):
    lectura = Signal(dict)
    # "ok", "error" o "parado", y el motivo para mostrar.
    estado = Signal(str, str)
    # Para el botón Probar de AJUSTES: (funciona, motivo, lectura).
    probado = Signal(bool, str, dict)

    def __init__(self, padre=None, crear_cliente=None, cada=CADA,
                 reintento=REINTENTO, script_parado=SCRIPT_PARADO):
        super().__init__(padre)
        self._crear = crear_cliente or obs_ws.Cliente
        self.cada, self.reintento, self.script_parado = cada, reintento, script_parado
        self._hilo = None
        self._parar = threading.Event()
        self.direccion = ""

    # -------------------------------------------------------------- vigilar

    @property
    def activo(self):
        return self._hilo is not None and self._hilo.is_alive()

    def arrancar(self, direccion, password):
        self.parar()
        self.direccion = direccion
        if not str(direccion or "").strip():
            return
        self._parar = threading.Event()
        self._hilo = threading.Thread(
            target=self._vigilar, args=(direccion, password, self._parar),
            daemon=True)
        self._hilo.start()

    def parar(self):
        self._parar.set()
        self._hilo = None

    def _vigilar(self, direccion, password, parar):
        cliente = self._crear(direccion, password)
        ultimo_estado = None
        tick, desde = None, 0.0
        reloj = 0.0
        while not parar.is_set():
            try:
                if not cliente.conectado:
                    cliente.conectar()
                lectura = cliente.lectura(deteccion.FUENTE_OBS)
            except Exception as e:
                # Cualquier otra cosa (una respuesta rara de OBS) mataba el
                # hilo en silencio, y la detección quedaba parada hasta
                # reiniciar: se trata como un corte y se reintenta.
                if not isinstance(e, obs_ws.ErrorOBS):
                    diagnostico.anotar(f"Vigía de OBS: {type(e).__name__}: {e}")
                    e = obs_ws.ErrorOBS("OBS respondió algo que no entiendo; reintento")
                if ultimo_estado != ("error", str(e)):
                    ultimo_estado = ("error", str(e))
                    _emitir(self.estado, "error", str(e))
                cliente.cerrar()
                tick = None
                if parar.wait(self.reintento):
                    break
                reloj += self.reintento
                continue
            if lectura.get("tick") != tick:
                tick, desde = lectura.get("tick"), reloj
            elif reloj - desde >= self.script_parado:
                motivo = ("el script de OBS no está corriendo en la PC del juego "
                          "(Herramientas → Scripts)")
                if ultimo_estado != ("parado", motivo):
                    ultimo_estado = ("parado", motivo)
                    _emitir(self.estado, "parado", motivo)
                if parar.wait(self.cada):
                    break
                reloj += self.cada
                continue
            if ultimo_estado is None or ultimo_estado[0] != "ok":
                ultimo_estado = ("ok", "")
                _emitir(self.estado, "ok", cliente.version)
            _emitir(self.lectura, lectura)
            if parar.wait(self.cada):
                break
            reloj += self.cada
        cliente.cerrar()

    # ---------------------------------------------------------------- probar

    def probar(self, direccion, password):
        """Una sola vez, para el botón Probar. Contesta con `probado`."""
        def hacer():
            cliente = self._crear(direccion, password)
            try:
                cliente.conectar()
                lectura = cliente.lectura(deteccion.FUENTE_OBS)
            except obs_ws.ErrorOBS as e:
                _emitir(self.probado, False, str(e), {})
                return
            finally:
                cliente.cerrar()
            _emitir(self.probado, True, cliente.version, lectura)
        threading.Thread(target=hacer, daemon=True).start()
