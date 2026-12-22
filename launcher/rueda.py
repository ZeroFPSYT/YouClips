# -*- coding: utf-8 -*-
"""La rueda del mouse no cambia valores por accidente.

Qt, de fábrica, le da la rueda al número, la barra o la lista que esté abajo
del puntero, aunque nunca se haya hecho clic en ella. Al bajar por AJUSTES,
el que pasaba por encima de "Videos por día" o de un volumen lo cambiaba sin
darse cuenta; así llegó la duración mínima a 60 segundos.

Acá esos controles solo toman la rueda si tienen el foco, o sea si se hizo
clic en ellos. Si no, la rueda sigue de largo hasta el contenedor y la página
baja como siempre.
"""
from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox, QSlider, QComboBox, QAbstractScrollArea, QApplication,
)

# QSlider y no QAbstractSlider: las barras de desplazamiento también son
# QAbstractSlider, y un área desplazable le pasa la rueda a su barra. Con la
# barra protegida, la barra se la devolvía al área y el área a la barra, sin
# fin, hasta que el launcher se caía: pasaba al usar la rueda sobre la consola.
TIPOS = (QAbstractSpinBox, QSlider, QComboBox)


class _Filtro(QObject):
    _reenviando = False

    def eventFilter(self, objeto, evento):
        if (evento.type() == QEvent.Wheel and not objeto.hasFocus()
                and not _Filtro._reenviando):
            # Se le manda al área desplazable que lo contiene, así la página
            # baja igual. No alcanza con ignorarlo y esperar que Qt lo pase
            # al padre: no siempre lo hace.
            area = _area_de(objeto)
            if area is not None:
                # Y por las dudas, nunca dos veces anidado: si lo que sea
                # vuelve acá mientras se reenvía, pasa de largo.
                _Filtro._reenviando = True
                try:
                    QApplication.sendEvent(area.viewport(), evento)
                finally:
                    _Filtro._reenviando = False
            else:
                evento.ignore()
            return True
        return False


def _area_de(widget):
    w = widget.parentWidget()
    while w is not None:
        if isinstance(w, QAbstractScrollArea):
            return w
        w = w.parentWidget()
    return None


def proteger(raiz):
    """Aplica la regla a todos los controles de `raiz`. Se puede llamar de
    nuevo cuando aparecen controles nuevos: los ya protegidos se saltean."""
    filtro = getattr(raiz, "_filtro_rueda", None)
    if filtro is None:
        filtro = _Filtro(raiz)
        raiz._filtro_rueda = filtro
    cuantos = 0
    for tipo in TIPOS:
        for w in raiz.findChildren(tipo):
            if w.property("rueda_protegida"):
                continue
            # Sin esto la rueda misma les da el foco y el filtro no sirve.
            w.setFocusPolicy(Qt.StrongFocus)
            w.installEventFilter(filtro)
            w.setProperty("rueda_protegida", True)
            cuantos += 1
    return cuantos
