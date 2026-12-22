# -*- coding: utf-8 -*-
"""Traer los datos de YouTube sin congelar la ventana.

Pedirle las cuentas a YouTube son varias llamadas de red encadenadas: con
doscientos clips puede tardar medio minuto. Hecho en el hilo de la interfaz,
la ventana queda tildada y Windows la pinta de blanco con un "no responde".

Asi que corre en un hilo aparte y vuelve por señales. Por señales y no por
`QTimer.singleShot`: un timer nace en el hilo que lo crea, y un hilo sin
bucle de eventos no lo dispara nunca —el pedido queda encolado para siempre y
en pantalla no pasa nada—. Con señales, Qt hace la cola sola hacia el hilo de
la interfaz.

Aca no hay ni una cuenta: solo se busca con que credenciales entrar, se llama
a `pipeline.analitica`, y se traduce cada fracaso a una frase que diga que
hacer. Las cuentas viven en `launcher.rendimiento`.
"""
import threading

from PySide6.QtCore import QObject, Signal


def juegos_conocidos():
    """Los nombres de juegos que YouClips ya conoce (géneros, alias y la
    librería de la detección): con eso se reconoce el juego en el título de
    un clip que no está en el registro de esta PC."""
    nombres = set()
    try:
        from pipeline.config import cargar_configuracion
        cfg = cargar_configuracion()
        nombres |= set(cfg.get("generos_juegos") or {})
        for k, v in (cfg.get("alias_juegos") or {}).items():
            nombres.add(k)
            nombres |= set(v if isinstance(v, list) else [v])
    except Exception:
        pass
    try:
        from pipeline import deteccion
        for datos in deteccion.libreria().values():
            nombres |= set(datos.get("nombres") or [])
    except Exception:
        pass
    return {str(n) for n in nombres if n}


class Actualizador(QObject):
    """Un pedido de actualizacion, con su hilo y sus señales."""

    # Una linea de "voy por acá", para que la espera no sea muda.
    avanza = Signal(str)
    # Termino bien: viaja el archivo nuevo ya leido.
    listo = Signal(dict)
    # Termino mal: el motivo, escrito para que se entienda qué hacer.
    falla = Signal(str)

    def __init__(self, padre=None):
        super().__init__(padre)
        self._corriendo = False

    def corriendo(self):
        return self._corriendo

    def arrancar(self, registros):
        """Dispara el pedido. Dos clics seguidos no lanzan dos hilos."""
        if self._corriendo:
            return False
        self._corriendo = True
        threading.Thread(target=self._trabajo, args=(list(registros),),
                         daemon=True).start()
        return True

    # ------------------------------------------------------------ el hilo

    def _trabajo(self, registros):
        try:
            datos = self._traer(registros)
        except Exception as e:
            self.falla.emit(f"{type(e).__name__}: {e}")
        else:
            if datos is not None:
                self.listo.emit(datos)
        finally:
            self._corriendo = False

    def _traer(self, registros):
        # El uploader se importa acá adentro y no arriba: arrastra las
        # librerias de Google, que pueden no estar instaladas, y el launcher
        # tiene que abrir igual.
        try:
            from pipeline.uploaders.youtube_api import (
                cargar_credenciales_env, construir_cliente_youtube,
                construir_cliente_analytics)
        except ImportError as e:
            self.falla.emit(
                "Faltan las librerías de Google.\n\n"
                "Instalalas con:\n"
                "pip install google-auth google-auth-oauthlib "
                f"google-api-python-client\n\n({e})")
            return None

        self.avanza.emit("Entrando a tu cuenta…")
        creds = cargar_credenciales_env()
        if not creds.get("refresh_token"):
            self.falla.emit(
                "Todavía no autorizaste la cuenta de YouTube.\n\n"
                "Andá a AJUSTES → Configurar credenciales de YouTube y "
                "autorizá.")
            return None

        youtube = construir_cliente_youtube(creds)
        if youtube is None:
            self.falla.emit(
                "No se pudo entrar con el permiso guardado.\n\n"
                "Suele ser que el permiso fue revocado. Reautorizá desde "
                "AJUSTES → Configurar credenciales de YouTube.")
            return None

        analytics = construir_cliente_analytics(creds)
        if analytics is None:
            self.falla.emit(
                "Entré a tu canal pero no a las métricas.\n\n"
                "Falta el permiso de YouTube Analytics: reautorizá desde "
                "AJUSTES y aceptá los tres permisos que pide Google.")
            return None

        from pipeline import analitica

        self.avanza.emit("Pidiendo la lista de tus clips…")
        datos = analitica.actualizar(youtube, analytics, registros,
                                     conocidos=juegos_conocidos())
        cuantos = len(datos.get("videos") or {})
        if not cuantos:
            self.falla.emit("Tu canal todavía no tiene Shorts para mostrar.")
            return None
        self.avanza.emit(f"Listo: {cuantos} clips.")
        return datos
