# -*- coding: utf-8 -*-
"""Pestana APARIENCIA: dos subpestañas, LAUNCHER y WIDGET (10/10).

Cada una con su catálogo de skins (lista, vista previa y datos) y abajo sus
ajustes. Antes era todo una sola pantalla y a 920x700 no entraba: la vista
previa se montaba sobre el nombre de la skin.

Aca no hay un interruptor global de claro/oscuro: Claro es una entrada mas
del catalogo, como en Afterburner. Y la transparencia queda AFUERA de la
skin, con su propia barra, porque es una propiedad de la ventana y no del
tema: una skin no deberia poder decidir cuanto se transparenta tu launcher.

La skin del launcher se aplica al reiniciar; lo del widget, al instante: el
widget es otro proceso, lee config.json cada segundo y se rehace solo.
"""
import os
import sys
import subprocess

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QComboBox, QListWidget, QListWidgetItem, QMessageBox, QApplication,
    QScrollArea, QStackedWidget,
)
from PySide6.QtCore import Qt, QSize, QTimer, QObject, QEvent
from PySide6.QtGui import QFont, QIcon, QMovie, QPixmap

from shared.paths import python_sin_consola, BASE_DIR
from shared.protocol import sin_etiquetas
from launcher.tabs import piezas
from launcher.controles import (
    create_float_slider, create_segmented_button,
    get_segmented_value, set_segmented_value,
    get_float_value, set_float_value,
)

from launcher import skins, preview, skin_widget

ENTRADA = "YouClips.pyw"
SUBPESTANAS = ("LAUNCHER", "WIDGET")
TAMANOS = ["920x700", "1024x768", "1180x820"]
MODOS_WIDGET = ["Gamer", "YouClips", "Completo"]
# El modo YouClips se llamaba «ClipBot» (10/10): lo guardado así se muestra bien.
MODOS_VIEJOS = {"ClipBot": "YouClips"}
TAMANOS_WIDGET = ["Pequeño", "Mediano", "Grande"]
DESTINOS_MINIMIZAR = ("Barra de tareas", "Bandeja del sistema")
# Medida fija: antes de mostrar la ventana, vista.width() todavia no
# es el ancho real y la vista previa salia del tamano de una estampilla.
ANCHO_VISTA = 310
ALTO_VISTA_WIDGET = 236
ANCHO_LISTA = 250
COLORES_WIDGET = [("Oscuro", "Dark"), ("Claro", "Light"), ("Translúcido", "Translucido")]
# Lo del widget se guarda solo, un momento después de tocarlo (al arrastrar
# la barra no se escribe el archivo en cada paso).
CLAVES_WIDGET = ("widget_enabled", "widget_skin", "app_mode", "widget_mode",
                 "widget_size", "widget_opacity")
ESPERA_GUARDADO_MS = 400


def _rotulo(texto, padre):
    lbl = QLabel(texto, padre)
    lbl.setFont(QFont("Segoe UI", 8, QFont.Bold))
    return lbl


def _aclaracion(texto, padre, skin, ajustar=True):
    lbl = QLabel(texto, padre)
    lbl.setFont(QFont("Segoe UI", 8))
    lbl.setWordWrap(ajustar)
    lbl.setStyleSheet(f"color: {skin.colores['text_secondary']};")
    return lbl


def _tarjeta(padre, skin):
    return piezas.tarjeta(padre, skin)


def _alto_justo(lista, maximo=320):
    """La lista del alto de sus filas, sin barra si entran todas. Las filas
    se miden de verdad: con la letra y el relleno de Windows salen más altas
    que acá, y con un alto fijo la última quedaba cortada (10/10)."""
    if not lista.count():
        return
    filas = sum(lista.sizeHintForRow(i) for i in range(lista.count()))
    alto = filas + 2 * lista.spacing() * lista.count() + 2 * lista.frameWidth() + 6
    lista.setFixedHeight(min(maximo, alto))


class _AltoAlMostrar(QObject):
    """Vuelve a medir la lista cuando se muestra: recién ahí tiene la hoja de
    estilos aplicada y sus filas el alto definitivo."""

    def __init__(self, lista):
        super().__init__(lista)
        self.lista = lista
        lista.installEventFilter(self)

    def eventFilter(self, obj, evento):
        if evento.type() == QEvent.Show:
            _alto_justo(self.lista)
        return False


def _pagina(ventana, pila):
    """Una subpestaña con su propio desplazamiento, como en AJUSTES."""
    scroll = QScrollArea(pila)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    adentro = QWidget()
    piezas.raiz(QVBoxLayout(adentro), ventana.skin)
    scroll.setWidget(adentro)
    pila.addWidget(scroll)
    return adentro.layout(), adentro


def construir(ventana, tab):
    raiz = QVBoxLayout(tab)
    raiz.setContentsMargins(0, 0, 0, 0)
    raiz.setSpacing(0)

    fila = QWidget(tab)
    h = QHBoxLayout(fila)
    m = piezas.margen(ventana.skin)
    h.setContentsMargins(m + 1, m, m + 1, 4)
    selector = create_segmented_button(fila, list(SUBPESTANAS))
    for boton in selector._buttons.values():
        boton.setMinimumWidth(124)
    h.addWidget(selector)
    h.addStretch()
    raiz.addWidget(fila)
    pila = QStackedWidget(tab)
    raiz.addWidget(pila, 1)

    lay, pagina = _pagina(ventana, pila)
    _catalogo(ventana, lay, pagina, tab)
    _ventana(ventana, lay, pagina)
    lay.addStretch()

    lay, pagina = _pagina(ventana, pila)
    mostrar_widget = _catalogo_widget(ventana, lay, pagina)
    _ajustes_widget(ventana, lay, pagina, mostrar_widget)
    lay.addStretch()

    def al_cambiar(indice):
        pila.setCurrentIndex(indice)
        if SUBPESTANAS[indice] == "WIDGET":
            mostrar_widget()
    selector._group.idClicked.connect(al_cambiar)
    set_segmented_value(selector, SUBPESTANAS[0])
    ventana.registro.registrar("subpestanas_apariencia", selector)
    ventana.registro.registrar("paginas_apariencia", pila)


# ------------------------------------------------------------------ catalogo

def _catalogo(ventana, lay_pagina, pagina, tab):
    skin_ui = ventana.skin
    tarjeta, lay = _tarjeta(pagina, skin_ui)
    cabecera = QHBoxLayout()
    cabecera.addWidget(_rotulo("SKIN DEL LAUNCHER", tarjeta))
    cabecera.addWidget(_aclaracion("se aplica al reiniciar el launcher", tarjeta, skin_ui, False))
    cabecera.addStretch()
    lay.addLayout(cabecera)

    cuerpo = QHBoxLayout()
    cuerpo.setSpacing(14)

    lista = QListWidget(tarjeta)
    lista.setFixedWidth(ANCHO_LISTA)
    lista.setIconSize(QSize(52, 34))
    lista.setSpacing(2)
    _AltoAlMostrar(lista)
    cuerpo.addWidget(lista, 0, Qt.AlignTop)

    vista = QLabel(tarjeta)
    vista.setFixedSize(ANCHO_VISTA, int(ANCHO_VISTA * 740 / 920))
    vista.setAlignment(Qt.AlignCenter)
    vista.setStyleSheet(
        f"border: 1px solid {skin_ui.colores['border_input']};"
        f" border-radius: 8px; background: {skin_ui.colores['bg_primary']};")
    cuerpo.addWidget(vista, 0, Qt.AlignTop)

    derecha = QVBoxLayout()
    derecha.setSpacing(6)
    titulo = QLabel(tarjeta)
    titulo.setFont(QFont("Segoe UI", 11, QFont.Bold))
    titulo.setWordWrap(True)
    derecha.addWidget(titulo)
    autor = _aclaracion("", tarjeta, skin_ui)
    derecha.addWidget(autor)
    detalle = _aclaracion("", tarjeta, skin_ui)
    derecha.addWidget(detalle)
    derecha.addStretch()
    aplicar = QPushButton("Aplicar", tarjeta)
    aplicar.setProperty("btn_role", "primary")
    derecha.addWidget(aplicar)
    generar = QPushButton("Generar vista previa", tarjeta)
    generar.setProperty("btn_role", "secondary")
    derecha.addWidget(generar)
    cuerpo.addLayout(derecha, 1)
    lay.addLayout(cuerpo)
    lay_pagina.addWidget(tarjeta)

    # La vista previa de verdad cuesta construir otra ventana entera, asi que
    # no se genera al abrir el launcher: hasta que no mires esta pestana
    # alcanza con el esquema. Sin esto, arrancar costaba casi un segundo de
    # mas dibujando algo que quiza nunca mires.
    estado = {"movie": None, "render_permitido": False}

    def refrescar_lista():
        lista.clear()
        actual = ventana.config.get("skin_launcher", skins.SKIN_POR_DEFECTO)
        fila_actual = 0
        for entrada in skins.listar():
            skin = skins.cargar(entrada["carpeta"])
            item = QListWidgetItem(skin.nombre)
            item.setData(Qt.UserRole, entrada["carpeta"])
            # Para la lista alcanza el esquema: armar una ventana entera por
            # cada skin del catalogo seria caro y nadie mira ese detalle en
            # una miniatura de 52 pixeles.
            item.setIcon(QIcon(preview.esquema(skin, 52)))
            if entrada["carpeta"] == actual:
                item.setText(skin.nombre + "  · en uso")
                fila_actual = lista.count()
            lista.addItem(item)
        _alto_justo(lista)
        if lista.count():
            # Se abre mostrando la que está puesta.
            lista.setCurrentRow(fila_actual)

    def mostrar(skin):
        if estado["movie"] is not None:
            estado["movie"].stop()
            estado["movie"] = None

        # Una skin es contenido de terceros: su nombre, su autor y su
        # descripción van sin «<» ni «>», que Qt leería como etiquetas.
        titulo.setText(sin_etiquetas(skin.nombre))
        autor.setText(sin_etiquetas(f"por {skin.autor}" if skin.autor else ""))
        autor.setVisible(bool(skin.autor))
        partes = []
        if skin.descripcion:
            partes.append(skin.descripcion)
        if skin.problemas:
            partes.append("⚠ " + " · ".join(skin.problemas))
        detalle.setText(sin_etiquetas("\n".join(partes)) or "Sin descripción.")

        # Cuando ESTA ventana es la que se esta dibujando para una vista
        # previa, no puede generar vistas previas: armaria otra ventana, que
        # armaria esta pestana, que pediria otra vista previa. El esquema se
        # dibuja con cuatro rectangulos y corta la cadena.
        if ventana.modo_preview or not estado["render_permitido"]:
            vista.setPixmap(preview.esquema(skin, ANCHO_VISTA))
            return

        tipo, valor = preview.para_mostrar(skin, ventana.config, ancho=ANCHO_VISTA)
        if tipo == "archivo" and valor.lower().endswith(".gif"):
            # Una skin puede traer un GIF recorriendo sus pestañas: se anima.
            movie = QMovie(valor)
            movie.setScaledSize(QSize(ANCHO_VISTA, int(ANCHO_VISTA * 740 / 920)))
            vista.setMovie(movie)
            movie.start()
            estado["movie"] = movie
        elif tipo == "archivo":
            pm = QPixmap(valor)
            vista.setPixmap(pm.scaledToWidth(ANCHO_VISTA, Qt.SmoothTransformation))
        else:
            vista.setPixmap(valor)

    def al_elegir():
        item = lista.currentItem()
        if item is None:
            return
        mostrar(skins.cargar(item.data(Qt.UserRole)))

    def al_aplicar():
        item = lista.currentItem()
        if item is None:
            return
        _aplicar_skin(ventana, item.data(Qt.UserRole))

    def al_generar():
        item = lista.currentItem()
        if item is None:
            return
        skin = skins.cargar(item.data(Qt.UserRole))
        ruta = preview.guardar(skin, ventana.config)
        if ruta:
            ventana.log(f"🖼️ Vista previa guardada en {os.path.basename(ruta)}")
            mostrar(skins.cargar(item.data(Qt.UserRole)))
        else:
            ventana.log("⚠️ No se pudo guardar la vista previa.")

    lista.currentItemChanged.connect(lambda *_: al_elegir())
    aplicar.clicked.connect(al_aplicar)
    generar.clicked.connect(al_generar)

    ventana.registro.registrar("lista_skins", lista)
    ventana.registro.registrar("vista_skin", vista)
    ventana.registro.registrar("btn_aplicar_skin", aplicar)

    def al_entrar(indice):
        """La primera vez que se mira la pestana, se pasa al render real."""
        if ventana.tabs.widget(indice) is not tab or estado["render_permitido"]:
            return
        estado["render_permitido"] = True
        al_elegir()

    ventana.tabs.currentChanged.connect(al_entrar)

    refrescar_lista()
    al_elegir()


def _aplicar_skin(ventana, carpeta):
    """Guarda la skin elegida, detiene el bot y reabre el launcher.

    Se reinicia en vez de repintar en vivo porque una skin puede cambiar
    estructura, no solo colores, y rearmar el arbol de widgets con la ventana
    abierta es un nido de estados a medias. Afterburner hace lo mismo.

    El cartel no dice "se va a detener" y listo: nombra el clip que esta a
    medias, porque cerrar sin avisar es justo el problema que arreglamos.
    """
    corriendo = bool(ventana.bot_state.get("bot_running"))
    video = ventana.bot_state.get("current_video") or ""

    texto = [f"Para cambiar a «{carpeta}» hay que reiniciar el launcher."]
    if corriendo:
        texto.append("\nYouClips está trabajando. Se va a detener antes de cerrar.")
        if video:
            texto.append(f"\nEl clip a medias ({video}) vuelve a la cola y se "
                         "rehace al arrancar de nuevo. El original no se toca.")
    if ventana.ajustes_pendientes():
        texto.append("\nHay cambios sin guardar en AJUSTES: se pierden al "
                     "reiniciar. Si los querés, cancelá y guardalos primero.")

    caja = QMessageBox(ventana)
    caja.setWindowTitle("Aplicar skin")
    caja.setText("\n".join(texto))
    caja.setIcon(QMessageBox.Warning if corriendo else QMessageBox.Question)
    seguir = caja.addButton("Detener y reiniciar" if corriendo else "Reiniciar",
                            QMessageBox.AcceptRole)
    caja.addButton("Cancelar", QMessageBox.RejectRole)
    caja.exec()
    if caja.clickedButton() is not seguir:
        return

    ventana.config["skin_launcher"] = carpeta
    ventana.registro.volcar(ventana.config)
    try:
        ventana._guardar_config(ventana.config)
    except Exception as e:
        ventana.log(f"❌ No se pudo guardar la configuración: {e}")
        return

    if ventana.controller:
        ventana.controller.detener_y_esperar(timeout=10)
        ventana.controller = None

    entrada = os.path.join(BASE_DIR, ENTRADA)
    # Antes de lanzar al nuevo, se le deja el lugar: si este siguiera con el
    # cerrojo, el nuevo creeria que es un segundo clic, le pediria a este que
    # se muestre y se iria. Y este ya se esta yendo.
    from launcher import instancia
    instancia.soltar_actual()
    try:
        hijo = subprocess.Popen([python_sin_consola(), entrada, "--skin", carpeta,
                                 "--relanzado"],
                                cwd=BASE_DIR)
    except Exception as e:
        ventana.log(f"❌ No se pudo reabrir el launcher: {e}")
        # Sigue abierto este, asi que vuelve a ser el dueno.
        if instancia.ACTUAL is not None:
            instancia.ACTUAL.tomar()
        return

    _cederle_el_frente(hijo.pid)
    QApplication.instance().quit()


def _cederle_el_frente(pid):
    """Le da permiso al launcher nuevo para ponerse adelante.

    Windows no deja que un proceso recien nacido se robe la ventana activa
    mientras otro la tiene: el launcher se reabria detras de todas las demas
    ventanas, como si se hubiera minimizado solo. El unico que puede levantar
    ese cerrojo es el que HOY esta adelante, que es este, justo antes de
    irse. En Linux y en Mac no existe el cerrojo ni la funcion.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(pid)
    except Exception:
        # Es una cortesia, no un requisito: si falla, el launcher abre igual.
        pass


# ------------------------------------------------------------------- ventana

def _ventana(ventana, lay_pagina, pagina):
    tarjeta, lay = _tarjeta(pagina, ventana.skin)
    lay.addWidget(_rotulo("VENTANA", tarjeta))
    grilla = QGridLayout()
    grilla.setHorizontalSpacing(18)
    grilla.setVerticalSpacing(8)

    opacidad = float(ventana.config.get("window_opacity", 1.0))
    lbl_op = QLabel(f"Transparencia    {opacidad:.0%}", tarjeta)
    grilla.addWidget(lbl_op, 0, 0)

    def al_mover(v):
        lbl_op.setText(f"Transparencia    {v:.0%}")
        ventana.setWindowOpacity(v)

    slider = create_float_slider(tarjeta, 0.5, 1.0, opacidad, al_mover)
    grilla.addWidget(slider, 0, 1)
    ventana.registro.registrar(
        "window_opacity", slider,
        lambda: round(get_float_value(slider), 2),
        lambda v: set_float_value(slider, float(v)))

    grilla.addWidget(QLabel("Tamaño", tarjeta), 0, 2)
    combo = QComboBox(tarjeta)
    combo.addItems(TAMANOS)
    combo.setCurrentText(ventana.config.get("window_size", TAMANOS[0]))
    combo.setFixedWidth(150)
    grilla.addWidget(combo, 0, 3)
    ventana.registro.registrar("window_size", combo,
                               combo.currentText, combo.setCurrentText)

    # Dos tramos y no dos interruptores. Eran dos switches en un grupo
    # exclusivo: andaba, pero mentia. Un interruptor promete "esto se enciende
    # y se apaga", y al de la bandeja no se lo podia apagar —habia que
    # encender el otro— asi que parecia trabado. Un selector no promete eso:
    # dice "elegi uno", que es lo que de verdad pasa.
    grilla.addWidget(QLabel("Al minimizar va a", tarjeta), 1, 0)
    a_bandeja = bool(ventana.config.get("minimize_to_tray", False))
    seg = create_segmented_button(tarjeta, list(DESTINOS_MINIMIZAR))
    set_segmented_value(seg, DESTINOS_MINIMIZAR[1 if a_bandeja else 0])
    grilla.addWidget(seg, 1, 1, 1, 3)
    ventana.registro.registrar(
        "minimize_to_tray", seg,
        lambda: get_segmented_value(seg) == DESTINOS_MINIMIZAR[1],
        lambda v: set_segmented_value(
            seg, DESTINOS_MINIMIZAR[1 if v else 0]))

    grilla.setColumnStretch(1, 1)
    lay.addLayout(grilla)
    lay_pagina.addWidget(tarjeta)


# -------------------------------------------------------------------- widget

def _catalogo_widget(ventana, lay_pagina, pagina):
    """Las skins del widget, con la vista previa dibujada por el widget de
    verdad. Devuelve la función que la dibuja: se llama al entrar a la
    subpestaña, no al abrir el launcher."""
    skin_ui = ventana.skin
    tarjeta, lay = _tarjeta(pagina, skin_ui)
    cabecera = QHBoxLayout()
    cabecera.addWidget(_rotulo("SKIN DEL WIDGET", tarjeta))
    cabecera.addWidget(_aclaracion("se aplica al instante", tarjeta, skin_ui, False))
    cabecera.addStretch()
    lay.addLayout(cabecera)

    cuerpo = QHBoxLayout()
    cuerpo.setSpacing(14)
    lista = QListWidget(tarjeta)
    lista.setFixedWidth(ANCHO_LISTA)
    lista.setIconSize(QSize(52, 34))
    lista.setSpacing(2)
    _AltoAlMostrar(lista)
    cuerpo.addWidget(lista, 0, Qt.AlignTop)

    centro = QVBoxLayout()
    centro.setSpacing(6)
    vista = QLabel(tarjeta)
    vista.setFixedSize(ANCHO_VISTA, ALTO_VISTA_WIDGET)
    vista.setAlignment(Qt.AlignCenter)
    vista.setStyleSheet(f"border: 1px solid {skin_ui.colores['border_input']};"
                        f" border-radius: 8px; background: #0b0f17;")
    centro.addWidget(vista)
    from launcher import vista_widget
    estados = create_segmented_button(tarjeta, list(vista_widget.ESTADOS))
    set_segmented_value(estados, "En espera")
    for boton in estados._buttons.values():
        boton.setMinimumWidth(ANCHO_VISTA // 3)
    centro.addWidget(estados, 0, Qt.AlignHCenter)
    cuerpo.addLayout(centro)

    derecha = QVBoxLayout()
    derecha.setSpacing(6)
    titulo = QLabel(tarjeta)
    titulo.setFont(QFont("Segoe UI", 11, QFont.Bold))
    derecha.addWidget(titulo)
    autor = _aclaracion("", tarjeta, skin_ui)
    derecha.addWidget(autor)
    detalle = _aclaracion("", tarjeta, skin_ui)
    derecha.addWidget(detalle)
    derecha.addStretch()
    cuerpo.addLayout(derecha, 1)
    lay.addLayout(cuerpo)
    lay_pagina.addWidget(tarjeta)

    entradas = skin_widget.listar()
    for entrada in entradas:
        item = QListWidgetItem(entrada["nombre"])
        item.setData(Qt.UserRole, entrada["carpeta"])
        lista.addItem(item)
    _alto_justo(lista)
    estado = {"dibujar": False, "miniaturas": False}

    def marcar_en_uso():
        actual = lista.currentItem().data(Qt.UserRole) if lista.currentItem() else None
        for i, entrada in enumerate(entradas):
            lista.item(i).setText(entrada["nombre"] + ("  · en uso" if entrada["carpeta"] == actual
                                                       else ""))

    def color_actual():
        valor = ventana.registro.valor("app_mode", ventana.config.get("app_mode", "Dark"))
        return valor or "Dark"

    def dibujar():
        """La vista previa: la skin elegida, con el color y el estado de arriba."""
        item = lista.currentItem()
        if item is None:
            return
        skin = skin_widget.cargar(item.data(Qt.UserRole))
        titulo.setText(sin_etiquetas(str(skin["nombre"])))
        autor.setText(sin_etiquetas(f"por {skin['autor']}" if skin.get("autor") else ""))
        autor.setVisible(bool(skin.get("autor")))
        partes = [skin.get("descripcion") or ""]
        if skin.get("problemas"):
            partes.append("⚠ " + " · ".join(skin["problemas"]))
        detalle.setText(sin_etiquetas("\n".join(str(p) for p in partes if p))
                        or "Sin descripción.")
        if ventana.modo_preview or not estado["dibujar"]:
            return
        img = vista_widget.imagen(skin["carpeta"], color_actual(), get_segmented_value(estados))
        vista.setPixmap(vista_widget.escenario(img, ANCHO_VISTA, ALTO_VISTA_WIDGET))
        if not estado["miniaturas"]:
            estado["miniaturas"] = True
            for i, entrada in enumerate(entradas):
                chica = vista_widget.imagen(entrada["carpeta"], "Dark", "En espera", "Pequeño")
                lista.item(i).setIcon(QIcon(vista_widget.escenario(chica, 52, 34)))
            _alto_justo(lista)

    def al_entrar():
        if not estado["dibujar"]:
            estado["dibujar"] = True
            dibujar()

    def poner_skin(carpeta):
        for i in range(lista.count()):
            if lista.item(i).data(Qt.UserRole) == (carpeta or skin_widget.CLASICO):
                lista.setCurrentRow(i)
                return
        lista.setCurrentRow(0)

    def al_elegir(*_):
        marcar_en_uso()
        dibujar()
        _guardar_widget_luego(ventana)

    poner_skin(ventana.config.get("widget_skin", skin_widget.CLASICO))
    marcar_en_uso()
    lista.currentItemChanged.connect(al_elegir)
    estados._group.idClicked.connect(lambda *_: dibujar())
    ventana.registro.registrar(
        "widget_skin", lista,
        lambda: lista.currentItem().data(Qt.UserRole) if lista.currentItem()
        else skin_widget.CLASICO,
        poner_skin)
    ventana.registro.registrar("vista_widget", vista)
    ventana.registro.registrar("estado_vista_widget", estados)
    al_entrar.dibujar = dibujar
    return al_entrar


def _ajustes_widget(ventana, lay_pagina, pagina, mostrar_widget):
    tarjeta, lay = _tarjeta(pagina, ventana.skin)
    cabecera = QHBoxLayout()
    cabecera.addWidget(_rotulo("WIDGET FLOTANTE", tarjeta))
    cabecera.addStretch()
    cabecera.addWidget(QLabel("Aparece al minimizar", tarjeta))
    sw = piezas.interruptor(tarjeta, ventana.skin)
    sw.setChecked(bool(ventana.config.get("widget_enabled", True)))
    cabecera.addWidget(sw)
    lay.addLayout(cabecera)
    ventana.registro.registrar("widget_enabled", sw, sw.isChecked, sw.setChecked)

    grilla = QGridLayout()
    grilla.setHorizontalSpacing(18)
    grilla.setVerticalSpacing(8)

    grilla.addWidget(QLabel("Color", tarjeta), 0, 0)
    seg = create_segmented_button(tarjeta, [e for e, _ in COLORES_WIDGET])
    guardado = ventana.config.get("app_mode", "Dark")
    set_segmented_value(seg, next((e for e, v in COLORES_WIDGET if v == guardado), "Oscuro"))
    grilla.addWidget(seg, 0, 1)
    # app_mode dejo de ser el tema del launcher: ahora solo dice de que color
    # es el widget, que es un programa aparte y lee esta clave por su cuenta.
    ventana.registro.registrar(
        "app_mode", seg,
        lambda: next((v for e, v in COLORES_WIDGET if e == get_segmented_value(seg)), "Dark"),
        lambda v: set_segmented_value(
            seg, next((e for e, v2 in COLORES_WIDGET if v2 == v), "Oscuro")))

    grilla.addWidget(QLabel("Contenido", tarjeta), 0, 2)
    combo = QComboBox(tarjeta)
    combo.addItems(MODOS_WIDGET)
    def poner_modo(valor):
        combo.setCurrentText(MODOS_VIEJOS.get(valor, valor))
    poner_modo(ventana.config.get("widget_mode", "Completo"))
    combo.setFixedWidth(150)
    grilla.addWidget(combo, 0, 3)
    ventana.registro.registrar("widget_mode", combo, combo.currentText, poner_modo)

    op = float(ventana.config.get("widget_opacity", 0.92))
    lbl = QLabel(f"Transparencia    {op:.0%}", tarjeta)
    grilla.addWidget(lbl, 1, 0)

    def al_mover(v):
        lbl.setText(f"Transparencia    {v:.0%}")
        _guardar_widget_luego(ventana)

    slider = create_float_slider(tarjeta, 0.5, 1.0, op, al_mover)
    grilla.addWidget(slider, 1, 1)
    ventana.registro.registrar(
        "widget_opacity", slider,
        lambda: round(get_float_value(slider), 2),
        lambda v: set_float_value(slider, float(v)))

    grilla.addWidget(QLabel("Tamaño", tarjeta), 1, 2)
    combo_tam = QComboBox(tarjeta)
    combo_tam.addItems(TAMANOS_WIDGET)
    combo_tam.setCurrentText(ventana.config.get("widget_size", "Mediano"))
    combo_tam.setFixedWidth(150)
    grilla.addWidget(combo_tam, 1, 3)
    ventana.registro.registrar("widget_size", combo_tam,
                               combo_tam.currentText, combo_tam.setCurrentText)

    grilla.setColumnStretch(1, 1)
    lay.addLayout(grilla)
    lay_pagina.addWidget(tarjeta)

    # Cambiar el color redibuja la vista previa; todo se guarda solo.
    seg._group.idClicked.connect(lambda *_: (mostrar_widget.dibujar(),
                                             _guardar_widget_luego(ventana)))
    for control in (combo, combo_tam):
        control.currentTextChanged.connect(lambda *_: _guardar_widget_luego(ventana))
    sw.toggled.connect(lambda *_: _guardar_widget_luego(ventana))


def _guardar_widget_luego(ventana):
    """Guarda lo del widget un momento después del último cambio: el widget
    lee config.json cada segundo y se rehace solo."""
    if ventana.modo_preview:
        return
    reloj = getattr(ventana, "_reloj_widget", None)
    if reloj is None:
        reloj = ventana._reloj_widget = QTimer(ventana)
        reloj.setSingleShot(True)
        reloj.timeout.connect(lambda: _guardar_widget(ventana))
    reloj.start(ESPERA_GUARDADO_MS)


def _guardar_widget(ventana):
    for clave in CLAVES_WIDGET:
        valor = ventana.registro.valor(clave)
        if valor is not None:
            ventana.config[clave] = valor
    try:
        ventana._guardar_config(ventana.config)
    except Exception as e:
        ventana.log(f"❌ No se pudo guardar lo del widget: {e}")


def _fila_switch(padre, lay, texto, marcado, skin):
    """Toda opcion de si/no es un switch. Ninguna casilla."""
    fila = QWidget(padre)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(QLabel(texto, fila))
    h.addStretch()
    sw = piezas.interruptor(fila, skin)
    sw.setChecked(marcado)
    h.addWidget(sw)
    lay.addWidget(fila)
    return sw
