# -*- coding: utf-8 -*-
"""Los dibujos de PRODUCCION: la tira semanal, la curva y las barras.

Se pintan a mano con QPainter y no con una libreria de graficos: el proyecto
no depende de ninguna y sumar una (matplotlib, pyqtgraph) por tres figuras
costaria mas de lo que ahorra, ademas de imponer su propia paleta encima de
la skin.

Ninguno calcula nada: reciben lo ya calculado por `launcher.estadisticas` y
solo deciden donde cae cada pixel. Todos los colores salen de la skin, asi
que una skin nueva repinta tambien los graficos.
"""
from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import (
    QPainter, QColor, QPen, QBrush, QFont, QPainterPath)

# Las tres series alcanzan porque las categorias son tres. Si algun dia hay
# mas, se repiten en vez de inventar colores que nadie valido para daltonismo.
SERIES = ("serie_1", "serie_2", "serie_3")
RAMPA = ("cal_vacio", "cal_1", "cal_2", "cal_3", "cal_4")


class _Base(QWidget):
    """Lo comun: guardar la paleta, recibir datos y volver a pintarse."""

    def __init__(self, padre, colores):
        super().__init__(padre)
        self.colores = dict(colores)
        self.datos = []

    def poner(self, datos):
        self.datos = datos
        self.update()

    def _pintor(self):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        return p

    def _vacio(self, p, texto="Todavía no hay datos"):
        p.setPen(QColor(self.colores["text_secondary"]))
        f = QFont("Segoe UI", 8)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, texto)


MESES_CORTOS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep",
                "oct", "nov", "dic")


class TiraSemanal(_Base):
    """Una barra por semana: la constancia sin el muro de cuadritos.

    El muro de GitHub reparte un color entre cinco escalones y deja el 86% de
    la cuadricula vacia cuando se publica a rachas, que es como se publica
    aca. La tira usa el alto para el numero —que es una variable continua y se
    lee con una regla, no con una rampa de color— y el area sensible pasa a
    ser una columna entera en vez de un cuadrito de seis pixeles.

    Recibe `(lunes, cantidad)` por semana, de la mas vieja a la mas nueva.
    """

    semana_elegida = Signal(object)

    # Lo que se le reserva abajo a los nombres de los meses.
    PIE = 14

    def __init__(self, padre, colores):
        super().__init__(padre, colores)
        self.elegida = None
        self._columnas = []
        self.setMinimumHeight(70)
        self.setCursor(Qt.PointingHandCursor)

    def marcar(self, lunes):
        self.elegida = lunes
        self.update()

    def paintEvent(self, _):
        p = self._pintor()
        self._columnas = []
        if not self.datos:
            self._vacio(p, "Todavía no publicaste nada")
            return

        base = self.height() - self.PIE
        alto_util = max(10, base - 6)
        paso = self.width() / len(self.datos)
        ancho = max(3.0, paso - 3)
        tope = max((c for _, c in self.datos), default=0) or 1
        hay_elegida = self.elegida is not None

        for i, (lunes, cuantos) in enumerate(self.datos):
            x = i * paso
            self._columnas.append((QRectF(x, 0, paso, base), lunes))
            esta = (lunes == self.elegida)

            if not cuantos:
                # Una semana en cero no se dibuja como barra de altura cero
                # —seria invisible— sino como una marca al ras: el hueco es
                # parte de la forma que se quiere ver.
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(QColor(self.colores["bg_tertiary"])))
                p.drawRoundedRect(QRectF(x, base - 3, ancho, 3), 1.5, 1.5)
                continue

            alto = max(5.0, alto_util * cuantos / tope)
            # Con una semana abierta, las demas se apagan: asi se ve cual es
            # sin tener que buscar un marquito.
            token = ("accent_primary" if (not hay_elegida or esta)
                     else "bg_tertiary")
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(self.colores[token])))
            p.drawRoundedRect(QRectF(x, base - alto, ancho, alto), 3, 3)

            if esta:
                p.setPen(QColor(self.colores["text_primary"]))
                p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                p.drawText(QRectF(x - 12, base - alto - 16, ancho + 24, 14),
                           Qt.AlignCenter, str(cuantos))

        # Los meses abajo, uno de cada cuatro semanas: mas seria una hilera
        # ilegible y menos deja la tira sin referencia de tiempo.
        p.setPen(QColor(self.colores["text_secondary"]))
        p.setFont(QFont("Segoe UI", 7))
        ultimo = None
        for i, (lunes, _) in enumerate(self.datos):
            if lunes.month == ultimo or i % 4:
                continue
            ultimo = lunes.month
            # Sin el max(0, ...), el primer mes arranca en negativo y se le
            # come la primera letra: "mar" sale "nar".
            p.drawText(QRectF(max(0.0, i * paso - 12), base + 1, 34,
                              self.PIE - 1),
                       Qt.AlignCenter, MESES_CORTOS[lunes.month - 1])

    def mousePressEvent(self, evento):
        punto = evento.position()
        for caja, lunes in self._columnas:
            if caja.contains(punto):
                self.semana_elegida.emit(lunes)
                return
        super().mousePressEvent(evento)


class Curva(_Base):
    """La primera semana de un clip contra la mediana de los demas.

    Es la unica forma de que "le fue mejor que al 80%" se vea en vez de solo
    afirmarse: dos lineas a la misma edad, con el mismo eje. Sin esto el
    percentil es un numero que hay que creer.

    Recibe `{"mio": [7 numeros], "mediana": [7 numeros]}`.
    """

    PIE = 12
    # Aire a los costados para que "d1" y "d7" entren enteros.
    LADO = 14

    def poner(self, datos):
        self.datos = datos or {}
        self.update()

    def paintEvent(self, _):
        p = self._pintor()
        mio = list((self.datos or {}).get("mio") or [])
        med = list((self.datos or {}).get("mediana") or [])
        if not mio:
            self._vacio(p, "Sin datos diarios de este clip")
            return

        base = self.height() - self.PIE
        tope = max(mio + med) or 1
        util = max(10, self.width() - 2 * self.LADO)
        paso = util / max(1, len(mio) - 1)

        def camino(serie):
            c = QPainterPath()
            for i, valor in enumerate(serie):
                x = self.LADO + i * paso
                y = base - (base - 4) * (valor or 0) / tope
                c.moveTo(x, y) if i == 0 else c.lineTo(x, y)
            return c

        p.setBrush(Qt.NoBrush)
        if med:
            # Punteada y gris: es la referencia, no el protagonista. Y la
            # diferencia entre las dos lineas no queda dicha solo por color.
            p.setPen(QPen(QColor(self.colores["text_secondary"]), 1.4,
                          Qt.DashLine))
            p.drawPath(camino(med))
        p.setPen(QPen(QColor(self.colores["accent_primary"]), 2))
        p.drawPath(camino(mio))

        p.setPen(QColor(self.colores["text_secondary"]))
        p.setFont(QFont("Segoe UI", 7))
        for i in (0, len(mio) // 2, len(mio) - 1):
            p.drawText(QRectF(self.LADO + i * paso - 14, base, 28, self.PIE),
                       Qt.AlignCenter, f"d{i + 1}")


class BarrasRendimiento(_Base):
    """Como rinde cada juego: la mediana de los percentiles de sus clips.

    El numero va escrito al lado de la barra y no solo en el largo: una barra
    sin su cifra obliga a estimar contra un eje que no existe.

    Recibe `{"nombre", "clips", "mediana"}` por grupo.
    """

    ALTO_FILA = 19
    ANCHO_NOMBRE = 126
    ANCHO_CIFRA = 30

    def paintEvent(self, _):
        p = self._pintor()
        if not self.datos:
            self._vacio(p, "Hacen falta 3 clips por juego")
            return

        x_barra = self.ANCHO_NOMBRE + 8
        ancho = max(20, self.width() - x_barra - self.ANCHO_CIFRA - 6)
        for i, grupo in enumerate(self.datos):
            y = i * self.ALTO_FILA
            p.setPen(QColor(self.colores["text_primary"]))
            p.setFont(QFont("Segoe UI", 8))
            p.drawText(QRectF(0, y, self.ANCHO_NOMBRE, self.ALTO_FILA),
                       Qt.AlignLeft | Qt.AlignVCenter, grupo["nombre"])

            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(self.colores["bg_tertiary"])))
            p.drawRoundedRect(QRectF(x_barra, y + 6, ancho, 6), 3, 3)

            # La mitad es el punto de equilibrio: por definicion la mediana de
            # todos los clips es 50, asi que un juego por debajo rinde menos
            # que tu promedio y el color lo dice.
            token = "stat_ok" if grupo["mediana"] >= 50 else "stat_warn"
            p.setBrush(QBrush(QColor(self.colores[token])))
            p.drawRoundedRect(
                QRectF(x_barra, y + 6, max(4, ancho * grupo["mediana"] / 100.0),
                       6), 3, 3)

            p.setPen(QColor(self.colores["text_primary"]))
            p.setFont(QFont("Segoe UI", 8, QFont.Bold))
            p.drawText(QRectF(self.width() - self.ANCHO_CIFRA, y,
                              self.ANCHO_CIFRA, self.ALTO_FILA),
                       Qt.AlignRight | Qt.AlignVCenter,
                       f"{grupo['mediana']:.0f}")
