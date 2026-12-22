# -*- coding: utf-8 -*-
"""Ventana del launcher: ensamblado, skin y ciclo de vida.

El agente lo lanza `launcher/agente.py` y habla por marcadores en stdout
(`shared/protocol.py`).
"""
import os
import queue
import threading

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTabWidget, QApplication,
)
from PySide6.QtCore import Qt, QTimer, QSize, QEvent
from PySide6.QtGui import QFont

from shared.version import NOMBRE_COMPLETO
from shared.protocol import (
    MARCA_STATUS, MARCA_VIDEO, MARCA_FONT, MARCA_MUSIC, MARCA_GAME,
    MARCA_MODE, MARCA_STATS, MARCA_PREVIEW, MARCA_SELECT, MARCA_PROGRESO,
)
from launcher.agente import BotController

from launcher import skins, plantilla, verificacion, rueda
from launcher.widget import PuenteWidget, etapa_y_avance
from launcher.registro import Registro

# Lo que una skin TIENE que dibujar. No es una lista de gustos: sin el boton de
# detener te quedas sin poder frenar el bot, y eso no es un problema estetico.
COMPONENTES_OBLIGATORIOS = ("btn_iniciar", "btn_detener")


# Los colores del ícono (14/11): «You» plateado y «Clips» rojo.
COLOR_YOU = "#f2f4f7"
COLOR_CLIPS = "#e3141b"


def titulo_con_colores(titulo, skin):
    """«YouClips 1.0» con los colores del ícono; la versión, más chica y
    del color secundario de la skin."""
    from shared.version import NOMBRE, VERSION
    if not titulo.startswith(NOMBRE) or not NOMBRE.endswith("Clips"):
        return titulo
    resto = titulo[len(NOMBRE):].strip() or VERSION
    gris = skin.colores.get("text_secondary", "#8fa9c4")
    pt = skin.geometria.get("tamano_titulo", 9)
    # En el texto y no con setFont: la hoja de estilos de la skin le gana.
    return (f"<span style='font-family:\"Segoe UI Black\",\"Arial Black\",sans-serif;"
            f" font-size:{pt}pt; font-weight:900; font-style:italic'>"
            f"<span style='color:{COLOR_YOU}'>{NOMBRE[:-5]}</span>"
            f"<span style='color:{COLOR_CLIPS}'>Clips</span></span>"
            f"<span style='color:{gris}; font-size:{max(7, round(pt * 0.6))}pt;"
            f" font-weight:600'>&nbsp;&nbsp;{resto}</span>")


class BarraTitulo(QWidget):
    """Barra propia, arrastrable, sin marco de Windows.

    Toma los colores de la skin, no de un modo claro/oscuro: en este launcher
    no existen los modos, existen las skins.
    """

    def __init__(self, ventana, titulo, skin):
        super().__init__(ventana)
        self.ventana = ventana
        self._arrastre = None
        self.alto = skin.geometria["alto_barra"]
        self.setObjectName("barra_titulo")
        # Un QWidget HEREDADO ignora el fondo de la hoja de estilos salvo que
        # se le pida explicitamente. Sin esto, el color plano se veia igual
        # (lo pintaba el padre) pero la imagen de la franja no aparecia nunca,
        # y la hoja de estilos se leia perfecta.
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(self.alto)

        g = skin.geometria
        lay = QHBoxLayout(self)
        lay.setContentsMargins(g["margen_titulo"], 0,
                               g["margen_derecho_barra"], 0)
        lay.setSpacing(g["espacio_botones_ventana"])

        self.lbl = QLabel(self)
        self.lbl.setTextFormat(Qt.RichText)
        self.lbl.setText(titulo_con_colores(titulo, skin))
        lay.addWidget(self.lbl)

        # Siempre a la vista mientras el modo prueba este prendido. El riesgo
        # no es probar: es olvidarse de que esta prendido y creer que se subio.
        self.aviso_prueba = QLabel("🧪 MODO PRUEBA", self)
        self.aviso_prueba.setFont(QFont("Segoe UI", 8, QFont.Bold))
        self.aviso_prueba.setToolTip(
            "No se publica nada: los clips van a la carpeta Prueba.\n"
            "Se apaga en AJUSTES.")
        self.aviso_prueba.hide()
        self.aviso_prueba.setFixedHeight(20)
        lay.addStretch()
        # A la derecha, junto a los botones: a la izquierda tapaba el titulo
        # que algunas skins traen dibujado en su arte.
        lay.addWidget(self.aviso_prueba, 0, Qt.AlignVCenter)
        lay.addSpacing(6)

        self.btn_min = QPushButton("—", self)
        self.btn_min.setFixedSize(g["ancho_boton_ventana"],
                                  g["alto_boton_ventana"])
        self.btn_min.setToolTip("Minimizar")
        self.btn_min.clicked.connect(self.ventana.showMinimized)
        lay.addWidget(self.btn_min)

        self.btn_cerrar = QPushButton("✕", self)
        self.btn_cerrar.setFixedSize(g["ancho_boton_ventana"],
                                     g["alto_boton_ventana"])
        self.btn_cerrar.setToolTip("Cerrar")
        self.btn_cerrar.clicked.connect(self.ventana.close)
        lay.addWidget(self.btn_cerrar)

        self.pintar(skin)

    def pintar(self, skin):
        """La barra no sale del QSS de la aplicacion: se arma a mano, asi que
        tiene que aplicarse la skin por su cuenta, imagen incluida."""
        c = skin.colores
        fondo = skin.imagenes.get("fondo_barra")
        capa = skins._regla_imagen(fondo) if fondo else ""
        # Con objectName: si no, el estilo cae tambien sobre el titulo y los
        # dos botones, y cada uno dibuja su propia copia de la franja entera.
        # Con imagen no va el borde de abajo: el arte trae su propio filo.
        borde = ("" if capa else
                 f" border-bottom: {skin.geometria['grosor_borde']}px"
                 f" solid {c['border']};")
        self.setStyleSheet(
            f"QWidget#barra_titulo {{"
            f" background-color: {c['bg_barra']};"
            f"{borde} {capa} }}"
        )
        self.lbl.setStyleSheet(f"color: {c['text_primary']}; background: transparent;")
        self.aviso_prueba.setStyleSheet(
            f"color: {c['text_on_accent']}; background: {c['accent_warn']};"
            f" border-radius: 4px; padding: 1px 8px;")
        for btn in (self.btn_min, self.btn_cerrar):
            # Al pasar el mouse se ilumina el glifo y nada mas. El recuadro
            # que se dibujaba atras quedaba feo sobre un arte y no hacia
            # falta: el signo cambiando de color ya dice "esto se puede tocar".
            btn.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none;"
                f" color: {c['text_secondary']}; font-size: 13px; }}"
                f"QPushButton:hover {{ background: transparent;"
                f" color: {c['text_primary']}; }}"
            )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._arrastre = event.globalPosition().toPoint() - self.ventana.pos()

    def mouseMoveEvent(self, event):
        if self._arrastre is not None and event.buttons() & Qt.LeftButton:
            self.ventana.move(event.globalPosition().toPoint() - self._arrastre)

    def mouseReleaseEvent(self, event):
        self._arrastre = None


class VentanaLauncher(QMainWindow):
    def __init__(self, skin, config, guardar_config, modo_preview=False):
        super().__init__()
        self.skin = skin
        self.config = config
        self._escribir_config = guardar_config
        # Como quedo AJUSTES la ultima vez que se apreto Guardar. Lo arma la
        # pestana al terminar de dibujarse; vacio hasta entonces.
        self.ajustes_guardados = {}
        # Una ventana en modo preview existe solo para que la dibujen a una
        # imagen: no late, no habla con el bot y su skin no sale de sus
        # limites. Sin esto, generar la vista previa de una skin repintaria
        # la ventana de verdad, porque el QSS se aplica a toda la aplicacion.
        self.modo_preview = modo_preview
        self.registro = Registro()
        # Que pestana usa que plantilla, para reubicarla cuando cambie de
        # tamano. Vacio si la skin no trae ninguna.
        self._plantilla_de = {}

        # Quien quiera enterarse de que cambio el estado del bot se anota aca.
        # Asi una skin que no dibuje el panel de estado simplemente no anota a
        # nadie, en vez de dejar referencias colgadas a widgets que no existen.
        self._observadores = []

        self.msg_queue = queue.Queue()
        self.stop_event = threading.Event()
        self.controller = None
        self.bot_state = {
            "bot_running": False,
            "status": "idle",
            "current_video": "",
            "current_platform": "",
            "font_used": "",
            "music_used": "",
            "game": "",
            "videos_today": 0,
            "queue_count": 0,
            "next_upload_ts": 0,
            "last_upload_ts": 0,
            "max_daily": config.get("max_videos_diarios", 5),
            # El avance que se ve en la consola, para el widget: la etapa
            # («🔥 Renderizando») y el porcentaje, o -1 si no tiene.
            "etapa": "",
            "progreso": -1,
        }

        self.setObjectName("ventana_launcher")
        self.setWindowFlags(Qt.FramelessWindowHint)
        ancho, alto = self._tamano()
        # El alto configurado es de CONTENIDO: la barra y la cabecera se le
        # suman. Asi una skin con cabecera no le come lugar a las pestanas.
        self.setFixedSize(ancho, alto + skin.geometria["alto_barra"]
                          + skin.geometria["alto_cabecera"])

        self.barra = BarraTitulo(self, NOMBRE_COMPLETO, skin)
        # Anotados para que una plantilla pueda esconderlos: si el arte ya trae
        # el titulo dibujado, el programa no tiene que escribirlo encima.
        self.registro.registrar("titulo_ventana", self.barra.lbl)
        self.registro.registrar("btn_minimizar", self.barra.btn_min)
        self.registro.registrar("btn_cerrar", self.barra.btn_cerrar)
        self.cabecera = self._armar_cabecera(skin)

        self.tabs = QTabWidget(self)
        # Con las solapas estiradas se reparten todo el ancho. Una skin con
        # arte a la derecha necesita apagarlo para que se junten a la izquierda.
        self.tabs.tabBar().setExpanding(skin.banderas["pestanas_estiradas"])

        contenedor = QWidget(self)
        lay = QVBoxLayout(contenedor)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.barra)
        if self.cabecera is not None:
            lay.addWidget(self.cabecera)
        # El hueco que la skin le reserva a la franja de solapas dibujada en su
        # arte de fondo. No agrega alto a la ventana: se lo saca a las pestanas,
        # porque el arte tiene que seguir entrando entera y sin deformarse.
        # Arriba de ese hueco no hay ningun widget, asi que se ve el fondo.
        lay.addSpacing(skin.geometria["alto_franja_arte"])
        lay.addWidget(self.tabs)
        self.setCentralWidget(contenedor)

        # Qué juego está abierto en la PC donde se juega (por OBS). Solo con
        # IP puesta en AJUSTES; sin eso no hace nada. Existe antes de armar
        # las pestañas porque AJUSTES muestra su estado.
        self.deteccion = None
        if not modo_preview:
            from launcher.deteccion_ui import Deteccion
            self.deteccion = Deteccion(self)

        self._armar_pestanas()
        self._armar_rotulos()
        self.mostrar_modo_prueba(bool(config.get("modo_prueba", False)))
        # Que la rueda del mouse no cambie números, barras ni listas al
        # pasar por encima. Se repite al cambiar de pestaña por si alguna
        # arma controles recién al mostrarse.
        rueda.proteger(self)
        self.tabs.currentChanged.connect(lambda _i: rueda.proteger(self))
        self.tabs.currentChanged.connect(lambda _: self._repintar_fondo())
        self._poner_iconos(skin)
        self.marca = self._armar_marca(skin, contenedor)
        self.aplicar_skin(skin)

        self._timer = None
        self.puente_widget = None
        # Arranca recién con las pestañas armadas: le cambia el texto al
        # botón de fijar.
        if self.deteccion is not None:
            self.deteccion.arrancar()
        if not modo_preview:
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._vaciar_cola)
            self._timer.start(120)
            # Una ventana de vista previa no tiene widget: existe para que la
            # dibujen a una imagen, no para minimizarla.
            self.puente_widget = PuenteWidget(self)

    # ------------------------------------------------------------ ensamblado

    def _tamano(self):
        try:
            w, h = self.config.get("window_size", "920x700").split("x")
            return int(w), int(h)
        except Exception:
            return 920, 700

    # Las cuatro solapas, en el orden en que se agregan. El nombre es el de la
    # skin, no el titulo visible: si manana cambia el rotulo, la skin sigue
    # sirviendo.
    PESTANAS = ("control", "ajustes", "produccion", "apariencia")

    def _aplicar_plantilla(self, tab, pestana):
        if not plantilla.hay(self.skin, pestana):
            return
        faltan = plantilla.aplicar(self, tab, pestana)
        for nombre in faltan:
            self.log(f"⚠️ La plantilla de {pestana} ubica '{nombre}', "
                     f"que esta pestaña no dibuja.")
        # Al construirla, la pestana todavia no tiene su tamano real: ubicar
        # ahi deja todo corrido. Se vuelve a ubicar cada vez que cambia de
        # tamano, que es cuando de verdad se sabe donde va cada cosa.
        self._plantilla_de[tab] = pestana
        tab.installEventFilter(self)

    def eventFilter(self, objeto, evento):
        if evento.type() == QEvent.Resize and objeto in self._plantilla_de:
            plantilla.ubicar(self, objeto, self._plantilla_de[objeto])
        return super().eventFilter(objeto, evento)

    def _repintar_fondo(self):
        """Repinta segun la pestana que se este mirando.

        La imagen de una plantilla dibuja ESA pantalla, no las otras. Y para
        que se vea hay que correr las superficies, cosa que no se puede hacer
        desde la paleta: los mismos tokens los usan las demas pestanas.

        Se regenera la hoja entera en vez de agregarle reglas encima porque
        una regla puesta a nivel de ventana NO le gana a la de la aplicacion:
        se probo y la barra y el panel seguian opacos.
        """
        activa = self._plantilla_de.get(self.tabs.currentWidget())
        fondo = plantilla.fondo_de(self.skin, activa) if activa else None
        # Lo que una plantilla esconde vuelve al salir de su pestana: el
        # titulo esta dibujado en el arte de CONTROL, no en el de las otras.
        plantilla.sincronizar_ocultos(self, activa)
        if self.skin.banderas["titulo_en_el_arte"]:
            # El arte de fondo se ve en las cuatro pestanas, asi que el titulo
            # que trae dibujado tambien: el programa no lo escribe nunca.
            self.barra.lbl.hide()

        # Alcanza con que la pestana TENGA plantilla: sus controles se apoyan
        # sobre el arte de la ventana, traiga la plantilla su propia imagen o
        # no. Si las superficies quedan opacas, tapan el arte y no se ve nada.
        pintora = skins.skin_transparente(self.skin) if activa else self.skin
        qss = skins.generar_qss(pintora)
        if fondo:
            qss += (f"\nQMainWindow {{ {skins._regla_imagen(fondo)} }}")

        # Solo si cambio, y comparando contra la hoja que esta puesta de
        # verdad: si alguien mas la cambio (la vista previa de APARIENCIA),
        # se reaplica.
        if self.modo_preview:
            # Primero, lo que la skin de la aplicación pinta y esta no: su
            # propia hoja va después y gana donde dice algo.
            qss = skins.sin_imagenes_ajenas(pintora) + "\n" + qss
            if self.styleSheet() != qss:
                self.setStyleSheet(qss)
        else:
            # La de la aplicacion queda fija, la opaca; la transparente va
            # ENCIMA, a nivel de ventana, solo mientras se mira una pestana
            # con plantilla. Antes se cambiaba la de la aplicacion al entrar
            # y salir de CONTROL, y eso vuelve a estilar los ~600 widgets de
            # todo el programa: casi un segundo por clic de solapa. A nivel
            # de ventana, la misma hoja cuesta unas cinco veces menos.
            # Las dos hojas se suman: la transparente tiene que decir cada
            # propiedad que la opaca pone, o esa propiedad sobrevive (ver
            # skins._tramo_encima y BOTONES_CON_SIGNIFICADO).
            base = skins.generar_qss(self.skin)
            app = QApplication.instance()
            if app is not None and app.styleSheet() != base:
                app.setStyleSheet(base)
            encima = qss if activa else ""
            if self.styleSheet() != encima:
                self.setStyleSheet(encima)
        self.barra.pintar(pintora)
        # Despues de la hoja: aplicarla vuelve a mostrar la fila de solapas que
        # esta ventana quiza acaba de esconder.
        self._aplicar_rotulos()

    def _reubicar_plantillas(self):
        for tab, pestana in self._plantilla_de.items():
            plantilla.ubicar(self, tab, pestana)
        self._ubicar_rotulos()

    # ------------------------------------------------- rotulos de las solapas

    def _armar_rotulos(self):
        """Cuatro botones transparentes para cuando el arte dibuje la fila.

        El QTabBar de Qt reparte las solapas en fila, pegadas y del ancho que
        le den el texto y el icono: no hay forma de correrle una. Y el arte las
        dibuja donde quiso el dibujo, con los iconos arriba y el rotulo abajo.
        Asi que cuando una plantilla dice donde va cada rotulo, la fila de Qt se
        esconde y estos cuatro ocupan su lugar.

        Existen siempre pero no se ven nunca hasta que una plantilla los pida:
        una skin sin plantilla no paga ni un pixel por esto.
        """
        self.rotulos = {}
        for i, nombre in enumerate(self.PESTANAS):
            b = QPushButton(self.tabs.tabText(i), self)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, n=i: self.tabs.setCurrentIndex(n))
            b.hide()
            self.rotulos[nombre] = b

    def _cajas_de_rotulos(self):
        """Los rectangulos que pida la skin, o None: ahi manda la fila de Qt.

        No dependen de la pestana abierta. La franja de arriba —el titulo, las
        solapas, el arte— se ve en las cuatro pantallas: es lo que hace que
        siga pareciendo el mismo programa cuando cambias de pestana.
        """
        return self.skin.franja.get("solapas") or None

    def _aplicar_rotulos(self):
        if not getattr(self, "rotulos", None):
            return
        cajas = self._cajas_de_rotulos()
        # La fila de Qt y los rotulos propios no conviven: o una o los otros.
        self.tabs.tabBar().setVisible(not cajas)
        for nombre, b in self.rotulos.items():
            b.setVisible(bool(cajas) and nombre in cajas)
        if not cajas:
            return
        self._ubicar_rotulos()
        self._pintar_rotulos()
        self._ubicar_botones_de_ventana()
        for b in self.rotulos.values():
            # Van ENCIMA del panel de las pestanas: el arte los dibuja en la
            # franja de arriba, que para Qt ya es parte de la pestana abierta.
            b.raise_()

    def _ubicar_rotulos(self):
        cajas = self._cajas_de_rotulos()
        if not cajas or not self.width():
            return
        ancho_base, alto_base = self.skin.franja["base"]
        escala_x = self.width() / ancho_base
        escala_y = self.height() / alto_base
        for nombre, (x, y, w, h) in cajas.items():
            b = self.rotulos.get(nombre)
            if b is None:
                continue
            b.setGeometry(round(x * escala_x), round(y * escala_y),
                          round(w * escala_x), round(h * escala_y))
        self._pintar_rotulos()
        self._ubicar_botones_de_ventana()

    def _ubicar_botones_de_ventana(self):
        """La — y la ✕, en las celdas que les dibuje el arte.

        La barra de titulo los acomoda a la derecha y centrados en su alto, que
        es lo correcto cuando no hay dibujo abajo. Con arte no alcanza: las
        celdas dibujadas no tienen por que estar centradas en la barra, y los
        glifos quedaban bajos y corridos adentro de su recuadro.
        """
        cajas = self.skin.franja.get("botones")
        if not cajas or not self.width():
            return
        ancho_base, alto_base = self.skin.franja["base"]
        escala_x = self.width() / ancho_base
        escala_y = self.height() / alto_base
        cual = {"minimizar": self.barra.btn_min, "cerrar": self.barra.btn_cerrar}
        izquierda = None
        for nombre, (x, y, w, h) in cajas.items():
            b = cual.get(nombre)
            if b is None:
                continue
            bx = round(x * escala_x)
            izquierda = bx if izquierda is None else min(izquierda, bx)
            # Sacarlo de la barra: mientras siga en su layout lo vuelve a
            # acomodar, igual que le pasaba a los controles de una plantilla.
            if b.parent() is not self:
                b.setParent(self)
                b.show()
            b.setFixedSize(round(w * escala_x), round(h * escala_y))
            b.move(round(x * escala_x), round(y * escala_y))
            b.raise_()

        # Fuera del layout, la barra ya no les guarda lugar: lo que ella
        # acomoda a la derecha (el cartel de MODO PRUEBA) quedaba debajo de
        # la —. Se le corre el margen derecho hasta el primer boton.
        if izquierda is not None:
            m = self.barra.layout().contentsMargins()
            self.barra.layout().setContentsMargins(
                m.left(), m.top(), max(0, self.width() - izquierda + 8),
                m.bottom())

    def _letra_de_rotulos(self, cajas):
        """El tamano mas grande que entre en la caja mas apretada.

        Uno solo para los cuatro: con cuatro tamanos distintos la fila se ve
        como un error, no como una decision. Y la caja manda porque la escribio
        la skin: el rotulo se achica antes que salirse del bloque que dibujo el
        arte, que es justo lo que pasaba con la fila de solapas de Qt.
        """
        from PySide6.QtGui import QFontMetrics
        visibles = [self.rotulos[n] for n in cajas if n in self.rotulos]
        tam = int(self.skin.tipografia["tamano_base"])
        while tam > 6:
            f = QFont(self.font())
            f.setPixelSize(tam)
            f.setBold(True)
            medida = QFontMetrics(f)
            if all(medida.horizontalAdvance(b.text()) <= max(1, b.width() - 6)
                   for b in visibles):
                break
            tam -= 1
        return tam

    def _pintar_rotulos(self):
        cajas = self._cajas_de_rotulos()
        if not cajas:
            return
        c = self.skin.colores
        tam = self._letra_de_rotulos(cajas)
        indice = self.tabs.currentIndex()
        activa = self.PESTANAS[indice] if 0 <= indice < len(self.PESTANAS) else None
        # Donde estas parado lo dice el COLOR del rotulo, nada mas. Lo dibuja
        # el programa y no el arte: una imagen sola no puede tener encendidas
        # las cuatro solapas, y la que venga encendida se queda encendida esa
        # para siempre. Sin filo ni recuadro: encima de un dibujo, cualquier
        # cosa que se agregue le compite.
        for nombre, b in self.rotulos.items():
            color = (c["accent_primary"] if nombre == activa
                     else c["text_secondary"])
            b.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none;"
                f" padding: 0px; color: {color};"
                f" font-size: {tam}px; font-weight: bold; }}"
                f"QPushButton:hover {{ color: {c['text_primary']}; }}")

    def _poner_iconos(self, skin):
        """Le pone a cada solapa el icono que la skin le asigne."""
        if not skin.iconos:
            self.tabs.setIconSize(QSize(0, 0))
            return
        from PySide6.QtGui import QIcon
        lado = skin.geometria["lado_icono_pestana"]
        self.tabs.setIconSize(QSize(lado, lado))
        for i, nombre in enumerate(self.PESTANAS):
            ruta = skin.iconos.get(nombre)
            if ruta and i < self.tabs.count():
                self.tabs.setTabIcon(i, QIcon(ruta))

    def _armar_cabecera(self, skin):
        """La franja de arte entre la barra y las pestanas.

        Devuelve None si la skin no le dio alto, que es el caso de fabrica: sin
        `alto_cabecera` la ventana queda exactamente como estaba, sin un widget
        vacio de mas.
        """
        alto = skin.geometria["alto_cabecera"]
        if alto <= 0:
            return None

        franja = QWidget(self)
        franja.setFixedHeight(alto)
        franja.setObjectName("cabecera")
        self._pintar_cabecera(franja, skin)
        self.registro.registrar("cabecera", franja)
        return franja

    def _pintar_cabecera(self, franja, skin):
        arte = skin.imagenes.get("cabecera")
        capa = skins._regla_imagen(arte) if arte else ""
        franja.setStyleSheet(
            f"QWidget#cabecera {{ background-color: {skin.colores['bg_secondary']};"
            f" {capa} }}")

    def _armar_marca(self, skin, contenedor):
        """Una imagen suelta apoyada donde la skin diga.

        Va ENCIMA de todo, asi que se usa con opacidad. Y no puede comerse los
        clics: sin `WA_TransparentForMouseEvents`, una marca grande dejaria
        botones que no responden y nadie entenderia por que.
        """
        dato = skin.imagenes.get("marca")
        if not dato:
            return None

        from PySide6.QtWidgets import QGraphicsOpacityEffect
        from PySide6.QtGui import QPixmap

        pm = QPixmap(dato["ruta"])
        if pm.isNull():
            return None
        if dato["ancho"]:
            pm = pm.scaledToWidth(dato["ancho"], Qt.SmoothTransformation)

        etiqueta = QLabel(contenedor)
        etiqueta.setPixmap(pm)
        etiqueta.setFixedSize(pm.size())
        etiqueta.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        etiqueta.setStyleSheet("background: transparent;")

        if dato["opacidad"] < 1.0:
            efecto = QGraphicsOpacityEffect(etiqueta)
            efecto.setOpacity(dato["opacidad"])
            etiqueta.setGraphicsEffect(efecto)

        self.registro.registrar("marca", etiqueta)
        return etiqueta

    def _ubicar_marca(self):
        """La apoya segun su ancla. Se recalcula al mostrar y al cambiar de
        tamano, no una sola vez: la ventana puede abrirse con otra medida."""
        if getattr(self, "marca", None) is None:
            return
        dato = self.skin.imagenes["marca"]
        m = dato["margen"]
        vertical, _, horizontal = dato["ancla"].partition("-")
        libre_x = self.width() - self.marca.width()
        libre_y = self.height() - self.marca.height()

        x = {"izquierda": m, "centro": libre_x // 2,
             "derecha": libre_x - m}[horizontal or "centro"]
        y = {"arriba": m, "centro": libre_y // 2,
             "abajo": libre_y - m}[vertical]
        self.marca.move(max(0, x), max(0, y))
        self.marca.raise_()

    def changeEvent(self, event):
        """Minimizar saca el widget flotante; restaurar lo guarda."""
        if event.type() == QEvent.WindowStateChange and self.puente_widget:
            if self.windowState() & Qt.WindowMinimized:
                self.puente_widget.al_minimizar()
                # Del control, no de `self.config`: esa copia solo se pone
                # al dia cuando se guarda, asi que elegir "Barra de tareas" y
                # minimizar seguia mandando a la bandeja hasta cerrar el
                # launcher. El widget ya leia en vivo; esto se me escapo.
                if self.registro.valor("minimize_to_tray", False):
                    self._mostrar_bandeja()
                    # hide() la saca de la barra de tareas. Va diferido porque
                    # un WindowStateChange no se puede atender escondiendose
                    # en el medio.
                    QTimer.singleShot(0, self.hide)
            elif event.oldState() & Qt.WindowMinimized:
                self.puente_widget.al_restaurar()
        super().changeEvent(event)

    def restaurar_desde_widget(self):
        """El widget pidio volver a la ventana grande."""
        # setWindowState y no showNormal a secas: si la ventana quedo escondida
        # Y minimizada, showNormal no siempre limpia el estado y vuelve sin
        # entrada en la barra de tareas.
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.traer_al_frente()
        if self.puente_widget:
            self.puente_widget.esconder()

    def traer_al_frente(self):
        """Adelante de todo, como un programa recién abierto, sin quedar
        "siempre visible" (shared/frente.py). Se repite un instante después:
        recién mostrada, a veces Windows todavía no terminó de armarla."""
        self.raise_()
        self.activateWindow()
        self._al_frente_de_nuevo()
        QTimer.singleShot(80, self._al_frente_de_nuevo)

    def _al_frente_de_nuevo(self):
        from shared import frente
        if self.isVisible():
            frente.traer_al_frente(int(self.winId()))

    def _mostrar_bandeja(self):
        """El icono de la bandeja, solo si la opcion lo pide.

        Se arma la primera vez que hace falta: quien no use la opcion no paga
        un icono que nadie va a mirar.
        """
        from PySide6.QtWidgets import QSystemTrayIcon, QMenu
        from PySide6.QtGui import QIcon
        from shared.paths import ICONO

        if getattr(self, "bandeja", None) is None:
            self.bandeja = QSystemTrayIcon(self)
            if os.path.exists(ICONO):
                self.bandeja.setIcon(QIcon(ICONO))
            else:
                self.bandeja.setIcon(self.style().standardIcon(
                    self.style().StandardPixmap.SP_ComputerIcon))
            menu = QMenu()
            menu.addAction("Mostrar", self.restaurar_desde_widget)
            menu.addAction("Salir", self._salir_desde_bandeja)
            self.bandeja.setContextMenu(menu)
            self.bandeja.activated.connect(
                lambda razon: (self.restaurar_desde_widget()
                               if razon == QSystemTrayIcon.DoubleClick else None))
        self.bandeja.show()

    def _salir_desde_bandeja(self):
        # Si al cerrar se cancela lo de los ajustes sin guardar, no se sale.
        if not self.close():
            return
        self.bandeja.hide()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._ubicar_marca()
        self._reubicar_plantillas()

    def showEvent(self, event):
        super().showEvent(event)
        self._ubicar_marca()
        self._reubicar_plantillas()

    def _armar_pestanas(self):
        from launcher.tabs import control, ajustes, produccion, apariencia

        self.tab_control = QWidget()
        self.tabs.addTab(self.tab_control, "CONTROL")
        control.construir(self, self.tab_control)
        self._aplicar_plantilla(self.tab_control, "control")

        self.tab_ajustes = QWidget()
        self.tabs.addTab(self.tab_ajustes, "AJUSTES")
        ajustes.construir(self, self.tab_ajustes)
        self._aplicar_plantilla(self.tab_ajustes, "ajustes")

        self.tab_produccion = QWidget()
        self.tabs.addTab(self.tab_produccion, "PRODUCCIÓN")
        produccion.construir(self, self.tab_produccion)
        self._aplicar_plantilla(self.tab_produccion, "produccion")

        self.tab_apariencia = QWidget()
        self.tabs.addTab(self.tab_apariencia, "APARIENCIA")
        apariencia.construir(self, self.tab_apariencia)
        self._aplicar_plantilla(self.tab_apariencia, "apariencia")

    def aplicar_skin(self, skin):
        """Pinta todo con la skin dada. La transparencia NO viene de la skin:
        es un ajuste propio, con su barra, como en Afterburner.

        En modo preview el estilo se aplica a esta ventana y no a la
        aplicacion, asi generar una vista previa no repinta la ventana real.
        """
        self.skin = skin
        self._repintar_fondo()
        # Aplicar la hoja de estilos vuelve a "pulir" la barra de solapas y Qt
        # le devuelve el estirado de fabrica. Sin esta linea, la bandera de la
        # skin funcionaba al armar y se perdia un instante despues.
        self.tabs.tabBar().setExpanding(skin.banderas["pestanas_estiradas"])

        if getattr(self, "cabecera", None) is not None:
            self._pintar_cabecera(self.cabecera, skin)
        self._ubicar_marca()
        self.setWindowOpacity(float(self.config.get("window_opacity", 1.0)))

    # ----------------------------------------------------------- guardado

    def _guardar_config(self, config):
        """Escribe el config.json. Todo el launcher pasa por aca.

        Lo de AJUSTES va siempre como quedo la ultima vez que se apreto
        Guardar. Varias partes escriben el archivo por su cuenta (el juego
        fijado, el widget, la skin), y antes cada una se llevaba de paso lo
        que estuviera tocado en AJUSTES: un interruptor movido sin querer
        quedaba guardado sin que nadie lo decidiera.
        """
        datos = dict(config)
        datos.update(self.ajustes_guardados)
        self._escribir_config(datos)

    def ajustes_pendientes(self):
        """Las claves de AJUSTES tocadas y todavia sin guardar."""
        return sorted(k for k, v in self.ajustes_guardados.items()
                      if self.registro.valor(k, v) != v)

    def guardar_ajustes(self):
        """El boton Guardar: lo que muestra AJUSTES pasa a ser lo guardado."""
        antes = bool(self.ajustes_guardados.get("modo_prueba"))
        previos = self.ajustes_guardados
        self.registro.volcar(self.config)
        self.ajustes_guardados = {k: self.config.get(k)
                                  for k in self.ajustes_guardados}
        try:
            self._guardar_config(self.config)
        except Exception as e:
            self.ajustes_guardados = previos
            self.log(f"❌ No se pudieron guardar los ajustes: {e}")
            return False
        ahora = bool(self.ajustes_guardados.get("modo_prueba"))
        self.mostrar_modo_prueba(ahora)
        self.log("💾 Ajustes guardados.")
        # Otra IP de la PC del juego: se vuelve a conectar con la nueva.
        if (self.deteccion is not None
                and previos.get("deteccion_ip") != self.ajustes_guardados.get("deteccion_ip")):
            self.deteccion.arrancar()
        if ahora and not antes:
            self.log("🧪 Modo prueba PRENDIDO: no se publica nada. Los clips "
                     "van a la carpeta Prueba.")
        elif antes and not ahora:
            self.log("🚀 Modo prueba apagado: los clips se vuelven a publicar.")
        return True

    def descartar_ajustes(self):
        """Vuelve AJUSTES a como estaba guardado.

        En mas de una vuelta: hay controles que mueven a otros al cambiar
        (repintar la lista de fuentes pone el modo en Fija), y el que se
        escribio primero puede quedar pisado por el que vino despues.
        """
        for _ in range(3):
            pendientes = self.ajustes_pendientes()
            if not pendientes:
                return
            for clave in pendientes:
                self.registro.poner(clave, self.ajustes_guardados[clave])

    def _preguntar_por_ajustes(self):
        """Al cerrar con cambios sin guardar. False si se cancela el cierre."""
        from PySide6.QtWidgets import QMessageBox
        caja = QMessageBox(self)
        caja.setWindowTitle("Cambios sin guardar")
        caja.setIcon(QMessageBox.Question)
        caja.setText("Tocaste ajustes y no los guardaste.\n\n"
                     "¿Qué hago con esos cambios?")
        guardar = caja.addButton("Guardar", QMessageBox.AcceptRole)
        descartar = caja.addButton("Descartar", QMessageBox.DestructiveRole)
        caja.addButton("Cancelar", QMessageBox.RejectRole)
        caja.setDefaultButton(guardar)
        caja.exec()
        elegido = caja.clickedButton()
        if elegido is guardar:
            return self.guardar_ajustes()
        if elegido is descartar:
            self.descartar_ajustes()
            return True
        return False

    def mostrar_modo_prueba(self, activo):
        """Muestra u oculta el cartel de MODO PRUEBA de la barra de titulo."""
        self.barra.aviso_prueba.setVisible(bool(activo))

    def observar_estado(self, fn):
        """Anota una funcion que se llama con bot_state cada vez que cambia."""
        self._observadores.append(fn)
        fn(self.bot_state)

    def _avisar_estado(self):
        for fn in self._observadores:
            try:
                fn(self.bot_state)
            except Exception:
                pass
        # Y al widget, que dibuja lo mismo con la ventana minimizada.
        if self.puente_widget:
            self.puente_widget.escribir_estado()

    # ----------------------------------------------------------------- bot

    def iniciar_bot(self):
        if self.controller:
            return
        # Arranca igual sin keys (sale con títulos genéricos), pero avisa qué
        # falta y cómo conseguirlo.
        try:
            from pipeline import claves
            for linea in claves.aviso_de_arranque():
                self.log(linea)
        except Exception:
            pass
        self.stop_event = threading.Event()
        # El bot hereda el entorno: así sabe que acá está la ventana Select
        # de Multiclips (sin ella, une todos los clips sin preguntar).
        from pipeline.multiclips_agente import VARIABLE_SELECT
        os.environ[VARIABLE_SELECT] = "1"
        self.controller = BotController(self.msg_queue, self.stop_event)
        self.bot_state["bot_running"] = True
        self.bot_state["status"] = "idle"
        self._avisar_estado()
        threading.Thread(target=self.controller.run, daemon=True).start()

    def detener_bot(self):
        """Corta ya en la interfaz; el matado, que tarda, va por detras."""
        controlador = self.controller
        self.controller = None
        self.bot_state.update(bot_running=False, status="idle",
                              current_video="", current_platform="",
                              etapa="", progreso=-1)
        self._avisar_estado()
        if controlador:
            threading.Thread(target=controlador.kill_now, daemon=True).start()

    def _vaciar_cola(self):
        hubo = False
        try:
            while True:
                tipo, contenido = self.msg_queue.get_nowait()
                if tipo == "LOG":
                    if not self._leer_marcador(contenido):
                        self.log(contenido)
                    else:
                        hubo = True
                elif tipo == "STATUS":
                    self.log(contenido)
        except queue.Empty:
            pass
        if hubo:
            self._avisar_estado()

    def _leer_marcador(self, linea):
        """True si la linea era un marcador de control (no va al log visible)."""
        bs = self.bot_state
        if linea.startswith(MARCA_PREVIEW):
            verificacion.atender(self, linea[len(MARCA_PREVIEW):].strip())
            return True
        if linea.startswith(MARCA_PROGRESO):
            texto = linea[len(MARCA_PROGRESO):].strip()
            self.log_en_lugar(texto)
            bs["etapa"], bs["progreso"] = etapa_y_avance(texto)
            return True
        if linea.startswith(MARCA_SELECT):
            from launcher import select
            select.atender(self, linea[len(MARCA_SELECT):].strip())
            return True
        if linea.startswith(MARCA_STATUS):
            bs["status"] = linea[len(MARCA_STATUS):].strip()
            if bs["status"] != "rendering":
                bs["etapa"], bs["progreso"] = "", -1
        elif linea.startswith(MARCA_VIDEO):
            bs["current_video"] = linea[len(MARCA_VIDEO):].strip()
        elif linea.startswith(MARCA_FONT):
            bs["font_used"] = linea[len(MARCA_FONT):].strip()
        elif linea.startswith(MARCA_MUSIC):
            bs["music_used"] = linea[len(MARCA_MUSIC):].strip()
        elif linea.startswith(MARCA_GAME):
            bs["game"] = linea[len(MARCA_GAME):].strip()
        elif linea.startswith(MARCA_MODE):
            # current_platform, no upload_mode: es el campo que se lee.
            bs["current_platform"] = linea[len(MARCA_MODE):].strip()
        elif linea.startswith(MARCA_STATS):
            self._leer_stats(linea[len(MARCA_STATS):].strip())
        else:
            return False
        return True

    def _leer_stats(self, crudo):
        import json
        try:
            datos = json.loads(crudo)
        except Exception:
            return
        for clave in ("videos_today", "queue_count", "next_upload_ts", "last_upload_ts"):
            if clave in datos:
                self.bot_state[clave] = datos[clave]
        self.bot_state["max_daily"] = self.config.get("max_videos_diarios", 5)

    def log(self, texto):
        consola = self.registro.widget("consola")
        if consola is not None:
            consola.appendPlainText(texto)
        self._progreso_al_final = False

    def log_en_lugar(self, texto):
        """El avance de un render: reemplaza la última línea si también era
        de avance, en vez de sumar una por cada número."""
        consola = self.registro.widget("consola")
        if consola is None:
            return
        if getattr(self, "_progreso_al_final", False):
            from PySide6.QtGui import QTextCursor
            cursor = consola.textCursor()
            cursor.movePosition(QTextCursor.End)
            cursor.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
            cursor.insertText(texto)
        else:
            consola.appendPlainText(texto)
        self._progreso_al_final = True

    # ------------------------------------------------------------- cierre

    def closeEvent(self, event):
        """Al cerrar, el bot se detiene DE VERDAD.

        No sirve el hilo daemon que usa el boton DETENER: el proceso se va
        antes de que taskkill termine de recorrer el arbol y el bot, con su
        ffmpeg, le sobrevive sin nadie que pueda pararlo.
        """
        # Nada se guarda por la espalda: si AJUSTES quedo tocado, se pregunta.
        if (not self.modo_preview and self.ajustes_pendientes()
                and not self._preguntar_por_ajustes()):
            event.ignore()
            return

        self.registro.volcar(self.config)
        try:
            self._guardar_config(self.config)
        except Exception:
            pass

        # Los temporizadores se paran ACA y no cuando el proceso se muera: una
        # ventana cerrada que sigue mirando la cola del bot cuatro veces por
        # segundo no molesta en el programa —se va con el proceso— pero en las
        # pruebas, que abren y cierran cuarenta, cada una le suma latidos a la
        # siguiente y la corrida se arrastra.
        if self._timer is not None:
            self._timer.stop()
        if self.deteccion is not None:
            self.deteccion.parar()
        if self.puente_widget:
            self.puente_widget.cerrar()
        if getattr(self, "bandeja", None) is not None:
            self.bandeja.hide()

        if self.controller:
            self.controller.detener_y_esperar(timeout=10)
            self.controller = None
        event.accept()
