# -*- coding: utf-8 -*-
"""AJUSTES → CLAVES: las API keys que el programa necesita, en un solo lugar.

Un campo donde se pega cualquier key: se reconoce sola de qué servicio es
(Groq empieza con gsk_, Gemini con AQ., Claude con sk-ant-…; las que no
tienen forma fija o la comparten se reconocen probándolas). Abajo, cada
servicio con sus keys y cómo anduvo la última prueba: verde funciona, rojo
no, azul falta o no se probó. Las IAs propias (Claude, ChatGPT…) aparecen
solo si tienen alguna, y al agregarlas se abre la ventana para elegir modelo,
esfuerzo y para qué usarlas (launcher/ia_elegida.py).

Las keys se guardan en el .env al apretar Agregar, sin pasar por el Guardar
de AJUSTES: pegar una key y apretar Agregar ya es hacerlo a propósito, no
se hace de casualidad.

Las pruebas corren en un hilo y vuelven por señal: son llamadas por red y la
interfaz no puede quedarse esperando.
"""
import threading

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QMessageBox, QInputDialog,
)
from PySide6.QtCore import QObject, Signal, QUrl
from PySide6.QtGui import QFont, QDesktopServices

from pipeline import claves
from launcher.tabs import piezas


class Probador(QObject):
    """Prueba keys en su hilo y avisa por señal."""

    resultado = Signal(str, str, dict)
    identificado = Signal(str, str, dict)      # servicio ("" si ninguno), key, prueba

    def __init__(self, padre=None, probar=None):
        super().__init__(padre)
        self._probar = probar

    def probar(self, servicio, key):
        threading.Thread(target=self._trabajo, args=(servicio, key),
                         daemon=True).start()

    def identificar(self, key, entre=None):
        """De qué servicio es una key sin forma conocida: se prueba contra
        los candidatos de una misma empresa, o contra el que eligió el
        usuario (`entre`). Nunca contra varias (pipeline/claves.py)."""
        def trabajo():
            try:
                servicio, res = claves.identificar(key, self._probar or claves.probar,
                                                   entre)
            except Exception as e:
                servicio, res = None, {"estado": claves.RED, "motivo": f"no se pudo probar ({e})"}
            try:
                self.identificado.emit(servicio or "", key, res)
            except RuntimeError:
                pass
        threading.Thread(target=trabajo, daemon=True).start()

    def _trabajo(self, servicio, key):
        try:
            res = (self._probar or claves.probar)(servicio, key)
        except Exception as e:
            res = {"estado": claves.RED, "motivo": f"no se pudo probar ({e})"}
        try:
            self.resultado.emit(servicio, key, res)
        except RuntimeError:
            pass    # se cerro la ventana mientras se probaba


def _color(colores, estado):
    return {
        claves.OK: colores["stat_ok"],
        claves.CUPO: colores["accent_warn"],
        claves.MAL: colores["accent_danger"],
        claves.RED: colores["text_secondary"],
    }.get(estado, colores["accent_primary"])


def _etiqueta(texto, padre, color, tam=9, negrita=False, ancho=None):
    lbl = QLabel(texto, padre)
    f = QFont("Segoe UI", tam)
    f.setBold(negrita)
    lbl.setFont(f)
    lbl.setStyleSheet(f"color: {color}; background: transparent;")
    if ancho:
        lbl.setFixedWidth(ancho)
    return lbl


def construir_seccion(ventana, lay, padre, ruta_env=None, ruta_estado=None,
                      registrar=True, probar=None, al_cambiar=None, al_elegir_ia=None):
    """La tarjeta CLAVES. Las rutas y `probar` se cambian en las pruebas;
    `al_cambiar` avisa a quien use las keys (la búsqueda semanal) y
    `al_elegir_ia`, a la tarjeta «QUIÉN HACE CADA COSA»."""
    colores = ventana.skin.colores
    tarjeta, caja = piezas.tarjeta(padre, ventana.skin)
    titulo = QLabel("CLAVES", tarjeta)
    titulo.setFont(QFont("Segoe UI", 8, QFont.Bold))
    caja.addWidget(titulo)

    fila = QHBoxLayout()
    entrada = QLineEdit(tarjeta)
    entrada.setEchoMode(QLineEdit.Password)
    entrada.setPlaceholderText("Pegá una key acá: se reconoce sola de qué servicio es")
    fila.addWidget(entrada, 1)
    btn_agregar = QPushButton("Agregar", tarjeta)
    btn_agregar.setMinimumWidth(110)
    fila.addWidget(btn_agregar)
    caja.addLayout(fila)

    aviso = _etiqueta("", tarjeta, colores["accent_warn"])
    aviso.setWordWrap(True)
    aviso.hide()
    caja.addWidget(aviso)

    lista = QWidget(tarjeta)
    lista_lay = QVBoxLayout(lista)
    lista_lay.setContentsMargins(0, 0, 0, 0)
    lista_lay.setSpacing(2)
    caja.addWidget(lista)
    lay.addWidget(tarjeta)

    probador = Probador(tarjeta, probar)
    probando = set()          # huellas que se estan probando
    por_reconocer = set()     # keys sin prefijo, esperando ver si son de Ollama

    def avisar(texto):
        aviso.setText(texto)
        aviso.setVisible(bool(texto))

    def cambio():
        if al_cambiar:
            al_cambiar()

    def lanzar(servicio, key):
        probando.add(claves.huella(key))
        probador.probar(servicio, key)

    # ---------------------------------------------------------- dibujo

    def limpiar():
        while lista_lay.count():
            item = lista_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                # deleteLater recien borra en la proxima vuelta del bucle: sin
                # esconderla, la fila vieja se ve debajo de la nueva un rato.
                w.hide()
                w.deleteLater()

    def estado_de(key, estados):
        if claves.huella(key) in probando:
            return {"estado": None, "motivo": "probando…"}
        return claves.estado_de(key, estados) or {"estado": None,
                                                   "motivo": "sin probar"}

    def resumen(keys, estados):
        if not keys:
            return None, "falta"
        es = [estado_de(k, estados) for k in keys]
        if any(e["motivo"] == "probando…" for e in es):
            return None, "probando…"
        if len(keys) == 1:
            return es[0]["estado"], es[0]["motivo"]
        andan = sum(1 for e in es if e["estado"] == claves.OK)
        if andan:
            return claves.OK, f"{andan} de {len(keys)} funcionan"
        if any(e["estado"] == claves.CUPO for e in es):
            return claves.CUPO, "todas sin cupo por ahora"
        if all(e["estado"] == claves.MAL for e in es):
            return claves.MAL, "ninguna funciona"
        return None, "sin probar"

    def fila_servicio(servicio, keys, estados):
        s = claves.SERVICIOS[servicio]
        w = QWidget(lista)
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 3, 0, 3)
        h.setSpacing(10)
        estado, texto = resumen(keys, estados)
        color = _color(colores, estado)
        h.addWidget(_etiqueta("●", w, color, 11))
        h.addWidget(_etiqueta(s["nombre"], w, colores["text_primary"], 10, True, 150))
        h.addWidget(_etiqueta(s["uso"], w, colores["text_secondary"]))
        h.addStretch()
        h.addWidget(_etiqueta(texto, w, color, 9, True))
        if keys and (s.get("propia") or servicio == "gemini"):
            # Gemini es la de siempre: acá solo se elige con qué modelo mira.
            boton = QPushButton("Usos" if s.get("propia") else "Modelo", w)
            boton.setProperty("btn_role", "secondary")
            boton.setFixedHeight(26)
            boton.setToolTip("Modelo, esfuerzo y para qué usarla" if s.get("propia")
                             else "Con qué modelo mira el clip")
            boton.clicked.connect(lambda _=False, sv=servicio, k=keys[0]: abrir_ventana(sv, k))
            h.addWidget(boton)
            w.boton_usos = boton
        elif not keys:
            boton = QPushButton("Cómo conseguirla", w)
            boton.setProperty("btn_role", "secondary")
            boton.setFixedHeight(26)
            boton.setToolTip(s["url"])
            boton.clicked.connect(
                lambda _=False, u=s["url"]: QDesktopServices.openUrl(QUrl(u)))
            h.addWidget(boton)
            w.boton_conseguir = boton
        w.servicio = servicio
        w.resumen = texto
        return w

    def fila_key(servicio, key, estados):
        w = QWidget(lista)
        h = QHBoxLayout(w)
        h.setContentsMargins(22, 1, 0, 1)
        h.setSpacing(10)
        e = estado_de(key, estados)
        color = _color(colores, e["estado"])
        h.addWidget(_etiqueta("•", w, color, 9))
        h.addWidget(_etiqueta(claves.enmascarar(key), w, colores["text_secondary"], 9,
                              False, 128))
        h.addStretch()
        h.addWidget(_etiqueta(e["motivo"], w, color, 9, True))
        quitar = QPushButton("✕", w)
        quitar.setProperty("btn_role", "secondary")
        quitar.setFixedSize(40, 26)
        quitar.setToolTip("Quitar esta key")
        quitar.clicked.connect(lambda _=False: quitar_key(servicio, key))
        h.addWidget(quitar)
        w.servicio = servicio
        w.key = key
        w.estado = e
        return w

    def pintar():
        limpiar()
        estados = claves.leer_estados(ruta_estado)
        for servicio in claves.ORDEN + claves.PROPIAS:
            keys = claves.leer(servicio, ruta_env)
            if not keys and servicio in claves.PROPIAS:
                continue
            lista_lay.addWidget(fila_servicio(servicio, keys, estados))
            for key in keys:
                lista_lay.addWidget(fila_key(servicio, key, estados))

    # --------------------------------------------------------- acciones

    def agregar():
        key = entrada.text().strip()
        if not key:
            return
        servicio = claves.reconocer(key)
        if servicio is None:
            if any(key in claves.leer(s, ruta_env) for s in claves.candidatos(key)):
                avisar("Esa key ya estaba cargada.")
                return
            # Sin forma conocida (Ollama, Mistral) o compartida («sk-» de
            # OpenAI, DeepSeek y Qwen): se pregunta de cuál es y se prueba
            # solo contra esa. Probarla contra todas era darle la clave de
            # una empresa a las otras. Las de Google (Gemini o Vertex) sí se
            # prueban contra las dos: el dueño es el mismo.
            entre = None
            if claves.hay_que_elegir(key):
                elegido = tarjeta.elegir_servicio(claves.candidatos(key))
                if not elegido:
                    avisar("Elegí de qué IA es esa clave para poder probarla.")
                    return
                entre = [elegido]
            por_reconocer.add(key)
            avisar("Probando la clave…" if entre else "Probando de qué IA es…")
            btn_agregar.setEnabled(False)
            probador.identificar(key, entre)
            return
        nombre = claves.SERVICIOS[servicio]["nombre"]
        try:
            nueva = claves.agregar(servicio, key, ruta_env)
        except Exception as e:
            avisar(f"No se pudo guardar: {e}")
            return
        if not nueva:
            avisar("Esa key ya estaba cargada.")
            return
        entrada.clear()
        avisar("")
        ventana.log(f"🔑 Key de {nombre} agregada. Probándola…")
        lanzar(servicio, key)
        pintar()
        cambio()
        if servicio in claves.PROPIAS:
            abrir_ventana(servicio, key)

    def abrir_ventana(servicio, key):
        from launcher import ia_elegida
        return ia_elegida.abrir(ventana, servicio, key, al_guardar=al_elegir_ia)

    def quitar_key(servicio, key):
        nombre = claves.SERVICIOS[servicio]["nombre"]
        if QMessageBox.question(
                ventana, "Quitar key",
                f"¿Quitar la key de {nombre} {claves.enmascarar(key)}?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            claves.quitar(servicio, key, ruta_env)
        except Exception as e:
            avisar(f"No se pudo quitar: {e}")
            return
        ventana.log(f"🔑 Key de {nombre} quitada.")
        pintar()
        cambio()

    activas = set()

    def al_identificar(servicio, key, res):
        por_reconocer.discard(key)
        btn_agregar.setEnabled(True)
        if servicio:
            claves.anotar(key, res, ruta_estado)
            claves.agregar(servicio, key, ruta_env)
            if entrada.text().strip() == key:
                entrada.clear()
            avisar("")
            ventana.log(f"🔑 Key de {claves.SERVICIOS[servicio]['nombre']} agregada.")
            cambio()
            pintar()
            if servicio in claves.PROPIAS:
                abrir_ventana(servicio, key)
        elif res.get("estado") == claves.RED:
            avisar("No pude comprobarla: revisá la conexión y probá de nuevo.")
        else:
            avisar("No la reconozco: no es de esa IA, o no funciona.")

    def elegir_servicio(posibles):
        """De cuál de esas IAs es la clave, según el usuario. None si cerró."""
        nombres = [claves.SERVICIOS[s]["nombre"] for s in posibles]
        nombre, acepto = QInputDialog.getItem(
            ventana, "¿De qué IA es esta clave?",
            "Por cómo empieza puede ser de más de una.\n"
            "Elegí cuál: se prueba solo contra esa.", nombres, 0, False)
        return posibles[nombres.index(nombre)] if acepto and nombre in nombres else None

    def al_probar(servicio, key, res):
        claves.anotar(key, res, ruta_estado)
        probando.discard(claves.huella(key))
        # En la consola, sin ningún pedazo de la key (eso se ve acá, en la
        # lista) y una sola vez por IA: «Gemini activa».
        nombre = claves.SERVICIOS[servicio]["nombre"]
        if res.get("estado") == claves.OK:
            if servicio not in activas:
                activas.add(servicio)
                ventana.log(f"🔑 {nombre} activa.")
        else:
            ventana.log(f"⚠️ Una key de {nombre}: {res.get('motivo', '')} "
                        f"(AJUSTES → IA).")
        pintar()

    def probar_viejas():
        """Las que no se probaron nunca o hace más de un día. Una vez por
        sesión: la llama AJUSTES la primera vez que se muestra."""
        if tarjeta.ya_probo:
            return
        tarjeta.ya_probo = True
        estados = claves.leer_estados(ruta_estado)
        hubo = False
        for servicio in claves.ORDEN + claves.PROPIAS:
            for key in claves.leer(servicio, ruta_env):
                if claves.toca_probar(key, estados):
                    lanzar(servicio, key)
                    hubo = True
        if hubo:
            pintar()

    btn_agregar.clicked.connect(agregar)
    entrada.returnPressed.connect(agregar)
    probador.resultado.connect(al_probar)
    probador.identificado.connect(al_identificar)
    pintar()

    if registrar:
        ventana.registro.registrar("claves", tarjeta)
        ventana.registro.registrar("entrada_clave", entrada)
        ventana.registro.registrar("btn_agregar_clave", btn_agregar)

    tarjeta.ya_probo = False
    tarjeta.pintar = pintar
    tarjeta.agregar = agregar
    tarjeta.elegir_servicio = elegir_servicio
    tarjeta.quitar_key = quitar_key
    tarjeta.probar_viejas = probar_viejas
    tarjeta.abrir_ventana = abrir_ventana
    tarjeta.probador = probador
    tarjeta.entrada = entrada
    tarjeta.btn_agregar = btn_agregar
    tarjeta.aviso = aviso
    tarjeta.lista = lista
    return tarjeta
