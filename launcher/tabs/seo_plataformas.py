# -*- coding: utf-8 -*-
"""AJUSTES → Búsqueda semanal.

La parte de `pipeline.seo.plataformas` que se ve: cuándo fue la última
búsqueda, el botón para buscar ahora y la ventana donde el usuario revisa la
propuesta punto por punto. Nada de lo que se busca entra al prompt sin pasar
por esa ventana. Viene apagada (14/11): se prende acá y se elige con
quién buscar, entre las IA que pueden y tienen clave (Gemini, Vertex, Ollama).

La búsqueda corre en un hilo aparte —son ocho consultas y un resumen, puede
tardar un minuto— y vuelve por señales, nunca por QTimer desde el hilo: un
timer creado en un hilo sin bucle de eventos no dispara nunca.
"""
import threading
from urllib.parse import urlparse
from html import escape

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QDialog, QCheckBox, QScrollArea, QFrame, QComboBox,
)
from PySide6.QtCore import Qt, QObject, Signal, QTimer
from PySide6.QtGui import QFont

from pipeline.seo import plataformas
from shared import diagnostico
from launcher.tabs import piezas

# Cuánto espera, después de abrir el launcher, para ver si toca la búsqueda
# semanal. Para que no compita con el arranque.
ESPERA_AL_ABRIR_MS = 5000


class Buscador(QObject):
    """La búsqueda de la semana, en su hilo y con sus señales."""

    listo = Signal(dict)
    falla = Signal(str)

    def __init__(self, padre=None, pedir=None, revisar=None):
        super().__init__(padre)
        # Llegan de afuera para poder probar esto sin red.
        self._pedir = pedir or pedir_resumen
        self._revisar = revisar or self._revisar_con_el_elegido
        self._corriendo = False
        self.buscador = "ollama"     # con quién busca: lo pone la tarjeta
        self.ruta = None

    def _revisar_con_el_elegido(self, keys, pedir):
        return plataformas.revisar(keys, pedir, ruta=self.ruta,
                                   _buscar=plataformas.buscador_de(self.buscador))

    def corriendo(self):
        return self._corriendo

    def arrancar(self, keys):
        if self._corriendo:
            return False
        self._corriendo = True
        threading.Thread(target=self._trabajo, args=(keys,), daemon=True).start()
        return True

    def _trabajo(self, keys):
        try:
            propuesta = self._revisar(keys, self._pedir)
        except Exception as e:
            self._corriendo = False
            self.falla.emit(f"{type(e).__name__}: {e}")
            return
        self._corriendo = False
        self.listo.emit(propuesta or {})


def pedir_resumen(prompt, config=None, _pedir_ia=None, _groq=None):
    """El resumen de la semana: la IA elegida para la búsqueda (AJUSTES → IA)
    o Groq, con el mejor modelo y esperando si hace falta.

    Buscar sigue siendo de Ollama: el resumen solo puede citar páginas que
    la búsqueda trajo, y así se controla que no invente fuentes. No baja a un
    modelo peor: un resumen flojo propone cosas flojas para el SEO, y esto no
    apura. Si no sale, lanza con el motivo.
    """
    from pipeline.config import cargar_configuracion
    from pipeline.ia import usos
    from pipeline.seo import brain
    config = config if config is not None else cargar_configuracion()
    eleccion = usos.elegido("busqueda", config)
    if eleccion:
        try:
            return (_pedir_ia or usos.pedir)(eleccion, prompt, max_tokens=8192)
        except Exception as e:
            diagnostico.anotar(f"{usos.nombre(eleccion)} ({eleccion['modelo']}), "
                               f"búsqueda semanal: {e}")
            if not usos.respaldo(config):
                raise RuntimeError(f"la IA elegida no contestó ({usos.motivo(e)})")
    keys = config.get("api_keys_groq") or []
    texto, motivo = (_groq or brain.pedir_con_el_mejor)(prompt, keys)
    if not texto:
        raise RuntimeError(motivo)
    return texto


# ------------------------------------------------------------- la revisión

NOMBRES = {"youtube": "YouTube", "tiktok": "TikTok"}


def _fuentes_html(urls, colores):
    enlaces = []
    for u in urls:
        host = (urlparse(u).hostname or u).replace("www.", "")
        marca = " ✓" if plataformas.es_oficial(u) else ""
        if not plataformas.es_web(u):
            # Guardada de antes y no es una página: se nombra, sin enlace.
            enlaces.append(escape(host))
            continue
        enlaces.append(f'<a style="color:{colores["accent_primary"]}" '
                       f'href="{escape(u)}">{escape(host)}{marca}</a>')
    return " · ".join(enlaces)


class DialogoRevision(QDialog):
    """Punto por punto: qué entra y qué sale de lo que el SEO sabe.

    Lo nuevo viene tildado solo si lo respalda la plataforma. Lo que la
    búsqueda dice que cambió viene tildado para retirar, con el motivo y la
    fuente a la vista; lo demás no se toca si el usuario no lo toca.
    """

    def __init__(self, padre, datos, colores):
        super().__init__(padre)
        self.setWindowTitle("Cómo funcionan las plataformas")
        self.resize(640, 560)
        self.datos = datos
        self.colores = colores
        self.aceptar = {}   # id -> QCheckBox de lo nuevo
        self.retirar = {}   # id -> QCheckBox de lo vigente

        lay = QVBoxLayout(self)
        propuesta = datos.get("propuesta") or {}
        if propuesta:
            cabeza = (f"Búsqueda del {propuesta.get('fecha', '')[:10]}: "
                      f"{propuesta.get('resultados', 0)} resultados leídos. "
                      f"Marcá lo que querés que el SEO tenga en cuenta. "
                      f"✓ = lo dice la plataforma.")
        else:
            cabeza = ("No hay búsqueda nueva para revisar. Esto es lo que el "
                      "SEO tiene en cuenta hoy; podés retirar lo que ya no "
                      "sirva.")
        lbl = QLabel(cabeza, self)
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        cuerpo = QWidget()
        filas = QVBoxLayout(cuerpo)
        scroll.setWidget(cuerpo)
        lay.addWidget(scroll, 1)

        motivos = {r["id"]: r for r in propuesta.get("retirar") or []}

        if propuesta.get("puntos"):
            filas.addWidget(self._rotulo("NUEVO", cuerpo))
            for p in propuesta["puntos"]:
                # Nada viene tildado: qué es «oficial» lo decide el modelo
                # según la fuente que cita, y una página ajena puede hacerle
                # citar una oficial. Aprobar es tildar, no dejar pasar.
                caja = self._fila(filas, cuerpo, p, marcado=False)
                self.aceptar[p["id"]] = caja

        vigentes = plataformas.vigentes(datos)
        if vigentes:
            filas.addWidget(self._rotulo(
                "LO QUE YA ESTÁ APROBADO (tildá para retirar)", cuerpo))
            for p in vigentes:
                sugerido = motivos.get(p["id"])
                caja = self._fila(filas, cuerpo, p, marcado=False,
                                  motivo=sugerido)
                self.retirar[p["id"]] = caja
        filas.addStretch()

        botones = QHBoxLayout()
        self.btn_aplicar = QPushButton("Aplicar lo marcado", self)
        self.btn_aplicar.clicked.connect(lambda: self.done(1))
        botones.addWidget(self.btn_aplicar)
        if propuesta:
            self.btn_descartar = QPushButton("Descartar la búsqueda", self)
            self.btn_descartar.setProperty("btn_role", "secondary")
            self.btn_descartar.clicked.connect(lambda: self.done(2))
            botones.addWidget(self.btn_descartar)
        botones.addStretch()
        cerrar = QPushButton("Decidir después", self)
        cerrar.setProperty("btn_role", "secondary")
        cerrar.clicked.connect(lambda: self.done(0))
        botones.addWidget(cerrar)
        lay.addLayout(botones)

    def _rotulo(self, texto, padre):
        lbl = QLabel(texto, padre)
        lbl.setStyleSheet(f"font-weight: bold; color: {self.colores['text_secondary']};"
                          f" margin-top: 8px;")
        return lbl

    def _fila(self, filas, padre, punto, marcado=False, motivo=None):
        fila = QWidget(padre)
        h = QHBoxLayout(fila)
        h.setContentsMargins(0, 4, 0, 4)
        caja = QCheckBox(fila)
        caja.setChecked(bool(marcado))
        h.addWidget(caja, 0, Qt.AlignTop)
        textos = QVBoxLayout()
        cuerpo = QLabel(f"<b>{NOMBRES.get(punto['plataforma'], '')}</b> · "
                        f"{escape(punto['texto'])}", fila)
        cuerpo.setWordWrap(True)
        textos.addWidget(cuerpo)
        fuentes = QLabel(_fuentes_html(punto.get("fuentes") or [], self.colores), fila)
        fuentes.setOpenExternalLinks(True)
        fuentes.setWordWrap(True)
        textos.addWidget(fuentes)
        if motivo:
            aviso = QLabel(f"La búsqueda dice que cambió: {escape(motivo.get('motivo', ''))}"
                           f"<br>{_fuentes_html(motivo.get('fuentes') or [], self.colores)}",
                           fila)
            aviso.setOpenExternalLinks(True)
            aviso.setWordWrap(True)
            aviso.setStyleSheet(f"color: {self.colores['accent_warn']};")
            textos.addWidget(aviso)
        h.addLayout(textos, 1)
        filas.addWidget(fila)
        return caja

    def elegidos(self):
        return ([i for i, c in self.aceptar.items() if c.isChecked()],
                [i for i, c in self.retirar.items() if c.isChecked()])


# ------------------------------------------------------------- la sección

def construir_seccion(ventana, lay, padre, ruta=None, registrar=True,
                     leer_keys=None):
    """La tarjeta de AJUSTES. `ruta` es el archivo, `registrar` si se anota en
    el registro de la ventana (las pruebas arman varias y el registro no
    acepta dos con el mismo nombre) y `leer_keys` de donde salen las keys de
    Ollama: el .env, salvo en las pruebas."""
    colores = ventana.skin.colores
    tarjeta, caja = piezas.tarjeta(padre, ventana.skin)
    tarjeta.leer_keys = leer_keys
    titulo = QLabel("BÚSQUEDA SEMANAL", tarjeta)
    titulo.setFont(QFont("Segoe UI", 8, QFont.Bold))
    caja.addWidget(titulo)

    # Prendida o no: viene apagada (14/11; Ollama empezó a cobrar).
    fila_sw = QWidget(tarjeta)
    h = QHBoxLayout(fila_sw)
    h.setContentsMargins(0, 0, 0, 0)
    textos = QVBoxLayout()
    textos.setSpacing(1)
    textos.addWidget(QLabel("Buscar novedades de YouTube Shorts y TikTok", fila_sw))
    sub = QLabel("Una vez por semana busca qué cambió y te lo muestra para aprobar. "
                 "Viene apagado.", fila_sw)
    sub.setFont(QFont("Segoe UI", 8))
    sub.setStyleSheet(f"color: {colores['text_secondary']};")
    sub.setWordWrap(True)
    textos.addWidget(sub)
    h.addLayout(textos, 1)
    interruptor = piezas.interruptor(fila_sw, ventana.skin)
    interruptor.setChecked(plataformas.prendida(ventana.config))
    h.addWidget(interruptor)
    caja.addWidget(fila_sw)

    fila_con = QWidget(tarjeta)
    h2 = QHBoxLayout(fila_con)
    h2.setContentsMargins(0, 0, 0, 0)
    h2.addWidget(QLabel("Buscar con", fila_con))
    h2.addStretch()
    selector = QComboBox(fila_con)
    selector.setMinimumWidth(300)
    h2.addWidget(selector)
    caja.addWidget(fila_con)

    estado = QLabel("", tarjeta)
    estado.setWordWrap(True)
    caja.addWidget(estado)

    fila_botones = QHBoxLayout()
    btn_buscar = QPushButton("Buscar ahora", tarjeta)
    btn_revisar = QPushButton("", tarjeta)
    btn_revisar.setProperty("btn_role", "secondary")
    fila_botones.addWidget(btn_buscar)
    fila_botones.addWidget(btn_revisar)
    fila_botones.addStretch()
    caja.addLayout(fila_botones)
    lay.addWidget(tarjeta)

    def leer_de(buscador):
        return (tarjeta.leer_keys or plataformas.leer_keys)(buscador)

    def llenar_selector():
        """Solo las IA que pueden buscar y tienen clave."""
        actual = selector.currentData() or ventana.config.get("busqueda_con")
        selector.blockSignals(True)
        selector.clear()
        for b in plataformas.disponibles(leer_de):
            selector.addItem(f"{plataformas.NOMBRE_BUSCADOR[b]} · "
                             f"{plataformas.NOTA_BUSCADOR[b]}", b)
        i = selector.findData(actual)
        selector.setCurrentIndex(i if i >= 0 else 0)
        selector.blockSignals(False)

    def elegido():
        return selector.currentData()

    def keys():
        b = elegido()
        return leer_de(b) if b else []

    buscador = Buscador(tarjeta)
    buscador.ruta = ruta

    def pintar():
        llenar_selector()
        prendida = interruptor.isChecked()
        fila_con.setEnabled(prendida)
        datos = plataformas.leer(ruta)
        key = keys()
        n = len(plataformas.vigentes(datos))
        ultima = (datos.get("ultima_busqueda") or "")[:10] or "nunca"
        if not prendida:
            estado.setText("Apagada: no se busca nada, ni a mano ni cada semana.")
        elif buscador.corriendo():
            estado.setText("🔎 Buscando… puede tardar un minuto.")
        elif not key:
            estado.setText("Ninguna IA que pueda buscar tiene clave: pegá la de "
                           "Gemini, Vertex u Ollama en CLAVES.")
        elif n:
            estado.setText(f"Aprobado: {n} punto{'s' if n != 1 else ''} "
                           f"(versión {plataformas.version_vigente(datos)}) · "
                           f"última búsqueda: {ultima}")
        else:
            estado.setText(f"Todavía no aprobaste nada · última búsqueda: {ultima}")
        # Si la última no trajo nada para revisar, por qué.
        explicacion = plataformas.explicar(datos.get("diagnostico"))
        if prendida and explicacion and not buscador.corriendo() and not (
                (datos.get("propuesta") or {}).get("puntos")
                or (datos.get("propuesta") or {}).get("retirar")):
            estado.setText(estado.text() + f"\nLa última trajo {explicacion}.")
        propuesta = datos.get("propuesta") or {}
        pendientes = len(propuesta.get("puntos") or []) + len(propuesta.get("retirar") or [])
        btn_revisar.setText(f"Revisar lo nuevo ({pendientes})" if pendientes
                            else "Ver lo aprobado")
        btn_revisar.setEnabled(bool(pendientes or n))
        btn_buscar.setEnabled(prendida and bool(key) and not buscador.corriendo())

    def buscar():
        key = keys()
        if not interruptor.isChecked():
            return
        buscador.buscador = elegido()
        if key and buscador.arrancar(key):
            ventana.log("🔎 Buscando qué cambió en YouTube Shorts y TikTok…")
        pintar()

    def al_terminar(propuesta):
        n = len(propuesta.get("puntos") or []) + len(propuesta.get("retirar") or [])
        if n:
            ventana.log(f"🔎 Hay {n} novedad{'es' if n != 1 else ''} sobre "
                        f"Shorts/TikTok para revisar en AJUSTES.")
        else:
            ventana.log("🔎 Búsqueda terminada: nada nuevo que valga la pena.")
        pintar()

    def al_fallar(motivo):
        ventana.log(f"⚠️ No se pudo buscar novedades de las plataformas: {motivo}")
        pintar()

    def revisar():
        datos = plataformas.leer(ruta)
        dialogo = DialogoRevision(ventana, datos, colores)
        resultado = dialogo.exec()
        if resultado == 1:
            aceptar, retirar = dialogo.elegidos()
            plataformas.guardar(plataformas.aplicar(datos, aceptar, retirar), ruta)
            ventana.log(f"✅ SEO actualizado: {len(aceptar)} agregado(s), "
                        f"{len(retirar)} retirado(s).")
        elif resultado == 2:
            plataformas.guardar(plataformas.descartar(datos), ruta)
            ventana.log("🗑️ Búsqueda descartada.")
        pintar()

    def semanal():
        """Al abrir el launcher: si pasó una semana, busca sola."""
        try:
            tarjeta.isVisible()
        except RuntimeError:
            return      # la ventana se cerró antes de que llegara el turno
        if (interruptor.isChecked() and keys()
                and plataformas.toca_buscar(plataformas.leer(ruta))):
            buscar()

    btn_buscar.clicked.connect(buscar)
    interruptor.toggled.connect(lambda _: pintar())
    selector.currentIndexChanged.connect(lambda _: pintar())
    btn_revisar.clicked.connect(revisar)
    buscador.listo.connect(al_terminar)
    buscador.falla.connect(al_fallar)
    pintar()
    # Timer del hilo de la interfaz, que sí tiene bucle de eventos.
    QTimer.singleShot(ESPERA_AL_ABRIR_MS, semanal)

    if registrar:
        ventana.registro.registrar("seo_plataformas", tarjeta)
        ventana.registro.registrar("busqueda_plataformas", interruptor,
                                   interruptor.isChecked, interruptor.setChecked)
        ventana.registro.registrar(
            "busqueda_con", selector, lambda: selector.currentData() or "",
            lambda v: selector.setCurrentIndex(max(0, selector.findData(v))))
    tarjeta.pintar = pintar
    tarjeta.buscador = buscador
    tarjeta.semanal = semanal
    tarjeta.revisar = revisar
    tarjeta.btn_buscar = btn_buscar
    tarjeta.btn_revisar = btn_revisar
    tarjeta.estado = estado
    tarjeta.interruptor = interruptor
    tarjeta.selector = selector
    return tarjeta
