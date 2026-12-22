# -*- coding: utf-8 -*-
"""AJUSTES → IA: usar una IA propia para todo o para una cosa sola.

Al pegar en CLAVES una clave de una IA que no es de las de siempre (Claude,
ChatGPT, Grok…), se abre esta ventana: dice de cuál es, deja elegir el modelo
(la lista sale de la cuenta) y el esfuerzo (solo los niveles que ese modelo
acepta), y con interruptores para qué usarla. Subtítulos no se elige: queda
siempre con la de siempre (11/10). Mirar el clip, solo Gemini (las
demás no miran video): su fila en CLAVES tiene «Modelo», que abre esta misma
ventana para elegir con qué modelo mira (29/10).

Debajo de CLAVES, la tarjeta «QUIÉN HACE CADA COSA» muestra lo elegido.

Lo elegido va al config.json («ia_usos») apenas se aprieta Guardar en la
ventana; el respaldo («ia_respaldo») es un ajuste más de AJUSTES. Quién lo
usa: pipeline/ia/usos.py.
"""
import threading

from PySide6.QtCore import Qt, QObject, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

from pipeline import claves
from pipeline.ia import cliente
from pipeline.ia.proveedores import (PROVEEDORES, USOS, USOS_LISTOS, NOMBRE_USO,
                                     nivel, puede)
from launcher.panel import Panel, cabeza, rgba
from launcher.controles import (ToggleSwitch, create_segmented_button,
                                set_segmented_value, get_segmented_value)

# Lo de siempre, para cada cosa.
DE_SIEMPRE = {"titulos": "Groq", "subtitulos": "Groq", "video": "Gemini", "busqueda": "Groq"}
FILAS = (("titulos", "Títulos y descripción"), ("subtitulos", "Subtítulos"),
         ("video", "Mirar el clip"), ("busqueda", "Búsqueda semanal"))


def _estilo(c):
    return f"""
      QLabel#etq {{ color: {c['text_secondary']}; font-size: 11px; font-weight: bold; }}
      QLabel#tarea {{ color: {c['text_primary']}; font-size: 12px; }}
      QLabel#tareaApagada {{ color: {c['text_secondary']}; font-size: 12px; font-weight: bold; }}
      QLabel#chica {{ color: {c['text_secondary']}; font-size: 10px; }}
      QLabel#fija {{ color: {c['accent_warn']}; font-size: 11px; }}
      QLabel#bien {{ color: {c['accent_ok']}; font-size: 11px; }}
      QLabel#mal {{ color: {c['accent_danger']}; font-size: 11px; }}
    """


class _Hilo(QObject):
    """La lista de modelos y la prueba de niveles van en un hilo (son por red)."""
    modelos = Signal(list, str)        # [(id, nombre)], error
    niveles = Signal(str, list)        # modelo, niveles aceptados

    def __init__(self, padre, proveedor, clave, listar, probar_niveles):
        super().__init__(padre)
        self.proveedor, self.clave = proveedor, clave
        self._listar, self._probar = listar, probar_niveles

    def pedir_modelos(self):
        def correr():
            try:
                lista, error = self._listar(self.proveedor, self.clave), ""
            except Exception as e:
                lista, error = [], str(e)
            try:
                self.modelos.emit(lista, error)
            except RuntimeError:
                pass            # se cerró la ventana
        threading.Thread(target=correr, daemon=True).start()

    def pedir_niveles(self, modelo):
        def correr():
            try:
                aceptados, _ = self._probar(self.proveedor, self.clave, modelo)
            except Exception:
                aceptados = list(PROVEEDORES[self.proveedor]["esfuerzos"])
            try:
                self.niveles.emit(modelo, aceptados)
            except RuntimeError:
                pass
        threading.Thread(target=correr, daemon=True).start()


class VentanaIA(QObject):
    """La ventana «Reconocí una clave de …»."""

    def __init__(self, ventana, proveedor, clave, al_guardar=None,
                 _listar=None, _probar_niveles=None):
        super().__init__(ventana)
        self.ventana, self.proveedor, self.clave = ventana, proveedor, clave
        self.al_guardar = al_guardar
        p = PROVEEDORES[proveedor]
        self.p = p
        c = ventana.skin.colores
        actuales = {u: e for u, e in (ventana.config.get("ia_usos") or {}).items()
                    if isinstance(e, dict) and e.get("proveedor") == proveedor}
        previo = next(iter(actuales.values()), {})
        self._modelo_previo = previo.get("modelo", "")
        self._esfuerzo_previo = previo.get("esfuerzo") or p["esfuerzo"]

        self.panel = Panel(ventana, c["accent_primary"], 600, "velo_ia", extra=_estilo(c))
        cuerpo, lay = self.panel.cuerpo, self.panel.lay
        if p.get("solo"):
            cabeza(cuerpo, lay, "✓", f"{p['nombre']}: con qué modelo mira el clip",
                   f"{p['empresa']} · gratis con tu clave; con facturación activada, "
                   "se cobra en tu cuenta.")
        else:
            cabeza(cuerpo, lay, "✓", f"Reconocí una clave de {p['nombre']}",
                   f"{p['empresa']} · paga: cada clip se cobra en tu cuenta.")

        def fila(etiqueta, *widgets):
            h = QHBoxLayout()
            h.setSpacing(8)
            e = QLabel(etiqueta, cuerpo)
            e.setObjectName("etq")
            e.setFixedWidth(64)
            h.addWidget(e)
            for i, w in enumerate(widgets):
                h.addWidget(w, 1 if i == 0 else 0)
            lay.addLayout(h)

        k = QLabel(claves.enmascarar(clave), cuerpo)
        k.setObjectName("rutaTxt")
        fila("Clave", k)

        self.combo = QComboBox(cuerpo)
        self.combo.setEditable(True)            # si la lista no llega, se escribe
        self.combo.addItem("cargando los modelos de tu cuenta…", "")
        self.combo.setEnabled(False)
        self.estado_modelos = QLabel("", cuerpo)
        self.estado_modelos.setObjectName("chica")
        fila("Modelo", self.combo, self.estado_modelos)

        self.seg = None
        self.fila_esfuerzo = QWidget(cuerpo)
        if p["esfuerzos"]:
            h = QHBoxLayout(self.fila_esfuerzo)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            e = QLabel("Esfuerzo", self.fila_esfuerzo)
            e.setObjectName("etq")
            e.setFixedWidth(64)
            h.addWidget(e)
            self.seg = create_segmented_button(self.fila_esfuerzo,
                                               [nivel(v) for v in p["esfuerzos"]])
            set_segmented_value(self.seg, nivel(self._esfuerzo_previo))
            h.addWidget(self.seg, 1)
            lay.addWidget(self.fila_esfuerzo)
        else:
            self.fila_esfuerzo.hide()
        self.nota_esfuerzo = QLabel(
            "Más esfuerzo: piensa más antes de contestar; mejor resultado, más lento "
            "y más caro. Se muestran los que acepta el modelo elegido.", cuerpo)
        self.nota_esfuerzo.setObjectName("chica")
        self.nota_esfuerzo.setWordWrap(True)
        self.nota_esfuerzo.setVisible(bool(p["esfuerzos"]))
        h = QHBoxLayout()
        h.addSpacing(72)
        h.addWidget(self.nota_esfuerzo, 1)
        lay.addLayout(h)

        t = QLabel("PARA QUÉ USARLA", cuerpo)
        t.setObjectName("seccion")
        lay.addSpacing(4)
        lay.addWidget(t)
        self.interruptores = {}
        notas = {"titulos": "los títulos, la descripción y los tags de cada clip",
                 "video": "mira el video entero, con el audio",
                 "busqueda": "lee lo que trae la búsqueda y propone qué cambió en Shorts y TikTok"}
        for uso in USOS:
            listo = uso in USOS_LISTOS
            if p.get("solo") and uso not in p["solo"]:
                continue
            if not puede(proveedor, uso):
                nota, interruptor = (("solo Gemini y Vertex AI miran videos" if uso == "video"
                                      else f"{p['nombre']} no puede hacer esto"), None)
            elif not listo:
                nota, interruptor = notas[uso] + " · en camino", ToggleSwitch()
                interruptor.setEnabled(False)
            else:
                nota, interruptor = notas[uso], ToggleSwitch()
                primero = p["solo"][0] if p.get("solo") else "titulos"
                interruptor.setChecked(uso in actuales or (not actuales and uso == primero))
            self._uso(cuerpo, lay, NOMBRE_USO[uso], nota, interruptor,
                      apagado=interruptor is None or not listo)
            if interruptor is not None and listo:
                self.interruptores[uso] = interruptor
        self._uso(cuerpo, lay, "Subtítulos", "quedan siempre con la de siempre",
                  None, apagado=True, derecha="sigue con Groq")

        self.panel.lay_pie.addStretch()
        cancelar = self.panel.boton("Cancelar", "secondary")
        self.guardar = self.panel.boton("Guardar", "primary")
        self.guardar.setEnabled(False)
        cancelar.setShortcut(Qt.Key_Escape)
        cancelar.clicked.connect(self.cerrar)
        self.guardar.clicked.connect(self._guardar)
        self.panel.lay_pie.addWidget(cancelar)
        self.panel.lay_pie.addWidget(self.guardar)
        self.boton_cancelar = cancelar

        self.hilo = _Hilo(self, proveedor, clave, _listar or cliente.listar_modelos,
                          _probar_niveles or cliente.esfuerzos_que_acepta)
        self.hilo.modelos.connect(self._modelos)
        self.hilo.niveles.connect(self._niveles)
        self.combo.activated.connect(lambda _i: self._modelo_cambiado())
        self.panel.mostrar()
        self.hilo.pedir_modelos()
        ventana._ventana_ia = self

    def _uso(self, padre, lay, titulo, nota, interruptor, apagado=False, derecha=""):
        f = QWidget(padre)
        h = QHBoxLayout(f)
        h.setContentsMargins(0, 2, 0, 2)
        col = QVBoxLayout()
        col.setSpacing(0)
        a = QLabel(titulo, f)
        a.setObjectName("tareaApagada" if apagado else "tarea")
        b = QLabel(nota, f)
        b.setObjectName("chica")
        b.setWordWrap(True)
        col.addWidget(a)
        col.addWidget(b)
        h.addLayout(col, 1)
        if interruptor is not None:
            h.addWidget(interruptor)
        elif derecha:
            d = QLabel(derecha, f)
            d.setObjectName("fija")
            h.addWidget(d)
        lay.addWidget(f)

    # ------------------------------------------------------------ red

    def _modelos(self, lista, error):
        self.combo.clear()
        self.combo.setEnabled(True)
        if error or not lista:
            self.combo.setEditText(self._modelo_previo)
            self.estado_modelos.setObjectName("mal")
            self.estado_modelos.setText(
                "no pude traer la lista: escribí el modelo")
        else:
            for mid, nombre in lista:
                self.combo.addItem(nombre if nombre == mid else f"{nombre}  ·  {mid}", mid)
            elegido = self._modelo_previo or cliente.recomendado(self.proveedor, lista)
            i = self.combo.findData(elegido)
            self.combo.setCurrentIndex(max(0, i))
            self.estado_modelos.setObjectName("chica")
            self.estado_modelos.setText(
                "precio en USD por millón (entrada / salida); podés escribir otro"
                if self.p.get("modelos") else "la lista sale de tu cuenta")
        self.estado_modelos.style().unpolish(self.estado_modelos)
        self.estado_modelos.style().polish(self.estado_modelos)
        self.guardar.setEnabled(True)
        self.panel.mostrar()
        self._modelo_cambiado()

    def modelo(self):
        dato = self.combo.currentData()
        texto = self.combo.currentText().strip()
        # Escrito a mano: lo escrito. Elegido de la lista: su id.
        if dato and self.combo.itemText(self.combo.currentIndex()) == texto:
            return dato
        return texto

    def _modelo_cambiado(self):
        if self.seg is None or not self.modelo():
            return
        for b in self.seg._group.buttons():
            b.setEnabled(False)
        self.nota_esfuerzo.setText("Probando qué niveles acepta este modelo…")
        self.hilo.pedir_niveles(self.modelo())

    def _niveles(self, modelo, aceptados):
        # La prueba de niveles vuelve de otro hilo: si la ventana ya se
        # cerró, sus controles no existen (launcher_crash.log, 11/10).
        try:
            if self.seg is None or modelo != self.modelo():
                return
        except RuntimeError:
            return
        visibles = {nivel(v) for v in aceptados}
        # Solo los que acepta: apagados se veían igual que los demás.
        for texto, b in self.seg._buttons.items():
            b.setEnabled(texto in visibles)
            b.setVisible(texto in visibles)
        # Las puntas redondeadas, en el primero y el último de los que quedan.
        quedan = [b for t, b in self.seg._buttons.items() if t in visibles]
        for i, b in enumerate(quedan):
            b.setProperty("position", "first" if i == 0 else
                          "last" if i == len(quedan) - 1 else "middle")
            b.style().unpolish(b)
            b.style().polish(b)
        if not visibles:
            self.fila_esfuerzo.hide()
            self.nota_esfuerzo.setText("Este modelo no tiene niveles de esfuerzo.")
            return
        self.fila_esfuerzo.show()
        actual = get_segmented_value(self.seg)
        if actual not in visibles:
            preferido = nivel(self.p["esfuerzo"])
            set_segmented_value(self.seg, preferido if preferido in visibles
                                else nivel(aceptados[-1]))
        self.nota_esfuerzo.setText(
            "Más esfuerzo: piensa más antes de contestar; mejor resultado, más lento "
            "y más caro. Se muestran los que acepta el modelo elegido.")

    def esfuerzo(self):
        if self.seg is None or self.fila_esfuerzo.isHidden():
            return None
        texto = get_segmented_value(self.seg)
        for valor in self.p["esfuerzos"]:
            if nivel(valor) == texto and self.seg._buttons[texto].isEnabled():
                return valor
        return None

    # ------------------------------------------------------------ guardar

    def _guardar(self):
        modelo = self.modelo()
        if not modelo:
            self.estado_modelos.setText("elegí o escribí un modelo")
            return
        usos = dict(self.ventana.config.get("ia_usos") or {})
        eleccion = {"proveedor": self.proveedor, "modelo": modelo,
                    "esfuerzo": self.esfuerzo()}
        prendidos = []
        for uso, sw in self.interruptores.items():
            if sw.isChecked():
                usos[uso] = dict(eleccion)
                prendidos.append(NOMBRE_USO[uso].lower())
            elif (usos.get(uso) or {}).get("proveedor") == self.proveedor:
                usos.pop(uso, None)
        self.ventana.config["ia_usos"] = usos
        try:
            self.ventana._guardar_config(self.ventana.config)
        except Exception as e:
            self.ventana.log(f"❌ No se pudo guardar la IA elegida: {e}")
            return
        # En la consola, sin nombrar a la IA (eso se ve en AJUSTES → IA); el
        # detalle, al registro.
        from shared import diagnostico
        detalle = modelo + (f", esfuerzo {eleccion['esfuerzo']}" if eleccion["esfuerzo"] else "")
        diagnostico.anotar(f"IA elegida: {self.p['nombre']} ({detalle}) para: "
                           f"{', '.join(prendidos) or 'nada'}")
        if prendidos:
            self.ventana.log(f"🤖 La IA elegida hace: {', '.join(prendidos)}.")
        else:
            self.ventana.log("🤖 La IA elegida quedó cargada, sin usarse para nada.")
        self.cerrar()
        if self.al_guardar:
            self.al_guardar()

    def cerrar(self):
        self.panel.cerrar()
        if getattr(self.ventana, "_ventana_ia", None) is self:
            self.ventana._ventana_ia = None


def abrir(ventana, proveedor, clave, al_guardar=None, **pruebas):
    return VentanaIA(ventana, proveedor, clave, al_guardar, **pruebas)


# ---------------------------------------------------------------- la tarjeta

def construir_tarjeta(ventana, lay, padre, tarjeta_fn, interruptor_fn):
    """«QUIÉN HACE CADA COSA». `tarjeta_fn` y `interruptor_fn` son los de
    launcher/tabs/ajustes.py, para que se vea igual que las demás."""
    c = ventana.skin.colores
    t, caja = tarjeta_fn(padre, ventana.skin, "QUIÉN HACE CADA COSA")
    grilla = QGridLayout()
    grilla.setHorizontalSpacing(14)
    grilla.setVerticalSpacing(6)
    caja.addLayout(grilla)
    celdas = {}
    for i, (uso, titulo) in enumerate(FILAS):
        a = QLabel(titulo, t)
        a.setFont(QFont("Segoe UI", 9, QFont.Bold))
        b = QLabel("", t)
        n = QLabel("", t)
        n.setFont(QFont("Segoe UI", 8))
        n.setStyleSheet(f"color: {c['text_secondary']};")
        grilla.addWidget(a, i, 0)
        grilla.addWidget(b, i, 1)
        grilla.addWidget(n, i, 2)
        celdas[uso] = (b, n)
    grilla.setColumnStretch(2, 1)

    respaldo = interruptor_fn(
        ventana, t, caja, "ia_respaldo", "Si la elegida falla, usar la de siempre", True,
        ayuda="sin saldo o caída: el clip sale igual y se avisa en la consola")
    pista = QLabel("Para usar otra IA, pegá su clave en CLAVES.", t)
    pista.setFont(QFont("Segoe UI", 8))
    pista.setStyleSheet(f"color: {c['text_secondary']};")
    caja.addWidget(pista)
    volver = QPushButton("Volver a lo de siempre", t)
    volver.setProperty("btn_role", "secondary")
    fila = QHBoxLayout()
    fila.addWidget(volver)
    fila.addStretch()
    caja.addLayout(fila)
    lay.addWidget(t)

    def pintar():
        usos = ventana.config.get("ia_usos") or {}
        alguna = False
        for uso, (b, n) in celdas.items():
            e = usos.get(uso) if isinstance(usos.get(uso), dict) else None
            if e and e.get("proveedor") in PROVEEDORES:
                alguna = True
                b.setText(PROVEEDORES[e["proveedor"]]["nombre"])
                b.setStyleSheet(f"color: {c['accent_primary']}; font-weight: bold;")
                detalle = e.get("modelo", "")
                if e.get("esfuerzo"):
                    detalle += f" · esfuerzo {nivel(e['esfuerzo']).lower()}"
                n.setText(detalle)
            else:
                b.setText(DE_SIEMPRE[uso])
                b.setStyleSheet(f"color: {c['text_primary']}; font-weight: bold;")
                n.setText("lo de siempre")
        volver.setVisible(alguna)
        t.respaldo_fila.setVisible(alguna)

    def a_lo_de_siempre():
        ventana.config["ia_usos"] = {}
        try:
            ventana._guardar_config(ventana.config)
        except Exception as e:
            ventana.log(f"❌ No se pudo guardar: {e}")
            return
        ventana.log("🤖 Todo vuelve a la IA de siempre.")
        pintar()

    volver.clicked.connect(a_lo_de_siempre)
    t.respaldo_fila = respaldo.parent()
    t.pintar = pintar
    t.boton_volver = volver
    t.celdas = celdas
    ventana.registro.registrar("tarjeta_quien_hace", t)
    pintar()
    return t
