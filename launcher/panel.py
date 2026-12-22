# -*- coding: utf-8 -*-
"""Un panel sobre la ventana, con los colores de la skin.

Oscurece el launcher y muestra una caja en el medio: lo usa «Acerca de»
(launcher/acerca_de.py). Es el mismo dibujo que la alerta de la limpieza
(launcher/alerta_limpieza.py).
"""
from PySide6.QtCore import Qt, QObject, QEvent
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)


def rgba(hexa, alfa):
    c = QColor(hexa)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alfa})"


def hoja(c, borde):
    """La hoja del panel. `borde` es el color de la franja de arriba."""
    return f"""
      #caja {{ background: {c['bg_secondary']}; border: 1px solid {c['border']};
               border-top: 3px solid {borde}; border-radius: 10px; }}
      #caja QLabel {{ background: transparent; border: none; }}
      QLabel#titulo {{ color: {c['text_primary']}; font-size: 16px; font-weight: bold; }}
      QLabel#grande {{ color: {c['text_primary']}; font-size: 24px; font-weight: bold; }}
      QLabel#sub {{ color: {c['text_secondary']}; font-size: 11px; }}
      QLabel#texto {{ color: {c['text_primary']}; font-size: 12px; }}
      QLabel#seccion {{ color: {c['text_secondary']}; font-size: 10px; font-weight: bold;
                        letter-spacing: 1px; padding-top: 3px; min-height: 16px; }}
      QLabel#icono {{ background: {rgba(borde, 40)}; border: 1px solid {rgba(borde, 120)};
                      border-radius: 22px; color: {borde}; font-size: 19px; font-weight: bold; }}
      QLabel#logo {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                         stop:0 {c['accent_primary']}, stop:1 {c['accent_alt']});
                     border-radius: 14px; color: {c['text_on_accent']};
                     font-size: 22px; font-weight: bold; }}
      #ruta {{ background: {c['bg_input']}; border: 1px solid {c['border']}; border-radius: 6px; }}
      QLabel#rutaTxt {{ color: {c['text_primary']}; font-family: Consolas, monospace; font-size: 11px; }}
      QLabel#rutaEtq {{ color: {c['text_secondary']}; font-size: 10px; font-weight: bold; }}
      #fila {{ background: {c['bg_tertiary']}; border: 1px solid {c['border']}; border-radius: 6px; }}
      #filaActiva {{ background: {rgba(c['accent_primary'], 26)};
                     border: 1px solid {rgba(c['accent_primary'], 150)}; border-radius: 6px; }}
      QLabel#nombre {{ color: {c['text_primary']}; font-weight: bold; }}
      QLabel#desc {{ color: {c['text_secondary']}; font-size: 11px; }}
      QLabel#peso {{ color: {c['text_primary']}; font-weight: bold; font-size: 12px; }}
      QLabel#hecho {{ color: {c['accent_ok']}; font-weight: bold; font-size: 12px; }}
      QLabel#aviso {{ color: {c['accent_warn']}; font-weight: bold; font-size: 12px; }}
      QLabel#espera {{ color: {c['text_secondary']}; font-size: 11px; }}
      QLabel#total {{ color: {c['text_primary']}; font-weight: bold; font-size: 13px; }}
      QLabel#nota {{ color: {c['text_primary']}; background: {rgba(c['accent_warn'], 22)};
                     border-left: 3px solid {c['accent_warn']}; border-radius: 4px; padding: 8px 10px; }}
      QLabel#notaRoja {{ color: {c['text_primary']}; background: {rgba(c['accent_danger'], 26)};
                     border-left: 3px solid {c['accent_danger']}; border-radius: 4px; padding: 8px 10px; }}
      QLabel#lic {{ color: {c['text_primary']}; font-size: 11px; }}
      QLabel#licTipo {{ color: {c['text_secondary']}; font-size: 11px; }}
      QLabel#enlace {{ color: {c['accent_primary']}; font-size: 11px; }}
      #patreon {{ background: {rgba(c['accent_danger'], 18)};
                  border: 1px solid {rgba(c['accent_danger'], 110)}; border-radius: 8px; }}
      QPushButton#btnPatreon {{ background: {c['accent_danger']}; color: {c['text_on_accent']};
                  border: none; border-radius: 6px; padding: 6px 14px; font-weight: bold; }}
      QPushButton#btnPatreon:disabled {{ background: {c['bg_tertiary']}; color: {c['text_secondary']}; }}
      QProgressBar {{ background: {c['bg_input']}; border: 1px solid {c['border']}; border-radius: 4px;
                      color: transparent; }}
      QProgressBar::chunk {{ background: {c['accent_primary']}; border-radius: 3px; }}
      QScrollArea, #lista {{ background: transparent; border: none; }}
      #pie {{ background: {c['bg_primary']}; border-top: 1px solid {c['border']};
              border-bottom-left-radius: 10px; border-bottom-right-radius: 10px; }}
    """


class _Seguir(QObject):
    """Mantiene el velo del tamaño de la ventana si se agranda o achica."""

    def __init__(self, velo, caja):
        super().__init__(velo)
        self.velo, self.caja = velo, caja

    def eventFilter(self, obj, evento):
        if evento.type() == QEvent.Resize:
            self.velo.setGeometry(obj.rect())
            centrar(self.velo, self.caja)
        return False


def centrar(velo, caja):
    # Lo que se agrega a una caja ya visible se muestra recién en la vuelta
    # siguiente del bucle de eventos: sin esto, adjustSize mide sin eso y la
    # caja queda aplastada. Lo escondido a propósito (hide) sigue escondido.
    for w in caja.findChildren(QWidget):
        if not w.isVisible() and not w.testAttribute(Qt.WA_WState_ExplicitShowHide):
            w.show()
    caja.adjustSize()
    # Con textos que se parten en renglones, el alto depende del ancho:
    # adjustSize a veces sobra, y lo que sobra lo estiraba el pie.
    lay = caja.layout()
    if lay is not None and lay.hasHeightForWidth():
        caja.resize(caja.width(), lay.totalHeightForWidth(caja.width()))
    caja.move((velo.width() - caja.width()) // 2,
              max(8, (velo.height() - caja.height()) // 2))


class Panel:
    """El velo, la caja, el cuerpo (con su layout `lay`) y el pie."""

    def __init__(self, ventana, borde, ancho=560, nombre="velo_panel", extra=""):
        self.ventana = ventana
        c = ventana.skin.colores
        self.velo = QFrame(ventana)
        self.velo.setObjectName(nombre)
        self.velo.setStyleSheet(f"#{nombre} {{ background: rgba(0,0,0,150); }}")
        self.velo.setGeometry(ventana.rect())
        self.caja = QFrame(self.velo)
        self.caja.setObjectName("caja")
        self.caja.setFixedWidth(ancho)
        # Todo de una vez: dentro de la ventana, cambiarle la hoja a la caja
        # ya armada no llega a lo de adentro.
        self._extra = extra
        self.caja.setStyleSheet(hoja(c, borde) + extra)
        v = QVBoxLayout(self.caja)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.cuerpo = QWidget(self.caja)
        self.lay = QVBoxLayout(self.cuerpo)
        self.lay.setContentsMargins(24, 18, 24, 16)
        self.lay.setSpacing(10)
        v.addWidget(self.cuerpo)
        self.pie = QFrame(self.caja)
        self.pie.setObjectName("pie")
        self.lay_pie = QHBoxLayout(self.pie)
        self.lay_pie.setContentsMargins(24, 12, 24, 12)
        self.lay_pie.setSpacing(10)
        v.addWidget(self.pie)
        self._seguir = _Seguir(self.velo, self.caja)
        ventana.installEventFilter(self._seguir)

    def borde(self, color):
        self.caja.setStyleSheet(hoja(self.ventana.skin.colores, color) + self._extra)

    def boton(self, texto, rol="secondary", ancho=120):
        b = QPushButton(texto, self.pie)
        b.setProperty("btn_role", rol)
        b.setMinimumWidth(ancho)
        b.setCursor(Qt.PointingHandCursor)
        return b

    def mostrar(self):
        centrar(self.velo, self.caja)
        self.velo.show()
        self.velo.raise_()

    def cerrar(self):
        self.ventana.removeEventFilter(self._seguir)
        self.velo.hide()
        self.velo.deleteLater()


def cabeza(padre, lay, simbolo, titulo, sub):
    """Ícono redondo, título y bajada. Devuelve (ícono, título, bajada)."""
    h = QHBoxLayout()
    h.setSpacing(14)
    icono = QLabel(simbolo, padre)
    icono.setObjectName("icono")
    icono.setFixedSize(44, 44)
    icono.setAlignment(Qt.AlignCenter)
    h.addWidget(icono, 0, Qt.AlignTop)
    textos = QVBoxLayout()
    textos.setSpacing(2)
    t = QLabel(titulo, padre)
    t.setObjectName("titulo")
    s = QLabel(sub, padre)
    s.setObjectName("sub")
    s.setWordWrap(True)
    textos.addWidget(t)
    textos.addWidget(s)
    h.addLayout(textos, 1)
    lay.addLayout(h)
    return icono, t, s


def limpiar_layout(lay):
    """Saca y borra todo lo que tenga un layout (para cambiar los botones del pie)."""
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.deleteLater()
