# -*- coding: utf-8 -*-
"""La alerta de AJUSTES → MANTENIMIENTO al elegir «Todos los archivos».

Un panel dentro de la ventana, con los colores de la skin: oscurece el
launcher y pregunta antes de que la limpieza borre las grabaciones
originales. No bloquea: avisa lo que se eligió con `al_aceptar` o
`al_cancelar`.
"""
from PySide6.QtCore import Qt, QObject, QEvent
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

CARPETAS = (
    ("Temporales", "Archivos intermedios del render", "se vuelven a crear", False),
    ("Publicados", "Clips publicados, con su título y registro", "siguen en YouTube y TikTok", False),
    ("Originales", "Grabaciones originales de OBS", "NO SE RECUPERAN", True),
)


def _rgba(hexa, alfa):
    c = QColor(hexa)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alfa})"


class _Seguir(QObject):
    """Mantiene el velo del tamaño de la ventana si se agranda o achica."""

    def __init__(self, velo, caja):
        super().__init__(velo)
        self.velo, self.caja = velo, caja

    def eventFilter(self, obj, evento):
        if evento.type() == QEvent.Resize:
            self.velo.setGeometry(obj.rect())
            self.caja.move((self.velo.width() - self.caja.width()) // 2,
                           (self.velo.height() - self.caja.height()) // 2)
        return False


def _hoja(c):
    return f"""
      #caja {{ background: {c['bg_secondary']}; border: 1px solid {c['border']};
               border-top: 3px solid {c['accent_danger']}; border-radius: 10px; }}
      #caja QLabel {{ background: transparent; border: none; }}
      QLabel#titulo {{ color: {c['text_primary']}; font-size: 16px; font-weight: bold; }}
      QLabel#sub {{ color: {c['text_secondary']}; font-size: 11px; }}
      QLabel#icono {{ background: {_rgba(c['accent_danger'], 40)};
                      border: 1px solid {_rgba(c['accent_danger'], 120)}; border-radius: 22px;
                      color: {c['accent_danger']}; font-size: 20px; font-weight: bold; }}
      #fila {{ background: {c['bg_tertiary']}; border: 1px solid {c['border']}; border-radius: 6px; }}
      #filaRoja {{ background: {_rgba(c['accent_danger'], 28)};
                   border: 1px solid {_rgba(c['accent_danger'], 140)}; border-radius: 6px; }}
      QLabel#nombre {{ color: {c['text_primary']}; font-weight: bold; }}
      QLabel#desc {{ color: {c['text_secondary']}; font-size: 11px; }}
      QLabel#chip {{ color: {c['text_secondary']}; border: 1px solid {c['border']};
                     border-radius: 9px; padding: 1px 8px; font-size: 10px; }}
      QLabel#chipRojo {{ color: {c['text_on_accent']}; background: {c['accent_danger']};
                         border-radius: 9px; padding: 1px 8px; font-size: 10px; font-weight: bold; }}
      QLabel#nota {{ color: {c['text_primary']}; background: {_rgba(c['accent_warn'], 22)};
                     border-left: 3px solid {c['accent_warn']}; border-radius: 4px; padding: 8px 10px; }}
      #pie {{ background: {c['bg_primary']}; border-top: 1px solid {c['border']};
              border-bottom-left-radius: 10px; border-bottom-right-radius: 10px; }}
    """


def mostrar(ventana, dias, al_aceptar, al_cancelar):
    """Arma el panel sobre la ventana y lo devuelve (el velo que lo contiene)."""
    c = ventana.skin.colores
    velo = QFrame(ventana)
    velo.setObjectName("velo_limpieza")
    velo.setStyleSheet("#velo_limpieza { background: rgba(0,0,0,150); }")
    velo.setGeometry(ventana.rect())

    caja = QFrame(velo)
    caja.setObjectName("caja")
    caja.setFixedWidth(540)
    caja.setStyleSheet(_hoja(c))
    v = QVBoxLayout(caja)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(0)

    cuerpo = QWidget(caja)
    b = QVBoxLayout(cuerpo)
    b.setContentsMargins(24, 20, 24, 18)
    b.setSpacing(12)
    cabeza = QHBoxLayout()
    cabeza.setSpacing(14)
    icono = QLabel("!", cuerpo)
    icono.setObjectName("icono")
    icono.setFixedSize(44, 44)
    icono.setAlignment(Qt.AlignCenter)
    cabeza.addWidget(icono, 0, Qt.AlignTop)
    textos = QVBoxLayout()
    textos.setSpacing(2)
    titulo = QLabel("¿Borrar también las grabaciones originales?", cuerpo)
    titulo.setObjectName("titulo")
    sub = QLabel(f"Limpieza automática · una vez por día, lo que tenga más de {dias} días", cuerpo)
    sub.setObjectName("sub")
    textos.addWidget(titulo)
    textos.addWidget(sub)
    cabeza.addLayout(textos, 1)
    b.addLayout(cabeza)

    for carpeta, desc, chip, roja in CARPETAS:
        fila = QFrame(cuerpo)
        fila.setObjectName("filaRoja" if roja else "fila")
        h = QHBoxLayout(fila)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(10)
        h.addWidget(QLabel("📁", fila))
        col = QVBoxLayout()
        col.setSpacing(0)
        nombre = QLabel(carpeta, fila)
        nombre.setObjectName("nombre")
        detalle = QLabel(desc, fila)
        detalle.setObjectName("desc")
        col.addWidget(nombre)
        col.addWidget(detalle)
        h.addLayout(col, 1)
        etiqueta = QLabel(chip, fila)
        etiqueta.setObjectName("chipRojo" if roja else "chip")
        h.addWidget(etiqueta, 0, Qt.AlignVCenter)
        b.addWidget(fila)

    nota = QLabel("Sin el original, esos clips ya no se pueden rehacer desde el preview: "
                  "deshacer el recorte, la música o un meme.", cuerpo)
    nota.setObjectName("nota")
    nota.setWordWrap(True)
    b.addWidget(nota)
    v.addWidget(cuerpo)

    pie = QFrame(caja)
    pie.setObjectName("pie")
    p = QHBoxLayout(pie)
    p.setContentsMargins(24, 12, 24, 12)
    p.setSpacing(10)
    p.addStretch()
    cancelar = QPushButton("Cancelar", pie)
    cancelar.setProperty("btn_role", "secondary")
    cancelar.setMinimumWidth(110)
    aceptar = QPushButton("Aceptar", pie)
    aceptar.setProperty("btn_role", "danger")
    aceptar.setMinimumWidth(130)
    p.addWidget(cancelar)
    p.addWidget(aceptar)
    v.addWidget(pie)

    def cerrar(fn):
        ventana.removeEventFilter(seguir)
        velo.hide()
        velo.deleteLater()
        fn()

    cancelar.clicked.connect(lambda: cerrar(al_cancelar))
    aceptar.clicked.connect(lambda: cerrar(al_aceptar))
    cancelar.setShortcut(Qt.Key_Escape)

    caja.adjustSize()
    seguir = _Seguir(velo, caja)
    ventana.installEventFilter(seguir)
    caja.move((velo.width() - caja.width()) // 2, (velo.height() - caja.height()) // 2)
    velo.show()
    velo.raise_()
    cancelar.setFocus()
    velo.aceptar, velo.cancelar = aceptar, cancelar
    return velo
