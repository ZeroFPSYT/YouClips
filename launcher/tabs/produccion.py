# -*- coding: utf-8 -*-
"""Pestana PRODUCCION: como te fue.

La pregunta que contesta es una sola —"a este clip, ¿le fue bien o mal?"— y
todo lo demas esta para sostenerla.

La version anterior contestaba "cuanto publique": un muro de constancia, una
torta de categorias y un ranking de juegos mas clipeados. Todo eso es sobre
el trabajo hecho, ninguno sobre el resultado. Se podia mirar la pestana
entera y no enterarse de cuantas vistas tuvo un video.

Lo que se mide es el clip a los siete dias de publicado, contra los demas a
su misma edad. Ordenar por vistas crudas daria siempre lo mismo —lo viejo
arriba, porque tuvo mas tiempo de juntarlas— y eso no es un ranking, es una
lista de antiguedad.

Las cuentas viven en `launcher.rendimiento`, los datos los trae
`launcher.actualizar` desde YouTube, y el dibujo esta en `launcher.graficos`.
Aca solo se acomodan las tarjetas.
"""
from shared.protocol import sin_etiquetas
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QApplication,
    QPushButton, QScrollArea, QSizePolicy, QMessageBox, QToolTip,
)
from PySide6.QtCore import Qt, Signal, QRectF, QEvent, QTimer, QElapsedTimer
from PySide6.QtGui import QPainter, QColor, QBrush, QFont, QFontMetrics

from datetime import datetime

from launcher import estadisticas as est
from launcher import rendimiento as ren
from launcher.actualizar import Actualizador
from launcher.tabs import piezas
from launcher.graficos import TiraSemanal, Curva, BarrasRendimiento
from pipeline import analitica

ALTO_KPI = 62
ALTO_MEDIO = 368
ALTO_ABAJO = 132
# El panel del clip. Ancho por proporcion y no fijo: la lista de la izquierda
# es la que tiene que crecer cuando la ventana crece.
PARTE_LISTA = 0.56
# El minimo de la fila. El real sale de lo que midan sus dos renglones: con
# una skin de letra grande, 30 pixeles fijos le cortan la cola a las jotas.
ALTO_FILA = 30
# Lo que se le reserva a la barra de desplazamiento de la lista.
ANCHO_BARRA_SCROLL = 8
# Las columnas de numeros. Estan aca y no escritas dos veces porque la
# cabecera y las filas tienen que medir igual o los rotulos no caen sobre sus
# numeros.
# Los minimos que necesitan los NUMEROS. El ancho real de cada columna sale
# de medir tambien su rotulo, en `_anchos`.
ANCHO_VISTAS, ANCHO_LIKES, ANCHO_COMENT = 54, 40, 34
ANCHO_CIFRA = 22
# Lo que mide la barra de comparacion cuando el rotulo no pide mas.
ANCHO_BARRA = 44

COLUMNAS = (("vistas", "VISTAS 7d", ANCHO_VISTAS),
            ("likes", "LIKES", ANCHO_LIKES),
            ("comentarios", "COM.", ANCHO_COMENT),
            ("comparacion", "VS. LOS TUYOS", ANCHO_BARRA + 6 + ANCHO_CIFRA))
# Cuantos clips se listan. La lista se dibuja y pinta solo lo que se ve, asi
# que el tope ya no es por costo: es un techo por si el canal crece sin fin, y
# nadie mira mas alla del puesto cuarenta.
MAX_FILAS = 500

MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep",
         "oct", "nov", "dic")

ORDENES = (("mejores", "Mejores"), ("recientes", "Recientes"),
           ("peores", "Peores"))

DIAS_ES = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


# ------------------------------------------------------------------ piezas

def _fecha_corta(f):
    if isinstance(f, str):
        try:
            f = datetime.strptime(f[:10], "%Y-%m-%d").date()
        except Exception:
            return "—"
    return f"{f.day} {MESES[f.month - 1]}"


def _miles(n):
    """Numeros grandes en corto. 39K se lee de un vistazo; 39.412 hay que
    contarlo."""
    n = int(n or 0)
    if n >= 10000:
        return f"{n / 1000:.0f}K"
    if n >= 1000:
        return f"{n / 1000:.1f}K"
    return str(n)


# El cuerpo base de la skin, en pixeles. Lo fija `construir` al armarse la
# pestana y despues no cambia: hay una sola ventana por vez.
_BASE = 12


def _texto(lbl, colores, delta=0, negrita=False, tono="text_primary",
           extra=""):
    """Tamano, peso y color del texto, en UNA sola hoja de estilo.

    No con `setFont`. La skin pone `QWidget {{ font-size: Npx }}` a nivel de
    aplicacion, y una hoja de estilo le gana a setFont: en cuanto el label
    recibe la suya para el color —que es siempre— el tamano puesto con
    setFont se pierde sin decir nada, y el tablero entero queda del mismo
    cuerpo: el total y su pie con la misma letra, sin jerarquia ninguna.

    `delta` es respecto del cuerpo base de la skin y no un numero absoluto,
    asi una skin de letra grande agranda la pestana en vez de romperla.
    """
    lbl.setStyleSheet(
        f"font-size: {max(7, _BASE + delta)}px;"
        f" font-weight: {'bold' if negrita else 'normal'};"
        f" color: {colores[tono]};{extra}")
    return lbl


def _titulo(texto, padre, colores):
    return _texto(QLabel(texto, padre), colores, -1, True, "text_secondary",
                  " letter-spacing: 1px;")


def _tarjeta(padre, skin, apretado=0):
    return piezas.tarjeta(padre, skin, fondo=skin.colores["card_bg"],
                          apretado=apretado)


class _Elidido(QLabel):
    """Un texto que se corta con puntos suspensivos en vez de empujar.

    Un QLabel normal le pide al layout todo el ancho que necesita su texto. Con
    titulos como "Asesinato en Resident Evil 9 Requiem #Shorts
    #residentevil9Requiem #Gaming" eso son seiscientos pixeles, y lo que se
    empuja fuera de la tarjeta son las columnas de numeros: la lista queda con
    los titulos completos y sin un solo dato, que es exactamente lo contrario
    de para lo que existe.

    Asi que el ancho no lo pide: lo acepta —`Ignored`— y recorta el texto a lo
    que entre. El titulo entero queda en el tooltip, que aca si corresponde
    porque no es la unica forma de leer un dato, es la forma de leer el resto
    de uno que ya se ve.
    """

    def __init__(self, texto, padre, lineas=1):
        super().__init__(padre)
        # Títulos y juegos que no escribió el programa: sin «<» ni «>», que
        # la etiqueta y su globo de ayuda leerían como formato.
        self.completo = sin_etiquetas(str(texto or ""))
        self.lineas = max(1, lineas)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setToolTip(self.completo)
        self.setText(self.completo)

    def poner(self, texto):
        self.completo = sin_etiquetas(str(texto or ""))
        self.setToolTip(self.completo)
        self._recortar()

    def changeEvent(self, evento):
        # La cuenta del alto hay que rehacerla cuando el cuerpo de letra
        # cambia de verdad. `setStyleSheet` no lo cambia en el acto: hasta que
        # Qt pule el widget, `fontMetrics` sigue devolviendo la metrica vieja,
        # asi que un `ajustar()` llamado al construir mide el cuerpo de la
        # skin y no el que va a tener. De ahi salia el renglon cortado.
        super().changeEvent(evento)
        if evento.type() in (QEvent.FontChange, QEvent.StyleChange):
            self.ajustar()

    def ajustar(self):
        """Fija el alto segun el cuerpo de letra que tiene AHORA.

        `ensurePolished` es lo que hace que ese "ahora" sea el de verdad:
        obliga a Qt a aplicar la hoja de estilo en el acto. Sin eso,
        `fontMetrics` devuelve la metrica de la skin —el widget todavia no
        fue pulido— y el alto se calcula para una letra que no es la que se
        va a dibujar.
        """
        self.ensurePolished()
        # lineSpacing y no height: entre renglon y renglon Qt agrega un
        # interlineado que height no cuenta. Los cuatro pixeles de yapa son
        # para las colas de las jotas y las ges del ultimo renglon, que con la
        # cuenta justa quedaban cortadas.
        self.setFixedHeight(
            self.fontMetrics().lineSpacing() * self.lineas + 4)
        self._recortar()

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._recortar()

    def _recortar(self):
        ancho = max(20, self.width())
        metrica = self.fontMetrics()
        if self.lineas == 1:
            super().setText(metrica.elidedText(self.completo, Qt.ElideRight,
                                               ancho))
            return

        # Varias lineas: se reparte por palabras y se recorta la ultima.
        palabras = self.completo.split()
        renglones, actual = [], ""
        for palabra in palabras:
            prueba = f"{actual} {palabra}".strip()
            if actual and metrica.horizontalAdvance(prueba) > ancho:
                renglones.append(actual)
                actual = palabra
                if len(renglones) == self.lineas:
                    break
            else:
                actual = prueba
        if len(renglones) < self.lineas and actual:
            renglones.append(actual)
        if not renglones:
            renglones = [self.completo]
        # Si sobro texto, la ultima linea lleva los puntos suspensivos.
        usado = len(" ".join(renglones))
        if usado < len(self.completo.strip()):
            renglones[-1] = metrica.elidedText(
                renglones[-1] + " …", Qt.ElideRight, ancho)
        super().setText("\n".join(renglones))


class _BarraChica(QWidget):
    """Una barra de proporcion, del alto de una linea de texto.

    Nunca va sola: al lado siempre esta la cifra escrita. Una barra sin su
    numero obliga a estimar contra un eje que no esta dibujado.
    """

    def __init__(self, padre, colores, ancho=44, alto=6):
        super().__init__(padre)
        self.colores = dict(colores)
        self.parte = 0.0
        self.token = "accent_primary"
        self.setFixedHeight(alto)
        # Con `ancho=None` la barra se estira con la tarjeta. Fijarla con
        # setFixedSize la dejaba clavada aunque despues le pidieran crecer.
        if ancho is not None:
            self.setFixedWidth(ancho)

    def poner(self, parte, token="accent_primary"):
        self.parte = max(0.0, min(1.0, float(parte or 0)))
        self.token = token
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        radio = self.height() / 2.0
        p.setBrush(QBrush(QColor(self.colores["bg_tertiary"])))
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()),
                          radio, radio)
        if self.parte > 0:
            ancho = max(self.height(), self.width() * self.parte)
            p.setBrush(QBrush(QColor(self.colores.get(
                self.token, self.colores["accent_primary"]))))
            p.drawRoundedRect(QRectF(0, 0, ancho, self.height()), radio, radio)


class _ListaClips(QWidget):
    """La lista de clips, dibujada entera por un solo widget.

    Antes era una fila de once widgets por clip: con sesenta clips, setecientos
    widgets. El costo no se veia en esta pestana sino en todas las demas:
    cada cambio de solapa vuelve a estilar la aplicacion entera, y esos
    setecientos widgets se re-estilaban aunque nadie estuviera mirando la
    lista. Entrar a CONTROL pasaba de 0.3 a 1.6 segundos. Dibujada, la lista es
    un widget solo, cuesta lo mismo con diez clips que con mil, y pinta
    unicamente las filas que se ven.

    La fila elegida, ademas, desplaza su titulo cuando no entra —como un
    estereo de auto—, y un clic en cualquier otra parte de la ventana lo
    frena. Con widgets eso era un label animado dentro de una fila dentro de
    una lista; aca es un numero que el reloj corre y un rectangulo que se
    vuelve a pintar.
    """

    tocada = Signal(str)

    # El desplazamiento del titulo.
    VELOCIDAD = 30.0   # pixeles por segundo: se lee sin perseguirlo
    PAUSA = 1500       # ms quieto al empezar cada vuelta, para leer el arranque
    HUECO = 48         # pixeles entre el final del titulo y su repeticion
    CUADRO = 33        # ms entre cuadro y cuadro

    # Donde arranca el texto: margen, marca de estado, flecha y sus aires.
    X_TEXTO = 35

    def __init__(self, padre, colores, anchos):
        super().__init__(padre)
        self.colores = dict(colores)
        self.anchos = dict(anchos)
        self.filas = []
        self.elegido = None
        self.encima = None
        # La zona donde un clic NO frena el desplazamiento: la lista con su
        # barra. La pone quien arma la tarjeta; sin ella, la lista misma.
        self.zona = None

        self.corrimiento = 0.0
        self._pausa_hasta = 0
        self._ultimo = 0
        self._vigilando = False
        self._tiempo = QElapsedTimer()
        self._tiempo.start()
        self.reloj = QTimer(self)
        self.reloj.setInterval(self.CUADRO)
        self.reloj.timeout.connect(self._avanzar)

        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    # ------------------------------------------------------------ medidas

    def _fuente(self, delta, negrita=False):
        f = QFont(self.font())
        f.setPixelSize(max(7, _BASE + delta))
        f.setBold(negrita)
        return f

    def alto_fila(self):
        """Lo que miden sus dos renglones, y nunca menos que ALTO_FILA.

        Sale de la letra y no de un numero fijo: con una skin de letra grande,
        treinta pixeles le cortan la cola a las jotas.
        """
        titulo = QFontMetrics(self._fuente(-1)).lineSpacing()
        pie = QFontMetrics(self._fuente(-3)).lineSpacing()
        return max(ALTO_FILA, titulo + pie + 8)

    def _ajustar_alto(self):
        self.ensurePolished()
        self.setFixedHeight(max(1, len(self.filas)) * self.alto_fila())

    def geometria(self, i):
        """Donde cae cada cosa de la fila `i`.

        Separado del dibujo para poder probarlo sin mirar pixeles. Las
        columnas se reparten de derecha a izquierda con los mismos anchos que
        la cabecera, asi cada numero queda debajo de su rotulo; el titulo se
        queda con lo que sobra.
        """
        alto = self.alto_fila()
        y = i * alto
        x = self.width() - 8
        cajas = {}
        for clave in ("comparacion", "comentarios", "likes", "vistas"):
            ancho = self.anchos[clave]
            cajas[clave] = QRectF(x - ancho, y, ancho, alto)
            x -= ancho + 6
        texto = QRectF(self.X_TEXTO, y, max(20.0, x - self.X_TEXTO), alto)
        l_titulo = QFontMetrics(self._fuente(-1)).lineSpacing()
        l_pie = QFontMetrics(self._fuente(-3)).lineSpacing()
        arriba = y + (alto - l_titulo - l_pie) / 2.0
        cajas["titulo"] = QRectF(texto.left(), arriba, texto.width(), l_titulo)
        cajas["pie"] = QRectF(texto.left(), arriba + l_titulo, texto.width(),
                              l_pie)
        cajas["fila"] = QRectF(0, y, self.width(), alto)
        return cajas

    def titulo_visible(self, i):
        """El titulo como se ve quieto: recortado con puntos suspensivos."""
        fila = self.filas[i]
        caja = self.geometria(i)["titulo"]
        return QFontMetrics(self._fuente(-1)).elidedText(
            str(fila.get("titulo") or "sin título"), Qt.ElideRight,
            int(caja.width()))

    def _indice(self, clip_id):
        for i, f in enumerate(self.filas):
            if f["id"] == clip_id:
                return i
        return None

    def _desborda(self, i):
        titulo = str(self.filas[i].get("titulo") or "")
        caja = self.geometria(i)["titulo"]
        return QFontMetrics(self._fuente(-1)).horizontalAdvance(titulo) > caja.width()

    # ------------------------------------------------------------- datos

    def poner(self, filas):
        self.frenar()
        self.filas = list(filas)
        self.encima = None
        self._ajustar_alto()
        self.update()

    def marcar(self, clip_id, animar=False):
        """Elige un clip. Con `animar`, su titulo empieza a desplazarse."""
        self.elegido = clip_id
        self.frenar()
        if animar:
            self._arrancar()
        self.update()

    # ---------------------------------------------------- el desplazamiento

    def desplazando(self):
        return self.reloj.isActive()

    def _arrancar(self):
        i = self._indice(self.elegido)
        # Un titulo que entra entero no tiene nada que mostrar moviendose.
        if i is None or (self.width() > 0 and not self._desborda(i)):
            return
        self.corrimiento = 0.0
        ahora = self._tiempo.elapsed()
        self._ultimo = ahora
        self._pausa_hasta = ahora + self.PAUSA
        self.reloj.start()
        self._vigilar(True)

    def frenar(self):
        """El titulo vuelve a sus puntos suspensivos."""
        self.reloj.stop()
        self._vigilar(False)
        if self.corrimiento:
            self.corrimiento = 0.0
            self.update()

    def _avanzar(self):
        ahora = self._tiempo.elapsed()
        paso = ahora - self._ultimo
        self._ultimo = ahora
        i = self._indice(self.elegido)
        if i is None:
            self.frenar()
            return
        if ahora < self._pausa_hasta:
            return
        titulo = str(self.filas[i].get("titulo") or "")
        vuelta = (QFontMetrics(self._fuente(-1)).horizontalAdvance(titulo)
                  + self.HUECO)
        self.corrimiento += self.VELOCIDAD * paso / 1000.0
        if self.corrimiento >= vuelta:
            # Dio la vuelta entera: vuelve al principio y se queda quieto un
            # momento, para que el arranque del titulo se pueda leer.
            self.corrimiento = 0.0
            self._pausa_hasta = ahora + self.PAUSA
        # Solo el renglon del titulo: el resto de la lista no cambio.
        self.update(self.geometria(i)["titulo"].toAlignedRect())

    def _vigilar(self, si):
        """Escucha los clics de TODA la aplicacion mientras hay algo que frenar.

        Solo mientras el titulo se mueve: un filtro de eventos global mira
        cada evento de cada widget, y no tiene sentido pagarlo quieto.
        """
        app = QApplication.instance()
        if app is None:
            return
        if si and not self._vigilando:
            app.installEventFilter(self)
            self._vigilando = True
        elif not si and self._vigilando:
            app.removeEventFilter(self)
            self._vigilando = False

    def eventFilter(self, objeto, evento):
        # Un clic se reparte entre la ventana del sistema y el widget que esta
        # debajo; se mira solo el de widget, y se decide por DONDE fue el clic
        # y no por a quien le llego: asi la barra de la lista cuenta como lista.
        if (evento.type() == QEvent.MouseButtonPress
                and isinstance(objeto, QWidget)):
            zona = self.zona or self
            punto = zona.mapFromGlobal(evento.globalPosition().toPoint())
            if not zona.rect().contains(punto):
                self.frenar()
        return False

    def hideEvent(self, evento):
        # Otra solapa, o la ventana minimizada: nadie lo esta mirando.
        self.frenar()
        super().hideEvent(evento)

    def changeEvent(self, evento):
        super().changeEvent(evento)
        if evento.type() in (QEvent.FontChange, QEvent.StyleChange):
            self._ajustar_alto()

    # ------------------------------------------------------------- mouse

    def _fila_en(self, y):
        i = int(y // self.alto_fila())
        return i if 0 <= i < len(self.filas) else None

    def mousePressEvent(self, evento):
        i = self._fila_en(evento.position().y())
        if i is not None:
            self.tocada.emit(self.filas[i]["id"])
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento):
        i = self._fila_en(evento.position().y())
        if i != self.encima:
            viejo, self.encima = self.encima, i
            for j in (viejo, i):
                if j is not None:
                    self.update(self.geometria(j)["fila"].toAlignedRect())
        super().mouseMoveEvent(evento)

    def leaveEvent(self, evento):
        if self.encima is not None:
            viejo, self.encima = self.encima, None
            self.update(self.geometria(viejo)["fila"].toAlignedRect())
        super().leaveEvent(evento)

    def event(self, evento):
        # El titulo entero en el tooltip. Aca si corresponde: no es la unica
        # forma de leer un dato, es el resto de uno que ya se ve.
        if evento.type() == QEvent.ToolTip:
            i = self._fila_en(evento.pos().y())
            if i is not None:
                QToolTip.showText(evento.globalPos(),
                                  str(self.filas[i].get("titulo") or ""), self)
            else:
                QToolTip.hideText()
            return True
        return super().event(evento)

    # ------------------------------------------------------------- dibujo

    @staticmethod
    def signo(clave):
        if clave in ("arriba", "bien"):
            return "▲"
        if clave == "flojo":
            return "▼"
        return "•"

    def textos(self, i):
        """Lo que dice cada columna de la fila `i`, ya formateado."""
        f = self.filas[i]
        pc = f["veredicto"].get("percentil")
        return {
            "vistas": (_miles(f["vistas_al_corte"])
                       if f.get("vistas_al_corte") is not None else "—"),
            "likes": _miles(f.get("likes")),
            "comentarios": str(int(f.get("comentarios") or 0)),
            "comparacion": "aún no" if pc is None else f"{pc:.0f}",
            "pie": (f"{_fecha_corta(f.get('publicado'))} · "
                    f"{f.get('juego') or 'sin juego'}"),
        }

    def paintEvent(self, evento):
        if not self.filas:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        alto = self.alto_fila()
        zona = evento.rect()
        desde = max(0, zona.top() // alto)
        hasta = min(len(self.filas), zona.bottom() // alto + 1)
        for i in range(desde, hasta):
            self._pintar_fila(p, i)
        p.end()

    def _pintar_fila(self, p, i):
        c = self.colores
        fila = self.filas[i]
        cajas = self.geometria(i)
        textos = self.textos(i)
        ver = fila["veredicto"]
        color = QColor(c.get(ver.get("estado") or "text_secondary",
                             c["text_secondary"]))
        caja_fila = cajas["fila"].adjusted(0, 1, 0, -1)

        # Elegida: el fondo de la skin. Debajo del mouse: el mismo, a media
        # luz. Es la pista de que la fila se puede tocar.
        p.setPen(Qt.NoPen)
        if fila["id"] == self.elegido:
            p.setBrush(QBrush(QColor(c["bg_tertiary"])))
            p.drawRoundedRect(caja_fila, 5, 5)
        elif i == self.encima:
            tenue = QColor(c["bg_tertiary"])
            tenue.setAlphaF(0.5)
            p.setBrush(QBrush(tenue))
            p.drawRoundedRect(caja_fila, 5, 5)

        # El estado con color, con forma y —en el panel— con palabra.
        p.setBrush(QBrush(color))
        p.drawRoundedRect(QRectF(6, caja_fila.top() + 6, 3,
                                 caja_fila.height() - 12), 1.5, 1.5)
        p.setFont(self._fuente(-1, True))
        p.setPen(color)
        p.drawText(QRectF(15, caja_fila.top(), 14, caja_fila.height()),
                   Qt.AlignCenter, self.signo(ver.get("clave")))

        # El titulo: quieto con puntos suspensivos, o desplazandose.
        p.setFont(self._fuente(-1))
        p.setPen(QColor(c["text_primary"]))
        caja_titulo = cajas["titulo"]
        if fila["id"] == self.elegido and self.corrimiento:
            completo = str(fila.get("titulo") or "")
            largo = p.fontMetrics().horizontalAdvance(completo)
            p.save()
            p.setClipRect(caja_titulo)
            for x in (caja_titulo.left() - self.corrimiento,
                      caja_titulo.left() - self.corrimiento + largo + self.HUECO):
                p.drawText(QRectF(x, caja_titulo.top(), largo + 4,
                                  caja_titulo.height()),
                           Qt.AlignLeft | Qt.AlignVCenter, completo)
            p.restore()
        else:
            p.drawText(caja_titulo, Qt.AlignLeft | Qt.AlignVCenter,
                       self.titulo_visible(i))

        p.setFont(self._fuente(-3))
        p.setPen(QColor(c["text_secondary"]))
        p.drawText(cajas["pie"], Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(textos["pie"], Qt.ElideRight,
                                              int(cajas["pie"].width())))

        derecha = Qt.AlignRight | Qt.AlignVCenter
        p.setFont(self._fuente(0, True))
        p.setPen(QColor(c["text_primary"]))
        p.drawText(cajas["vistas"], derecha, textos["vistas"])
        p.setFont(self._fuente(-1))
        p.setPen(QColor(c["text_secondary"]))
        p.drawText(cajas["likes"], derecha, textos["likes"])
        p.drawText(cajas["comentarios"], derecha, textos["comentarios"])

        comp = cajas["comparacion"]
        pc = ver.get("percentil")
        if pc is None:
            p.setFont(self._fuente(-3))
            p.drawText(comp, derecha, textos["comparacion"])
            return
        ancho_barra = comp.width() - 6 - ANCHO_CIFRA
        pista = QRectF(comp.left(), comp.center().y() - 3, ancho_barra, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(c["bg_tertiary"])))
        p.drawRoundedRect(pista, 3, 3)
        p.setBrush(QBrush(color))
        p.drawRoundedRect(QRectF(pista.left(), pista.top(),
                                 max(6.0, ancho_barra * pc / 100.0), 6), 3, 3)
        p.setFont(self._fuente(-3, True))
        p.setPen(color)
        p.drawText(QRectF(comp.right() - ANCHO_CIFRA, comp.top(), ANCHO_CIFRA,
                          comp.height()), derecha, textos["comparacion"])


class _Medida(QWidget):
    """Un renglon de metrica: nombre, barra y cifra escrita."""

    def __init__(self, padre, colores, nombre):
        super().__init__(padre)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lbl = _texto(QLabel(nombre, self), colores, -3, False,
                     "text_secondary")
        lbl.setFixedWidth(132)
        lay.addWidget(lbl)
        self.barra = _BarraChica(self, colores, ancho=None)
        self.barra.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay.addWidget(self.barra, 1)
        self.cifra = _texto(QLabel("—", self), colores, -1, True)
        self.cifra.setFixedWidth(42)
        self.cifra.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.cifra)

    def poner(self, parte, texto):
        self.barra.poner(parte)
        self.cifra.setText(texto)


# ------------------------------------------------------------------ la fila de arriba

KPIS = (
    ("vistas", "VISTAS TOTALES", "text_primary"),
    ("likes", "ME GUSTA", "stat_ok"),
    ("comentarios", "COMENTARIOS", "accent_alt"),
    ("retencion", "RETENCIÓN MEDIA", "stat_info"),
)


def _fila_kpis(ventana, raiz, tab, colores):
    fila = QHBoxLayout()
    fila.setSpacing(11)
    valores = {}

    for clave, rotulo, token in KPIS:
        tarjeta, lay = _tarjeta(tab, ventana.skin, apretado=2)
        lay.setSpacing(0)
        lay.addWidget(_titulo(rotulo, tarjeta, colores))

        valor = _texto(QLabel("—", tarjeta), colores, 12, True, token)
        lay.addWidget(valor)

        # El pie dice de que esta hecho el numero de arriba. Un total sin
        # escala no se puede juzgar: 245K puede ser mucho o poco segun de
        # cuantos clips salga.
        pie = _texto(QLabel("", tarjeta), colores, -3, False, "text_secondary")
        lay.addWidget(pie)

        tarjeta.setFixedHeight(ALTO_KPI)
        fila.addWidget(tarjeta, 1)
        valores[clave] = valor
        valores[clave + "_pie"] = pie
        ventana.registro.registrar(f"prod_kpi_{clave}", valor)

    raiz.addLayout(fila)
    return valores


# ------------------------------------------------------- la lista y el panel

def _boton_orden(padre, colores, texto):
    b = QPushButton(texto, padre)
    b.setCheckable(True)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(20)
    # Sin ancho minimo: "Recientes" es mas largo que "Peores" y forzarlos al
    # mismo numero le corta la palabra a uno de los tres.
    b.setMinimumWidth(0)
    b.setStyleSheet(
        f"QPushButton {{ background: {colores['bg_tertiary']}; border: none;"
        f" border-radius: 10px; padding: 0px 10px; font-weight: bold;"
        f" font-size: {max(7, _BASE - 3)}px;"
        f" color: {colores['text_secondary']}; }}"
        f"QPushButton:checked {{ background: {colores['accent_primary']};"
        f" color: {colores['text_on_accent']}; }}")
    return b


def _lista(ventana, tab, colores):
    """La tarjeta de la izquierda: el ranking de clips."""
    tarjeta, lay = _tarjeta(tab, ventana.skin, apretado=4)

    cabecera = QHBoxLayout()
    cabecera.setSpacing(6)
    cabecera.addWidget(_titulo("CÓMO LE FUE A CADA CLIP", tarjeta, colores))
    cabecera.addStretch()

    # Con palabra y no solo con un simbolo. Un glifo suelto dentro de un
    # circulo oscuro no dice que hace ni que se puede apretar, y este boton es
    # el unico camino para que la pestana tenga datos: el dia uno es LA accion
    # de la pantalla.
    actualizar = QPushButton("Actualizar", tarjeta)
    actualizar.setToolTip("Traer de YouTube las vistas, los me gusta y los "
                          "comentarios de tus clips")
    actualizar.setCursor(Qt.PointingHandCursor)
    actualizar.setFixedHeight(20)
    actualizar.setStyleSheet(
        f"QPushButton {{ background: {colores['bg_tertiary']};"
        f" border: 1px solid {colores['accent_primary']};"
        f" border-radius: 10px; padding: 0px 10px; font-weight: bold;"
        f" font-size: {max(7, _BASE - 3)}px;"
        f" color: {colores['accent_primary']}; }}"
        f"QPushButton:hover {{ background: {colores['accent_primary']};"
        f" color: {colores['text_on_accent']}; }}"
        f"QPushButton:disabled {{ border-color: {colores['bg_tertiary']};"
        f" color: {colores['text_secondary']}; }}")
    cabecera.addWidget(actualizar)

    botones = {}
    for clave, rotulo in ORDENES:
        b = _boton_orden(tarjeta, colores, rotulo)
        cabecera.addWidget(b)
        botones[clave] = b
    botones["mejores"].setChecked(True)
    lay.addLayout(cabecera)

    # Los nombres de las columnas. Sin esto, "30K 1.8K 85" son tres numeros
    # sin decir de que.
    # Los mismos margenes y anchos que las filas, mas el lugar de la barra de
    # desplazamiento: la cabecera vive fuera del area que se desplaza, asi que
    # sin ese descuento los rotulos quedan corridos de sus numeros.
    rotulos = QHBoxLayout()
    rotulos.setContentsMargins(6, 0, 8 + ANCHO_BARRA_SCROLL, 0)
    rotulos.setSpacing(6)
    hueco = QLabel("CLIP", tarjeta)
    # Lo que ocupan la marca de estado y la flecha en cada fila,
    # para que "CLIP" caiga sobre los titulos y no sobre la marca.
    hueco.setContentsMargins(29, 0, 0, 0)
    rotulos.addWidget(_texto(hueco, colores, -4, True, "text_secondary"), 1)
    anchos = {}
    for clave, rotulo, minimo in COLUMNAS:
        w = _texto(QLabel(rotulo, tarjeta), colores, -4, True,
                   "text_secondary")
        # Se mide DESPUES de vestirlo: el ancho que hace falta depende del
        # cuerpo de letra, y el cuerpo lo fija la hoja de estilo, no setFont.
        anchos[clave] = max(minimo, w.sizeHint().width() + 4)
        w.setFixedWidth(anchos[clave])
        w.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        rotulos.addWidget(w)
    lay.addLayout(rotulos)

    scroll = QScrollArea(tarjeta)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setStyleSheet(
        f"QScrollArea {{ background: transparent; border: none; }}"
        f"QScrollBar:vertical {{ background: transparent;"
        f" width: {ANCHO_BARRA_SCROLL}px; margin: 0px; }}"
        f"QScrollBar::handle:vertical {{ background: {colores['scrollbar_handle']};"
        f" border-radius: {ANCHO_BARRA_SCROLL // 2}px; min-height: 24px; }}"
        f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{"
        f" height: 0px; }}"
        f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{"
        f" background: transparent; }}")
    vista = _ListaClips(scroll, colores, anchos)
    vista.zona = scroll
    scroll.setWidget(vista)
    lay.addWidget(scroll, 1)

    # Sin datos, en vez de una lista vacia va la explicacion de como tenerlos.
    vacio = _aviso(tarjeta, colores,
                   "Todavía no traje los datos de YouTube.\n\n"
                   "Tocá «Actualizar» acá arriba para pedirlos.\n"
                   "Hace falta haber autorizado la cuenta en AJUSTES.")
    vacio.hide()
    lay.addWidget(vacio, 1)

    pie = _texto(QLabel("", tarjeta), colores, -3, False, "text_secondary")
    lay.addWidget(pie)

    return {"tarjeta": tarjeta, "vista": vista, "scroll": scroll,
            "vacio": vacio, "pie": pie,
            "botones": botones, "actualizar": actualizar, "anchos": anchos}


def _panel(ventana, tab, colores):
    """La tarjeta de la derecha: el clip abierto.

    Mas apretada que las demas: son ocho bloques en una columna y con el aire
    de fabrica el ultimo —la curva— se quedaba sin alto.
    """
    tarjeta, lay = _tarjeta(tab, ventana.skin, apretado=7)
    lay.addWidget(_titulo("ESTE CLIP", tarjeta, colores))

    # Dos lineas y no mas: con wordWrap suelto, un titulo largo se comia el
    # alto del resto y la caja de YouTube terminaba pisando su propio rotulo.
    titulo = _texto(_Elidido("—", tarjeta, lineas=2), colores, 4, True)
    titulo.ajustar()
    lay.addWidget(titulo)

    subtitulo = _texto(_Elidido("", tarjeta), colores, -3, False,
                       "text_secondary")
    subtitulo.ajustar()
    lay.addWidget(subtitulo)

    # El veredicto: la frase primero y grande, el percentil abajo y chico. La
    # frase es lo que se queria saber; el percentil es como se llego a ella.
    caja_ver = QFrame(tarjeta)
    caja_ver.setObjectName("cajaVeredicto")
    lay_ver = QVBoxLayout(caja_ver)
    lay_ver.setContentsMargins(12, 7, 10, 7)
    lay_ver.setSpacing(2)
    frase = QLabel("", caja_ver)
    frase.setWordWrap(True)
    lay_ver.addWidget(frase)
    detalle_ver = _texto(QLabel("", caja_ver), colores, -3, False,
                         "text_secondary")
    detalle_ver.setWordWrap(True)
    lay_ver.addWidget(detalle_ver)
    lay.addWidget(caja_ver)

    # Los tres numeros que se piden mirando un video.
    trio = QHBoxLayout()
    trio.setSpacing(8)
    numeros = {}
    for clave, rotulo, token in (("vistas", "VISTAS", "text_primary"),
                                 ("likes", "ME GUSTA", "stat_ok"),
                                 ("comentarios", "COMENT.", "accent_alt")):
        caja = QFrame(tarjeta)
        caja.setObjectName("cajaNumero")
        caja.setStyleSheet(
            f"QFrame#cajaNumero {{ background-color: {colores['bg_tertiary']};"
            f" border-radius: 8px; }}")
        c_lay = QVBoxLayout(caja)
        c_lay.setContentsMargins(10, 6, 10, 6)
        c_lay.setSpacing(0)
        c_lay.addWidget(_titulo(rotulo, caja, colores))
        valor = _texto(QLabel("—", caja), colores, 7, True, token)
        c_lay.addWidget(valor)
        trio.addWidget(caja, 1)
        numeros[clave] = valor
    lay.addLayout(trio)

    # Retencion, CTR y suscriptores van aparte y con fecha. Vienen de la API
    # de Analytics, que reporta con dos o tres dias de atraso; los de arriba
    # son de ahora. Juntos y sin rotulo pareceria la misma foto y son dos.
    caja_yt = QFrame(tarjeta)
    caja_yt.setObjectName("cajaYouTube")
    caja_yt.setStyleSheet(
        f"QFrame#cajaYouTube {{ background-color: {colores['bg_primary']};"
        f" border: 1px solid {colores['border']}; border-radius: 8px; }}")
    lay_yt = QVBoxLayout(caja_yt)
    lay_yt.setContentsMargins(10, 7, 10, 7)
    lay_yt.setSpacing(3)
    rotulo_yt = _titulo("SEGÚN YOUTUBE", caja_yt, colores)
    lay_yt.addWidget(rotulo_yt)
    medidas = {}
    for clave, nombre in (("retencion", "Retención"),
                          ("ctr", "CTR de la miniatura"),
                          ("suscriptores", "Suscriptores que trajo")):
        m = _Medida(caja_yt, colores, nombre)
        lay_yt.addWidget(m)
        medidas[clave] = m
    lay.addWidget(caja_yt)

    lay.addWidget(_titulo("SU PRIMERA SEMANA VS. TU MEDIANA", tarjeta, colores))
    curva = Curva(tarjeta, colores)
    curva.setMinimumHeight(52)
    lay.addWidget(curva, 1)

    leyenda = _texto(
        QLabel("— este clip     - - la mediana de los tuyos", tarjeta),
        colores, -3, False, "text_secondary")
    leyenda.setAlignment(Qt.AlignRight)
    lay.addWidget(leyenda)

    return {"tarjeta": tarjeta, "titulo": titulo, "subtitulo": subtitulo,
            "caja_veredicto": caja_ver, "frase": frase,
            "detalle": detalle_ver, "numeros": numeros, "medidas": medidas,
            "rotulo_yt": rotulo_yt, "curva": curva, "leyenda": leyenda,
            "colores": colores}


def _fila_medio(ventana, raiz, tab, colores):
    fila = QHBoxLayout()
    fila.setSpacing(11)
    lista = _lista(ventana, tab, colores)
    panel = _panel(ventana, tab, colores)
    fila.addWidget(lista["tarjeta"], int(PARTE_LISTA * 100))
    fila.addWidget(panel["tarjeta"], int((1 - PARTE_LISTA) * 100))
    for t in (lista["tarjeta"], panel["tarjeta"]):
        t.setFixedHeight(ALTO_MEDIO)
    raiz.addLayout(fila)
    return lista, panel


# ------------------------------------------------------------ la fila de abajo

def _constancia(ventana, tab, colores):
    tarjeta, lay = _tarjeta(tab, ventana.skin, apretado=4)
    lay.addWidget(_titulo("CONSTANCIA", tarjeta, colores))

    cuerpo = QHBoxLayout()
    cuerpo.setSpacing(12)

    # La columna de la izquierda cambia de tema cuando se abre una semana: el
    # total del periodo deja lugar al detalle de esa semana. Es el mismo
    # espacio contando otra cosa, no un panel nuevo que aparece y empuja.
    izq = QVBoxLayout()
    izq.setSpacing(0)
    izq.setContentsMargins(0, 0, 0, 0)
    rotulo = _texto(QLabel("", tarjeta), colores, -3, True, "text_secondary",
                    " letter-spacing: 1px;")
    izq.addWidget(rotulo)
    total = _texto(QLabel("—", tarjeta), colores, 9, True)
    izq.addWidget(total)
    pie = _texto(QLabel("", tarjeta), colores, -3, False, "text_secondary")
    izq.addWidget(pie)
    racha = _texto(QLabel("", tarjeta), colores, -1, True, "accent_primary")
    izq.addWidget(racha)
    izq.addStretch()

    caja_izq = QWidget(tarjeta)
    caja_izq.setFixedWidth(148)
    caja_izq.setLayout(izq)
    cuerpo.addWidget(caja_izq)

    tira = TiraSemanal(tarjeta, colores)
    cuerpo.addWidget(tira, 1)
    lay.addLayout(cuerpo, 1)

    return {"tarjeta": tarjeta, "tira": tira, "rotulo": rotulo,
            "total": total, "pie": pie, "racha": racha}


def _por_juego(ventana, tab, colores):
    tarjeta, lay = _tarjeta(tab, ventana.skin, apretado=4)
    lay.addWidget(_titulo("QUÉ JUEGO TE RINDE", tarjeta, colores))
    barras = BarrasRendimiento(tarjeta, colores)
    lay.addWidget(barras, 1)
    pie = _texto(
        QLabel("mediana del percentil · grupos de 3 clips o más", tarjeta),
        colores, -3, False, "text_secondary")
    lay.addWidget(pie)
    return {"tarjeta": tarjeta, "barras": barras}


def _fila_abajo(ventana, raiz, tab, colores):
    fila = QHBoxLayout()
    fila.setSpacing(11)
    constancia = _constancia(ventana, tab, colores)
    juegos = _por_juego(ventana, tab, colores)
    fila.addWidget(constancia["tarjeta"], 62)
    fila.addWidget(juegos["tarjeta"], 38)
    for t in (constancia["tarjeta"], juegos["tarjeta"]):
        t.setFixedHeight(ALTO_ABAJO)
    raiz.addLayout(fila)
    return constancia, juegos


# ------------------------------------------------------------------ pintar

def _aviso(padre, colores, texto):
    lbl = _texto(QLabel(texto, padre), colores, -1, False, "text_secondary")
    lbl.setWordWrap(True)
    lbl.setAlignment(Qt.AlignCenter)
    return lbl


def _ordenar(ranking, orden):
    if orden == "peores":
        # Solo los que tienen nota: los que todavia no cumplieron la semana no
        # son los peores, son los que no se pueden juzgar todavia.
        con = [f for f in ranking if f["veredicto"].get("percentil") is not None]
        return con[::-1] + [f for f in ranking
                            if f["veredicto"].get("percentil") is None]
    if orden == "recientes":
        return sorted(ranking, key=lambda f: str(f.get("publicado") or ""),
                      reverse=True)
    return ranking


def _pintar_lista(lista, ranking, orden, elegido):
    lista["vista"].poner(_ordenar(ranking, orden)[:MAX_FILAS])
    # Al rearmar la lista el clip sigue elegido, pero quieto: el titulo se
    # mueve cuando lo tocas vos, no cuando la pestana se refresca sola.
    lista["vista"].marcar(elegido, animar=False)


def _hoja_frase(color):
    """La hoja de la frase del veredicto. Se rehace en cada clip porque el
    color cambia, y el cuerpo tiene que viajar con ella: escribir solo el
    color dejaria la frase del tamano que impone la skin."""
    return (f"font-size: {max(7, _BASE)}px; font-weight: bold;"
            f" color: {color};")


def _pintar_panel(panel, clave, videos, ranking, corte):
    """Rehace el panel de la derecha con el clip elegido."""
    c = panel["colores"]
    fila = next((f for f in ranking if f["id"] == clave), None)

    if fila is None:
        panel["titulo"].poner("Ningún clip elegido")
        panel["subtitulo"].poner("")
        panel["frase"].setText("Tocá un clip de la lista para ver cómo le fue.")
        panel["frase"].setStyleSheet(_hoja_frase(c["text_secondary"]))
        panel["detalle"].setText("")
        panel["caja_veredicto"].setStyleSheet(
            f"QFrame#cajaVeredicto {{ background-color: {c['bg_tertiary']};"
            f" border-radius: 8px; }}")
        for valor in panel["numeros"].values():
            valor.setText("—")
        for m in panel["medidas"].values():
            m.poner(0, "—")
        panel["rotulo_yt"].setText("SEGÚN YOUTUBE")
        panel["curva"].poner({})
        return

    ver = fila["veredicto"]
    color = c.get(ver.get("estado") or "text_secondary", c["text_secondary"])

    panel["titulo"].poner(fila.get("titulo") or "sin título")
    panel["subtitulo"].poner(
        f"{_fecha_corta(fila.get('publicado'))} · "
        f"{fila.get('juego') or 'sin juego'}")

    # La banda de color va al costado y no de fondo: sobre un fondo teñido,
    # el texto del veredicto pierde contraste justo cuando mas importa.
    panel["caja_veredicto"].setStyleSheet(
        f"QFrame#cajaVeredicto {{ background-color: {c['bg_tertiary']};"
        f" border-left: 3px solid {color}; border-radius: 8px; }}")
    panel["frase"].setText(ver.get("texto") or "")
    panel["frase"].setStyleSheet(_hoja_frase(color))
    panel["detalle"].setText(ren.frase_comparacion(ver))

    panel["numeros"]["vistas"].setText(_miles(fila.get("vistas")))
    panel["numeros"]["likes"].setText(_miles(fila.get("likes")))
    panel["numeros"]["comentarios"].setText(
        str(int(fila.get("comentarios") or 0)))

    panel["rotulo_yt"].setText(
        f"SEGÚN YOUTUBE · HASTA EL {_fecha_corta(corte).upper()}"
        if corte else "SEGÚN YOUTUBE")

    ret = fila.get("retencion")
    panel["medidas"]["retencion"].poner(
        ret or 0, f"{ret * 100:.0f}%" if ret is not None else "sin datos")
    ctr = fila.get("ctr")
    # El tope de la barra del CTR no es 100%: un CTR del 10% ya es muy bueno,
    # y contra una escala de cien todos los clips se verian igual de planos.
    panel["medidas"]["ctr"].poner(
        (ctr or 0) / 0.15, f"{ctr * 100:.1f}%" if ctr is not None
        else "sin datos")
    subs = fila.get("suscriptores")
    panel["medidas"]["suscriptores"].poner(
        (subs or 0) / 60.0, str(int(subs)) if subs is not None else "sin datos")

    panel["curva"].poner(ren.curva(clave, videos, corte=corte))


def _pintar_constancia(caja, registros, semana):
    """El bloque de la izquierda: el total, o la semana abierta."""
    if semana is None:
        activos = len({r["fecha"][:10] for r in registros if r.get("fecha")})
        caja["rotulo"].setText("")
        caja["total"].setText(str(len(registros)))
        caja["pie"].setText(
            f"clips en {activos} día{'s' if activos != 1 else ''}")
        dias = est.racha(registros)
        caja["racha"].setText(
            f"{dias} día{'s' if dias != 1 else ''} seguidos" if dias
            else "sin racha activa")
        return

    dias = est.de_la_semana(semana, registros)
    total = sum(c for _, c in dias)
    publicados = sum(1 for _, c in dias if c)
    caja["rotulo"].setText(f"SEMANA DEL {_fecha_corta(semana).upper()}")
    caja["total"].setText(str(total))
    caja["pie"].setText(f"en {publicados} de 7 días")
    # El detalle por dia, que es lo que se pierde cuando se agrupa por semana.
    caja["racha"].setText("  ".join(
        f"{DIAS_ES[i][0]}{c}" for i, (_, c) in enumerate(dias)))


# ------------------------------------------------------------------ armado

def _hace_cuanto(texto):
    """"hace 2 h" en vez de una fecha. Lo que importa de la ultima
    actualizacion no es cuando fue sino si esta vieja."""
    try:
        cuando = datetime.strptime(str(texto)[:16], "%Y-%m-%d %H:%M")
    except Exception:
        return ""
    minutos = int((datetime.now() - cuando).total_seconds() // 60)
    if minutos < 2:
        return "recién actualizado"
    if minutos < 60:
        return f"actualizado hace {minutos} min"
    horas = minutos // 60
    if horas < 24:
        return f"actualizado hace {horas} h"
    dias = horas // 24
    return f"actualizado hace {dias} día{'s' if dias != 1 else ''}"


def construir(ventana, tab):
    global _BASE
    # Todo lo que se dibuja abajo se mide contra este numero.
    _BASE = int(ventana.skin.tipografia.get("tamano_base") or 12)
    colores = ventana.skin.colores

    # El fondo de la pestana, un escalon mas oscuro que las tarjetas. En esta
    # skin `card_bg` y el fondo de widget son el mismo color, asi que sin esto
    # las tarjetas no se ven como tarjetas: queda una sabana de texto y la
    # estructura —que numero pertenece a que bloque— hay que adivinarla.
    # Con objectName para que la regla no caiga sobre los hijos: una hoja
    # puesta en un contenedor la heredan todos los widgets de adentro.
    tab.setObjectName("tabProduccion")
    tab.setStyleSheet(
        f"QWidget#tabProduccion {{ background-color: {colores['bg_primary']}; }}")

    raiz = QVBoxLayout(tab)
    piezas.raiz(raiz, ventana.skin)

    kpis = _fila_kpis(ventana, raiz, tab, colores)
    lista, panel = _fila_medio(ventana, raiz, tab, colores)
    constancia, juegos = _fila_abajo(ventana, raiz, tab, colores)

    estado = {"elegido": None, "orden": "mejores", "semana": None,
              "videos": {}, "ranking": [], "corte": None}

    actualizador = Actualizador(tab)

    # ------------------------------------------------------------ pintar

    def elegir(clip_id):
        # Volver a tocar el mismo clip no lo cierra: a diferencia de un dia
        # del calendario, el panel del clip nunca esta de mas, y cerrarlo
        # dejaria la mitad derecha de la pantalla vacia sin ganar nada.
        estado["elegido"] = clip_id
        lista["vista"].marcar(clip_id, animar=True)
        _pintar_panel(panel, clip_id, estado["videos"], estado["ranking"],
                      estado["corte"])

    def refrescar():
        datos = analitica.leer()
        videos = datos.get("videos") or {}
        estado["videos"] = videos
        estado["corte"] = datos.get("corte")

        resumen = ren.resumen(videos, corte=estado["corte"])
        if videos:
            kpis["vistas"].setText(_miles(resumen["vistas"]))
            kpis["vistas_pie"].setText(
                f"{_miles(resumen['vistas_por_clip'])} por clip")
            kpis["likes"].setText(_miles(resumen["likes"]))
            kpis["likes_pie"].setText(
                f"{100.0 * resumen['likes'] / max(1, resumen['vistas']):.1f}%"
                f" de las vistas")
            kpis["comentarios"].setText(_miles(resumen["comentarios"]))
            kpis["comentarios_pie"].setText(
                f"1 cada {resumen['vistas'] // max(1, resumen['comentarios'])}"
                f" vistas" if resumen["comentarios"] else "todavía ninguno")
            ret = resumen["retencion"]
            kpis["retencion"].setText(
                f"{ret * 100:.0f}%" if ret is not None else "—")
            kpis["retencion_pie"].setText(
                "de cada clip visto" if ret is not None
                else "falta el permiso de Analytics")
        else:
            for clave, _, _ in KPIS:
                kpis[clave].setText("—")
                kpis[clave + "_pie"].setText("")

        estado["ranking"] = ren.ranking(videos, corte=estado["corte"])
        # Un clip que ya no esta —se borro del canal, cambio de titulo— no
        # puede quedar abierto en el panel hablando de algo que no existe.
        if estado["elegido"] not in videos:
            estado["elegido"] = (estado["ranking"][0]["id"]
                                 if estado["ranking"] else None)

        if not videos:
            lista["vista"].poner([])
            lista["scroll"].hide()
            lista["vacio"].show()
            lista["pie"].setText("")
        else:
            lista["vacio"].hide()
            lista["scroll"].show()
            _pintar_lista(lista, estado["ranking"], estado["orden"],
                          estado["elegido"])
            cuantos = len(estado["ranking"])
            visibles = min(cuantos, MAX_FILAS)
            pie = (f"{cuantos} clips · comparados a los "
                   f"{ren.EDAD_DE_CORTE} días de publicados")
            if visibles < cuantos:
                pie = (f"los {visibles} primeros de {cuantos} · comparados a "
                       f"los {ren.EDAD_DE_CORTE} días de publicados")
            cuando = _hace_cuanto(datos.get("actualizado"))
            lista["pie"].setText(f"{pie} · {cuando}" if cuando else pie)

        _pintar_panel(panel, estado["elegido"], videos, estado["ranking"],
                      estado["corte"])

        # Lo publicado según YouTube también cuenta: en otra PC (o con clips
        # subidos a mano) el registro local no los tiene.
        registros = est.leer_registros() + [
            {"fecha": f"{v['publicado']} 12:00", "titulo": v.get("titulo", "")}
            for v in videos.values()
            if v.get("origen") == "youtube" and v.get("publicado")]
        estado["registros"] = registros
        constancia["tira"].poner(est.por_semana(registros))
        constancia["tira"].marcar(estado["semana"])
        _pintar_constancia(constancia, registros, estado["semana"])
        juegos["barras"].poner(ren.por_grupo(videos, "juego", corte=estado["corte"],
                                          alias=ventana.config.get("alias_juegos"))[:4])

    # ------------------------------------------------------------ eventos

    def cambiar_orden(clave):
        estado["orden"] = clave
        for c, b in lista["botones"].items():
            b.setChecked(c == clave)
        if estado["videos"]:
            _pintar_lista(lista, estado["ranking"], clave, estado["elegido"])

    for clave, _ in ORDENES:
        lista["botones"][clave].clicked.connect(
            lambda _=False, c=clave: cambiar_orden(c))
    lista["vista"].tocada.connect(elegir)

    def tocar_semana(lunes):
        # Volver a tocarla la cierra: el bloque vuelve a contar el total en
        # vez de quedarse pegado a la ultima semana que miraste.
        estado["semana"] = None if lunes == estado["semana"] else lunes
        constancia["tira"].marcar(estado["semana"])
        _pintar_constancia(constancia, estado.get("registros") or [],
                           estado["semana"])

    constancia["tira"].semana_elegida.connect(tocar_semana)

    # -------------------------------------------------- traer de YouTube

    def pedir_datos():
        if not actualizador.arrancar(est.leer_registros()):
            return
        lista["actualizar"].setEnabled(False)
        lista["pie"].setText("Hablando con YouTube…")

    def al_avanzar(texto):
        lista["pie"].setText(texto)

    def al_llegar(_datos):
        lista["actualizar"].setEnabled(True)
        refrescar()

    def al_fallar(motivo):
        lista["actualizar"].setEnabled(True)
        refrescar()
        QMessageBox.critical(ventana, "No pude traer los datos", motivo)

    lista["actualizar"].clicked.connect(pedir_datos)
    actualizador.avanza.connect(al_avanzar)
    actualizador.listo.connect(al_llegar)
    actualizador.falla.connect(al_fallar)

    def al_entrar(indice):
        """Leer el log y el archivo de analitica cuesta; se hace cuando mirás
        la pestaña, no en cada tick del reloj."""
        if ventana.tabs.widget(indice) is tab:
            refrescar()

    ventana.tabs.currentChanged.connect(al_entrar)

    ventana.registro.registrar("prod_lista", lista["tarjeta"])
    ventana.registro.registrar("prod_panel", panel["tarjeta"])
    ventana.registro.registrar("prod_tira", constancia["tira"])
    ventana.registro.registrar("prod_curva", panel["curva"])
    ventana.registro.registrar("prod_juegos", juegos["barras"])
    ventana.registro.registrar("prod_actualizar", lista["actualizar"])
    for clave, _ in ORDENES:
        ventana.registro.registrar(f"prod_orden_{clave}",
                                   lista["botones"][clave])

    # Colgado de la pestana para que las pruebas puedan mirar y mover el
    # estado sin simular clics ni esperar a la red.
    tab.refrescar_produccion = refrescar
    tab.estado_produccion = estado
    tab.elegir_clip = elegir
    tab.cambiar_orden = cambiar_orden
    tab.tocar_semana = tocar_semana
    tab.actualizador = actualizador

    refrescar()
