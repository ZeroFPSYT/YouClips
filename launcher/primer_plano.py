# -*- coding: utf-8 -*-
"""Que el preview y Select no interrumpan un juego.

Decisión del usuario (05/10): si en esta PC hay un juego al frente, la ventana
suena, queda debajo y titila en la barra de tareas; pasa al frente cuando
se abre YouClips. Si no, aparece como siempre. No hay que configurar nada:
con YouClips en otra PC, ahí nunca hay un juego al frente.

Qué cuenta como «ocupado» (ocupado()):
  · el programa de adelante es un juego de la librería (pipeline/deteccion),
    en pantalla completa, en ventana o en ventana sin bordes;
  · o, sea lo que sea, ocupa todo el monitor (una película, una
    presentación): tampoco se interrumpe.
El escritorio y el mismo YouClips no cuentan.
"""
import os
import sys

from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtWidgets import QApplication

# Las ventanas del escritorio y de la barra de tareas ocupan toda la pantalla
# y no son nada.
CLASES_DEL_ESCRITORIO = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def ocupado(al_frente, libreria, pid_propio=None):
    """True si no conviene interrumpir. `al_frente`: lo que devuelve
    programa_al_frente(), o None si no se supo (entonces, como siempre)."""
    if not al_frente:
        return False
    if al_frente.get("pid") == (pid_propio if pid_propio is not None else os.getpid()):
        return False
    if al_frente.get("clase") in CLASES_DEL_ESCRITORIO:
        return False
    from pipeline.deteccion import normalizar_exe
    if normalizar_exe(al_frente.get("exe") or "") in libreria:
        return True
    return bool(al_frente.get("pantalla_completa"))


def programa_al_frente():
    """{exe, pid, clase, pantalla_completa} de la ventana de adelante, o None."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        clase = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, clase, 256)
        exe = ""
        proceso = kernel32.OpenProcess(0x1000, False, pid.value)   # QUERY_LIMITED_INFORMATION
        if proceso:
            try:
                ruta = ctypes.create_unicode_buffer(1024)
                largo = wintypes.DWORD(1024)
                if kernel32.QueryFullProcessImageNameW(proceso, 0, ruta, ctypes.byref(largo)):
                    exe = ruta.value
            finally:
                kernel32.CloseHandle(proceso)

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        monitor = user32.MonitorFromWindow(hwnd, 2)                 # el más cercano
        completa = False
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            m = info.rcMonitor
            completa = (rect.left <= m.left and rect.top <= m.top
                        and rect.right >= m.right and rect.bottom >= m.bottom)
        return {"exe": exe, "pid": pid.value, "clase": clase.value,
                "pantalla_completa": completa}
    except Exception:
        return None


def hay_juego_al_frente():
    try:
        from pipeline import deteccion
        return ocupado(programa_al_frente(), deteccion.libreria())
    except Exception:
        return False


def _poner_encima(dialogo):
    """Siempre encima, sin rehacer la ventana. En Windows, setWindowFlag la
    destruye y la vuelve a crear: el VLC que dibujaba en ella quedaba
    apuntando a una ventana que ya no existía y se cerraba el launcher
    (05/10). SetWindowPos solo la cambia de capa."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            # HWND_TOPMOST = -1; SWP_NOMOVE | SWP_NOSIZE = 3
            ctypes.windll.user32.SetWindowPos(int(dialogo.winId()), -1, 0, 0, 0, 0, 3)
        except Exception:
            pass
        return
    dialogo.setWindowFlag(Qt.WindowStaysOnTopHint, True)


class _AlVolver(QObject):
    """Cuando se abre YouClips, las ventanas que esperaban pasan al frente."""

    def __init__(self, principal):
        super().__init__(principal)
        self.principal = principal
        self.esperando = []

    def eventFilter(self, obj, evento):
        if evento.type() == QEvent.WindowActivate and self.esperando:
            esperando, self.esperando = self.esperando, []
            for dialogo, encima in esperando:
                try:
                    if not dialogo.isVisible():         # ya se contestó
                        continue
                    dialogo._en_espera = False
                    dialogo.setAttribute(Qt.WA_ShowWithoutActivating, False)
                    if encima:
                        _poner_encima(dialogo)
                    dialogo.show()
                    dialogo.raise_()
                    dialogo.activateWindow()
                    al_frente = getattr(dialogo, "al_frente", None)
                    if callable(al_frente):
                        al_frente()
                except RuntimeError:          # ya se borró
                    pass
        return False


def mostrar(dialogo, principal, ocupado_ahora=None):
    """Muestra la ventana sin interrumpir un juego. Devuelve True si quedó
    esperando debajo (y marcada con `_en_espera`: el preview no arranca el
    video hasta que pasa al frente)."""
    ocupado_ahora = hay_juego_al_frente() if ocupado_ahora is None else ocupado_ahora
    if not ocupado_ahora or principal is None:
        dialogo.show()
        dialogo.raise_()
        dialogo.activateWindow()
        return False
    vigia = getattr(principal, "_al_volver", None)
    if vigia is None:
        vigia = principal._al_volver = _AlVolver(principal)
        principal.installEventFilter(vigia)
    encima = bool(dialogo.windowFlags() & Qt.WindowStaysOnTopHint)
    # Todavía no se mostró: cambiar la marca ahora no rehace nada.
    dialogo.setWindowFlag(Qt.WindowStaysOnTopHint, False)
    dialogo.setAttribute(Qt.WA_ShowWithoutActivating, True)
    dialogo._en_espera = True
    dialogo.show()
    dialogo.lower()
    vigia.esperando.append((dialogo, encima))
    QApplication.alert(principal, 0)
    return True
