# -*- coding: utf-8 -*-
"""Pestana CONTROL: que esta pasando y que necesita de mi.

Dos cambios de fondo respecto de la pestana vieja:

- Se fueron los cuatro botones de carpeta (ahora son selectores en Ajustes) y
  los destinos YouTube y TikTok sueltos. Esos los decide la ventana de
  verificacion, video por video; el selector global solo elige entre guardar
  local, publicar o copiar a la nube.
- Llego el estado. El launcher ya recibia por stdout que video se esta
  renderizando, con que fuente, con que musica y cuanto falta para la proxima
  subida: lo consumia, se lo mandaba al widget flotante y en su propia ventana
  no mostraba nada. Ahora se ve.
"""
import os
import json
import time

from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QComboBox, QPlainTextEdit, QCompleter, QMessageBox,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from shared.protocol import sin_etiquetas
from shared.paths import CONTEXTO_FILE
from launcher.tabs import piezas
from launcher import nombre_juego
from pipeline import generos
from launcher.controles import (
    create_segmented_button, get_segmented_value, set_segmented_value,
)

# La etiqueta que se ve no es el valor que se guarda. El scheduler entiende
# "TODO", "LOCAL" y "NUBE"; cambiarle el vocabulario seria tocar el pipeline
# para un cambio de interfaz. "PUBLICAR" es como se llama ahora en pantalla
# porque, sin YT y TT sueltos, "TODO" ya no se opone a nada.
DESTINOS = [
    ("LOCAL", "💾 LOCAL"),
    ("PUBLICAR", "🌍 TODO"),
    ("NUBE", "☁️ NUBE"),
]
FRECUENCIAS = ["15 min (Fijo)", "30 min (Fijo)", "60 min (Fijo)", "Random (15-45)"]
# Antes eran Shooter / Aventura / Charla; ahora el género del juego
# (pipeline/generos.py). El nombre CATEGORIAS queda por los que lo importan.
CATEGORIAS = list(generos.GENEROS)


def _titulo(texto, padre):
    lbl = QLabel(texto, padre)
    lbl.setFont(QFont("Segoe UI", 8, QFont.Bold))
    lbl.setStyleSheet("color: palette(mid); letter-spacing: 1px;")
    return lbl


def _tarjeta(padre, skin):
    return piezas.tarjeta(padre, skin)


def construir(ventana, tab):
    raiz = QVBoxLayout(tab)
    piezas.raiz(raiz, ventana.skin)

    _contexto(ventana, raiz, tab)
    _destino(ventana, raiz, tab)
    _botones(ventana, raiz, tab)
    _estado(ventana, raiz, tab)
    _consola(ventana, raiz, tab)


# ------------------------------------------------------------------ contexto

def _contexto(ventana, raiz, tab):
    tarjeta, lay = _tarjeta(tab, ventana.skin)
    lay.addWidget(_titulo("CONTEXTO DE JUEGO", tarjeta))

    fila = QHBoxLayout()
    fila.setSpacing(10)

    entrada = QLineEdit(tarjeta)
    entrada.setPlaceholderText("Escribí el nombre del juego...")

    # El arreglo del launcher viejo: las sugerencias eran BOTONES agregados al
    # layout, y como la ventana es de tamano fijo cada sugerencia le robaba
    # alto a los demas controles y los aplastaba. Un QCompleter se dibuja
    # ENCIMA, en su propia ventana emergente, y no ocupa lugar en el layout.
    juegos = sorted(generos.todos(ventana.config))
    completador = QCompleter(juegos, entrada)
    completador.setCaseSensitivity(Qt.CaseInsensitive)
    completador.setFilterMode(Qt.MatchContains)
    completador.setCompletionMode(QCompleter.PopupCompletion)
    completador.popup().setObjectName("sugerencias")
    entrada.setCompleter(completador)
    fila.addWidget(entrada, 1)

    categoria = QComboBox(tarjeta)
    categoria.addItems(CATEGORIAS)
    categoria.setFixedWidth(150)
    fila.addWidget(categoria)

    fijar = QPushButton("FIJAR DATOS", tarjeta)
    fijar.setProperty("btn_role", "fijar")
    fijar.setFixedWidth(140)
    fijar.clicked.connect(lambda: _al_fijar(ventana, entrada, categoria))
    # Si el juego venía detectado de la otra PC y el usuario lo toca, el botón
    # vuelve a decir FIJAR DATOS (launcher/deteccion_ui.py).
    entrada.textEdited.connect(lambda _t: _al_editar(ventana))
    categoria.activated.connect(lambda _i: _al_editar(ventana))
    fila.addWidget(fijar)
    ventana.registro.registrar("btn_fijar", fijar)

    lay.addLayout(fila)
    raiz.addWidget(tarjeta)

    ventana.registro.registrar("juego_entrada", entrada)
    ventana.registro.registrar("juego_categoria", categoria)
    _cargar_contexto(entrada, categoria)

    # El que pregunta el nombre oficial. Uno por ventana, y la funcion que
    # habla con la IA queda colgada para que las pruebas la puedan cambiar.
    verificador = nombre_juego.Verificador(nombre_juego.pedir_a_groq, tarjeta)
    verificador.propone.connect(
        lambda escrito, oficial: _proponer_nombre(ventana, entrada, escrito,
                                                  oficial))
    verificador.nada.connect(
        lambda escrito, contesto: _sin_propuesta(ventana, escrito, contesto))
    ventana.verificador_de_juegos = verificador


# Las listas de antes, que el launcher viejo sigue leyendo. El género de
# cada juego vive en `generos_juegos`; generos.guardar escribe las dos cosas.
LISTAS_DE_JUEGOS = {"Shooter": "juegos_shooter", "Aventura": "juegos_aventura"}


def _guardar_contexto(ventana, juego, genero, silencioso=False):
    # El género para el bot nuevo; la categoría, para el launcher viejo.
    genero = generos.normalizar(genero)
    datos = {"juego": juego, "genero": genero,
             "categoria": generos.categoria_de(genero)}
    try:
        with open(CONTEXTO_FILE, "w", encoding="utf-8") as f:
            json.dump(datos, f, indent=4, ensure_ascii=False)
        if not silencioso:
            ventana.log(f"✅ Contexto fijado: {juego} ({genero})")
        return True
    except Exception as e:
        ventana.log(f"❌ No se pudo guardar el contexto: {e}")
        return False


def _al_fijar(ventana, entrada, categoria):
    deteccion = getattr(ventana, "deteccion", None)
    if deteccion is not None and deteccion.al_fijar():
        return
    _fijar_contexto(ventana, entrada, categoria)


def _al_editar(ventana):
    deteccion = getattr(ventana, "deteccion", None)
    if deteccion is not None:
        deteccion.al_editar()


def categoria_guardada(ventana, juego):
    """El género con el que ese juego ya está guardado, o None."""
    return generos.de_la_libreria(juego, ventana.config) or None


def fijar_detectado(ventana, juego, cat):
    """Lo que detectó la otra PC queda fijado como si el usuario lo hubiera
    escrito: en el fijador, en contexto_juego.json y en las listas."""
    entrada = ventana.registro.widget("juego_entrada")
    categoria = ventana.registro.widget("juego_categoria")
    if entrada is not None:
        entrada.setText(juego)
    cat = generos.normalizar(cat)
    if categoria is not None:
        categoria.setCurrentText(cat)
    if not _guardar_contexto(ventana, juego, cat, silencioso=True):
        return
    if entrada is not None:
        _aprender_juego(ventana, entrada, juego, cat)
        _guardar_config(ventana)


def _fijar_contexto(ventana, entrada, categoria):
    juego = entrada.text().strip()
    if not juego:
        ventana.log("⚠️ Escribí un juego antes de fijar.")
        return
    cat = categoria.currentText()
    if not _guardar_contexto(ventana, juego, cat):
        return
    _aprender_juego(ventana, entrada, juego, cat)

    # Se fija YA con lo escrito —el bot no espera a nadie— y en paralelo se
    # pregunta si ese es el nombre oficial. Solo la primera vez para cada
    # nombre: despues de revisado, fijarlo no cuesta ninguna llamada.
    verificador = getattr(ventana, "verificador_de_juegos", None)
    if verificador is not None and not nombre_juego.ya_verificado(
            ventana.config, juego):
        ventana._categoria_pendiente = cat
        verificador.revisar(juego)


def _proponer_nombre(ventana, entrada, escrito, oficial):
    """El modelo reconocio el juego con otro nombre. Decide el usuario."""
    respuesta = QMessageBox.question(
        ventana, "Nombre del juego",
        f"Escribiste «{escrito}».\n\n"
        f"¿Usar el nombre oficial «{oficial}»?\n\n"
        f"Es el que va en el título y en el hashtag. Si decís que no, queda "
        f"como lo escribiste y no se vuelve a preguntar.",
        QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
    if respuesta != QMessageBox.Yes:
        nombre_juego.anotar_verificado(ventana.config, escrito)
        _guardar_config(ventana)
        return

    nombre_juego.adoptar(ventana.config, escrito, oficial,
                         LISTAS_DE_JUEGOS.values())
    cat = getattr(ventana, "_categoria_pendiente", None)
    # Si mientras tanto se fijo OTRO juego, ese se respeta: el cambio de
    # nombre queda en las listas, pero el contexto no se pisa.
    if entrada.text().strip() == escrito:
        entrada.setText(oficial)
        if cat:
            _guardar_contexto(ventana, oficial, cat)
    _rearmar_sugerencias(ventana, entrada)
    _guardar_config(ventana)
    ventana.log(f"✏️ «{escrito}» ahora es «{oficial}». Los clips que ya "
                f"subiste con el nombre viejo se cuentan juntos.")


def adoptar_nombre_oficial(ventana, escrito, oficial):
    """Desde la verificación: el juego fijado pasa a llamarse como lo nombró
    Gemini. Queda en las listas, como alias del viejo, y en el fijador."""
    nombre_juego.adoptar(ventana.config, escrito, oficial,
                         LISTAS_DE_JUEGOS.values())
    try:
        with open(CONTEXTO_FILE, encoding="utf-8") as f:
            ctx = json.load(f)
    except Exception:
        ctx = {}
    if ctx.get("juego") == escrito:
        _guardar_contexto(ventana, oficial, ctx.get("genero") or ctx.get("categoria"))
    entrada = ventana.registro.widget("juego_entrada")
    if entrada is not None:
        if entrada.text().strip() == escrito:
            entrada.setText(oficial)
        _rearmar_sugerencias(ventana, entrada)
    _guardar_config(ventana)
    ventana.log(f"✏️ «{escrito}» ahora es «{oficial}».")


def _sin_propuesta(ventana, escrito, contesto):
    # Si el modelo no contesto, no se anota: se vuelve a preguntar la
    # proxima vez que se fije ese nombre.
    if contesto:
        nombre_juego.anotar_verificado(ventana.config, escrito)
        _guardar_config(ventana)


def _guardar_config(ventana):
    try:
        ventana._guardar_config(ventana.config)
    except Exception as e:
        ventana.log(f"⚠️ No se pudo guardar la configuración: {e}")


def _aprender_juego(ventana, entrada, juego, genero):
    """Guarda el juego con su género, para sugerirlo la proxima vez.

    El launcher viejo lo hacia y el nuevo no: leia las listas para sugerir
    pero nunca les agregaba nada, asi que el autocompletado se quedaba con los
    juegos de antes y cada juego nuevo habia que escribirlo entero siempre.
    Si el juego ya estaba, se actualiza el género (el usuario lo cambió a mano).
    """
    genero = generos.normalizar(genero)
    antes = generos.de_la_libreria(juego, ventana.config)
    if antes == genero:
        return
    generos.guardar(juego, genero, ventana.config)
    if antes:
        ventana.log(f"✏️ «{juego}» ahora es {genero}.")
    else:
        ventana.log(f"🆕 «{juego}» agregado a {genero}.")
    _rearmar_sugerencias(ventana, entrada)


def _rearmar_sugerencias(ventana, entrada):
    """El autocompletado con las listas de ahora. Si no se rearma, un juego
    recien agregado —o renombrado— no se sugiere hasta reabrir el launcher."""
    completador = entrada.completer()
    if completador is not None:
        from PySide6.QtCore import QStringListModel
        todos = sorted(generos.todos(ventana.config))
        completador.setModel(QStringListModel(todos, completador))


def _cargar_contexto(entrada, categoria):
    if not os.path.exists(CONTEXTO_FILE):
        return
    try:
        with open(CONTEXTO_FILE, encoding="utf-8") as f:
            datos = json.load(f)
    except Exception:
        return
    entrada.setText(datos.get("juego", ""))
    categoria.setCurrentText(
        generos.normalizar(datos.get("genero") or datos.get("categoria")))


# ------------------------------------------------------- destino y frecuencia

def _destino(ventana, raiz, tab):
    fila = QHBoxLayout()
    fila.setSpacing(11)

    t_destino, lay_destino = _tarjeta(tab, ventana.skin)
    lay_destino.addWidget(_titulo("DESTINO", t_destino))
    seg = create_segmented_button(t_destino, [etiqueta for etiqueta, _ in DESTINOS])
    lay_destino.addWidget(seg)
    fila.addWidget(t_destino, 1)

    guardado = ventana.config.get("upload_mode", "🌍 TODO")
    etiqueta_actual = next(
        (et for et, valor in DESTINOS if valor == guardado), "PUBLICAR")
    set_segmented_value(seg, etiqueta_actual)

    def leer_destino():
        etiqueta = get_segmented_value(seg)
        return next((v for et, v in DESTINOS if et == etiqueta), "🌍 TODO")

    def escribir_destino(valor):
        et = next((et for et, v in DESTINOS if v == valor), "PUBLICAR")
        set_segmented_value(seg, et)

    ventana.registro.registrar("upload_mode", seg, leer_destino, escribir_destino)

    t_freq, lay_freq = _tarjeta(tab, ventana.skin)
    lay_freq.addWidget(_titulo("FRECUENCIA", t_freq))
    freq = QComboBox(t_freq)
    freq.addItems(FRECUENCIAS)
    freq.setCurrentText(ventana.config.get("frecuencia_subida", "Random (15-45)"))
    lay_freq.addWidget(freq)
    t_freq.setFixedWidth(300)
    fila.addWidget(t_freq)
    ventana.registro.registrar(
        "frecuencia_subida", freq, freq.currentText, freq.setCurrentText)

    t_hoy, lay_hoy = _tarjeta(tab, ventana.skin)
    lay_hoy.addWidget(_titulo("HOY", t_hoy))
    lbl_hoy = QLabel("—", t_hoy)
    lbl_hoy.setFont(QFont("Segoe UI", 15, QFont.Bold))
    lay_hoy.addWidget(lbl_hoy)
    t_hoy.setFixedWidth(150)
    fila.addWidget(t_hoy)
    ventana.registro.registrar("lbl_hoy", lbl_hoy)

    raiz.addLayout(fila)

    def refrescar(bs):
        lbl_hoy.setText(f"{bs.get('videos_today', 0)} / {bs.get('max_daily', 5)}")

    ventana.observar_estado(refrescar)


# ------------------------------------------------------------------- botones

def _botones(ventana, raiz, tab):
    fila = QHBoxLayout()
    fila.setSpacing(11)

    iniciar = QPushButton("▶  INICIAR", tab)
    iniciar.setProperty("btn_role", "start")
    iniciar.clicked.connect(ventana.iniciar_bot)
    fila.addWidget(iniciar)

    detener = QPushButton("■  DETENER", tab)
    detener.setProperty("btn_role", "stop")
    detener.setEnabled(False)
    detener.clicked.connect(ventana.detener_bot)
    fila.addWidget(detener)

    raiz.addLayout(fila)

    # Obligatorios: sin DETENER dibujado no hay forma de frenar el bot.
    ventana.registro.registrar("btn_iniciar", iniciar, obligatorio=True)
    ventana.registro.registrar("btn_detener", detener, obligatorio=True)

    def refrescar(bs):
        corriendo = bool(bs.get("bot_running"))
        iniciar.setEnabled(not corriendo)
        detener.setEnabled(corriendo)

    ventana.observar_estado(refrescar)


# -------------------------------------------------------------------- estado

ETIQUETAS_ESTADO = {
    "idle": ("En espera", "stat_info"),
    "rendering": ("Renderizando", "stat_warn"),
    "uploading": ("Subiendo", "stat_ok"),
    "paused": ("Modo LOCAL", "stat_info"),
}


def _estado(ventana, raiz, tab):
    fila = QHBoxLayout()
    fila.setSpacing(11)
    colores = ventana.skin.colores

    ahora, lay_ahora = _tarjeta(tab, ventana.skin)
    ahora.setStyleSheet(f"QFrame {{ background-color: {colores['card_bg']}; }}")

    cabecera = QHBoxLayout()
    punto = QLabel("●", ahora)
    punto.setFont(QFont("Segoe UI", 11))
    cabecera.addWidget(punto)
    lbl_etapa = QLabel("YouClips apagado", ahora)
    lbl_etapa.setFont(QFont("Segoe UI", 10, QFont.Bold))
    cabecera.addWidget(lbl_etapa)
    cabecera.addStretch()
    lay_ahora.addLayout(cabecera)

    lbl_video = QLabel("—", ahora)
    lbl_video.setFont(QFont("Consolas", 10))
    lay_ahora.addWidget(lbl_video)

    lbl_detalle = QLabel("", ahora)
    lbl_detalle.setFont(QFont("Segoe UI", 8))
    lbl_detalle.setStyleSheet(f"color: {colores['text_secondary']};")
    lay_ahora.addWidget(lbl_detalle)

    lay_ahora.addStretch()

    pie = QHBoxLayout()
    lbl_pie = QLabel("Próxima subida en", ahora)
    lbl_pie.setFont(QFont("Segoe UI", 8))
    lbl_pie.setStyleSheet(f"color: {colores['text_secondary']};")
    pie.addWidget(lbl_pie)
    lbl_cuenta = QLabel("—", ahora)
    lbl_cuenta.setFont(QFont("Consolas", 12, QFont.Bold))
    lbl_cuenta.setStyleSheet(f"color: {colores['accent_primary']};")
    pie.addWidget(lbl_cuenta)
    pie.addStretch()
    lay_ahora.addLayout(pie)

    fila.addWidget(ahora, 1)

    cola, lay_cola = _tarjeta(tab, ventana.skin)
    cola.setStyleSheet(f"QFrame {{ background-color: {colores['card_bg']}; }}")
    lay_cola.addWidget(_titulo("EN COLA", cola))
    lbl_cola = QLabel("—", cola)
    lbl_cola.setFont(QFont("Segoe UI", 9))
    lbl_cola.setAlignment(Qt.AlignTop)
    lbl_cola.setWordWrap(True)
    lay_cola.addWidget(lbl_cola)
    lay_cola.addStretch()
    cola.setFixedWidth(340)
    fila.addWidget(cola)

    raiz.addLayout(fila)

    ventana.registro.registrar("panel_ahora", ahora)
    ventana.registro.registrar("panel_cola", cola)
    # Y tambien cada dato por separado. Una skin con plantilla no quiere la
    # tarjeta entera —el marco, el titulo y el icono ya estan en la imagen—
    # sino los renglones vivos, para ponerlos uno por uno en su hueco.
    ventana.registro.registrar("estado_punto", punto)
    ventana.registro.registrar("estado_etapa", lbl_etapa)
    ventana.registro.registrar("estado_video", lbl_video)
    ventana.registro.registrar("estado_detalle", lbl_detalle)
    ventana.registro.registrar("estado_pie", lbl_pie)
    ventana.registro.registrar("estado_cuenta", lbl_cuenta)
    ventana.registro.registrar("cola_lista", lbl_cola)

    def refrescar(bs):
        if not bs.get("bot_running"):
            punto.setStyleSheet(f"color: {colores['text_secondary']};")
            lbl_etapa.setText("YouClips apagado")
            lbl_video.setText("—")
            lbl_detalle.setText("")
            lbl_cuenta.setText("—")
            lbl_cola.setText("—")
            return

        texto, token = ETIQUETAS_ESTADO.get(
            bs.get("status", "idle"), ("En espera", "stat_info"))
        punto.setStyleSheet(f"color: {colores[token]};")
        lbl_etapa.setText(texto)
        # El juego puede venir del título de una ventana de otra PC o de
        # una IA, y estas etiquetas leerían «<…>» como formato.
        lbl_video.setText(sin_etiquetas(bs.get("current_video") or "—"))

        partes = []
        if bs.get("game"):
            partes.append(f"Juego · {bs['game']}")
        if bs.get("font_used"):
            partes.append(f"Fuente · {bs['font_used']}")
        if bs.get("music_used"):
            partes.append(f"Música · {bs['music_used']}")
        if bs.get("current_platform"):
            partes.append(f"Subiendo a · {bs['current_platform']}")
        lbl_detalle.setText(sin_etiquetas("     ".join(partes)))

        lbl_cuenta.setText(_cuenta_regresiva(bs.get("next_upload_ts", 0)))

        pendientes = bs.get("queue_count", 0)
        lbl_cola.setText(
            f"{pendientes} video(s) esperando" if pendientes else "Nada en cola")

    ventana.observar_estado(refrescar)


def _cuenta_regresiva(marca):
    """Minutos y segundos hasta la marca de tiempo. El bot manda la MARCA, no
    los minutos, justamente para que la cuenta la haga esta ventana."""
    if not marca:
        return "—"
    faltan = int(marca - time.time())
    if faltan <= 0:
        return "ahora"
    return f"{faltan // 60:02d}:{faltan % 60:02d}"


# ------------------------------------------------------------------- consola

def _consola(ventana, raiz, tab):
    consola = QPlainTextEdit(tab)
    consola.setReadOnly(True)
    consola.setMaximumBlockCount(500)
    consola.setPlaceholderText("La consola de YouClips aparece acá.")
    raiz.addWidget(consola, 1)
    ventana.registro.registrar("consola", consola)
