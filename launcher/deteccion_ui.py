# -*- coding: utf-8 -*-
"""Lo que hace el launcher con lo que ve la PC del juego.

  · Un juego de la librería al frente → se fija solo; el botón de CONTROL
    dice "🎮 DETECTADO" (texto verde, sin relleno: así lo pidió el usuario).
  · Un programa desconocido en pantalla completa → el botón dice
    "JUEGO NUEVO" (ámbar) y, al apretarlo, se pregunta si es un juego.
  · El navegador, Discord, el escritorio → nada cambia: queda el último juego.
  · Si el usuario escribe otro juego y lo fija, se respeta hasta que la otra PC
    muestre un juego distinto.
  · Sin conexión → "FIJAR DATOS" de siempre.

Cada lectura queda en el historial (pipeline/deteccion.py): con eso el bot
sabe qué juego había al grabarse cada clip.
"""
from html import escape

from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QLineEdit,
    QComboBox, QPushButton,
)

from pipeline import deteccion, claves
from launcher.vigia import Vigia

VARIABLE_PASSWORD = "OBS_WS_PASSWORD"
TEXTO_DETECTADO = "🎮 DETECTADO"
TEXTO_NUEVO = "JUEGO NUEVO"
TEXTO_FIJAR = "FIJAR DATOS"
MARCA = "/* deteccion */"


class Deteccion(QObject):
    def __init__(self, ventana, vigia=None, ruta_libreria=None,
                 ruta_historial=None, ruta_env=None, preguntar=None):
        super().__init__(ventana)
        self.v = ventana
        self.vigia = vigia or Vigia(ventana)
        self.ruta_libreria = ruta_libreria
        self.ruta_historial = ruta_historial
        self.ruta_env = ruta_env
        # Quien pregunta por un juego nuevo: las pruebas lo cambian.
        self.preguntar = preguntar or preguntar_juego_nuevo
        self.conexion = "apagada"      # apagada | ok | error
        self.modo = "manual"           # manual | detectado | nuevo
        self.exe_juego = ""            # el .exe del juego fijado solo
        self.manual = False
        self.nuevo = None              # (exe, título) esperando respuesta
        self._texto_fijar = None       # el que trae el botón (según el tema)
        self.vigia.lectura.connect(self._al_leer)
        self.vigia.estado.connect(self._al_estado)

    # ------------------------------------------------------------- arranque

    def direccion(self):
        return str(self.v.config.get("deteccion_ip", "") or "").strip()

    def password(self):
        return claves.leer_variable(VARIABLE_PASSWORD, self.ruta_env)

    def arrancar(self):
        """(Re)conecta con lo que haya guardado. Sin IP, no hace nada."""
        self.vigia.parar()
        self.conexion = "apagada"
        self._poner_modo("manual")
        if self.direccion():
            self.vigia.arrancar(self.direccion(), self.password())

    def parar(self):
        self.vigia.parar()

    # ----------------------------------------------------------- lecturas

    def _al_estado(self, estado, motivo):
        antes = self.conexion
        if estado == "ok":
            self.conexion = "ok"
            if antes != "ok":
                self.v.log(f"🔌 Conectado a la PC del juego ({self.direccion()}).")
            return
        self.conexion = "error"
        if antes == "ok":
            juego = self._entrada_texto()
            self.v.log(f"⚠️ Se cortó la conexión con la PC del juego: {motivo}. "
                       + (f"Queda fijado {juego}: si cambiás de juego, fijalo a mano."
                          if juego else "Fijá el juego a mano."))
        elif antes == "apagada":
            self.v.log(f"🔌 No me pude conectar a la PC del juego: {motivo}.")
        self.exe_juego = ""
        self.nuevo = None
        self._poner_modo("manual")

    def _al_leer(self, lectura):
        try:
            deteccion.anotar(lectura, ruta=self.ruta_historial)
        except Exception as e:
            self.v.log(f"⚠️ No se pudo anotar el historial de juegos: {e}")
        lib = deteccion.libreria(self.ruta_libreria)
        clase, exe, info = deteccion.clasificar(
            lectura, lib, deteccion.ignorados(self.ruta_libreria))
        if clase == "juego":
            if exe != self.exe_juego:
                self._fijar_detectado(exe, info)
            elif not self.manual and self.modo != "nuevo":
                self._poner_modo("detectado")
        elif clase == "nuevo" and (self.nuevo is None or self.nuevo[0] != exe):
            self.nuevo = (exe, lectura.get("titulo", ""))
            self.v.log(f"❓ En la PC del juego hay un programa en pantalla completa "
                       f"que no conozco: {exe}. Apretá «JUEGO NUEVO» para decirme "
                       f"si es un juego.")
            self._poner_modo("nuevo")

    def _fijar_detectado(self, exe, info):
        from launcher.tabs import control
        self.exe_juego = exe
        self.manual = False
        self.nuevo = None
        nombre = deteccion.preferido(info)
        categoria = control.categoria_guardada(self.v, nombre) or info["categoria"]
        control.fijar_detectado(self.v, nombre, categoria)
        otros = [n for n in info["nombres"] if n != nombre]
        self.v.log(f"🎮 Detectado: {nombre} ({exe}). Fijado solo."
                   + (f" En cada clip, YouClips elige entre {nombre} y "
                      f"{', '.join(otros)}." if otros else ""))
        self._poner_modo("detectado")

    # ------------------------------------------------------------- CONTROL

    def al_editar(self):
        """El usuario tocó el juego o la categoría: el botón vuelve a FIJAR DATOS."""
        if self.modo == "detectado":
            self._poner_modo("manual")

    def al_fijar(self):
        """El botón de CONTROL. True si ya lo resolvió (juego nuevo)."""
        if self.modo == "nuevo" and self.nuevo:
            self._resolver_nuevo()
            return True
        if self.conexion == "ok" and self.exe_juego:
            texto = self._entrada_texto()
            info = deteccion.libreria(self.ruta_libreria).get(self.exe_juego)
            if info and texto in info["nombres"]:
                # Eligió otro de los nombres de ese .exe: queda como el de
                # siempre y sigue siendo lo detectado.
                deteccion.anotar_ultimo(self.exe_juego, texto, self.ruta_libreria)
                self.manual = False
                self._poner_modo("detectado")
                return False
            self.manual = True
            self._poner_modo("manual")
        return False

    def _resolver_nuevo(self):
        exe, titulo = self.nuevo
        respuesta = self.preguntar(self.v, exe, titulo)
        if respuesta is None:
            return
        if respuesta is False:
            deteccion.ignorar(exe, self.ruta_libreria)
            self.v.log(f"🙈 {exe} no es un juego: no vuelvo a preguntar.")
            self.nuevo = None
            self._poner_modo("detectado" if self.exe_juego and not self.manual
                             else "manual")
            return
        nombre, categoria = respuesta
        deteccion.agregar(exe, [nombre], categoria, self.ruta_libreria)
        self.v.log(f"🆕 {exe} es {nombre}: queda en la librería de juegos.")
        info = deteccion.libreria(self.ruta_libreria).get(deteccion.normalizar_exe(exe))
        if info:
            self._fijar_detectado(deteccion.normalizar_exe(exe), info)

    def _entrada_texto(self):
        entrada = self.v.registro.widget("juego_entrada")
        return entrada.text().strip() if entrada is not None else ""

    def _poner_modo(self, modo):
        self.modo = modo
        boton = self.v.registro.widget("btn_fijar")
        if boton is None:
            return
        # Lo que el botón ya traía, sin la regla que pudo haberle puesto esto
        # antes: cambiar de tema le rearma la hoja, así que no se guarda.
        hoja = (boton.styleSheet() or "").split(MARCA)[0].rstrip()
        if not boton.objectName():
            boton.setObjectName("btn_fijar_contexto")
        if self._texto_fijar is None:
            self._texto_fijar = boton.text() or TEXTO_FIJAR
        c = self.v.skin.colores
        texto, color = {"detectado": (TEXTO_DETECTADO, c.get("stat_ok")),
                        "nuevo": (TEXTO_NUEVO, c.get("accent_warn"))}.get(
                            modo, (self._texto_fijar, None))
        boton.setText(texto)
        # Solo el color de la letra, encima de la hoja que el botón ya traía
        # (en los temas con plantilla es la que le deja el fondo transparente).
        if color:
            regla = f"QPushButton#{boton.objectName()} {{ color: {color}; }}"
            boton.setStyleSheet(f"{hoja}\n{MARCA}\n{regla}".strip())
        else:
            boton.setStyleSheet(hoja)


def preguntar_juego_nuevo(ventana, exe, titulo):
    """(nombre, género) si es un juego, False si no, None si cerró."""
    from launcher.tabs.control import CATEGORIAS
    d = QDialog(ventana)
    d.setWindowTitle("¿Es un juego?")
    d.setMinimumWidth(460)
    lay = QVBoxLayout(d)
    lay.setSpacing(10)
    # El .exe y el título llegan por la red: escapados, para que no puedan
    # meter etiquetas (una imagen de otra PC, por ejemplo) en el cartel.
    texto = QLabel(f"En la PC del juego está en pantalla completa <b>{escape(exe)}</b>."
                   + (f"<br>La ventana se llama «{escape(titulo)}»." if titulo else "")
                   + " ¿Es un juego?", d)
    texto.setWordWrap(True)
    lay.addWidget(texto)
    form = QFormLayout()
    nombre = QLineEdit(deteccion.nombre_sugerido(titulo, exe), d)
    categoria = QComboBox(d)
    categoria.addItems(CATEGORIAS)
    form.addRow("Nombre:", nombre)
    form.addRow("Género:", categoria)
    lay.addLayout(form)
    nota = QLabel("Si ese .exe abre más de un juego o modo, agregá los otros "
                  "nombres en AJUSTES → DETECCIÓN DEL JUEGO.", d)
    nota.setWordWrap(True)
    lay.addWidget(nota)
    fila = QHBoxLayout()
    fila.addStretch()
    no = QPushButton("No, ignorarlo siempre", d)
    no.setProperty("btn_role", "secondary")
    si = QPushButton("Sí, es un juego", d)
    fila.addWidget(no)
    fila.addWidget(si)
    lay.addLayout(fila)
    eleccion = {}
    no.clicked.connect(lambda: (eleccion.update(r=False), d.accept()))
    si.clicked.connect(lambda: (eleccion.update(r=True), d.accept()))
    d.exec()
    if "r" not in eleccion:
        return None
    if not eleccion["r"]:
        return False
    if not nombre.text().strip():
        return None
    return nombre.text().strip(), categoria.currentText()
