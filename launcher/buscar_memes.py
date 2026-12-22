# -*- coding: utf-8 -*-
"""«Buscar memes nuevos» (AJUSTES → EDITOR → MEMES), decisión del usuario (08/10).

Un panel dentro de la ventana, con los colores de la skin, en cuatro pasos:
  · Buscando: la lupa se mueve dentro del círculo mientras se revisa la carpeta;
  · Encontré N: cuáles faltan, y si se rehacen también los otros;
  · Memes procesados X de N: uno por uno, en un hilo aparte; Detener para
    después del meme que está haciendo (lo hecho ya quedó guardado);
  · Listo: qué quedó de cada uno, con «reintentar» para los que fallaron.

El trabajo de verdad está en pipeline/variantes_memes.py.
"""
import math
import os
import threading

from PySide6.QtCore import Qt, QObject, QEvent, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

# Lo mínimo que se ve «Buscando…»: revisar la carpeta es instantáneo y, sin
# esto, el paso pasaba sin que se llegara a leer.
BUSCANDO_MS = 900
CADA_MS = 40


def _rgba(hexa, alfa):
    c = QColor(hexa)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alfa})"


def _hoja(c):
    return f"""
      #caja {{ background: {c['bg_secondary']}; border: 1px solid {c['border']};
               border-top: 3px solid {c['accent_primary']}; border-radius: 10px; }}
      #caja QLabel {{ background: transparent; border: none; }}
      QLabel#titulo {{ color: {c['text_primary']}; font-size: 16px; font-weight: bold; }}
      QLabel#sub {{ color: {c['text_secondary']}; font-size: 11px; }}
      QLabel#icono {{ background: {_rgba(c['accent_primary'], 40)};
                      border: 1px solid {_rgba(c['accent_primary'], 120)}; border-radius: 22px;
                      color: {c['accent_primary']}; font-size: 20px; }}
      QLabel#lupa {{ color: {c['accent_primary']}; font-size: 20px; }}
      #lista, #listaCuerpo {{ background: transparent; border: none; }}
      #fila {{ background: {c['bg_tertiary']}; border: 1px solid {c['border']}; border-radius: 6px; }}
      QLabel#nombre {{ color: {c['text_primary']}; font-weight: bold; }}
      QLabel#desc {{ color: {c['text_secondary']}; font-size: 11px; }}
      QLabel#ok {{ color: {c['accent_ok']}; font-weight: bold; }}
      QLabel#espera {{ color: {c['text_secondary']}; }}
      QLabel#ahora {{ color: {c['accent_primary']}; font-weight: bold; }}
      QLabel#mal {{ color: {c['accent_warn']}; font-weight: bold; }}
      QLabel#chipNuevo {{ color: {c['text_on_accent']}; background: {c['accent_primary']};
                          border-radius: 9px; padding: 1px 8px; font-size: 10px; font-weight: bold; }}
      QLabel#chipAviso {{ color: {c['text_on_accent']}; background: {c['accent_warn']};
                          border-radius: 9px; padding: 1px 8px; font-size: 10px; font-weight: bold; }}
      QPushButton#reintentar {{ color: {c['text_on_accent']}; background: {c['accent_warn']};
                                border: none; border-radius: 9px; padding: 2px 10px;
                                font-size: 10px; font-weight: bold; min-height: 0; }}
      QPushButton#reintentar:disabled {{ background: {c['border']}; }}
      QLabel#nota {{ color: {c['text_primary']}; background: {_rgba(c['accent_primary'], 22)};
                     border-left: 3px solid {c['accent_primary']}; border-radius: 4px;
                     padding: 8px 10px; font-size: 11px; }}
      QLabel#notaAviso {{ color: {c['text_primary']}; background: {_rgba(c['accent_warn'], 22)};
                          border-left: 3px solid {c['accent_warn']}; border-radius: 4px;
                          padding: 8px 10px; font-size: 11px; }}
      #pie {{ background: {c['bg_primary']}; border-top: 1px solid {c['border']};
              border-bottom-left-radius: 10px; border-bottom-right-radius: 10px; }}
      QProgressBar {{ background: {c['bg_tertiary']}; border: none; border-radius: 4px; }}
      QProgressBar::chunk {{ background: {c['accent_primary']}; border-radius: 4px; }}
    """


def _s(n, uno="", varios="s"):
    return uno if n == 1 else varios


def describir(hecho):
    """La línea de un meme ya hecho: sus etiquetas y cuántas frases."""
    partes = []
    if hecho.get("etiquetas"):
        partes.append(hecho["etiquetas"])
    n = len(hecho.get("variantes") or [])
    if n:
        partes.append(f"{n} frase{_s(n)}")
    return " · ".join(partes) or "Ya estaba completo"


def que_falta(pendiente):
    if pendiente["falta_frases"] and pendiente["faltan_etiquetas"]:
        return "Sin frases ni etiquetas", "nuevo", "chipNuevo"
    if pendiente["faltan_etiquetas"]:
        return "Tiene frases; le faltan las etiquetas", "sin etiquetas", "chipAviso"
    return "Tiene etiquetas; le faltan las frases", "sin frases", "chipAviso"


class _Seguir(QObject):
    """Mantiene el velo del tamaño de la ventana si se agranda o achica."""

    def __init__(self, panel):
        super().__init__(panel.velo)
        self.panel = panel

    def eventFilter(self, obj, evento):
        if evento.type() == QEvent.Resize:
            self.panel.velo.setGeometry(obj.rect())
            self.panel.centrar()
        return False


class _Fila(QFrame):
    """Un meme en la lista: la marca (✓ ● ○ ⚠), el nombre, el detalle y un chip."""

    def __init__(self, padre, nombre):
        super().__init__(padre)
        self.setObjectName("fila")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 7, 12, 7)
        h.setSpacing(10)
        self.marca = QLabel("", self)
        self.marca.setFixedWidth(18)
        h.addWidget(self.marca)
        col = QVBoxLayout()
        col.setSpacing(0)
        n = QLabel(nombre, self)
        n.setObjectName("nombre")
        col.addWidget(n)
        self.desc = QLabel("", self)
        self.desc.setObjectName("desc")
        self.desc.setWordWrap(True)
        col.addWidget(self.desc)
        h.addLayout(col, 1)
        self.chip = QLabel("", self)
        h.addWidget(self.chip, 0, Qt.AlignVCenter)
        self.boton = None

    def poner(self, marca, estilo, desc, chip="", estilo_chip="chipNuevo"):
        self.marca.setText(marca)
        self.marca.setObjectName(estilo)
        self.marca.style().unpolish(self.marca)
        self.marca.style().polish(self.marca)
        self.desc.setText(desc)
        self.desc.setVisible(bool(desc))
        # Uno nuevo, con su nombre desde el principio: re-pulir uno ya
        # mostrado le cambia el color pero no el relleno.
        h = self.layout()
        lugar = h.indexOf(self.chip)
        self.chip.hide()
        self.chip.deleteLater()
        self.chip = QLabel(chip, self)
        self.chip.setObjectName(estilo_chip)
        h.insertWidget(lugar, self.chip, 0, Qt.AlignVCenter)
        self.chip.setVisible(bool(chip))


class _Avisos(QObject):
    """Del hilo que trabaja a la ventana."""
    empezo = Signal(int)
    termino = Signal(int, dict)
    fin = Signal()


def _en_hilo(trabajo):
    threading.Thread(target=trabajo, daemon=True).start()


class PanelMemes:
    """El panel entero. `al_cerrar` se llama al cerrarlo (AJUSTES repinta)."""

    def __init__(self, ventana, carpeta=None, keys=None, al_cerrar=None,
                 _consultar=None, _hilo=None, _abrir=None, buscando_ms=BUSCANDO_MS):
        from pipeline import memes
        self.ventana = ventana
        self.c = ventana.skin.colores
        self.carpeta = carpeta or memes.CARPETA_MEMES
        if keys is None:
            from pipeline import claves
            keys = claves.leer("gemini")
        self.keys = keys
        self.al_cerrar = al_cerrar or (lambda: None)
        self._consultar = _consultar
        self._hilo = _hilo or _en_hilo
        self._abrir = _abrir
        self.estado = ""
        self.detener = False
        self.trabajando = False
        self.hechos = {}
        self.filas = []
        self.timers = []

        self.velo = QFrame(ventana)
        self.velo.setObjectName("velo_memes")
        self.velo.setStyleSheet("#velo_memes { background: rgba(0,0,0,150); }")
        self.velo.setGeometry(ventana.rect())
        self.caja = QFrame(self.velo)
        self.caja.setObjectName("caja")
        self.caja.setFixedWidth(560)
        self.caja.setStyleSheet(_hoja(self.c))
        v = QVBoxLayout(self.caja)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        # Sin padre: si se cierra el panel con un meme a mitad, el hilo
        # todavía avisa cuando termina, y no puede encontrarlo borrado.
        self.avisos = _Avisos()
        self.avisos.empezo.connect(self._empezo)
        self.avisos.termino.connect(self._termino)
        self.avisos.fin.connect(self._fin)
        self.seguir = _Seguir(self)
        ventana.installEventFilter(self.seguir)
        self.velo.show()
        self.velo.raise_()
        self._buscando(buscando_ms)

    # ------------------------------------------------------------ armado

    def _parar_timers(self):
        for t in self.timers:
            t.stop()
        self.timers = []

    def _armar(self, estado, icono, titulo, sub, botones):
        """Vacía la caja y la arma de nuevo. Devuelve el layout del cuerpo
        para sumarle cosas, y los botones por texto en self.botones."""
        self._parar_timers()
        self.estado = estado
        lay = self.caja.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.filas = []
        cuerpo = QWidget(self.caja)
        b = QVBoxLayout(cuerpo)
        b.setContentsMargins(24, 20, 24, 18)
        b.setSpacing(10)
        cabeza = QHBoxLayout()
        cabeza.setSpacing(14)
        self.icono = QLabel(icono, cuerpo)
        self.icono.setObjectName("icono")
        self.icono.setFixedSize(44, 44)
        self.icono.setAlignment(Qt.AlignCenter)
        cabeza.addWidget(self.icono, 0, Qt.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        self.titulo = QLabel(titulo, cuerpo)
        self.titulo.setObjectName("titulo")
        self.sub = QLabel(sub, cuerpo)
        self.sub.setObjectName("sub")
        self.sub.setWordWrap(True)
        textos.addWidget(self.titulo)
        textos.addWidget(self.sub)
        cabeza.addLayout(textos, 1)
        b.addLayout(cabeza)
        lay.addWidget(cuerpo)
        pie = QFrame(self.caja)
        pie.setObjectName("pie")
        p = QHBoxLayout(pie)
        p.setContentsMargins(24, 12, 24, 12)
        p.setSpacing(10)
        p.addStretch()
        self.botones = {}
        for texto, rol, ancho, fn in botones:
            boton = QPushButton(texto, pie)
            boton.setProperty("btn_role", rol)
            boton.setMinimumWidth(ancho)
            boton.clicked.connect(fn)
            p.addWidget(boton)
            self.botones[texto] = boton
        if botones:
            # Escape hace lo del primero (Cancelar, Detener o Cerrar).
            self.botones[botones[0][0]].setShortcut(Qt.Key_Escape)
        lay.addWidget(pie)
        self._partes = (cuerpo, pie)
        return cuerpo, b

    def _lista(self, cuerpo, b, nombres):
        """Las filas, con barra si son muchas para la ventana."""
        lista = QScrollArea(cuerpo)
        lista.setObjectName("lista")
        lista.setWidgetResizable(True)
        lista.setFrameShape(QFrame.NoFrame)
        lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        adentro = QWidget()
        adentro.setObjectName("listaCuerpo")
        v = QVBoxLayout(adentro)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        for nombre in nombres:
            fila = _Fila(adentro, nombre)
            v.addWidget(fila)
            self.filas.append(fila)
        lista.setWidget(adentro)
        lista.viewport().setAutoFillBackground(False)
        self._lista_widget = lista
        b.addWidget(lista)
        return lista

    def _ajustar_lista(self):
        lista = getattr(self, "_lista_widget", None)
        if lista is None:
            return
        try:
            adentro = lista.widget()
            # Lo que deja libre la ventana, con lugar para la cabeza, la nota y el pie.
            libre = max(120, self.velo.height() - 400)
            lista.setFixedHeight(min(adentro.sizeHint().height() + 2, libre))
        except RuntimeError:
            pass

    def centrar(self):
        # Lo que se suma a una ventana visible se muestra recién en la vuelta
        # siguiente, y lo oculto no cuenta al medir: la caja quedaba vacía.
        for parte in getattr(self, "_partes", ()):
            parte.show()
        self._ajustar_lista()
        self.caja.adjustSize()
        self.caja.move((self.velo.width() - self.caja.width()) // 2,
                       (self.velo.height() - self.caja.height()) // 2)

    def _nota(self, cuerpo, b, texto, aviso=False):
        nota = QLabel(texto, cuerpo)
        nota.setObjectName("notaAviso" if aviso else "nota")
        nota.setWordWrap(True)
        b.addWidget(nota)
        return nota

    def _barra(self, cuerpo, b, maximo, valor):
        barra = QProgressBar(cuerpo)
        barra.setRange(0, maximo)
        barra.setValue(valor)
        barra.setTextVisible(False)
        barra.setFixedHeight(8)
        b.addWidget(barra)
        return barra

    def _cada(self, ms, fn):
        t = QTimer(self.velo)
        t.timeout.connect(fn)
        t.start(ms)
        self.timers.append(t)
        return t

    # ------------------------------------------------------------ pasos

    def _buscando(self, ms):
        cuerpo, b = self._armar("buscando", "", "Buscando memes nuevos…",
                                "Revisando la carpeta Memes",
                                [("Cancelar", "secondary", 110, self.cerrar)])
        self.barra = self._barra(cuerpo, b, 100, 0)
        # La lupa da vueltas chiquitas adentro del círculo.
        lupa = QLabel("🔍", self.icono)
        lupa.setObjectName("lupa")
        lupa.setFixedSize(30, 30)
        lupa.setAlignment(Qt.AlignCenter)
        lupa.move(7, 7)
        self.lupa = lupa
        paso = [0]
        total = max(1, ms // CADA_MS)

        def mover():
            paso[0] += 1
            angulo = paso[0] * 0.35
            lupa.move(7 + round(3 * math.cos(angulo)), 7 + round(3 * math.sin(angulo)))
            self.barra.setValue(min(100, paso[0] * 100 // total))
        self._cada(CADA_MS, mover)
        self.centrar()
        from pipeline import variantes_memes
        self.lista, self.total = variantes_memes.pendientes(self.carpeta,
                                                            etiquetas=bool(self.keys))
        if ms <= 0:
            self._encontrados()
        else:
            QTimer.singleShot(ms, self._encontrados_si_sigue)

    def _encontrados_si_sigue(self):
        if self.estado == "buscando":
            self._encontrados()

    def _encontrados(self):
        from pipeline import memes
        n, total = len(self.lista), self.total
        otros = total - n
        if not total:
            cuerpo, b = self._armar(
                "vacio", "🔍", "No hay memes en la carpeta",
                "Poné los videos en la carpeta Memes: el nombre del archivo es la frase.",
                [("Cerrar", "primary", 110, self.cerrar),
                 ("📁  Abrir carpeta", "secondary", 150, lambda: self._abrir_carpeta(self.carpeta))])
            self.centrar()
            return
        if not n:
            cuerpo, b = self._armar(
                "al_dia", "✓",
                "Todos los memes están completos" if self.keys else "Todos los memes tienen frases",
                f"{total} en la carpeta · todos tienen frases"
                + (" y etiquetas" if self.keys else ""),
                [("Cerrar", "primary", 110, self.cerrar),
                 ("Rehacer todos", "secondary", 140, lambda: self._empezar(True))])
            self._nota(cuerpo, b, "Rehacer todos pisa lo que corregiste a mano en frases.txt y "
                                  "etiquetas.txt (antes guarda una copia).", aviso=True)
            self._nota_sin_key(cuerpo, b)
            self.centrar()
            return
        cuerpo, b = self._armar(
            "encontrados", "🔍", f"Encontré {n} meme{_s(n)} para completar",
            f"{total} en la carpeta · {otros} ya tiene{_s(otros, '', 'n')} frases y etiquetas",
            [("Cancelar", "secondary", 110, self.cerrar),
             ("✨  Crear frases y etiquetas", "primary", 220,
              lambda: self._empezar(bool(self.rehacer and self.rehacer.isChecked())))])
        self._lista(cuerpo, b, [memes.nombre_limpio(p["archivo"]) for p in self.lista])
        for fila, p in zip(self.filas, self.lista):
            desc, chip, estilo = que_falta(p)
            fila.poner("🎬", "espera", desc, chip, estilo)
        self.rehacer = None
        if otros:
            from launcher.tabs import piezas
            fila = QWidget(cuerpo)
            h = QHBoxLayout(fila)
            h.setContentsMargins(2, 4, 2, 0)
            col = QVBoxLayout()
            col.setSpacing(0)
            texto = QLabel(f"Rehacer también {'el otro' if otros == 1 else f'los otros {otros}'}",
                           fila)
            texto.setObjectName("nombre")
            desc = QLabel("Pisa lo que corregiste a mano (guarda una copia antes)", fila)
            desc.setObjectName("desc")
            col.addWidget(texto)
            col.addWidget(desc)
            h.addLayout(col, 1)
            self.rehacer = piezas.interruptor(fila, self.ventana.skin)
            self.rehacer.setChecked(False)
            h.addWidget(self.rehacer)
            b.addWidget(fila)
        if self.keys:
            self._nota(cuerpo, b, "YouClips mira y escucha cada meme, busca en internet cómo se "
                                  "usa hoy y escribe sus frases (también en otro orden) y sus "
                                  "etiquetas. Tarda unos segundos por meme.")
        self._nota_sin_key(cuerpo, b)
        self.centrar()

    def _nota_sin_key(self, cuerpo, b):
        if not self.keys:
            self._nota(cuerpo, b, "YouClips no puede mirar los memes: falta la key en "
                                  "AJUSTES → IA. Se crean solo las frases básicas, sin "
                                  "etiquetas.", aviso=True)

    def _empezar(self, todos):
        from pipeline import memes, variantes_memes
        if todos:
            self.lista, self.total = variantes_memes.pendientes(self.carpeta, todos=True,
                                                                etiquetas=bool(self.keys))
            try:
                variantes_memes.respaldar(self.carpeta)
            except OSError as e:
                self.ventana.log(f"⚠️ Memes: no se pudo guardar la copia ({e}). No rehago nada.")
                self.cerrar()
                return
        n = len(self.lista)
        cuerpo, b = self._armar("procesando", "✨", f"Memes procesados 0 de {n}",
                                "No cierres YouClips mientras termina",
                                [("Detener", "secondary", 110, self._detener)])
        self.barra = self._barra(cuerpo, b, n, 0)
        self._lista(cuerpo, b, [memes.nombre_limpio(p["archivo"]) for p in self.lista])
        for fila in self.filas:
            fila.poner("○", "espera", "En espera")
        # El ✨ late mientras trabaja.
        efecto = QGraphicsOpacityEffect(self.icono)
        self.icono.setGraphicsEffect(efecto)
        fase = [0.0]

        def latir():
            fase[0] += 0.18
            efecto.setOpacity(0.7 + 0.3 * math.cos(fase[0]))
        self._cada(CADA_MS * 2, latir)
        self.centrar()
        self._correr(list(range(n)))

    def _correr(self, indices):
        """Procesa esos memes, uno por uno, en otro hilo."""
        from pipeline import variantes_memes
        self.detener = False
        self.trabajando = True
        lista, carpeta, keys, consultar = self.lista, self.carpeta, self.keys, self._consultar
        avisos = self.avisos

        def trabajo():
            try:
                for i in indices:
                    if self.detener:
                        break
                    avisos.empezo.emit(i)
                    try:
                        hecho = variantes_memes.procesar(carpeta, lista[i], keys, consultar)
                    except Exception as e:
                        # No se pudo ni guardar: lo de antes quedó como estaba.
                        hecho = {"archivo": lista[i]["archivo"], "variantes": [],
                                 "etiquetas": "", "que_es": "", "con_gemini": False,
                                 "error": str(e) or type(e).__name__, "no_guardo": True}
                    avisos.termino.emit(i, hecho)
            finally:
                avisos.fin.emit()
        self._hilo(trabajo)

    def _empezo(self, i):
        if self.estado == "cerrado" or i >= len(self.filas):
            return
        fila = self.filas[i]
        fila.poner("●", "ahora", "Mirándolo y buscando cómo se usa…" if self.keys
                   else "Armando las frases…")
        if fila.boton is not None:
            fila.boton.setEnabled(False)
        try:
            self._lista_widget.ensureWidgetVisible(fila, 0, 8)
        except (AttributeError, RuntimeError):
            pass

    def _termino(self, i, hecho):
        self.hechos[i] = hecho
        if self.estado == "cerrado":
            return
        if i < len(self.filas):
            fila = self.filas[i]
            self._pintar_hecho(fila, hecho)
            if fila.boton is not None:
                fila.boton.setEnabled(True)
                fila.boton.setVisible(bool(hecho.get("error")))
        if self.estado == "procesando":
            n = len(self.lista)
            listos = len(self.hechos)
            self.titulo.setText(f"Memes procesados {listos} de {n}")
            self.barra.setValue(listos)

    def _pintar_hecho(self, fila, hecho):
        if hecho.get("no_guardo"):
            fila.poner("⚠", "mal", f"No se pudo guardar: {hecho['error']}")
        elif hecho.get("error"):
            fila.poner("⚠", "mal", "No se pudo consultar: quedó con las frases de siempre, "
                                   "sin etiquetas")
        else:
            fila.poner("✓", "ok", describir(hecho))

    def _detener(self):
        self.detener = True
        boton = self.botones.get("Detener")
        if boton is not None:
            boton.setEnabled(False)
            boton.setText("Deteniendo…")
        self.sub.setText("Termina el meme que está haciendo y para")

    def _fin(self):
        self.trabajando = False
        if self.estado == "cerrado":
            n = len(self.hechos)
            if n:
                self.ventana.log(f"😂 Memes: {n} completado{_s(n)} antes de cerrar la ventana.")
        elif self.estado == "procesando":
            self._listo()
        elif self.estado == "listo":
            self._resumen()

    def _listo(self):
        from pipeline import memes
        n = len(self.lista)
        hechos = len(self.hechos)
        botones = [("Cerrar", "primary", 110, self.cerrar),
                   ("📁  Abrir carpeta", "secondary", 150,
                    lambda: self._abrir_carpeta(memes.carpeta_datos(self.carpeta)))]
        cuerpo, b = self._armar("listo", "✓", "", "", botones)
        self.botones["📁  Abrir carpeta"].setToolTip(
            "Abre Memes/Datos, donde están frases.txt y etiquetas.txt")
        self._lista(cuerpo, b, [memes.nombre_limpio(p["archivo"]) for p in self.lista])
        for i, fila in enumerate(self.filas):
            if i in self.hechos:
                self._pintar_hecho(fila, self.hechos[i])
                if self.hechos[i].get("error") and self.keys:
                    boton = QPushButton("reintentar", fila)
                    boton.setObjectName("reintentar")
                    boton.setCursor(Qt.PointingHandCursor)
                    boton.clicked.connect(lambda _=False, j=i: self._reintentar(j))
                    fila.layout().addWidget(boton, 0, Qt.AlignVCenter)
                    fila.boton = boton
            else:
                fila.poner("○", "espera", "Sin hacer: queda para la próxima búsqueda")
        self._nota(cuerpo, b, "Se pueden corregir a mano en Memes/Datos (frases.txt y "
                              "etiquetas.txt): al buscar de nuevo, lo tuyo no se toca.")
        self._resumen()
        self.centrar()
        con = sum(1 for h in self.hechos.values() if h.get("etiquetas"))
        if hechos:
            self.ventana.log(f"😂 Memes: {hechos} completado{_s(hechos)}"
                             + (f" ({con} con etiquetas)" if con != hechos else "") + ".")
        if hechos < n:
            self.ventana.log(f"😂 Memes: detenido; {n - hechos} quedan para la próxima.")

    def _resumen(self):
        n = len(self.lista)
        hechos = len(self.hechos)
        mal = sum(1 for h in self.hechos.values() if h.get("error"))
        con = sum(1 for h in self.hechos.values() if h.get("etiquetas"))
        sin = hechos - con
        if hechos < n:
            self.titulo.setText(f"Detenido: {hechos} de {n} meme{_s(n)}")
        else:
            self.titulo.setText(f"Listo: {n} meme{_s(n)} completado{_s(n)}")
        self.icono.setText("⚠" if mal else "✓")
        partes = []
        if con:
            partes.append(f"{con} con frases y etiquetas")
        if sin:
            partes.append(f"{sin} sin etiquetas")
        if hechos < n:
            partes.append(f"{n - hechos} sin hacer")
        self.sub.setText(" · ".join(partes))

    def _reintentar(self, i):
        if self.trabajando:
            return
        self.hechos.pop(i, None)
        self._correr([i])

    def _abrir_carpeta(self, ruta):
        try:
            os.makedirs(ruta, exist_ok=True)
        except OSError:
            pass
        if self._abrir:
            self._abrir(ruta)
            return
        from launcher.tabs.ajustes import _abrir_en_el_explorador
        _abrir_en_el_explorador(self.ventana, ruta, "Memes")

    def cerrar(self):
        # Si está trabajando, para después del meme de ahora; lo hecho queda.
        self.detener = True
        self._parar_timers()
        try:
            self.ventana.removeEventFilter(self.seguir)
        except RuntimeError:
            pass
        self.velo.hide()
        self.velo.deleteLater()
        self.estado = "cerrado"
        self.al_cerrar()


def abrir(ventana, al_cerrar=None, **kw):
    """Abre el panel sobre la ventana y lo devuelve."""
    return PanelMemes(ventana, al_cerrar=al_cerrar, **kw)
