# -*- coding: utf-8 -*-
"""«Acerca de YouClips»: versión, créditos, canal, GPL, enlaces, Patreon y
licencias de terceros.

Se abre desde AJUSTES → SISTEMA → ACERCA DE. Es un panel sobre la ventana
(launcher/panel.py), con los colores de la skin.

Las licencias: YouClips usa programas de otros y tiene que decir cuáles y con
qué licencia (las GPL y LGPL lo piden). El detalle, con dónde leer cada una,
está en LICENCIAS.txt.
"""
import os
import sys

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from shared.paths import BASE_DIR, ICONO
from shared.version import (NOMBRE, VERSION, FECHA, AUTOR, PATREON, CANAL,
                            TUTORIAL, REPOSITORIO)
from launcher.panel import Panel

# (programa, licencia, para qué lo usa YouClips)
LICENCIAS = [
    ("Python", "PSF", "el lenguaje"),
    ("Qt · PySide6", "LGPL v3", "la ventana y el widget"),
    ("FFmpeg", "GPL v3", "el render (con x264)"),
    ("VLC · python-vlc", "LGPL v2.1", "el video del preview"),
    ("Selenium", "Apache 2.0", "la subida a TikTok"),
    ("Google API Client · google-auth", "Apache 2.0", "la subida a YouTube"),
    ("watchdog", "Apache 2.0", "ver los clips nuevos"),
    ("requests", "Apache 2.0", "hablar con las IA"),
    ("websocket-client", "Apache 2.0", "hablar con OBS"),
    ("truststore", "MIT", "HTTPS con antivirus"),
    ("psutil", "BSD 3", "el modo gamer"),
    ("Send2Trash", "BSD 3", "borrar a la papelera"),
]
DETALLE = os.path.join(BASE_DIR, "LICENCIAS.txt")
DESCRIPCION = ("Convierte tus grabaciones de OBS en Shorts y TikToks: recorta, subtitula, "
               "les pone música y memes, y los sube solo.")


def _abrir(destino):
    try:
        if destino.startswith("http"):
            QDesktopServices.openUrl(QUrl(destino))
        elif sys.platform == "win32":
            os.startfile(destino)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(destino))
    except Exception:
        pass


def _boton_enlace(texto, destino, padre):
    """Un botón que abre un enlace; sin enlace todavía, apagado."""
    b = QPushButton(texto, padre)
    b.setProperty("btn_role", "secondary")
    b.setCursor(Qt.PointingHandCursor)
    b.setEnabled(bool(destino))
    if not destino:
        b.setToolTip("Muy pronto")
    b.clicked.connect(lambda: _abrir(destino))
    return b


def mostrar(ventana):
    """Arma el panel y lo devuelve. Se cierra con Cerrar o con Escape."""
    c = ventana.skin.colores
    p = Panel(ventana, c["accent_primary"], 560, "velo_acerca")
    cuerpo, lay = p.cuerpo, p.lay

    cabeza = QHBoxLayout()
    cabeza.setSpacing(16)
    logo = QLabel(cuerpo)
    logo.setFixedSize(72, 72)
    logo.setAlignment(Qt.AlignCenter)
    icono = QIcon(ICONO)
    if not icono.isNull():
        logo.setPixmap(icono.pixmap(72, 72))
    else:                       # sin el .ico, las iniciales de antes
        logo.setText("YC")
        logo.setObjectName("logo")
    cabeza.addWidget(logo, 0, Qt.AlignTop)
    textos = QVBoxLayout()
    textos.setSpacing(1)
    nombre = QLabel(NOMBRE, cuerpo)
    nombre.setObjectName("grande")
    version = QLabel(f"Versión {VERSION}  ·  {FECHA}", cuerpo)
    version.setObjectName("sub")
    que_es = QLabel(DESCRIPCION, cuerpo)
    que_es.setObjectName("texto")
    que_es.setWordWrap(True)
    textos.addWidget(nombre)
    textos.addWidget(version)
    textos.addSpacing(4)
    textos.addWidget(que_es)
    cabeza.addLayout(textos, 1)
    lay.addLayout(cabeza)

    creditos = QLabel("CRÉDITOS", cuerpo)
    creditos.setObjectName("seccion")
    lay.addSpacing(2)
    lay.addWidget(creditos)
    fila_autor = QHBoxLayout()
    autor = QLabel(f"Creado por <b>{AUTOR}</b>.", cuerpo)
    autor.setObjectName("texto")
    fila_autor.addWidget(autor, 1)
    btn_canal = _boton_enlace("▶  Mi canal de YouTube", CANAL, cuerpo)
    fila_autor.addWidget(btn_canal)
    lay.addLayout(fila_autor)

    libre = QLabel("SOFTWARE LIBRE", cuerpo)
    libre.setObjectName("seccion")
    lay.addSpacing(2)
    lay.addWidget(libre)
    gpl = QLabel(f"YouClips es software libre bajo la licencia <b>GPL v3</b>: lo podés "
                 f"usar, estudiar, cambiar y compartir. "
                 f"<a href='#' style='color:{c['accent_primary']}'>Leer la licencia</a>",
                 cuerpo)
    gpl.setObjectName("texto")
    gpl.setWordWrap(True)
    gpl.linkActivated.connect(lambda _: _abrir(os.path.join(BASE_DIR, "LICENSE")))
    lay.addWidget(gpl)
    fila_enlaces = QHBoxLayout()
    btn_tutorial = _boton_enlace("📖  Video tutorial", TUTORIAL, cuerpo)
    btn_codigo = _boton_enlace("💻  Código fuente", REPOSITORIO, cuerpo)
    fila_enlaces.addWidget(btn_tutorial)
    fila_enlaces.addWidget(btn_codigo)
    fila_enlaces.addStretch()
    lay.addLayout(fila_enlaces)

    patreon = QFrame(cuerpo)
    patreon.setObjectName("patreon")
    h = QHBoxLayout(patreon)
    h.setContentsMargins(14, 10, 10, 10)
    texto = ("¿Te sirve YouClips? Podés apoyarlo en Patreon." if PATREON else
             "¿Te sirve YouClips? Muy pronto vas a poder apoyarlo en Patreon.")
    t = QLabel(texto, patreon)
    t.setObjectName("texto")
    t.setWordWrap(True)
    boton = QPushButton("❤  Apoyar en Patreon", patreon)
    boton.setObjectName("btnPatreon")
    boton.setCursor(Qt.PointingHandCursor)
    boton.setEnabled(bool(PATREON))
    boton.clicked.connect(lambda: _abrir(PATREON))
    h.addWidget(t, 1)
    h.addWidget(boton)
    lay.addWidget(patreon)

    titulo = QLabel("PROGRAMAS QUE USA YOUCLIPS", cuerpo)
    titulo.setObjectName("seccion")
    lay.addSpacing(2)
    lay.addWidget(titulo)
    lista = QScrollArea(cuerpo)
    lista.setWidgetResizable(True)
    lista.setFixedHeight(120)
    adentro = QWidget()
    adentro.setObjectName("lista")
    g = QVBoxLayout(adentro)
    g.setContentsMargins(0, 0, 8, 0)
    g.setSpacing(4)
    for programa, licencia, para in LICENCIAS:
        fila = QHBoxLayout()
        fila.setSpacing(8)
        a = QLabel(f"<b>{programa}</b>  <span style='color:{c['text_secondary']}'>· {para}</span>",
                   adentro)
        a.setObjectName("lic")
        b = QLabel(licencia, adentro)
        b.setObjectName("licTipo")
        fila.addWidget(a, 1)
        fila.addWidget(b)
        g.addLayout(fila)
    lista.setWidget(adentro)
    lay.addWidget(lista)
    enlace = QLabel(f"<a href='#' style='color:{c['accent_primary']}'>"
                    "Ver el detalle de las licencias</a>", cuerpo)
    enlace.setObjectName("enlace")
    enlace.setCursor(Qt.PointingHandCursor)
    enlace.linkActivated.connect(lambda _: _abrir(DETALLE))
    lay.addWidget(enlace)

    pie = QLabel("YouClips es gratis. Cada programa de la lista es de sus autores.", p.pie)
    pie.setObjectName("sub")
    p.lay_pie.addWidget(pie)
    p.lay_pie.addStretch()
    cerrar = p.boton("Cerrar", "primary")
    cerrar.setShortcut(Qt.Key_Escape)
    p.lay_pie.addWidget(cerrar)

    def al_cerrar():
        p.cerrar()
        if getattr(ventana, "_acerca_de", None) is p:
            ventana._acerca_de = None

    cerrar.clicked.connect(al_cerrar)
    p.boton_cerrar, p.boton_patreon, p.enlace = cerrar, boton, enlace
    p.boton_canal, p.boton_tutorial, p.boton_codigo = btn_canal, btn_tutorial, btn_codigo
    p.mostrar()
    cerrar.setFocus()
    ventana._acerca_de = p
    return p
