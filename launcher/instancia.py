# -*- coding: utf-8 -*-
"""Un solo launcher abierto por vez.

Cada clic en el acceso directo abria un launcher nuevo. Con dos abiertos, los
dos pueden arrancar el bot: dos bots mirando la misma carpeta de clips, cada
uno subiendo lo mismo por su lado, y el contador del dia contando la mitad.

Dos piezas, porque cada una hace algo que la otra no:

  · Un cerrojo (`QLockFile`). Es lo que de verdad decide quien se queda. Un
    doble clic lanza dos procesos casi en el mismo milisegundo; un "¿hay otro
    escuchando?" deja pasar a los dos, porque ninguno llego a escuchar
    todavia. El cerrojo lo toma uno solo, siempre, a nivel del sistema de
    archivos. Y si el dueno murio de golpe —un corte de luz, el administrador
    de tareas— el cerrojo sabe que ese proceso ya no existe y se deja tomar.

  · Un canal (`QLocalServer`). El segundo no se va mudo: le pide al primero
    que se muestre. Para quien hizo clic, el efecto es el esperado —el
    launcher aparece adelante—, aunque no sea una ventana nueva.

Los nombres llevan un pedacito de la carpeta del proyecto: dos copias de
YouClips en la misma PC son dos instalaciones distintas y no se bloquean.
"""
import os
import sys
import hashlib
import tempfile

from PySide6.QtCore import QObject, Signal, QLockFile
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from shared.paths import BASE_DIR

# Lo que se manda por el canal. Una sola orden, pero con nombre: si un dia hay
# otra, el que escucha sabe distinguirlas.
MOSTRAR = b"mostrar\n"


def _sufijo(carpeta):
    return hashlib.sha1(os.path.abspath(carpeta).lower().encode("utf-8")
                        ).hexdigest()[:10]


def nombre_por_defecto(carpeta=BASE_DIR):
    return f"YouClips.Launcher.{_sufijo(carpeta)}"


class Unica(QObject):
    """El cerrojo y el canal de este launcher."""

    # Otro launcher quiso abrirse: hay que mostrarse.
    despertar = Signal()

    def __init__(self, nombre=None, padre=None):
        super().__init__(padre)
        self.nombre = nombre or nombre_por_defecto()
        self.ruta_cerrojo = os.path.join(tempfile.gettempdir(),
                                         self.nombre + ".lock")
        self.cerrojo = QLockFile(self.ruta_cerrojo)
        # Sin vencimiento por tiempo: un launcher abierto una semana sigue
        # siendo el dueno. Lo unico que libera un cerrojo ajeno es que su
        # proceso ya no exista, y eso Qt lo mira solo.
        self.cerrojo.setStaleLockTime(0)
        self.servidor = None

    # ------------------------------------------------------------ tomar

    def tomar(self, espera_ms=0):
        """True si este proceso se queda con el launcher.

        `espera_ms` es para el launcher que reabre APARIENCIA al cambiar de
        skin: el anterior esta terminando de irse y todavia puede tener el
        cerrojo un momento.
        """
        if not self.cerrojo.tryLock(espera_ms):
            return False

        # Un cierre brusco en Linux o Mac deja el archivo del canal tirado y
        # el siguiente `listen` fallaria. Se puede borrar sin miedo: si ahora
        # el cerrojo es nuestro, nadie mas esta escuchando.
        QLocalServer.removeServer(self.nombre)
        self.servidor = QLocalServer(self)
        if self.servidor.listen(self.nombre):
            self.servidor.newConnection.connect(self._llega)
        else:
            # Sin canal el launcher funciona igual: lo unico que se pierde es
            # que un segundo clic lo traiga al frente.
            self.servidor = None
        return True

    def soltar(self):
        """Libera el launcher. Lo usa APARIENCIA antes de reabrirse."""
        if self.servidor is not None:
            self.servidor.close()
            # Con deleteLater y no soltando la referencia a secas: puede haber
            # una conexion a medio cerrar con eventos todavia en la cola, y
            # borrar el servidor de golpe los deja apuntando a la nada.
            self.servidor.deleteLater()
            self.servidor = None
        if self.cerrojo.isLocked():
            self.cerrojo.unlock()

    # ------------------------------------------------ hablar con el otro

    def pid_del_dueno(self):
        """El proceso que tiene el cerrojo, o None si no se sabe.

        PySide6 no lo devuelve con la forma de Qt en C++ (ok, pid, host, app):
        devuelve (pid, host, app), y segun la version puede no devolver nada
        si el archivo no existe. Se acepta cualquiera de las formas.
        """
        try:
            info = self.cerrojo.getLockInfo()
        except Exception:
            return None
        if not info:
            return None
        if isinstance(info[0], bool):
            return info[1] if info[0] and len(info) > 1 else None
        return info[0] or None

    def avisar_al_otro(self, espera_ms=2000):
        """Le pide al launcher que ya esta abierto que se muestre.

        Espera un poco a que conteste porque el otro puede estar recien
        arrancando: tomo el cerrojo pero todavia no abrio el canal.
        """
        _ceder_el_frente(self.pid_del_dueno())
        socket = QLocalSocket()
        socket.connectToServer(self.nombre)
        if not socket.waitForConnected(espera_ms):
            return False
        socket.write(MOSTRAR)
        socket.waitForBytesWritten(1000)
        socket.disconnectFromServer()
        return True

    def _llega(self):
        while self.servidor is not None and self.servidor.hasPendingConnections():
            conexion = self.servidor.nextPendingConnection()
            conexion.readyRead.connect(
                lambda c=conexion: self._leer(c))
            conexion.disconnected.connect(conexion.deleteLater)
            # A veces la orden ya llego junto con la conexion.
            if conexion.bytesAvailable():
                self._leer(conexion)

    def _leer(self, conexion):
        if MOSTRAR.strip() in bytes(conexion.readAll()):
            self.despertar.emit()


def _ceder_el_frente(pid):
    """Deja que el launcher que ya estaba abierto se ponga adelante.

    Windows no deja que un proceso en segundo plano se robe la ventana activa.
    El que puede darle permiso es este, que es al que le acaban de hacer clic.
    """
    if not pid or sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(int(pid))
    except Exception:
        pass


# El launcher de este proceso, para que APARIENCIA lo pueda soltar antes de
# reabrirse con otra skin sin tener que pasarlo de mano en mano.
ACTUAL = None


def soltar_actual():
    if ACTUAL is not None:
        ACTUAL.soltar()
