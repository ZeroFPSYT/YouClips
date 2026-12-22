# -*- coding: utf-8 -*-
"""Pestana AJUSTES: carpetas, subida, subtitulos y mantenimiento.

Sin presets: eran una comodidad del launcher que nadie usaba y que el
pipeline nunca leyo.

Nada de lo que se toca aca vale hasta apretar Guardar, como en el launcher
viejo: un interruptor movido sin querer no puede cambiar lo que hace el bot.
Al cerrar con cambios pendientes, se pregunta.

Toda opcion de si/no es un switch. En el launcher viejo habia siete casillas
y siete switches, mitad y mitad; aca no queda ninguna casilla, y hay un test
que falla si aparece una.
"""
import os

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QFrame, QLineEdit, QScrollArea, QFileDialog, QSpinBox, QListWidget,
    QListWidgetItem, QMessageBox, QStackedWidget,
)
import threading

from PySide6.QtCore import Qt, QTimer, QObject, Signal
from PySide6.QtGui import QFont

from shared.protocol import sin_etiquetas
from shared.paths import DATOS_DIR
from launcher import navegador, alerta_limpieza
from pipeline import limpieza
from launcher.tabs import piezas
from launcher.tabs import seo_plataformas
from launcher.tabs import claves as seccion_claves
from launcher.tabs import deteccion as seccion_deteccion
from launcher.controles import (
    create_float_slider, get_float_value, set_float_value,
    create_segmented_button, set_segmented_value,
)

MODOS_KARAOKE = ["Palabra", "Oración"]
# Cuánto espera la limpieza del día después de abrir el launcher.
ESPERA_LIMPIEZA_MS = 10000
MODOS_PISTA = [("Mezclada", "1"), ("Solo micrófono", "2")]
MODOS_FUENTE = ["Rotar", "Fija"]

# Cuantos videos por dia, en criollo. El numero suelto no dice si tres es poco
# o mucho; el nombre del perfil si. Manual va ultimo y no fija ninguno: deja
# el que vos pongas a mano.
PERFILES_DIARIOS = [("Pequeño", 3), ("Crecimiento", 5), ("Grande", 7),
                    ("Manual", None)]

# Lo tuyo vive todo junto en Documentos\YouClips (10/10): la tarjeta
# muestra esa carpeta y, aparte, las dos que se pueden elegir.
CARPETAS = [
    ("carpeta_musica", "Música",
     "Biblioteca\\Musica, en Documentos · elegí otra si querés",
     "adentro van Frenetica, Relax y Aventura"),
    ("cloud_path", "Nube",
     "Elegí la carpeta sincronizada", "la que compartís con Drive, Mega o la que uses"),
]


def _al_entrar(ventana, widget, fn):
    """Corre `fn` al mirar la pestaña donde está `widget` (AJUSTES), no en
    cada cambio de solapa: algunas leen archivos (la analítica, el juez) y
    se hacían en cada clic, aunque fueras a CONTROL."""
    def al_cambiar(_i):
        actual = ventana.tabs.currentWidget()
        if actual is not None and actual.isAncestorOf(widget):
            fn()
    ventana.tabs.currentChanged.connect(al_cambiar)


def _rotulo(texto, padre):
    lbl = QLabel(texto, padre)
    lbl.setFont(QFont("Segoe UI", 8, QFont.Bold))
    return lbl


def _tarjeta(padre, skin, titulo):
    f, lay = piezas.tarjeta(padre, skin)
    lay.addWidget(_rotulo(titulo, f))
    return f, lay


def _switch(ventana, padre, lay, clave, texto, por_defecto=True, ayuda=""):
    """Una opcion de si/no. Siempre switch, nunca casilla."""
    fila = QWidget(padre)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)

    izq = QVBoxLayout()
    izq.setSpacing(1)
    izq.addWidget(QLabel(texto, fila))
    if ayuda:
        sub = QLabel(ayuda, fila)
        sub.setFont(QFont("Segoe UI", 8))
        sub.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
        izq.addWidget(sub)
    h.addLayout(izq)
    h.addStretch()

    sw = piezas.interruptor(fila, ventana.skin)
    sw.setChecked(bool(ventana.config.get(clave, por_defecto)))
    h.addWidget(sw)
    lay.addWidget(fila)
    ventana.registro.registrar(clave, sw, sw.isChecked, sw.setChecked)
    return sw


def _numero(ventana, padre, lay, clave, texto, minimo, maximo, por_defecto, sufijo=""):
    fila = QWidget(padre)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(QLabel(texto, fila))
    h.addStretch()
    spin = QSpinBox(fila)
    spin.setRange(minimo, maximo)
    try:
        spin.setValue(int(ventana.config.get(clave, por_defecto)))
    except (TypeError, ValueError):
        spin.setValue(por_defecto)
    if sufijo:
        spin.setSuffix(sufijo)
    spin.setFixedWidth(110)
    h.addWidget(spin)
    lay.addWidget(fila)
    ventana.registro.registrar(clave, spin, spin.value,
                               lambda v: spin.setValue(int(v)))
    return spin


def _perfil_diario(ventana, padre, lay):
    """Cuantos videos por dia: un perfil con nombre, y el numero al lado.

    El numero es el que manda —es lo que el bot lee— y el perfil es un atajo
    para ponerlo sin pensar. Elegir un perfil pone su numero; mover el numero
    acomoda el perfil, y si no cae en ninguno queda en Manual. Asi los dos
    nunca se contradicen en pantalla.
    """
    fila = QWidget(padre)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(QLabel("Videos por día", fila))
    h.addStretch()

    combo = QComboBox(fila)
    combo.addItems([n for n, _ in PERFILES_DIARIOS])
    combo.setFixedWidth(150)
    h.addWidget(combo)

    spin = QSpinBox(fila)
    spin.setRange(1, 50)
    try:
        spin.setValue(int(ventana.config.get("max_videos_diarios", 5)))
    except (TypeError, ValueError):
        spin.setValue(5)
    spin.setFixedWidth(70)
    h.addWidget(spin)
    lay.addWidget(fila)

    def perfil_del_numero(n):
        return next((nombre for nombre, cuantos in PERFILES_DIARIOS
                     if cuantos == n), "Manual")

    # El perfil sale del numero, siempre, y no de lo que hubiera guardado. El
    # numero es lo que lee el bot; si el guardado dijera otra cosa —y el
    # launcher viejo los anotaba con emoji, asi que casi nunca coincide— la
    # pantalla mostraria "Pequeño" al lado de un 7.
    combo.setCurrentText(perfil_del_numero(spin.value()))

    def al_elegir_perfil(nombre):
        cuantos = next((c for n, c in PERFILES_DIARIOS if n == nombre), None)
        if cuantos is not None and spin.value() != cuantos:
            spin.setValue(cuantos)

    def al_mover_numero(n):
        esperado = perfil_del_numero(n)
        if combo.currentText() != esperado:
            combo.setCurrentText(esperado)

    combo.currentTextChanged.connect(al_elegir_perfil)
    spin.valueChanged.connect(al_mover_numero)

    ventana.registro.registrar("max_videos_diarios", spin, spin.value,
                               lambda v: spin.setValue(int(v)))
    ventana.registro.registrar("perfil_creador", combo, combo.currentText,
                               combo.setCurrentText)
    return spin


def _combo(ventana, padre, lay, clave, texto, opciones, por_defecto, ancho=140):
    fila = QWidget(padre)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(QLabel(texto, fila))
    h.addStretch()
    combo = QComboBox(fila)
    combo.addItems(opciones)
    combo.setCurrentText(str(ventana.config.get(clave, por_defecto)))
    combo.setFixedWidth(ancho)
    h.addWidget(combo)
    lay.addWidget(fila)
    ventana.registro.registrar(clave, combo, combo.currentText,
                               combo.setCurrentText)
    return combo


def _decimal(ventana, padre, lay, clave, texto, minimo, maximo, por_defecto,
             paso=0.01, formato="{:.0%}", ayuda=""):
    """Un valor con coma: barra para moverlo y el numero al lado.

    Un QSpinBox no sirve: estos valores se ajustan a oido o a ojo —cuanta
    musica, cuanto se adelanta un subtitulo— y ahi lo que importa es poder
    barrer el rango, no tipear 0.064.
    """
    fila = QWidget(padre)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    try:
        valor = float(ventana.config.get(clave, por_defecto))
    except (TypeError, ValueError):
        valor = por_defecto

    etiqueta = QLabel(f"{texto}    {formato.format(valor)}", fila)
    izq = QVBoxLayout()
    izq.setSpacing(1)
    izq.addWidget(etiqueta)
    if ayuda:
        sub = QLabel(ayuda, fila)
        sub.setFont(QFont("Segoe UI", 8))
        sub.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
        izq.addWidget(sub)
    h.addLayout(izq)
    h.addStretch()

    barra = create_float_slider(
        fila, minimo, maximo, valor,
        lambda v: etiqueta.setText(f"{texto}    {formato.format(v)}"), paso)
    barra.setFixedWidth(170)
    h.addWidget(barra)
    lay.addWidget(fila)

    def escribir(v):
        set_float_value(barra, float(v))
        etiqueta.setText(f"{texto}    {formato.format(float(v))}")

    ventana.registro.registrar(clave, barra,
                               lambda: round(get_float_value(barra), 3),
                               escribir)
    return barra


# Las sub-pestañas de AJUSTES y qué va en cada una. El orden es el de la
# fila de arriba.
SUBPESTANAS = ("PUBLICAR", "IA", "CLIP", "EDITOR", "JUEGO", "SISTEMA")


def _pagina(ventana, pila):
    """Una sub-pestaña: su propio desplazamiento, con las tarjetas adentro."""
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

    # La fila de sub-pestañas: mismo estilo que el selector de DESTINO.
    fila = QWidget(tab)
    h = QHBoxLayout(fila)
    m = piezas.margen(ventana.skin)
    h.setContentsMargins(m + 1, m, m + 1, 4)
    selector = create_segmented_button(fila, list(SUBPESTANAS))
    for boton in selector._buttons.values():
        boton.setMinimumWidth(124)
    h.addWidget(selector)
    h.addSpacing(8)
    h.addWidget(_boton_acerca(ventana, fila))
    h.addStretch()
    raiz.addWidget(fila)
    pila = QStackedWidget(tab)
    raiz.addWidget(pila, 1)

    antes = set(ventana.registro.claves())
    por_pagina = {}
    busqueda = []
    claves = None
    for nombre in SUBPESTANAS:
        lay, adentro = _pagina(ventana, pila)
        previas = set(ventana.registro.claves())
        if nombre == "PUBLICAR":
            _subida(ventana, lay, adentro)
            _tiktok(ventana, lay, adentro)
        elif nombre == "IA":
            quien = []
            claves = seccion_claves.construir_seccion(
                ventana, lay, adentro,
                al_cambiar=lambda: busqueda and busqueda[0].pintar(),
                al_elegir_ia=lambda: quien and quien[0].pintar())
            from launcher import ia_elegida
            quien.append(ia_elegida.construir_tarjeta(ventana, lay, adentro,
                                                      _tarjeta, _switch))
            _ia_en_cada_clip(ventana, lay, adentro)
            busqueda.append(seo_plataformas.construir_seccion(ventana, lay, adentro))
        elif nombre == "CLIP":
            _subtitulos(ventana, lay, adentro)
            _fuentes(ventana, lay, adentro)
            _audio(ventana, lay, adentro)
        elif nombre == "EDITOR":
            _editor(ventana, lay, adentro)
        elif nombre == "JUEGO":
            seccion_deteccion.construir_seccion(ventana, lay, adentro)
        elif nombre == "SISTEMA":
            _carpetas(ventana, lay, adentro)
            _mantenimiento(ventana, lay, adentro)
        lay.addStretch()
        por_pagina[nombre] = set(ventana.registro.claves()) - previas

    selector._group.idClicked.connect(pila.setCurrentIndex)
    set_segmented_value(selector, SUBPESTANAS[0])
    ventana.registro.registrar("subpestanas_ajustes", selector)
    ventana.registro.registrar("paginas_ajustes", pila)

    def marcar(pendientes):
        """Un ● en la sub-pestaña que tiene algo sin guardar."""
        pendientes = set(pendientes)
        for i, nombre in enumerate(SUBPESTANAS):
            boton = selector._group.button(i)
            boton.setText(nombre + ("  ●" if por_pagina[nombre] & pendientes else ""))

    # Lo guardado es lo que se ve recien armado, no el config.json crudo: un
    # control que ajusta el valor al mostrarlo (un numero fuera de rango, la
    # ruta de Chrome encontrada sola) no tiene que figurar como cambio.
    nada = object()
    ajustes = [c for c in ventana.registro.claves()
               if c not in antes and ventana.registro.valor(c, nada) is not nada]
    ventana.ajustes_guardados = {c: ventana.registro.valor(c) for c in ajustes}
    raiz.addWidget(_barra_guardar(ventana, tab, al_pintar=marcar))

    # Las keys se prueban la primera vez que se mira AJUSTES, no al abrir el
    # launcher: son llamadas por red y quien no entra no las necesita.
    ventana.tabs.currentChanged.connect(
        lambda _i: ventana.tabs.currentWidget() is tab and claves.probar_viejas())


# ------------------------------------------------------------------ guardar

# Cada cuanto se mira si hay cambios, solo con AJUSTES a la vista.
VIGILAR_MS = 400


def _barra_guardar(ventana, tab, al_pintar=None):
    """Abajo, fuera del desplazamiento: siempre a la vista."""
    c = ventana.skin.colores
    barra = QFrame(tab)
    barra.setObjectName("barra_guardar")
    barra.setStyleSheet(
        f"QFrame#barra_guardar {{ border-top: 1px solid {c['border']}; }}")
    h = QHBoxLayout(barra)
    m = piezas.margen(ventana.skin)
    h.setContentsMargins(m + 1, 6, m + 1, 6)

    estado = QLabel(barra)
    estado.setFont(QFont("Segoe UI", 9))
    h.addWidget(estado)
    h.addStretch()

    boton = QPushButton("💾  Guardar", barra)
    boton.setMinimumWidth(130)
    # Alto fijo: el estilo de "hay cambios" trae otro relleno y la barra
    # saltaba unos pixeles cada vez que cambiaba de estado.
    boton.setFixedHeight(34)
    boton.clicked.connect(ventana.guardar_ajustes)
    h.addWidget(boton)
    ventana.registro.registrar("btn_guardar_ajustes", boton)
    ventana.registro.registrar("estado_guardar_ajustes", estado)

    ultimo = [None]

    def pintar():
        pendientes = ventana.ajustes_pendientes()
        if al_pintar is not None:
            al_pintar(pendientes)
        hay = bool(pendientes)
        if hay == ultimo[0]:
            return
        ultimo[0] = hay
        boton.setEnabled(hay)
        # Cambiar el rol obliga a repulir el boton para que tome el estilo.
        boton.setProperty("btn_role", "start" if hay else "secondary")
        boton.style().unpolish(boton)
        boton.style().polish(boton)
        if hay:
            estado.setText("●  Hay cambios sin guardar")
            estado.setStyleSheet(f"color: {c['accent_warn']}; font-weight: bold;")
        else:
            estado.setText("Todo guardado")
            estado.setStyleSheet(f"color: {c['text_secondary']};")

    reloj = QTimer(barra)
    reloj.setInterval(VIGILAR_MS)
    reloj.timeout.connect(pintar)

    def al_cambiar_de_pestana(_i):
        if ventana.tabs.currentWidget() is tab:
            pintar()
            reloj.start()
        else:
            reloj.stop()

    ventana.tabs.currentChanged.connect(al_cambiar_de_pestana)
    barra.pintar = pintar
    pintar()
    return barra


# ------------------------------------------------------------------ carpetas

def _carpetas(ventana, lay, padre):
    tarjeta, caja = _tarjeta(padre, ventana.skin, "CARPETAS")
    _fila_documentos(ventana, caja, tarjeta)

    # Los nombres que el usuario le pone a cada carpeta viajan juntos en UNA
    # clave. Si cada uno fuera su propia clave, armada con f-string, ninguna
    # aparecería escrita en el codigo y el test de claves muertas las marcaria
    # como huerfanas: tendria razon, porque nadie las leeria por su nombre.
    campos = {}
    ayuda = QLabel("el ícono elige la carpeta · el nombre lo ponés vos", tarjeta)
    ayuda.setFont(QFont("Segoe UI", 8))
    ayuda.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    caja.addWidget(ayuda)

    for clave, rol, vacio, nota in CARPETAS:
        campos[clave] = _fila_carpeta(ventana, caja, tarjeta, clave, rol,
                                      vacio, nota)

    ventana.registro.registrar(
        "carpetas_nombres", tarjeta,
        lambda: {c: w.text().strip() for c, w in campos.items() if w.text().strip()},
        # Todos, no solo los que vienen: volver a un guardado sin nombre
        # tiene que borrar el que se escribio despues.
        lambda d: [w.setText((d or {}).get(c, "")) for c, w in campos.items()])

    lay.addWidget(tarjeta)


def _fila_documentos(ventana, caja, padre):
    """Documentos\\YouClips: no se elige, se abre. Ahí está todo lo tuyo."""
    c = ventana.skin.colores
    fila = QWidget(padre)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(10)
    boton = QPushButton("📁", fila)
    boton.setProperty("btn_role", "icon")
    boton.setFixedSize(34, 30)
    boton.setToolTip("Abrir Documentos\\YouClips")
    h.addWidget(boton)
    etiqueta = QLabel("Documentos", fila)
    etiqueta.setFixedWidth(96)
    etiqueta.setFont(QFont("Segoe UI", 9, QFont.Bold))
    h.addWidget(etiqueta)
    ruta = QLabel(DATOS_DIR, fila)
    ruta.setFont(QFont("Segoe UI", 8))
    ruta.setStyleSheet(f"color: {c['text_secondary']};")
    ruta.setTextInteractionFlags(Qt.TextSelectableByMouse)
    h.addWidget(ruta, 1)
    caja.addWidget(fila)
    nota = QLabel("        grabaciones, clips, ajustes y estadísticas: todo lo tuyo", padre)
    nota.setFont(QFont("Segoe UI", 8))
    nota.setStyleSheet(f"color: {c['text_secondary']};")
    caja.addWidget(nota)

    def abrir():
        try:
            os.makedirs(DATOS_DIR, exist_ok=True)
        except Exception as e:
            ventana.log(f"❌ No se pudo crear {DATOS_DIR}: {e}")
            return
        _abrir_en_el_explorador(ventana, DATOS_DIR, "Documentos")

    boton.clicked.connect(abrir)
    ventana.registro.registrar("btn_abrir_documentos", boton)


def _boton_abrir(ventana, padre, rol, ruta, ayuda):
    """Boton chico que abre una carpeta fija en el explorador."""
    boton = QPushButton(f"📁  {rol}", padre)
    boton.setProperty("btn_role", "secondary")
    boton.setToolTip(ayuda)

    def abrir():
        try:
            os.makedirs(ruta, exist_ok=True)
        except Exception as e:
            ventana.log(f"❌ No se pudo crear {rol}: {e}")
            return
        _abrir_en_el_explorador(ventana, ruta, rol)

    boton.clicked.connect(abrir)
    ventana.registro.registrar(f"btn_abrir_{rol.lower()}", boton)
    return boton


def _abrir_en_el_explorador(ventana, ruta, rol):
    try:
        os.startfile(ruta)                      # Windows
    except AttributeError:
        import subprocess
        try:
            subprocess.Popen(["xdg-open", ruta])
        except Exception as e:
            ventana.log(f"❌ No se pudo abrir {rol}: {e}")
    except Exception as e:
        ventana.log(f"❌ No se pudo abrir {rol}: {e}")


def _fila_carpeta(ventana, caja, padre, clave, rol, texto_vacio, nota):
    fila = QWidget(padre)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(10)

    boton = QPushButton("📁", fila)
    boton.setProperty("btn_role", "icon")
    boton.setFixedSize(34, 30)
    boton.setToolTip(f"Elegir la carpeta de {rol}")
    h.addWidget(boton)

    etiqueta = QLabel(rol, fila)
    etiqueta.setFixedWidth(96)
    etiqueta.setFont(QFont("Segoe UI", 9, QFont.Bold))
    h.addWidget(etiqueta)

    nombre = QLineEdit(fila)
    nombre.setPlaceholderText("Ponele un nombre")
    nombre.setText((ventana.config.get("carpetas_nombres") or {}).get(clave, ""))
    nombre.setFixedWidth(170)
    h.addWidget(nombre)

    ruta = QLabel(fila)
    ruta.setFont(QFont("Segoe UI", 8))

    def pintar_ruta():
        valor = (ventana.config.get(clave) or "").strip()
        if valor:
            ruta.setText(valor)
            existe = os.path.isdir(valor)
            color = (ventana.skin.colores["text_secondary"] if existe
                     else ventana.skin.colores["accent_danger"])
            ruta.setStyleSheet(f"color: {color};")
            if not existe:
                ruta.setText(valor + "   (no está)")
        else:
            ruta.setText(texto_vacio)
            ruta.setStyleSheet(f"color: {ventana.skin.colores['accent_primary']};"
                               " font-style: italic;")

    pintar_ruta()
    h.addWidget(ruta, 1)
    caja.addWidget(fila)

    if nota:
        sub = QLabel("        " + nota, padre)
        sub.setFont(QFont("Segoe UI", 8))
        sub.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
        caja.addWidget(sub)

    def elegir():
        inicial = (ventana.config.get(clave) or "").strip() or os.path.expanduser("~")
        elegida = QFileDialog.getExistingDirectory(
            ventana, f"Elegí la carpeta de {rol}", inicial)
        if elegida:
            ventana.config[clave] = elegida
            pintar_ruta()
            ventana.log(f"📁 {rol}: {elegida}")

    boton.clicked.connect(elegir)

    ventana.registro.registrar(clave, ruta,
                               lambda: ventana.config.get(clave, ""),
                               lambda v: ventana.config.__setitem__(clave, v))
    ventana.registro.registrar(f"btn_carpeta_{clave}", boton)
    return nombre


# -------------------------------------------------------------------- subida

def _subida(ventana, lay, padre):
    tarjeta, caja = _tarjeta(padre, ventana.skin, "SUBIDA")

    _modo_prueba(ventana, tarjeta, caja)

    _switch(ventana, tarjeta, caja, "verificar_antes_de_subir",
            "Revisar cada video antes de publicar", True,
            "abre la ventana de verificación y decidís vos")

    _switch(ventana, tarjeta, caja, "youtube_api_enabled",
            "Subir a YouTube por la API", False,
            "si está apagado se usa el método asistido, con navegador")
    _credenciales_youtube(ventana, tarjeta, caja)

    _switch(ventana, tarjeta, caja, "ab_titulos_enabled",
            "Generar un título alternativo", False,
            "el segundo título queda anotado para probar cuál rinde mejor")

    caja.addWidget(_rotulo("PLATAFORMAS POR DEFECTO", tarjeta))
    explic = QLabel(
        "Con la verificación activa, así vienen tildadas las casillas de la "
        "ventana previa. Con la verificación apagada, esto es lo que se usa.",
        tarjeta)
    explic.setFont(QFont("Segoe UI", 8))
    explic.setWordWrap(True)
    explic.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    caja.addWidget(explic)

    _switch(ventana, tarjeta, caja, "plataforma_youtube", "YouTube Shorts", True)
    _switch(ventana, tarjeta, caja, "plataforma_tiktok", "TikTok", True)

    _perfil_diario(ventana, tarjeta, caja)

    lay.addWidget(tarjeta)


def _ia_en_cada_clip(ventana, lay, padre):
    """Lo que la IA hace con cada clip, y el juez. Antes estaba repartido
    entre SUBIDA y SUBTÍTULOS."""
    tarjeta, caja = _tarjeta(padre, ventana.skin, "IA EN CADA CLIP")
    _switch(ventana, tarjeta, caja, "vision_enabled",
            "Mirar el clip con Gemini", True,
            "reconoce el juego y avisa si se filtra algo · necesita la key de Gemini")
    _numero(ventana, tarjeta, caja, "min_palabras_ia",
            "Mínimo de palabras para usar la IA", 0, 30, 5)
    _juez(ventana, tarjeta, caja)
    lay.addWidget(tarjeta)


def _editor(ventana, lay, padre):
    """Fase 3 (pipeline/edicion.py): lo que propone Gemini, aplicado al clip.
    Un interruptor por edición; para probar sin publicar está el modo prueba.
    En el preview cada edición se puede deshacer y lleva 👍/👎."""
    _duracion(ventana, lay, padre)
    _ending(ventana, lay, padre)
    tarjeta, caja = _tarjeta(padre, ventana.skin, "EDITOR AUTOMÁTICO")
    ayuda = QLabel("Lo prendido se aplica al clip. En el preview cada edición "
                   "aparece en verde y se puede deshacer. Necesita que YouClips "
                   "pueda mirar el clip (AJUSTES → IA).", tarjeta)
    ayuda.setFont(QFont("Segoe UI", 8))
    ayuda.setWordWrap(True)
    ayuda.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    caja.addWidget(ayuda)
    _switch(ventana, tarjeta, caja, "editor_recorte", "Recorte de tiempos muertos",
            True, "saca esperas, menús y caminatas sin acción · nunca corta a "
            "alguien hablando")
    _switch(ventana, tarjeta, caja, "editor_musica", "Música según el momento",
            True, "en el juego, YouClips elige ninguna, suave o intensa")
    _switch(ventana, tarjeta, caja, "editor_subtitulos", "Corrección de subtítulos",
            True, "arregla las palabras que se entendieron mal")
    _en_prueba(ventana, tarjeta, caja)
    lay.addWidget(tarjeta)
    _memes(ventana, lay, padre)


def _duracion(ventana, lay, padre):
    """La duración máxima del clip (pipeline/edicion.py): si pasa, el editor
    corta lo menos interesante; lo que siga sobrando sale del principio."""
    from pipeline import edicion
    tarjeta, caja = _tarjeta(padre, ventana.skin, "DURACIÓN Y ARMADO")
    combo = _combo(ventana, tarjeta, caja, "duracion_clip", "Duración máxima del clip",
                   list(edicion.DURACIONES), edicion.DURACION_POR_DEFECTO, ancho=160)
    combo.setCurrentText(edicion.etiqueta_tope(ventana.config))
    from pipeline import multiclips
    multi = _switch(ventana, tarjeta, caja, "multiclips_enabled", "Multiclips", False,
                    "une varios clips en un solo video, en el orden en que llegaron")
    nota_multi = QLabel(
        f"4 clips con 3 minutos, 3 con 2 minutos y 2 con 1 minuto. Al juntarlos (o tras "
        f"{multiclips.ESPERA_MAXIMA // 60} min sin clips nuevos) se abre Select para elegir "
        f"cuáles entran. Después se editan como un solo clip: si pasa la duración, queda lo "
        f"más intenso. Con uno solo, sale como clip normal.", tarjeta)
    nota_multi.setFont(QFont("Segoe UI", 8))
    nota_multi.setWordWrap(True)
    nota_multi.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    caja.addWidget(nota_multi)
    multi.toggled.connect(lambda prendido: nota_multi.setVisible(prendido))
    nota_multi.setVisible(multi.isChecked())
    ventana.registro.registrar("nota_multiclips", nota_multi)
    _switch(ventana, tarjeta, caja, "gancho_enabled", "Gancho al principio", True,
            "los primeros 2 segundos muestran el mejor momento; después, un flash y el "
            "clip en orden")
    aviso = QLabel("⚠ Con más de 1 minuto, si YouTube encuentra música con derechos, "
                   "bloquea el Short.", tarjeta)
    aviso.setFont(QFont("Segoe UI", 8))
    aviso.setWordWrap(True)
    aviso.setStyleSheet(f"color: {ventana.skin.colores['accent_warn']};")
    caja.addWidget(aviso)

    def pintar(texto):
        aviso.setVisible(edicion.DURACIONES.get(texto, 60) > 60)
    combo.currentTextChanged.connect(pintar)
    pintar(combo.currentText())
    ventana.registro.registrar("aviso_duracion", aviso)
    lay.addWidget(tarjeta)


# Lo que se puede elegir como Ending.
FILTRO_ENDING = ("Imagen, GIF o video (*.png *.jpg *.jpeg *.webp *.bmp *.gif "
                 "*.mp4 *.mov *.webm *.mkv)")


def _ending(ventana, lay, padre):
    """El Ending (pipeline/edicion.py): una imagen, GIF o video al final del
    clip, sin sonido. El interruptor y el archivo entran en Guardar."""
    tarjeta, caja = _tarjeta(padre, ventana.skin, "ENDING")
    fila = QWidget(tarjeta)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(QLabel("Agregar Ending", fila))
    h.addStretch()
    nombre = QLineEdit(fila)
    nombre.setReadOnly(True)
    nombre.setFixedWidth(300)
    nombre.setPlaceholderText("Elegí una imagen, GIF o video")
    h.addWidget(nombre)
    elegir = QPushButton("📁  Elegir", fila)
    elegir.setProperty("btn_role", "secondary")
    h.addWidget(elegir)
    sw = piezas.interruptor(fila, ventana.skin)
    sw.setChecked(bool(ventana.config.get("ending_enabled", False)))
    h.addWidget(sw)
    caja.addWidget(fila)
    nota = QLabel("Al final del clip, sin sonido. Imagen: 2 s; GIF o video: lo que dure, "
                  "hasta 3 s. Se ajusta al tamaño del clip (en vertical, hasta "
                  "1080×1920). Sus segundos cuentan dentro de la duración máxima.", tarjeta)
    nota.setFont(QFont("Segoe UI", 8))
    nota.setWordWrap(True)
    nota.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    caja.addWidget(nota)
    lay.addWidget(tarjeta)

    ruta = [str(ventana.config.get("ending_archivo") or "")]

    def poner(valor):
        ruta[0] = str(valor or "")
        nombre.setText(os.path.basename(ruta[0]))
        nombre.setToolTip(ruta[0])

    def al_elegir():
        inicio = os.path.dirname(ruta[0]) if ruta[0] else ""
        elegida, _ = QFileDialog.getOpenFileName(ventana, "Elegir el Ending", inicio,
                                                 FILTRO_ENDING)
        if elegida:
            poner(os.path.normpath(elegida))
            sw.setChecked(True)

    elegir.clicked.connect(al_elegir)
    poner(ruta[0])
    ventana.registro.registrar("ending_enabled", sw, sw.isChecked, sw.setChecked)
    ventana.registro.registrar("ending_archivo", nombre, lambda: ruta[0], poner)
    ventana.registro.registrar("btn_elegir_ending", elegir)


def _memes(ventana, lay, padre):
    """Los memes de la biblioteca (pipeline/memes.py): el interruptor, cómo
    se ven y la carpeta. Los límites son fijos (decisión del usuario, 03/10)."""
    from pipeline import memes
    from shared.paths import CARPETA_MEMES
    tarjeta, caja = _tarjeta(padre, ventana.skin, "MEMES")
    principal = _switch(ventana, tarjeta, caja, "memes_enabled", "Memes de tu biblioteca", True,
                        f"cuando decís una frase que tiene meme, lo inserta · hasta "
                        f"{memes.MAXIMO} por clip, {memes.SEPARACION:.0f} s como mínimo entre "
                        f"uno y otro")
    # Debajo y corrido: depende de Memes (decisión del usuario, 06/10).
    sugeridos = _switch(ventana, tarjeta, caja, "memes_sugeridos",
                        "Memes sugeridos por YouClips", True,
                        f"propone un meme de tu biblioteca para un momento donde no dijiste "
                        f"la frase · hasta {memes.SUGERIDOS_POR_CLIP} por clip, sin esperar los "
                        f"{memes.SEPARACION:.0f} s")
    fila_sugeridos = sugeridos.parentWidget()
    fila_sugeridos.layout().setContentsMargins(24, 0, 0, 0)
    from PySide6.QtWidgets import QGraphicsOpacityEffect
    tenue = QGraphicsOpacityEffect(fila_sugeridos)
    fila_sugeridos.setGraphicsEffect(tenue)

    def segun_memes(prendido):
        # El interruptor no se dibuja distinto deshabilitado: se atenúa todo.
        fila_sugeridos.setEnabled(prendido)
        tenue.setOpacity(1.0 if prendido else 0.35)
    principal.toggled.connect(segun_memes)
    segun_memes(principal.isChecked())
    # Completa frases y etiquetas de los memes nuevos (decisión del usuario,
    # 08/10: antes era un .bat dentro de la carpeta).
    fila_buscar = QWidget(tarjeta)
    hb = QHBoxLayout(fila_buscar)
    hb.setContentsMargins(0, 4, 0, 4)
    izq = QVBoxLayout()
    izq.setSpacing(1)
    izq.addWidget(QLabel("Buscar memes nuevos", fila_buscar))
    faltan = QLabel("", fila_buscar)
    faltan.setFont(QFont("Segoe UI", 8))
    izq.addWidget(faltan)
    hb.addLayout(izq)
    hb.addStretch()
    buscar = QPushButton("🔍  Buscar", fila_buscar)
    buscar.setProperty("btn_role", "primary")
    buscar.setMinimumWidth(120)
    buscar.setToolTip("Busca los memes sin frases ni etiquetas y las crea")
    hb.addWidget(buscar)
    caja.addWidget(fila_buscar)
    combo = _combo(ventana, tarjeta, caja, "memes_estilo", "Cómo se ve", list(memes.ESTILOS),
                   memes.ESTILO_POR_DEFECTO, ancho=200)
    # «Recuadro con pausa» (lo de antes) se muestra como «Recuadro».
    combo.setCurrentText(memes.etiqueta_estilo(ventana.config))
    nota = QLabel("El meme aparece cuando decís la frase, encima del clip, que sigue "
                  "andando. Mientras suena no se escucha tu micrófono. Pantalla completa: "
                  "el meme tapa todo. Recuadro: el clip se ve alrededor. El archivo se "
                  "llama como la frase. Sus variantes y cuándo se usa cada uno van en "
                  "Memes/Datos (frases.txt y etiquetas.txt): los completa «Buscar» y se "
                  "pueden corregir a mano.", tarjeta)
    nota.setFont(QFont("Segoe UI", 8))
    nota.setWordWrap(True)
    nota.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    caja.addWidget(nota)

    fila = QWidget(tarjeta)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    cuantos = QLabel("", fila)
    h.addWidget(cuantos)
    h.addStretch()
    h.addWidget(_boton_abrir(ventana, fila, "Memes", CARPETA_MEMES,
                             "Abre la carpeta de los memes"))
    caja.addWidget(fila)
    problemas = QLabel("", tarjeta)
    problemas.setFont(QFont("Segoe UI", 8))
    problemas.setWordWrap(True)
    problemas.setStyleSheet(f"color: {ventana.skin.colores['accent_warn']};")
    caja.addWidget(problemas)

    def pintar(_i=None):
        n, frases = memes.contar()
        cuantos.setText(f"Carpeta Memes · {n} meme{'s' if n != 1 else ''}"
                        + (f", {frases} frases" if frases != n else ""))
        from pipeline import variantes_memes
        lista, total = variantes_memes.pendientes()
        color = "accent_warn" if lista else "text_secondary"
        faltan.setStyleSheet(f"color: {ventana.skin.colores[color]};")
        if not total:
            faltan.setText("la carpeta Memes está vacía")
        elif lista:
            faltan.setText(f"{total} meme{'s' if total != 1 else ''} en la carpeta · "
                           f"{len(lista)} sin frases o etiquetas")
        else:
            faltan.setText(f"{total} meme{'s' if total != 1 else ''} en la carpeta · "
                           f"todos con frases y etiquetas")
        _, lista = memes.leer_variantes()
        problemas.setText(sin_etiquetas("⚠️ En frases.txt, " + "; ".join(lista[:3])
                           + (f" (y {len(lista) - 3} más)" if len(lista) > 3 else "") + ".")
                          if lista else "")
        problemas.setVisible(bool(lista))

    pintar()
    _al_entrar(ventana, cuantos, pintar)

    def al_buscar():
        from launcher import buscar_memes
        ventana._panel_memes = buscar_memes.abrir(ventana, al_cerrar=pintar)
    buscar.clicked.connect(al_buscar)
    ventana.registro.registrar("memes_cuantos", cuantos)
    ventana.registro.registrar("memes_problemas", problemas)
    ventana.registro.registrar("memes_faltan", faltan)
    ventana.registro.registrar("btn_buscar_memes", buscar)
    lay.addWidget(tarjeta)


def _modo_prueba(ventana, tarjeta, caja):
    """Hace todo igual y no publica.

    Como el resto, vale recien al apretar Guardar. El cartel de la barra de
    titulo muestra lo guardado, no la posicion del interruptor: si lo
    prendes y no guardas, el cartel no aparece y se nota que falta.
    """
    _switch(ventana, tarjeta, caja, "modo_prueba", "Modo prueba", False,
            "hace todo igual, pero no publica: el clip va a la carpeta Prueba")


def _en_prueba(ventana, tarjeta, caja):
    """Cuánto acertó cada edición (recorte, música, subtítulos), según los
    👍/👎 que el usuario marca en el preview. Es registro: no decide nada."""
    from pipeline import sombra
    lbl = QLabel("", tarjeta)
    lbl.setFont(QFont("Segoe UI", 8))
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    caja.addWidget(lbl)

    def pintar(_i=None):
        texto = sombra.resumen()
        lbl.setText(texto)
        lbl.setVisible(bool(texto))

    pintar()
    _al_entrar(ventana, lbl, pintar)
    ventana.registro.registrar("en_prueba", lbl)


class _Juez(QObject):
    """Corre el juez en un hilo: son decenas de llamadas con espera."""
    avanza = Signal(int, int)
    listo = Signal(dict)
    falla = Signal(str)

    def __init__(self, padre):
        super().__init__(padre)
        self.corriendo = False

    def arrancar(self, videos, keys):
        self.corriendo = True
        threading.Thread(target=self._trabajo, args=(videos, keys), daemon=True).start()

    def _trabajo(self, videos, keys):
        from pipeline import juez
        try:
            r = juez.correr(videos, keys,
                            al_avanzar=lambda h, t: self._emitir(self.avanza, h, t))
        except Exception as e:
            self.corriendo = False
            self._emitir(self.falla, f"{type(e).__name__}: {e}")
            return
        self.corriendo = False
        self._emitir(self.listo, r)

    @staticmethod
    def _emitir(senal, *datos):
        try:
            senal.emit(*datos)
        except RuntimeError:
            pass     # se cerró la ventana mientras corría


def _datos_del_juez():
    """(videos publicados, vistas a 7 días) de la analítica."""
    from pipeline import analitica
    from launcher import rendimiento
    datos = analitica.leer() or {}
    videos = datos.get("videos") or {}
    vistas = rendimiento.comparables(videos, corte=datos.get("corte"))
    return videos, vistas


def _juez(ventana, tarjeta, caja):
    """El juez: Gemini puntúa los videos publicados sin ver cómo les fue, y
    se compara con las vistas reales (pipeline.juez)."""
    from pipeline import juez, claves
    fila = QHBoxLayout()
    estado = QLabel("", tarjeta)
    estado.setFont(QFont("Segoe UI", 8))
    estado.setWordWrap(True)
    estado.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    fila.addWidget(estado, 1)
    boton = QPushButton("🧑‍⚖️ Probar al juez", tarjeta)
    boton.setProperty("btn_role", "secondary")
    boton.setToolTip("Gemini mira tus Shorts publicados y predice cómo les iba a ir, "
                     "sin ver las métricas. Después se compara con lo que pasó.")
    fila.addWidget(boton)
    caja.addLayout(fila)
    trabajador = _Juez(tarjeta)

    def pintar(_i=None, extra=""):
        try:
            videos, vistas = _datos_del_juez()
        except Exception:
            videos, vistas = {}, {}
        datos = juez.leer()
        faltan = len(juez.pendientes(videos, datos))
        texto = juez.explicar(juez.comparar(vistas, datos))
        if trabajador.corriendo:
            base = "El juez está mirando tus videos…"
        elif not videos:
            base = "Juez: primero traé los datos de YouTube en PRODUCCIÓN."
        elif faltan:
            base = f"Juez: le faltan {faltan} de {len(videos)} videos."
        else:
            base = "Juez: ya puntuó todos tus videos."
        estado.setText(" ".join(t for t in (base, extra, texto) if t))
        boton.setEnabled(bool(videos) and bool(faltan) and not trabajador.corriendo
                         and bool(claves.leer("gemini")))

    def correr():
        videos, _ = _datos_del_juez()
        keys = claves.leer("gemini")
        if not keys or not videos or trabajador.corriendo:
            return
        trabajador.arrancar(videos, keys)
        ventana.log("🧑‍⚖️ El juez empezó a mirar tus videos publicados. Puede tardar: "
                    "espera entre uno y otro para no pasarse del cupo gratis.")
        pintar()

    def al_avanzar(hechos, total):
        estado.setText(f"El juez está mirando tus videos… {hechos} de {total}.")

    def al_terminar(r):
        if r.get("corte"):
            ventana.log(f"🧑‍⚖️ El juez paró ({r['corte']}): puntuó {r['hechos']}, "
                        f"quedan {r['quedan']}. Sigue desde ahí la próxima vez.")
        else:
            ventana.log(f"🧑‍⚖️ El juez terminó: puntuó {r['hechos']}.")
        pintar()

    def al_fallar(motivo):
        ventana.log(f"⚠️ El juez no pudo seguir: {motivo}")
        pintar()

    boton.clicked.connect(correr)
    trabajador.avanza.connect(al_avanzar)
    trabajador.listo.connect(al_terminar)
    trabajador.falla.connect(al_fallar)
    pintar()
    _al_entrar(ventana, estado, pintar)
    ventana.registro.registrar("juez_estado", estado)
    ventana.registro.registrar("btn_juez", boton)
    tarjeta.juez = trabajador


def _credenciales_youtube(ventana, padre, lay):
    """El boton que abre la ventana de credenciales de la API de YouTube.

    Es de una sola vez —se pega el client_secret y listo— pero sin el no hay
    manera de dejar andando la subida por API, y era lo unico que quedaba
    viviendo solo en el launcher viejo.
    """
    boton = QPushButton("Configurar credenciales de YouTube…", padre)
    # En rojo y no en gris: sin esto no hay subida por API, y es lo primero
    # que hay que hacer. Un boton secundario se lee como "opcional".
    boton.setProperty("btn_role", "danger")

    def abrir():
        try:
            from launcher.youtube_auth import YouTubeAuthWindow
            YouTubeAuthWindow(ventana).exec()
        except Exception as e:
            # La consola vive en CONTROL y este botón está en AJUSTES: un
            # mensaje allá es un mensaje que nadie lee. El cartel va acá.
            ventana.log(f"❌ No se pudo abrir la ventana de credenciales: {e}")
            QMessageBox.critical(
                ventana, "No se pudo abrir",
                f"La ventana de credenciales no llegó a abrirse.\n\n"
                f"{type(e).__name__}: {e}")

    boton.clicked.connect(abrir)
    lay.addWidget(boton)
    ventana.registro.registrar("btn_credenciales_youtube", boton)
    return boton


def _tiktok(ventana, lay, padre):
    """La sesion de TikTok, que no existia en el launcher nuevo.

    TikTok no tiene API para subir: el bot abre Chrome y sube como si fueras
    vos, con una sesion guardada en `PerfilChrome`. Sin eso, TikTok falla y no
    hay forma de enterarse desde aca.
    """
    tarjeta, caja = _tarjeta(padre, ventana.skin, "TIKTOK")

    explic = QLabel(
        "TikTok se sube con navegador, así que necesita una sesión iniciada. "
        "El botón abre un Chrome aparte, con su propio perfil. No toca tu "
        "Chrome de siempre ni tus cuentas.", tarjeta)
    explic.setFont(QFont("Segoe UI", 8))
    explic.setWordWrap(True)
    explic.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    caja.addWidget(explic)

    estado = QLabel(tarjeta)
    estado.setFont(QFont("Segoe UI", 9, QFont.Bold))
    caja.addWidget(estado)

    def pintar_estado():
        c = ventana.skin.colores
        if navegador.hay_sesion():
            estado.setText(f"Sesión guardada · {navegador.peso_sesion():.0f} MB")
            estado.setStyleSheet(f"color: {c['accent_ok']};")
        else:
            estado.setText("Sin sesión — TikTok va a fallar")
            estado.setStyleSheet(f"color: {c['accent_warn']};")

    fila = QWidget(tarjeta)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(7)

    entrar = QPushButton("Iniciar sesión en TikTok", fila)
    entrar.clicked.connect(
        lambda: navegador.iniciar_sesion(ventana, pintar_estado))
    h.addWidget(entrar, 1)

    borrar = QPushButton("Borrar sesión", fila)
    borrar.setProperty("btn_role", "danger")
    borrar.clicked.connect(
        lambda: navegador.borrar_sesion(ventana, pintar_estado))
    h.addWidget(borrar)
    caja.addWidget(fila)

    # La ruta de Chrome solo se muestra si la busqueda falla. No es una
    # eleccion: el navegador es siempre Chrome y el perfil siempre aparte, asi
    # que un boton "Elegir..." al frente prometia algo que no existe.
    aviso = QWidget(tarjeta)
    h2 = QHBoxLayout(aviso)
    h2.setContentsMargins(0, 0, 0, 0)
    texto = QLabel("No encuentro chrome.exe en este equipo.", aviso)
    texto.setFont(QFont("Segoe UI", 8))
    texto.setStyleSheet(f"color: {ventana.skin.colores['accent_warn']};")
    h2.addWidget(texto)
    h2.addStretch()
    senalar = QPushButton("Señalarlo…", aviso)
    senalar.setProperty("btn_role", "secondary")
    h2.addWidget(senalar)
    caja.addWidget(aviso)

    def revisar_chrome():
        aviso.setVisible(navegador.buscar_chrome(ventana.config) is None)

    def al_senalar():
        navegador.elegir_a_mano(ventana)
        revisar_chrome()

    senalar.clicked.connect(al_senalar)
    revisar_chrome()
    pintar_estado()

    ventana.registro.registrar("tiktok_estado", estado)
    ventana.registro.registrar("btn_tiktok_entrar", entrar)
    ventana.registro.registrar("btn_tiktok_borrar", borrar)
    ventana.registro.registrar("btn_senalar_chrome", senalar)
    ventana.registro.registrar(
        "chrome_path", texto,
        lambda: ventana.config.get("chrome_path", ""),
        lambda v: (ventana.config.__setitem__("chrome_path", v),
                   revisar_chrome())[0])

    lay.addWidget(tarjeta)


# ---------------------------------------------------------------- subtitulos

def _subtitulos(ventana, lay, padre):
    tarjeta, caja = _tarjeta(padre, ventana.skin, "SUBTÍTULOS")

    _switch(ventana, tarjeta, caja, "subtitulos_enabled", "Generar subtítulos", True)
    _switch(ventana, tarjeta, caja, "subs_solo_si_voz",
            "Solo si se detecta voz", True,
            "un clip sin hablar no se llena de subtítulos vacíos")
    _switch(ventana, tarjeta, caja, "censura_enabled",
            "Censurar palabras prohibidas", True)

    _decimal(ventana, tarjeta, caja, "subtitle_offset", "Adelanto",
             0.0, 1.0, 0.20, 0.05, "{:.2f} s",
             "aparece un toque antes de que se escuche, que es como se lee mejor")
    _decimal(ventana, tarjeta, caja, "subtitle_max_duration",
             "Máximo en pantalla", 1.0, 10.0, 4.0, 0.5, "{:.1f} s")
    fila = QWidget(tarjeta)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(QLabel("Karaoke", fila))
    h.addStretch()
    combo = QComboBox(fila)
    combo.addItems(MODOS_KARAOKE)
    combo.setCurrentText(ventana.config.get("karaoke_mode", "Palabra"))
    combo.setFixedWidth(130)
    h.addWidget(combo)
    caja.addWidget(fila)
    ventana.registro.registrar("karaoke_mode", combo,
                               combo.currentText, combo.setCurrentText)

    lay.addWidget(tarjeta)


# ----------------------------------------------------------------- audio

def _pista_audio(ventana, tarjeta, caja):
    """De qué pista sale lo que se transcribe. Estaba en SUBTÍTULOS."""
    fila2 = QWidget(tarjeta)
    h2 = QHBoxLayout(fila2)
    h2.setContentsMargins(0, 0, 0, 0)
    h2.addWidget(QLabel("Pista de audio", fila2))
    h2.addStretch()
    combo2 = QComboBox(fila2)
    combo2.addItems([e for e, _ in MODOS_PISTA])
    guardado = str(ventana.config.get("modo_pista_audio", "2"))
    combo2.setCurrentText(next((e for e, v in MODOS_PISTA if v == guardado),
                               "Solo micrófono"))
    # 130 le cortaba la «o» final a «Solo micrófono».
    combo2.setFixedWidth(160)
    h2.addWidget(combo2)
    caja.addWidget(fila2)
    ventana.registro.registrar(
        "modo_pista_audio", combo2,
        lambda: next((v for e, v in MODOS_PISTA if e == combo2.currentText()), "2"),
        lambda v: combo2.setCurrentText(
            next((e for e, v2 in MODOS_PISTA if v2 == str(v)), "Solo micrófono")))


def _audio(ventana, lay, padre):
    tarjeta, caja = _tarjeta(padre, ventana.skin, "AUDIO")
    _pista_audio(ventana, tarjeta, caja)
    # En porcentaje y no en el 0.064 del archivo: nadie regula volumen en
    # milesimas, y el numero crudo no dice nada al mirarlo.
    _decimal(ventana, tarjeta, caja, "volumen_video", "Volumen del clip",
             0.0, 2.0, 1.0, 0.05, "{:.0%}", "100% es el del video original")
    lay.addWidget(tarjeta)
    _musica(ventana, lay, padre)


def _musica(ventana, lay, padre):
    """La música la elige el tipo de clip (pipeline/edicion.py), no la
    categoría. «Sin música en Aventura» ya no se muestra: la clave queda en
    el config para el launcher viejo."""
    tarjeta, caja = _tarjeta(padre, ventana.skin, "MÚSICA")
    _switch(ventana, tarjeta, caja, "musica_enabled", "Música de fondo", True,
            "la elige el tipo de clip: reacción sin música; charla, suave; "
            "en el juego decide YouClips")
    _switch(ventana, tarjeta, caja, "musica_baja_al_hablar",
            "La música baja cuando hablás", True,
            "y vuelve a subir cuando te callás · necesita el micrófono en su pista")
    _switch(ventana, tarjeta, caja, "musica_fundido", "Entrada y salida suaves",
            True, "la música no arranca ni corta de golpe")
    # Las claves son las de siempre: intensa era la de Shooter; suave, la de
    # Charla.
    _decimal(ventana, tarjeta, caja, "volumen_musica_shooter",
             "Volumen de la música intensa", 0.0, 0.30, 0.06, 0.005, "{:.1%}")
    _decimal(ventana, tarjeta, caja, "volumen_musica_charla",
             "Volumen de la música suave", 0.0, 0.30, 0.05, 0.005, "{:.1%}")
    nota = QLabel("Si YouClips no pudo mirar el clip: shooters y battle royale "
                  "con música intensa; el resto, sin música.", tarjeta)
    nota.setFont(QFont("Segoe UI", 8))
    nota.setWordWrap(True)
    nota.setStyleSheet(f"color: {ventana.skin.colores['text_secondary']};")
    caja.addWidget(nota)
    lay.addWidget(tarjeta)


# ---------------------------------------------------------------- fuentes

def _fuentes(ventana, lay, padre):
    """Las tipografias de los subtitulos y cual se usa.

    En el archivo son pares [nombre, tamano]. Aca son una lista con su alta y
    su baja: el launcher viejo las dibujaba como casillas tildadas que al
    destildarse las borraban, que no es lo que promete una casilla.
    """
    tarjeta, caja = _tarjeta(padre, ventana.skin, "FUENTES DE LOS SUBTÍTULOS")

    lista = QListWidget(tarjeta)
    lista.setFixedHeight(96)

    combo_fija = QComboBox(tarjeta)
    combo_fija.setFixedWidth(200)

    def leer():
        return [[lista.item(i).data(Qt.UserRole)[0],
                 lista.item(i).data(Qt.UserRole)[1]]
                for i in range(lista.count())]

    def pintar(fuentes):
        lista.clear()
        for nombre, tamano in fuentes:
            item = QListWidgetItem(f"{nombre}    ·    {tamano} px", lista)
            item.setData(Qt.UserRole, (nombre, int(tamano)))
        elegida = combo_fija.currentText()
        combo_fija.clear()
        nombres = [f[0] for f in fuentes]
        combo_fija.addItems(nombres or ["Arial"])
        if elegida in nombres:
            combo_fija.setCurrentText(elegida)

    crudas = ventana.config.get("fuentes") or []
    limpias = []
    for f in crudas:
        # Una entrada mal escrita no puede dejar sin fuentes al resto.
        try:
            limpias.append([str(f[0]), int(f[1])])
        except Exception:
            continue
    pintar(limpias)
    combo_fija.setCurrentText(
        str(ventana.config.get("fuente_fija", limpias[0][0] if limpias else "Arial")))

    modo = _combo(ventana, tarjeta, caja, "fuente_modo", "Modo",
                  MODOS_FUENTE, "Rotar")

    fila_fija = QWidget(tarjeta)
    h = QHBoxLayout(fila_fija)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(QLabel("Cuál, si es fija", fila_fija))
    h.addStretch()
    h.addWidget(combo_fija)
    caja.addWidget(fila_fija)
    ventana.registro.registrar("fuente_fija", combo_fija,
                               combo_fija.currentText, combo_fija.setCurrentText)
    # Elegir una fuente es decir "quiero esta": el modo se acomoda solo, en
    # vez de dejarte eligiendo algo que el modo Rotar va a ignorar.
    combo_fija.currentTextChanged.connect(lambda _: modo.setCurrentText("Fija"))

    caja.addWidget(lista)

    alta = QWidget(tarjeta)
    h2 = QHBoxLayout(alta)
    h2.setContentsMargins(0, 0, 0, 0)
    h2.setSpacing(7)
    nombre = QLineEdit(alta)
    nombre.setPlaceholderText("Nombre de la fuente, como la ve Windows")
    h2.addWidget(nombre, 1)
    tamano = QSpinBox(alta)
    tamano.setRange(10, 300)
    tamano.setValue(80)
    tamano.setSuffix(" px")
    tamano.setFixedWidth(90)
    h2.addWidget(tamano)
    agregar = QPushButton("Agregar", alta)
    agregar.setProperty("btn_role", "secondary")
    h2.addWidget(agregar)
    quitar = QPushButton("Quitar", alta)
    quitar.setProperty("btn_role", "secondary")
    h2.addWidget(quitar)
    caja.addWidget(alta)

    def al_agregar():
        texto = nombre.text().strip()
        if not texto:
            return
        actuales = leer()
        if any(n.lower() == texto.lower() for n, _ in actuales):
            ventana.log(f"⚠️ La fuente «{texto}» ya estaba en la lista.")
            return
        actuales.append([texto, tamano.value()])
        pintar(actuales)
        nombre.clear()
        ventana.log(f"🔤 Fuente agregada: {texto} ({tamano.value()} px)")

    def al_quitar():
        i = lista.currentRow()
        if i < 0:
            return
        actuales = leer()
        fuera = actuales.pop(i)
        if not actuales:
            # Sin ninguna fuente el pipeline no tiene con que escribir.
            QMessageBox.information(
                ventana, "Hace falta al menos una",
                "Los subtítulos necesitan una tipografía. Agregá otra antes "
                "de sacar la última.")
            return
        pintar(actuales)
        ventana.log(f"🔤 Fuente quitada: {fuera[0]}")

    agregar.clicked.connect(al_agregar)
    quitar.clicked.connect(al_quitar)

    ventana.registro.registrar("fuentes", lista, leer, pintar)
    ventana.registro.registrar("btn_agregar_fuente", agregar)
    ventana.registro.registrar("btn_quitar_fuente", quitar)

    lay.addWidget(tarjeta)


# ------------------------------------------------------------- mantenimiento

NOTAS_LIMPIEZA = {
    limpieza.NADA: "No se borra nada.",
    limpieza.TEMPORALES: "Borra los archivos intermedios del render: se vuelven a crear, "
                         "no se pierde nada.",
    limpieza.SUBIDOS: "Borra los temporales y los clips de Publicados con su título, registro "
                      "y estado de subida. En YouTube y TikTok siguen publicados. Originales "
                      "no se toca.",
    limpieza.TODOS: "Borra los temporales, Publicados y las grabaciones de Originales: "
                    "esos clips ya no se pueden rehacer desde el preview.",
}


class _Limpiador(QObject):
    """Borra en un hilo: con muchos clips viejos tarda, y la ventana no se
    puede congelar."""
    listo = Signal(int, int, int)

    def arrancar(self, que, dias):
        threading.Thread(target=self._trabajo, args=(que, dias), daemon=True).start()

    def _trabajo(self, que, dias):
        try:
            r = limpieza.limpiar(que, dias)
        except Exception:
            r = (0, 0, 1)
        try:
            self.listo.emit(*r)
        except RuntimeError:
            pass     # se cerró la ventana mientras borraba


def _boton_acerca(ventana, padre):
    """«Acerca de», a la derecha de SISTEMA (14/11: adentro de
    SISTEMA no se veía). Resaltado con el acento de la skin, un brillo suave;
    no es una pestaña: abre el panel encima (launcher/acerca_de.py)."""
    from PySide6.QtWidgets import QGraphicsDropShadowEffect
    from PySide6.QtGui import QColor
    acento = QColor(ventana.skin.colores.get("accent_primary", "#1e9bff"))
    r, g, b = acento.red(), acento.green(), acento.blue()
    boton = QPushButton("ⓘ  ACERCA DE", padre)
    boton.setObjectName("btn_acerca_de")
    boton.setCursor(Qt.PointingHandCursor)
    boton.setMinimumWidth(124)
    boton.setStyleSheet(
        f"QPushButton#btn_acerca_de {{ color: rgb({r},{g},{b}); font-weight: bold;"
        f" background: rgba({r},{g},{b},0.08); border: 1px solid rgba({r},{g},{b},0.55);"
        f" border-radius: 2px; padding: 6px 14px; }}"
        f"QPushButton#btn_acerca_de:hover {{ background: rgba({r},{g},{b},0.20);"
        f" color: {ventana.skin.colores.get('text_primary', '#ffffff')}; }}")
    brillo = QGraphicsDropShadowEffect(boton)
    brillo.setColor(QColor(r, g, b, 110))
    brillo.setBlurRadius(10)
    brillo.setOffset(0, 0)
    boton.setGraphicsEffect(brillo)

    def abrir():
        from launcher import acerca_de
        acerca_de.mostrar(ventana)

    boton.clicked.connect(abrir)
    ventana.registro.registrar("btn_acerca_de", boton)
    return boton


def _mantenimiento(ventana, lay, padre):
    tarjeta, caja = _tarjeta(padre, ventana.skin, "MANTENIMIENTO")
    c = ventana.skin.colores
    combo = _combo(ventana, tarjeta, caja, "limpieza_que", "Qué borrar",
                   limpieza.OPCIONES, limpieza.NADA, ancho=200)
    dias = _numero(ventana, tarjeta, caja, "dias_limpieza",
                   "Lo que tenga más de", 1, 90, 15, " días")
    nota = QLabel(tarjeta)
    nota.setFont(QFont("Segoe UI", 8))
    nota.setWordWrap(True)
    nota.setStyleSheet(f"color: {c['text_secondary']};")
    caja.addWidget(nota)

    fila = QWidget(tarjeta)
    h = QHBoxLayout(fila)
    h.setContentsMargins(0, 4, 0, 0)
    estado = QLabel("Se hace sola una vez por día, al abrir el launcher.", fila)
    estado.setFont(QFont("Segoe UI", 8))
    estado.setStyleSheet(f"color: {c['text_secondary']};")
    h.addWidget(estado, 1)
    boton = QPushButton("Borrar ahora", fila)
    boton.setProperty("btn_role", "danger")
    boton.setMinimumWidth(130)
    h.addWidget(boton)
    caja.addWidget(fila)
    lay.addWidget(tarjeta)

    limpiador = _Limpiador(tarjeta)
    previo = [combo.currentText()]

    def pintar(_=None):
        que = combo.currentText()
        nota.setText(NOTAS_LIMPIEZA.get(que, ""))
        boton.setEnabled(que != limpieza.NADA and not getattr(limpiador, "corriendo", False))

    def al_elegir(_i):
        # Solo lo que elige la persona: volver atrás con Descartar no pregunta.
        que = combo.currentText()
        if que == limpieza.TODOS and previo[0] != limpieza.TODOS:
            def cancelar():
                combo.setCurrentText(previo[0])
            def aceptar():
                previo[0] = limpieza.TODOS
            alerta_limpieza.mostrar(ventana, dias.value(), aceptar, cancelar)
        else:
            previo[0] = que

    def borrar():
        # F5 (15/11): «Todos» borra originales al instante: se confirma.
        if combo.currentText() == limpieza.TODOS:
            from PySide6.QtWidgets import QMessageBox
            if QMessageBox.question(
                    ventana, "Borrar ahora",
                    f"Se van a borrar todos los archivos de más de {dias.value()} días, "
                    f"originales incluidos (los clips que esperan en Listos se "
                    f"salvan). No se puede deshacer.\n\n¿Borrar?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        limpiador.corriendo = True
        boton.setEnabled(False)
        estado.setText("Borrando…")
        limpiador.arrancar(combo.currentText(), dias.value())

    def terminado(cuantos, liberado, fallidos):
        limpiador.corriendo = False
        texto = limpieza.resumen(cuantos, liberado, fallidos)
        estado.setText(f"Última limpieza: {texto}.")
        ventana.log(f"🧹 Limpieza: {texto}.")
        pintar()

    combo.currentTextChanged.connect(pintar)
    combo.currentTextChanged.connect(lambda t: t != limpieza.TODOS and previo.__setitem__(0, t))
    combo.activated.connect(al_elegir)
    boton.clicked.connect(borrar)
    limpiador.listo.connect(terminado)
    ventana.registro.registrar("btn_borrar_ahora", boton)
    pintar()

    # Una vez por día, al abrir, con lo guardado. Unos segundos después: que
    # abrir el launcher no espere a que se borre nada.
    if not ventana.modo_preview and limpieza.toca_hoy(ventana.config):
        def del_dia():
            que = ventana.ajustes_guardados.get("limpieza_que", limpieza.NADA)
            if que == limpieza.NADA:
                return
            ventana.config["limpieza_ultima"] = limpieza.date.today().isoformat()
            try:
                ventana._guardar_config(ventana.config)
            except Exception:
                pass
            dias_guardados = ventana.ajustes_guardados.get("dias_limpieza", dias.value())
            limpiador.corriendo = True
            pintar()
            limpiador.arrancar(que, dias_guardados)
        QTimer.singleShot(ESPERA_LIMPIEZA_MS, tarjeta, del_dia)
