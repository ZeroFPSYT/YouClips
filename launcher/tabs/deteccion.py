# -*- coding: utf-8 -*-
"""AJUSTES → DETECCIÓN DEL JUEGO.

La IP de la PC donde se juega (entra en Guardar, como cualquier ajuste), la
contraseña del WebSocket de OBS (va al .env, como las keys: nunca al
config.json), el botón Probar, y la librería de juegos por programa: qué
.exe es qué juego, con uno o más nombres.
"""
import os
from html import escape

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QFont, QDesktopServices
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QComboBox, QMessageBox,
)

from shared.paths import BASE_DIR
from pipeline import deteccion, claves
from launcher.tabs import piezas
from launcher.deteccion_ui import VARIABLE_PASSWORD

CARPETA_SCRIPT = os.path.join(BASE_DIR, "obs")

PASOS = """<b>En la PC donde jugás</b> (una sola vez):<br><br>
1. En OBS: <i>Herramientas → Scripts</i> → botón <b>+</b> → elegí
<b>youclips_juego.lua</b> (el botón «Abrir el script para OBS» te muestra
dónde está; copialo a esa PC).<br>
2. En OBS: <i>Herramientas → Configuración del servidor WebSocket</i> →
<b>Habilitar servidor WebSocket</b>, con autenticación. Copiá la contraseña.<br>
3. La primera vez que YouClips se conecte, Windows puede preguntar si deja
pasar a OBS por el firewall: decí que sí (red privada).<br><br>
<b>Acá</b>: poné la IP de esa PC (en esa PC: <i>Configuración → Red →
Propiedades</i>, «Dirección IPv4») y la contraseña, apretá Probar y después
Guardar.<br><br>
Si jugás en esta misma PC, la IP es <b>127.0.0.1</b>."""


def _etiqueta(texto, padre, color=None, tam=9, negrita=False):
    lbl = QLabel(texto, padre)
    fuente = QFont("Segoe UI", tam)
    fuente.setBold(negrita)
    lbl.setFont(fuente)
    lbl.setWordWrap(True)
    if color:
        lbl.setStyleSheet(f"color: {color};")
    return lbl


def construir_seccion(ventana, lay, padre, ruta_libreria=None, ruta_env=None,
                      vigia=None, registrar=True):
    c = ventana.skin.colores
    tarjeta, caja = piezas.tarjeta(padre, ventana.skin)
    titulo = QLabel("DETECCIÓN DEL JUEGO", tarjeta)
    titulo.setFont(QFont("Segoe UI", 8, QFont.Bold))
    caja.addWidget(titulo)
    caja.addWidget(_etiqueta(
        "Mira por OBS qué juego está abierto en la PC donde jugás y lo fija "
        "solo. Si jugás en esta misma PC, poné 127.0.0.1.", tarjeta,
        c["text_secondary"]))

    # ------------------------------------------------------ conexión
    fila = QHBoxLayout()
    fila.addWidget(_etiqueta("IP", tarjeta, c["text_secondary"]))
    ip = QLineEdit(tarjeta)
    ip.setPlaceholderText("IP de la PC del juego")
    ip.setText(str(ventana.config.get("deteccion_ip", "") or ""))
    ip.setFixedWidth(170)
    fila.addWidget(ip)
    fila.addWidget(_etiqueta("Contraseña", tarjeta, c["text_secondary"]))
    password = QLineEdit(tarjeta)
    password.setEchoMode(QLineEdit.Password)
    password.setPlaceholderText("Contraseña del WebSocket de OBS")
    password.setText(claves.leer_variable(VARIABLE_PASSWORD, ruta_env))
    fila.addWidget(password, 1)
    probar = QPushButton("Probar", tarjeta)
    probar.setMinimumWidth(110)
    fila.addWidget(probar)
    caja.addLayout(fila)

    estado = _etiqueta("", tarjeta)
    estado.setTextFormat(Qt.RichText)
    caja.addWidget(estado)

    botones = QHBoxLayout()
    abrir = QPushButton("Abrir el script para OBS", tarjeta)
    abrir.setProperty("btn_role", "secondary")
    ayuda = QPushButton("Cómo instalarlo", tarjeta)
    ayuda.setProperty("btn_role", "secondary")
    botones.addWidget(abrir)
    botones.addWidget(ayuda)
    botones.addStretch()
    caja.addLayout(botones)

    # ------------------------------------------------------ librería
    sub = QLabel("JUEGOS POR PROGRAMA", tarjeta)
    sub.setFont(QFont("Segoe UI", 8, QFont.Bold))
    sub.setStyleSheet(f"color: {c['text_secondary']}; margin-top: 6px;")
    caja.addWidget(sub)
    lista = QWidget(tarjeta)
    lista_lay = QVBoxLayout(lista)
    lista_lay.setContentsMargins(0, 0, 0, 0)
    lista_lay.setSpacing(2)
    caja.addWidget(lista)

    alta = QHBoxLayout()
    exe = QLineEdit(tarjeta)
    exe.setPlaceholderText("programa.exe")
    exe.setFixedWidth(250)
    nombres = QLineEdit(tarjeta)
    nombres.setPlaceholderText("Nombres del juego, separados por coma (si abre más de uno)")
    categoria = QComboBox(tarjeta)
    categoria.addItems(list(deteccion.CATEGORIAS))
    categoria.setFixedWidth(130)
    agregar = QPushButton("Agregar", tarjeta)
    agregar.setMinimumWidth(110)
    alta.addWidget(exe)
    alta.addWidget(nombres, 1)
    alta.addWidget(categoria)
    alta.addWidget(agregar)
    caja.addLayout(alta)

    aviso = _etiqueta("", tarjeta, c.get("accent_warn"))
    aviso.hide()
    caja.addWidget(aviso)

    ignorados = QWidget(tarjeta)
    ign_lay = QHBoxLayout(ignorados)
    ign_lay.setContentsMargins(0, 0, 0, 0)
    ign_lay.setSpacing(6)
    caja.addWidget(ignorados)
    lay.addWidget(tarjeta)

    # ------------------------------------------------------ dibujo

    def poner_estado(color, texto):
        estado.setText(f"<span style='color:{color}'>●</span> {texto}")

    def avisar(texto):
        aviso.setText(texto)
        aviso.setVisible(bool(texto))

    def vaciar(layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()

    def pintar():
        vaciar(lista_lay)
        lib = deteccion.libreria(ruta_libreria)
        orden = sorted(lib, key=lambda e: (lib[e]["de_fabrica"], e))
        for nombre_exe in orden:
            info = lib[nombre_exe]
            w = QWidget(lista)
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 1, 0, 1)
            e = _etiqueta(nombre_exe, w, c["text_primary"], negrita=True)
            e.setWordWrap(False)
            e.setFixedWidth(250)
            h.addWidget(e)
            h.addWidget(_etiqueta("→ " + " · ".join(info["nombres"])
                                  + f"   ({info['categoria']})", w,
                                  c["text_secondary"]), 1)
            if info["de_fabrica"]:
                h.addWidget(_etiqueta("de fábrica", w, c["text_secondary"], tam=8))
            quitar = QPushButton("✕", w)
            quitar.setProperty("btn_role", "secondary")
            quitar.setFixedHeight(26)
            quitar.setToolTip(f"Sacar {nombre_exe} de la librería")
            quitar.clicked.connect(lambda _=False, x=nombre_exe: sacar(x))
            h.addWidget(quitar)
            lista_lay.addWidget(w)

        vaciar(ign_lay)
        propios = deteccion.ignorados(ruta_libreria)
        if propios:
            ign_lay.addWidget(_etiqueta("Ignorados:", ignorados, c["text_secondary"], tam=8))
            for x in propios:
                b = QPushButton(f"{x} ✕", ignorados)
                b.setProperty("btn_role", "secondary")
                b.setFixedHeight(24)
                b.setToolTip("Dejar de ignorarlo: si vuelve a aparecer, se pregunta")
                b.clicked.connect(lambda _=False, y=x: (
                    deteccion.dejar_de_ignorar(y, ruta_libreria), pintar()))
                ign_lay.addWidget(b)
        ign_lay.addWidget(_etiqueta(
            "El navegador, Discord, OBS y otros programas comunes se ignoran siempre.",
            ignorados, c["text_secondary"], tam=8), 1)

    def sacar(nombre_exe):
        deteccion.quitar(nombre_exe, ruta_libreria)
        ventana.log(f"🗑️ {nombre_exe} ya no se detecta como juego.")
        pintar()

    def al_agregar():
        programa = exe.text().strip()
        if programa and not programa.lower().endswith(".exe"):
            programa += ".exe"
        lista_nombres = [n.strip() for n in nombres.text().split(",") if n.strip()]
        if not programa or not lista_nombres:
            avisar("Poné el .exe y al menos un nombre.")
            return
        deteccion.agregar(programa, lista_nombres, categoria.currentText(), ruta_libreria)
        ventana.log(f"🆕 {deteccion.normalizar_exe(programa)} → {', '.join(lista_nombres)}.")
        exe.clear()
        nombres.clear()
        avisar("")
        pintar()

    # ------------------------------------------------------ probar

    vigia_propio = vigia
    if vigia_propio is None:
        det = getattr(ventana, "deteccion", None)
        if det is not None:
            vigia_propio = det.vigia
        else:
            from launcher.vigia import Vigia
            vigia_propio = Vigia(tarjeta)

    def describir(lectura):
        if not lectura.get("exe"):
            return ""
        lib = deteccion.libreria(ruta_libreria)
        clase, nombre_exe, info = deteccion.clasificar(
            lectura, lib, deteccion.ignorados(ruta_libreria))
        # Lo que llega por la red entra a un texto con formato: va escapado.
        texto = f" · ahora al frente: <b>{escape(nombre_exe)}</b>"
        if clase == "juego":
            texto += f" → {escape(str(deteccion.preferido(info)))}"
        return texto

    def al_probar():
        # La contraseña se guarda al probarla, como una key al agregarla.
        claves.escribir_variable(VARIABLE_PASSWORD, password.text().strip(), ruta_env)
        poner_estado(c["accent_primary"], "Probando…")
        probar.setEnabled(False)
        vigia_propio.probar(ip.text().strip(), password.text().strip())

    def al_probado(funciona, motivo, lectura):
        probar.setEnabled(True)
        if not funciona:
            poner_estado(c["accent_danger"], escape(motivo))
            ventana.log(f"🔌 La prueba con la PC del juego falló: {motivo}.")
            return
        guardada = str(ventana.config.get("deteccion_ip", "") or "").strip()
        falta = "" if ip.text().strip() == guardada else " · <b>Apretá Guardar</b> para usar esta IP"
        poner_estado(c["stat_ok"], "Conectado · el script de OBS responde"
                     + describir(lectura) + falta)
        ventana.log(f"🔌 La PC del juego responde ({ip.text().strip()}).")
        # Con la IP ya guardada, se reconecta ahora con la contraseña nueva.
        det = getattr(ventana, "deteccion", None)
        if det is not None and not falta:
            det.arrancar()

    def al_estado(que, motivo):
        if que == "ok":
            poner_estado(c["stat_ok"], "Conectado · el script de OBS responde")
        else:
            poner_estado(c["accent_danger"], escape(motivo))

    def al_leer(lectura):
        poner_estado(c["stat_ok"], "Conectado · el script de OBS responde"
                     + describir(lectura))

    def abrir_carpeta():
        QDesktopServices.openUrl(QUrl.fromLocalFile(CARPETA_SCRIPT))

    def mostrar_pasos():
        caja_pasos = QMessageBox(ventana)
        caja_pasos.setWindowTitle("Cómo instalar la detección del juego")
        caja_pasos.setTextFormat(Qt.RichText)
        caja_pasos.setText(PASOS)
        caja_pasos.exec()

    probar.clicked.connect(al_probar)
    vigia_propio.probado.connect(al_probado)
    vigia_propio.estado.connect(al_estado)
    vigia_propio.lectura.connect(al_leer)
    agregar.clicked.connect(al_agregar)
    nombres.returnPressed.connect(al_agregar)
    abrir.clicked.connect(abrir_carpeta)
    ayuda.clicked.connect(mostrar_pasos)

    if ip.text().strip():
        poner_estado(c["accent_primary"], "Conectando…")
    else:
        poner_estado(c["accent_primary"],
                     "Sin configurar: el juego se fija a mano, como siempre.")
    pintar()

    if registrar:
        ventana.registro.registrar(
            "deteccion_ip", ip, leer=lambda: ip.text().strip(),
            escribir=lambda v: ip.setText(str(v or "")))
        ventana.registro.registrar("deteccion", tarjeta)
        ventana.registro.registrar("btn_probar_obs", probar)

    tarjeta.pintar = pintar
    tarjeta.ip = ip
    tarjeta.password = password
    tarjeta.estado = estado
    tarjeta.probar = probar
    tarjeta.exe = exe
    tarjeta.nombres = nombres
    tarjeta.categoria = categoria
    tarjeta.agregar = agregar
    tarjeta.lista = lista
    tarjeta.aviso = aviso
    tarjeta.ignorados = ignorados
    return tarjeta
