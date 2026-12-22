# -*- coding: utf-8 -*-
"""La verificación antes de subir, con el clip lo más grande posible.

Si no abre, queda la de respaldo (launcher/preview_respaldo.py). Lo que cruza
la frontera con el bot es lo mismo en las dos, byte por byte:
  · lee y escribe <video>_METADATA.txt con el formato CLAVE: valor
  · escribe <video>_UPLOAD_DECISION.json con accion/youtube/tiktok/
    borrar_archivos y la clave vieja `aprobar`
  · a los 30 minutos sin decidir, posterga; cerrar con la X, también

Lo que cambia es la ventana:
  · Se arma con el tamaño del clip y de la pantalla donde está el launcher:
    un vertical usa el 90 % del alto; uno ancho, el 70 % del ancho, como una
    ventana sin maximizar. El panel va a la derecha y mide el 20 % del ancho
    (entre 320 y 420). Si el panel no entra, se desplaza; los botones de
    abajo no se mueven nunca.
  · YouTube y TikTok se ven juntos, cada uno con su título A y su B. El que
    está marcado es el que se sube: queda escrito en TITULO_YT / TITULO_TT,
    que es lo único que leen los uploaders. La ventana vieja tenía el
    interruptor A/B pero subía siempre el A, y al cambiar de plataforma se
    olvidaba de lo elegido.
  · Un lugar para avisos arriba del panel, que no ocupa nada si no hay.
"""
import os
import sys
import json
import subprocess

from PySide6.QtWidgets import (
    QDialog, QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QCheckBox, QTextEdit, QLineEdit, QScrollArea, QSlider,
    QMessageBox, QListWidget, QListWidgetItem,
    QSizePolicy,
)
import threading

from PySide6.QtCore import Qt, QTimer, QObject, Signal
from PySide6.QtGui import QFont, QGuiApplication, QTextOption, QColor

from shared.protocol import (
    ruta_metadata, ruta_decision, ruta_render_info, sin_etiquetas, es_video,
)
from shared.paths import programa, SIN_VENTANA

# VLC es opcional, como en la ventana vieja: si no está, el clip se abre en
# el reproductor del sistema. Tiene que ser de los mismos bits que Python
# (launcher/reproductor.py).
from launcher import reproductor  # noqa: E402
reproductor.preparar()
try:
    import vlc
    HAY_VLC = True
except Exception:
    vlc = None
    HAY_VLC = False

TIMEOUT_SEGUNDOS = 1800

# --------------------------------------------------------------- medidas

UMBRAL_ANCHO = 1.1        # más ancho que esto es "ancho"; 1:1 y 5:4 no
ALTO_VERTICAL = 0.90      # verticales y cuadrados: 90 % del alto disponible
ANCHO_ANCHO = 0.70        # anchos: 70 % del ancho, sin maximizar
ALTO_MAX_ANCHO = 0.80
PANEL_FRACCION = 0.20
PANEL_MIN, PANEL_MAX = 320, 420
BARRA_CONTROLES = 44
# Lo que Windows le suma a la ventana: barra de título y bordes.
MARCO = (16, 40)
PROPORCION_POR_DEFECTO = (1080, 1920)


def medidas(ancho_video, alto_video, ancho_disp, alto_disp):
    """Tamaño del video, del panel y de la ventana para esta pantalla.

    Todo sale de porcentajes del área disponible (la pantalla menos la barra
    de tareas), así que sirve igual en 1366×768 que en 2560×1440 y respeta
    el escalado de Windows: Qt ya trabaja en esos pixeles.
    """
    if not ancho_video or not alto_video:
        ancho_video, alto_video = PROPORCION_POR_DEFECTO
    r = ancho_video / alto_video
    panel = max(PANEL_MIN, min(PANEL_MAX, round(ancho_disp * PANEL_FRACCION)))
    if r <= UMBRAL_ANCHO:
        vh = ALTO_VERTICAL * alto_disp - MARCO[1] - BARRA_CONTROLES
        vw = vh * r
        tope = 0.90 * ancho_disp - MARCO[0] - panel
        if vw > tope:
            vw = tope
            vh = vw / r
    else:
        vw = ANCHO_ANCHO * ancho_disp - MARCO[0] - panel
        vh = vw / r
        tope = ALTO_MAX_ANCHO * alto_disp - MARCO[1] - BARRA_CONTROLES
        if vh > tope:
            vh = tope
            vw = vh * r
    vw, vh = max(160, int(vw)), max(160, int(vh))
    return {"video": (vw, vh), "panel": panel,
            "ventana": (vw + panel, vh + BARRA_CONTROLES)}


def dimensiones(video_path):
    """(ancho, alto, segundos) del clip con ffprobe, o None si no se pudo."""
    try:
        res = subprocess.run(
            [programa("ffprobe"), "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height:format=duration",
             "-of", "json", os.path.abspath(video_path)],
            capture_output=True, text=True, timeout=15,
            creationflags=SIN_VENTANA)
        datos = json.loads(res.stdout or "{}")
        s = (datos.get("streams") or [{}])[0]
        w, h = int(s.get("width") or 0), int(s.get("height") or 0)
        dur = float((datos.get("format") or {}).get("duration") or 0)
        return (w, h, dur) if w and h else None
    except Exception:
        return None


# ---------------------------------------------------------- metadata

ORDEN_META = ["TITULO_YT", "TITULO_TT", "DESC_TT", "TAGS_TT",
              "ALT_TITULO_YT", "ALT_TITULO_TT", "ELEGIDO_YT", "ELEGIDO_TT"]


def leer_meta(ruta):
    """El _METADATA.txt como dict. Claves que no conoce, las conserva."""
    meta = {}
    try:
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                clave, dos_puntos, valor = linea.rstrip("\n").partition(":")
                if dos_puntos and clave.strip() and " " not in clave.strip():
                    meta[clave.strip()] = valor.strip()
    except Exception:
        pass
    return meta


def escribir_meta(ruta, meta):
    """Mismo formato que escribe el bot: CLAVE: valor, una por línea."""
    claves = [c for c in ORDEN_META if c in meta] + \
             [c for c in meta if c not in ORDEN_META]
    lineas = []
    for c in claves:
        valor = " ".join(str(meta[c]).split())     # nada de saltos de línea
        if c.startswith(("ALT_", "ELEGIDO_")) and not valor:
            continue
        lineas.append(f"{c}: {valor}")
    # Entero o nada: son los títulos que se van a subir.
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))
    os.replace(tmp, ruta)


def alternativo_valido(a, b):
    """Si B es un título de verdad. El alternativo puede venir vacío o con
    solo los hashtags (" #Shorts #Juego #Gaming"), y eso no se ofrece."""
    from pipeline.seo.juego import texto_del_titulo
    tb = texto_del_titulo(b or "").strip()
    return bool(tb) and tb != texto_del_titulo(a or "").strip()


def titulos(meta, plataforma):
    """(A, B, elegido) de una plataforma. B es None si no hay uno válido.

    Lo que se sube está siempre en TITULO_*; el otro, en ALT_TITULO_*. Si
    se había elegido el B, ELEGIDO_* lo dice y los nombres se acomodan: al
    reabrir un clip postergado, A sigue siendo A.
    """
    sufijo = "YT" if plataforma == "yt" else "TT"
    principal = meta.get(f"TITULO_{sufijo}", "")
    otro = meta.get(f"ALT_TITULO_{sufijo}", "")
    if meta.get(f"ELEGIDO_{sufijo}") == "B":
        a, b, elegido = otro, principal, "B"
    else:
        a, b, elegido = principal, otro, "A"
    if not alternativo_valido(a, b):
        return a if elegido == "A" else b, None, "A"
    return a, b, elegido


def aplicar_eleccion(meta, plataforma, a, b, elegido):
    """Escribe en `meta` lo que se sube (TITULO_*) y lo que no (ALT_*)."""
    sufijo = "YT" if plataforma == "yt" else "TT"
    if b is None:
        meta[f"TITULO_{sufijo}"] = a
        meta.pop(f"ELEGIDO_{sufijo}", None)
        return meta
    sube, queda = (b, a) if elegido == "B" else (a, b)
    meta[f"TITULO_{sufijo}"] = sube
    meta[f"ALT_TITULO_{sufijo}"] = queda
    meta[f"ELEGIDO_{sufijo}"] = elegido
    return meta


def escribir_decision(video_path, accion, youtube=True, tiktok=True,
                      borrar_archivos=False):
    """El archivo que espera el bot. Igual que la ventana vieja."""
    decision = {"accion": accion, "youtube": youtube, "tiktok": tiktok,
                "borrar_archivos": borrar_archivos,
                "aprobar": accion == "subir"}
    with open(ruta_decision(video_path), "w") as f:
        json.dump(decision, f)


def _hms(segundos):
    segundos = max(0, int(segundos or 0))
    return f"{segundos // 60}:{segundos % 60:02d}"


# ---------------------------------------------------------- la ventana

class _Opcion(QFrame):
    """Un título, A o B, que se puede editar y elegir."""

    def __init__(self, letra, texto, colores, al_elegir, padre=None):
        super().__init__(padre)
        self.letra = letra
        self.colores = colores
        self.setObjectName("opcion")
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 8, 10, 8)
        h.setSpacing(10)
        self.marca = QLabel(self)
        self.marca.setFixedWidth(34)
        self.marca.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        h.addWidget(self.marca, 0, Qt.AlignTop)
        # QTextEdit y no QPlainTextEdit: el plano mide el documento en líneas
        # y no en pixeles, y el recuadro quedaba de tres pixeles de alto.
        self.editor = QTextEdit(self)
        self.editor.setAcceptRichText(False)
        self.editor.setPlainText(texto)
        self.editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.editor.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.editor.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.editor.setFrameShape(QFrame.NoFrame)
        self.editor.textChanged.connect(self._ajustar)
        h.addWidget(self.editor, 1)
        self._al_elegir = al_elegir
        self.editor.installEventFilter(self)
        self.elegida = False
        self.pintar(False)

    def eventFilter(self, objeto, evento):
        # Hacer clic para escribir en un título también lo elige.
        if objeto is self.editor and evento.type() == evento.Type.FocusIn:
            self._al_elegir(self.letra)
        return False

    def mousePressEvent(self, evento):
        self._al_elegir(self.letra)
        super().mousePressEvent(evento)

    def _ajustar(self):
        doc = self.editor.document()
        doc.setTextWidth(max(50, self.editor.viewport().width()))
        alto = int(doc.size().height()) + 4
        self.editor.setFixedHeight(max(24, alto))

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._ajustar()

    def texto(self):
        return " ".join(self.editor.toPlainText().split())

    def pintar(self, elegida):
        self.elegida = elegida
        c = self.colores
        borde = c["accent_primary"] if elegida else c["border"]
        fondo = "rgba(30,155,255,0.12)" if elegida else c["bg_input"]
        self.setStyleSheet(
            f"QFrame#opcion {{ border: 1px solid {borde}; border-radius: 6px;"
            f" background: {fondo}; }}")
        color = c["text_primary"] if elegida else c["text_secondary"]
        self.marca.setText(("◉ " if elegida else "○ ") + self.letra)
        self.marca.setStyleSheet(
            f"color: {c['accent_primary'] if elegida else c['text_secondary']};"
            f" font-weight: bold; background: transparent;")
        self.editor.setStyleSheet(
            f"QTextEdit {{ background: transparent; border: none; padding: 0;"
            f" color: {color}; }}")


def _escrito_distinto(a, b):
    """True si son nombres escritos distinto, no solo en mayúsculas."""
    import re as _re
    limpio = lambda x: " ".join(_re.findall(r"[a-z0-9]+", str(x).lower()))
    return limpio(a) != limpio(b)


def misma_saga(fijado, vision):
    from pipeline.vision import misma_saga as misma
    return misma(fijado, vision)


def _coincide(fijado, visto):
    from pipeline.vision import coincide
    return coincide(fijado, visto)


def texto_para_seo(analisis):
    from pipeline.vision import texto_para_seo as texto
    return texto(analisis)


def rehacer_titulos(juego, info):
    """Los títulos de nuevo, con otro juego. Mismo camino que usa el bot,
    con el hashtag del género sumado igual que en pipeline/watcher.py."""
    from pipeline.config import cargar_configuracion
    from pipeline.seo import brain
    from pipeline import generos
    cfg = cargar_configuracion()
    texto = info.get("texto", "")
    genero = info.get("genero") or generos.normalizar(info.get("categoria"))
    meta = brain.generar_metadatos(
        texto, juego, genero,
        cfg.get("api_keys_groq") or [],
        usar_ia=len(texto.split()) >= cfg.get("min_palabras_ia", 5),
        generar_alternativo=cfg.get("ab_titulos_enabled", False),
        vision=texto_para_seo(info.get("vision")))
    if meta and "TAGS_TT" in meta:
        meta["TAGS_TT"] = generos.sumar_hashtag(meta["TAGS_TT"], genero)
    return meta


def juegos_conocidos():
    """{juego: género} para «¿Es otro juego?»: los del fijador más los
    nombres de la librería de .exe (pipeline/deteccion.py)."""
    from pipeline.config import cargar_configuracion
    from pipeline import generos, deteccion
    juegos = {}
    try:
        for info in deteccion.libreria().values():
            for nombre in info.get("nombres") or []:
                juegos.setdefault(nombre, generos.normalizar(info.get("categoria")))
    except Exception:
        pass
    try:
        juegos.update(generos.todos(cargar_configuracion()))
    except Exception:
        pass
    return juegos


def _sin_tildes(texto):
    import unicodedata
    texto = unicodedata.normalize("NFD", str(texto or "").lower())
    return "".join(ch for ch in texto if unicodedata.category(ch) != "Mn")


def lista_de_otros(juegos, genero, actual="", buscar=""):
    """Lo que muestra «¿Es otro juego?»: [(encabezado, [juegos])].

    Primero los del mismo género que vio Gemini; después el resto, por
    orden alfabético. Sin el juego del clip, y filtrado por lo buscado
    (sin mayúsculas ni tildes).
    """
    buscar = _sin_tildes(buscar).strip()
    actual = _sin_tildes(actual).strip()
    mismos, otros = [], []
    for nombre in sorted(juegos, key=_sin_tildes):
        clave = _sin_tildes(nombre)
        if clave == actual or (buscar and buscar not in clave):
            continue
        (mismos if genero and juegos[nombre] == genero else otros).append(nombre)
    grupos = []
    if mismos:
        grupos.append((genero, mismos))
    if otros:
        grupos.append(("OTROS" if mismos else "", otros))
    return grupos


class _Rehacedor(QObject):
    """Rehace los títulos en un hilo y vuelve por señal."""

    listo = Signal(str, dict)
    falla = Signal(str)

    def __init__(self, padre, funcion):
        super().__init__(padre)
        self._funcion = funcion
        self.corriendo = False

    def arrancar(self, juego, info):
        self.corriendo = True
        threading.Thread(target=self._trabajo, args=(juego, info), daemon=True).start()

    def _trabajo(self, juego, info):
        try:
            meta = self._funcion(juego, info) or {}
        except Exception as e:
            self.corriendo = False
            try:
                self.falla.emit(f"{type(e).__name__}: {e}")
            except RuntimeError:
                pass
            return
        self.corriendo = False
        try:
            self.listo.emit(juego, meta)
        except RuntimeError:
            pass     # se cerró la ventana mientras tanto


def _deshacer_edicion(video_path, info, quitar):
    from pipeline import config, edicion
    config.recargar()
    return edicion.rehacer(video_path, info, quitar)


class _Deshacedor(QObject):
    """Rehace el clip sin una edición, en un hilo: es un render entero."""
    listo = Signal(dict)
    falla = Signal(str)

    def __init__(self, padre, funcion):
        super().__init__(padre)
        self._funcion = funcion
        self.corriendo = False

    def arrancar(self, video_path, info, quitar):
        self.corriendo = True
        threading.Thread(target=self._trabajo, args=(video_path, info, quitar),
                         daemon=True).start()

    def _trabajo(self, video_path, info, quitar):
        try:
            nueva = self._funcion(video_path, info, quitar)
        except Exception as e:
            self.corriendo = False
            self._emitir(self.falla, str(e) or type(e).__name__)
            return
        self.corriendo = False
        self._emitir(self.listo, nueva)

    @staticmethod
    def _emitir(senal, dato):
        try:
            senal.emit(dato)
        except RuntimeError:
            pass     # se cerró la ventana mientras rehacía


class _TextoAjustado(QTextEdit):
    """Un texto de varias líneas que crece con lo que tiene adentro.

    La descripción era un QPlainTextEdit, y la skin les pone a esos la letra
    de la consola: se veía distinta del resto y cortada con una barra.
    """

    def __init__(self, texto, colores, padre=None):
        super().__init__(padre)
        self.setAcceptRichText(False)
        self.setPlainText(texto)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet(
            f"QTextEdit {{ background: {colores['bg_input']};"
            f" color: {colores['text_primary']};"
            f" border: 1px solid {colores['border_input']}; border-radius: 5px;"
            f" padding: 4px 6px; }}")
        self.textChanged.connect(self._ajustar)

    def _ajustar(self):
        doc = self.document()
        doc.setTextWidth(max(50, self.viewport().width()))
        self.setFixedHeight(max(40, int(doc.size().height()) + 14))

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._ajustar()


class _Plataforma(QWidget):
    """YouTube o TikTok: la casilla, los títulos A/B y, en TikTok, el resto."""

    def __init__(self, clave, nombre, meta, colores, marcada, padre=None):
        super().__init__(padre)
        self.clave = clave
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.casilla = QCheckBox(nombre, self)
        self.casilla.setChecked(marcada)
        f = self.casilla.font()
        f.setBold(True)
        self.casilla.setFont(f)
        v.addWidget(self.casilla)

        a, b, elegido = titulos(meta, clave)
        self.hay_b = b is not None
        rotulo = "TÍTULO · ELEGÍ CUÁL SE SUBE" if self.hay_b else "TÍTULO"
        v.addWidget(_rotulo(rotulo, self, colores))
        self.opciones = {"A": _Opcion("A", a, colores, self.elegir, self)}
        v.addWidget(self.opciones["A"])
        if self.hay_b:
            self.opciones["B"] = _Opcion("B", b, colores, self.elegir, self)
            v.addWidget(self.opciones["B"])
        self.elegido = elegido if self.hay_b else "A"
        self.elegir(self.elegido)

    def elegir(self, letra):
        if letra not in self.opciones:
            return
        self.elegido = letra
        for l, op in self.opciones.items():
            op.pintar(l == letra)

    def aplicar(self, meta):
        a = self.opciones["A"].texto()
        b = self.opciones["B"].texto() if self.hay_b else None
        return aplicar_eleccion(meta, self.clave, a, b, self.elegido)


def _rotulo(texto, padre, colores):
    lbl = QLabel(texto, padre)
    f = QFont("Segoe UI", 8)
    f.setBold(True)
    lbl.setFont(f)
    lbl.setStyleSheet(f"color: {colores['text_secondary']}; letter-spacing: 1px;"
                      f" background: transparent;")
    return lbl


def _separador(padre, colores):
    s = QFrame(padre)
    s.setFixedHeight(1)
    s.setStyleSheet(f"background: {colores['border']};")
    return s


class VentanaRevision(QDialog):
    """La verificación. No modal: el launcher sigue respondiendo."""

    def __init__(self, parent, video_path, colores, marcadas=(True, True),
                 modo_prueba=False, datos_video=None, pantalla=None,
                 usar_vlc=True, rehacer=None, al_adoptar=None, deshacer=None,
                 juegos=None):
        super().__init__(parent)
        self.video_path = video_path
        self._usar_vlc = usar_vlc
        self.meta_path = ruta_metadata(video_path)
        self.colores = colores
        self.modo_prueba = modo_prueba
        self._decidido = False
        self._vlc_instancia = None
        self._vlc = None
        self._arrastrando = False
        # Quién guarda un nombre oficial para los próximos clips (el launcher).
        self._al_adoptar = al_adoptar
        # {juego: género} para «¿Es otro juego?».
        self._juegos = juegos if juegos is not None else juegos_conocidos()
        self._rehacedor = _Rehacedor(self, rehacer or rehacer_titulos)
        self._rehacedor.listo.connect(self._titulos_rehechos)
        self._rehacedor.falla.connect(self._no_se_pudo_rehacer)
        # Deshacer una edición de la fase 3 vuelve a renderizar el clip.
        self._deshacedor = _Deshacedor(self, deshacer or _deshacer_edicion)
        self._deshacedor.listo.connect(self._deshecho)
        self._deshacedor.falla.connect(self._no_se_pudo_deshacer)

        titulo = f"Verificación · {os.path.basename(video_path)}"
        if modo_prueba:
            titulo = f"🧪 MODO PRUEBA · no se publica · {titulo}"
        self.setWindowTitle(titulo)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setObjectName("revision")
        self.setStyleSheet(f"QDialog#revision {{ background: {colores['bg_primary']}; }}")

        self.meta = leer_meta(self.meta_path)
        self.info = {}
        try:
            with open(ruta_render_info(video_path), encoding="utf-8") as f:
                # Los avisos se arman con lo que hay acá (lo que vio Gemini,
                # el juego, los motivos de cada edición) y se muestran con
                # formato: un clip de antes puede traer etiquetas guardadas.
                self.info = sin_etiquetas(json.load(f))
        except Exception:
            pass
        if not isinstance(self.info, dict):
            self.info = {}

        datos = datos_video if datos_video is not None else dimensiones(video_path)
        self.ancho_video, self.alto_video, self.duracion = datos or (0, 0, 0)
        area = self._area_disponible(parent)
        geo = pantalla or (area[2], area[3])
        self.medidas = medidas(self.ancho_video, self.alto_video,
                               geo[0], geo[1])

        self._armar(marcadas)
        self.resize(*self.medidas["ventana"])
        # Centrada en la pantalla, no sobre el launcher: es más grande que él
        # y centrada ahí se salía por un costado.
        if pantalla is None:
            w, h = self.medidas["ventana"]
            self.move(area[0] + max(0, (area[2] - w - MARCO[0]) // 2),
                      area[1] + max(0, (area[3] - h - MARCO[1]) // 2))

        self._restante = TIMEOUT_SEGUNDOS
        self._reloj = QTimer(self)
        self._reloj.timeout.connect(self._tic)
        self._reloj.start(1000)

        self._reloj_video = QTimer(self)
        self._reloj_video.setInterval(250)
        self._reloj_video.timeout.connect(self._pintar_tiempo)
        self._video_pendiente = False
        if usar_vlc and HAY_VLC:
            QTimer.singleShot(200, self._arrancar_video)

        if modo_prueba:
            self.agregar_aviso("ambar", "<b>Modo prueba:</b> no se publica nada. "
                               "El clip va a la carpeta Prueba.")
        self._avisos_de_gemini()
        # Un clip renderizado con la fase 3 trae lo que se le editó; uno de
        # antes, solo las propuestas de Gemini para juzgar.
        if "edicion" in self.info:
            self._ediciones()
        else:
            self._propuestas_en_prueba()

    # ------------------------------------------- fase 2: en prueba (sombra)

    def _propuestas_en_prueba(self):
        """Recorte, música y subtítulos que Gemini propone. No se aplican:
        se muestran con 👍/👎 y lo que digas queda anotado (pipeline.sombra)."""
        from pipeline.vision import ordenar_cortes
        self.propuestas = {}
        vision = self.info.get("vision") or {}
        if not vision.get("ok") or vision.get("bloqueado"):
            return
        duracion = self.duracion or max(
            [c.get("hasta", 0) for c in vision.get("cortar") or []] + [0]) + 60
        cortes = ordenar_cortes(vision.get("cortar") or [], duracion)
        if cortes:
            partes = [f"{_hms(c['desde'])}–{_hms(c['hasta'])}"
                      + (f" ({c['motivo']})" if c.get("motivo") else "")
                      for c in cortes]
            quedaria = ""
            if self.duracion:
                cortado = sum(c["hasta"] - c["desde"] for c in cortes)
                quedaria = (f" Quedaría en {_hms(self.duracion - cortado)} "
                            f"de {_hms(self.duracion)}.")
            ver = [(f"Ver {_hms(c['desde'])}",
                    lambda _=False, t=c["desde"]: self.ir_a(t)) for c in cortes[:2]]
            self._propuesta("recorte", cortes,
                            f"✂️ <b>En prueba · recorte:</b> cortaría "
                            f"{', '.join(partes)}.{quedaria}", ver)
        musica = vision.get("musica") or {}
        if musica.get("sugerida"):
            usada = self.info.get("music") or "Sin música"
            motivo = f" — {musica['motivo']}" if musica.get("motivo") else ""
            self._propuesta("musica", musica,
                            f"🎵 <b>En prueba · música:</b> pondría "
                            f"<b>{musica['sugerida']}</b>{motivo}. Se usó: {usada}.")
        dudas = vision.get("subtitulos") or []
        if dudas:
            partes = [f"en {_hms(d['segundo'])} dice «{d['escrito']}» y se escucha "
                      f"«{d['se_escucha']}»" for d in dudas[:3]]
            ver = [(f"Ver {_hms(d['segundo'])}",
                    lambda _=False, t=d["segundo"]: self.ir_a(t)) for d in dudas[:1]]
            self._propuesta("subtitulos", dudas,
                            f"📝 <b>En prueba · subtítulos:</b> {'; '.join(partes)}.",
                            ver)

    # --------------------------------------------- fase 3: lo que se editó

    def _ediciones(self):
        """Lo que la fase 3 le hizo al clip (pipeline.edicion), en verde, con
        Deshacer y 👍/👎 para el registro de aciertos."""
        self.ediciones = {}
        ed = self.info.get("edicion") or {}
        cortes = ed.get("recorte") or []
        # Con gancho, el clip arranca unos segundos después: los «Ver» se corren.
        g = ed.get("gancho")
        corrido = (g["hasta"] - g["desde"]) if g else 0.0
        if g:
            self._edicion("gancho", g,
                          f"🪝 <b>Editado · gancho:</b> el clip arranca con "
                          f"{_hms(g['desde'])}–{_hms(g['hasta'])}, el momento más fuerte, "
                          f"y sigue en orden después de un flash.",
                          [("Ver 0:00", lambda _=False: self.ir_a(0))])
        if cortes:
            partes = [f"{_hms(c['desde'])}–{_hms(c['hasta'])}"
                      + (f" ({c['motivo']})" if c.get("motivo") else "") for c in cortes]
            dur = ed.get("duracion_original") or 0
            quedo = dur - sum(c["hasta"] - c["desde"] for c in cortes)
            self._edicion("recorte", cortes,
                          f"✂️ <b>Editado · recorte:</b> saqué {', '.join(partes)}. "
                          f"Quedó en {_hms(quedo)} de {_hms(dur)}.")
        cambios = ed.get("subtitulos") or []
        if cambios:
            from pipeline.edicion import mover_tiempo
            partes = [f"en {_hms(h['segundo'])}, «{h['de']}» → «{h['a']}»" for h in cambios]
            donde = mover_tiempo(cambios[0]["segundo"], cortes)
            donde = donde + corrido if donde is not None else None
            ver = ([(f"Ver {_hms(donde)}", lambda _=False, t=donde: self.ir_a(t))]
                   if donde is not None else [])
            self._edicion("subtitulos", cambios,
                          f"📝 <b>Editado · subtítulos:</b> {'; '.join(partes)}.", ver)
        musica = ed.get("musica")
        if musica:
            usada = self.info.get("music") or "Sin música"
            que = ("sin música" if musica["estilo"] == "ninguna"
                   else f"{musica['estilo']} ({usada})")
            motivo = f" — {musica['motivo']}" if musica.get("motivo") else ""
            self._edicion("musica", musica,
                          f"🎵 <b>Editado · música:</b> {que}{motivo}.")
        # Los memes (pipeline/memes.py): uno por caja, para quitar solo ese.
        from pipeline import memes as memes_mod
        lista = ed.get("memes") or []
        for m, (desde, _) in zip(lista, memes_mod.cuando_suena(lista)):
            desde += corrido
            estilo = ("pantalla completa" if ed.get("memes_estilo") == "completa"
                      else "recuadro")
            if m.get("sugerido"):
                por = f" — {m['motivo']}" if m.get("motivo") else ""
                texto = (f"😂 <b>Editado · meme sugerido por YouClips:</b> «{m['nombre']}» "
                         f"en {_hms(desde)}{por}. Dura {m['duracion']:.0f} s ({estilo}).")
            else:
                texto = (f"😂 <b>Editado · meme:</b> «{m['nombre']}» en {_hms(desde)}, al "
                         f"decir «{m['frase']}». Dura {m['duracion']:.0f} s ({estilo}).")
            self._edicion(
                memes_mod.clave(m), m, texto,
                [(f"Ver {_hms(desde)}", lambda _=False, t=desde: self.ir_a(t))],
                quitar="Quitar", registro="memes")

    def _edicion(self, tipo, propuesta, texto, botones=(), quitar="Deshacer",
                 registro=None):
        caja = None

        def juzgar(bien):
            from pipeline import sombra
            try:
                sombra.anotar(registro or tipo, os.path.basename(self.video_path),
                              propuesta, bien)
            except Exception as e:
                print(f"No se pudo anotar: {e}")
                return
            for b in caja.botones[-2:]:
                b.hide()
            caja.lbl.setText(caja.lbl.text() + (" <i>Anotado: bien.</i>" if bien
                                                else " <i>Anotado: mal.</i>"))
        caja = self.agregar_aviso(
            "verde", texto, list(botones) + [
                (quitar, lambda _=False: self._deshacer(tipo)),
                ("👍", lambda _=False: juzgar(True)),
                ("👎", lambda _=False: juzgar(False))])
        caja.texto_original = texto
        self.ediciones[tipo] = caja
        return caja

    def _botones_de_decision(self, habilitados):
        for b in (self.btn_subir, self.btn_despues, self.btn_descartar):
            b.setEnabled(habilitados)
        self.btn_subir.setText("✅  Subir" if habilitados else "⏳  Rehaciendo el clip…")

    def _deshacer(self, tipo):
        # De a una cosa: rehacer el clip y rehacer los títulos escriben los
        # dos el registro del clip, y cada uno vuelve a prender «Subir» al
        # terminar. Juntos, «Subir» se prendía con el clip a medio rehacer y
        # salía la versión con justo lo que se había pedido quitar.
        if self._decidido or self._deshacedor.corriendo or self._rehacedor.corriendo:
            return
        from pipeline.edicion import nombre
        caja = self.ediciones.get(tipo)
        if caja is not None:
            caja.lbl.setText(f"<b>Deshaciendo {nombre(tipo)}…</b> vuelvo a armar "
                             f"el clip desde el original (tarda lo que un render).")
            for b in caja.botones:
                b.hide()
        self._botones_de_decision(False)
        # El reproductor suelta el archivo: en Windows no se puede reemplazar
        # un video abierto.
        self._cerrar_vlc()
        self._deshaciendo = tipo
        self._deshacedor.arrancar(self.video_path, dict(self.info), [tipo])

    def _deshecho(self, info):
        from pipeline.edicion import nombre
        tipo = getattr(self, "_deshaciendo", "")
        self.info = sin_etiquetas(info)
        caja = self.ediciones.get(tipo)
        if caja is not None:
            caja.lbl.setText(f"<b>Deshecho · {nombre(tipo)}.</b> "
                             f"El clip ya quedó sin eso.")
        try:
            datos = dimensiones(self.video_path)
            if datos:
                self.ancho_video, self.alto_video, self.duracion = datos
                partes = [os.path.basename(self.video_path), _hms(self.duracion),
                          f"{self.ancho_video}×{self.alto_video}"]
                self.lbl_datos.setText("  ·  ".join(partes))
        except Exception:
            pass
        self._botones_de_decision(True)
        self._volver_a_ver()

    def _no_se_pudo_deshacer(self, motivo):
        tipo = getattr(self, "_deshaciendo", "")
        caja = self.ediciones.get(tipo)
        if caja is not None:
            caja.lbl.setText(caja.texto_original
                             + f" <i>No se pudo deshacer: {motivo}.</i>")
            for b in caja.botones:
                b.show()
        self._botones_de_decision(True)
        self._volver_a_ver()

    def _volver_a_ver(self):
        if self._usar_vlc and HAY_VLC and not self._decidido:
            QTimer.singleShot(200, self._iniciar_vlc)

    def _propuesta(self, tipo, propuesta, texto, botones=()):
        caja = None

        def juzgar(bien):
            from pipeline import sombra
            try:
                sombra.anotar(tipo, os.path.basename(self.video_path),
                              propuesta, bien)
            except Exception as e:
                print(f"No se pudo anotar la prueba: {e}")
                return
            for b in caja.botones[-2:]:
                b.hide()
            caja.lbl.setText(caja.lbl.text() + (" <i>Anotado: bien.</i>" if bien
                                                else " <i>Anotado: mal.</i>"))
        caja = self.agregar_aviso(
            "azul", texto, list(botones) + [("👍 Bien", lambda _=False: juzgar(True)),
                                           ("👎 Mal", lambda _=False: juzgar(False))])
        self.propuestas[tipo] = caja
        return caja

    # --------------------------------------------------- lo que vio Gemini

    def _avisos_de_gemini(self):
        """Los avisos que dejó el análisis del clip (pipeline.vision)."""
        vision = self.info.get("vision") or {}
        multi = self.info.get("multiclips")
        if multi:
            clips = multi.get("clips") or []
            lista = "; ".join(f"{i}) {c.get('juego') or 'sin detectar'} · "
                              f"{_hms(c.get('duracion') or 0)}" for i, c in enumerate(clips, 1))
            self.agregar_aviso(
                "verde", f"🎞️ <b>Multiclips:</b> {len(clips)} clips unidos en orden "
                f"({multi.get('razon')}). {lista}.")
        fijado = self.info.get("juego_fijado") or ""
        usado = self.info.get("juego") or ""
        self.aviso_juego = None
        if "vision" in self.info and not vision.get("ok"):
            # F15 (19/11): sin Gemini, el clip pasa siempre por acá.
            motivo = f" ({vision['error']})" if vision.get("error") else ""
            self.agregar_aviso(
                "ambar", f"<b>Gemini no pudo mirar este clip</b>{motivo}. "
                f"Revisá vos que el juego sea el correcto y que no se vea "
                f"nada privado.")
        if vision.get("bloqueado"):
            self.agregar_aviso(
                "rojo", "<b>YouClips no pudo mirar este clip por su contenido.</b> "
                "Puede haber algo que no conviene publicar: miralo entero antes "
                "de subirlo.")
        musica_agregada = (self.info.get("music") or "Sin música") != "Sin música"
        if self.duracion > 60 and ((vision.get("musica") or {}).get("juego_tiene_musica")
                                   or musica_agregada):
            self.agregar_aviso(
                "ambar", f"<b>Dura {_hms(self.duracion)} y tiene música.</b> Con más de "
                "1 minuto, si YouTube encuentra música con derechos, bloquea el Short.")
        for s in vision.get("sensible") or []:
            momento = _hms(s.get("segundo", 0))
            que = ("Se ve algo privado" if s.get("tipo") == "privacidad"
                   else "Posible contenido sensible")
            self.agregar_aviso(
                "rojo", f"<b>{que} en {momento}:</b> "
                f"{s.get('detalle', '')}",
                [(f"Ver {momento}", lambda _=False, t=s.get("segundo", 0): self.ir_a(t))])
        visto = vision.get("juego") or ""
        detectado = self.info.get("juego_detectado")
        if detectado:
            # El juego salió de la PC del juego: es el que estaba abierto. Solo
            # se avisa si Gemini ve otra saga (una reacción en el navegador de
            # esta PC, por ejemplo).
            from pipeline.vision import elegir_entre
            if (visto and usado and not _coincide(usado, visto)
                    and not misma_saga(usado, vision)
                    and not elegir_entre(detectado.get("nombres"), visto)):
                self.aviso_juego = self.agregar_aviso(
                    "ambar", f"En la PC del juego estaba abierto <b>«{usado}»</b> "
                    f"({detectado.get('exe', '')}), pero en el clip se ve <b>«{visto}»</b>. "
                    f"Si es una reacción o un clip de otra cosa, usá el que se ve.",
                    [(f"Usar «{visto}»", lambda _=False: self._rehacer_con(visto))])
            return
        if fijado and usado and fijado != usado:
            self.aviso_juego = self.agregar_aviso(
                "ambar", f"<b>El juego no era «{fijado}».</b> Por imagen y audio es "
                f"<b>«{usado}»</b>, y los títulos ya se armaron con ese. "
                f"Revisá el fijador.",
                [(f"Usar el que fijé ({fijado})",
                  lambda _=False: self._rehacer_con(fijado))])
        elif visto and fijado and not _coincide(fijado, visto):
            if misma_saga(fijado, vision):
                # Misma saga, otra entrega: Gemini no conoce las nuevas ni
                # las betas. Manda el fijado y no se ofrece nada.
                return
            # Lo vio, pero sin seguridad: no se cambió nada, solo se avisa.
            confianza = vision.get("confianza", 0)
            self.aviso_juego = self.agregar_aviso(
                "ambar", f"Podría ser <b>«{visto}»</b> "
                f"({confianza:.0%}), pero YouClips no está seguro: los títulos quedaron con "
                f"«{fijado}».",
                [(f"Usar «{visto}»", lambda _=False: self._rehacer_con(visto))])
        elif visto and fijado and usado == fijado and _escrito_distinto(fijado, visto):
            # Es el mismo juego, pero Gemini lo nombra como se llama de
            # verdad: "COD MW4 WARZONE" salía así en el título y en el hashtag.
            self.aviso_juego = self.agregar_aviso(
                "azul", f"YouClips lo reconoce como <b>«{visto}»</b>. ¿Usar ese nombre en "
                f"el título y el hashtag? Queda para los próximos clips.",
                [(f"Usar «{visto}»",
                  lambda _=False: self._usar_nombre_oficial(fijado, visto))])

    def _usar_nombre_oficial(self, escrito, oficial):
        if self._al_adoptar is not None:
            try:
                self._al_adoptar(escrito, oficial)
            except Exception as e:
                print(f"No se pudo guardar el nombre oficial: {e}")
        self._rehacer_con(oficial)

    def _genero_de(self, juego):
        clave = _sin_tildes(juego).strip()
        for nombre, genero in self._juegos.items():
            if _sin_tildes(nombre).strip() == clave:
                return genero
        return ""

    def _rehacer_con(self, juego, genero=None):
        """Rehace los títulos con otro juego, en un hilo (llama a Groq). El
        género pasa a ser el de ese juego, si se lo conoce."""
        if self._decidido or self._rehacedor.corriendo or self._deshacedor.corriendo:
            return
        self._genero_previo = self.info.get("genero")
        genero = genero or self._genero_de(juego)
        if genero:
            self.info["genero"] = genero
        self.btn_subir.setEnabled(False)
        self._estado_otro(f"Rehaciendo los títulos con «{juego}»…", trabajando=True)
        if self.aviso_juego is not None:
            self.aviso_juego.lbl.setText(f"Rehaciendo los títulos con «{juego}»…")
            for b in self.aviso_juego.botones:
                b.setEnabled(False)
        self._rehacedor.arrancar(juego, dict(self.info))

    def _titulos_rehechos(self, juego, nuevos):
        if self._decidido:
            return
        meta = dict(self.meta)
        for c in ("ELEGIDO_YT", "ELEGIDO_TT", "ALT_TITULO_YT", "ALT_TITULO_TT"):
            meta.pop(c, None)
        meta.update({k: v for k, v in nuevos.items()
                     if k in ("TITULO_YT", "TITULO_TT", "DESC_TT", "TAGS_TT",
                              "ALT_TITULO_YT", "ALT_TITULO_TT")})
        self.meta = meta
        try:
            escribir_meta(self.meta_path, meta)
        except Exception as e:
            print(f"Error guardando los títulos rehechos: {e}")
        # El registro del clip tiene que decir el juego con el que se subió.
        self.info["juego"] = juego
        for clave in ("VERSION_SEO", "MODELO_SEO"):
            if nuevos.get(clave):
                self.info[clave.lower()] = nuevos[clave]
        try:
            with open(ruta_render_info(self.video_path), "w", encoding="utf-8") as f:
                json.dump(self.info, f, ensure_ascii=False)
        except Exception:
            pass
        self._reponer_plataformas()
        self.descripcion.setPlainText(meta.get("DESC_TT", ""))
        self.tags.setText(meta.get("TAGS_TT", ""))
        self.tags.setCursorPosition(0)
        self.lbl_juego.setText(f"🎮  {juego}")
        self._estado_otro(f"Títulos rehechos con «{juego}».")
        self._llenar_otros()
        if self.aviso_juego is not None:
            self.aviso_juego.lbl.setText(f"Títulos rehechos con «{juego}».")
            for b in self.aviso_juego.botones:
                b.hide()
        self.btn_subir.setEnabled(not self._deshacedor.corriendo)

    def _no_se_pudo_rehacer(self, motivo):
        if getattr(self, "_genero_previo", None) is not None:
            self.info["genero"] = self._genero_previo
        self._estado_otro(f"No se pudieron rehacer los títulos: {motivo}")
        if self.aviso_juego is not None:
            self.aviso_juego.lbl.setText(f"No se pudieron rehacer los títulos: {motivo}")
            for b in self.aviso_juego.botones:
                b.setEnabled(True)
        self.btn_subir.setEnabled(not self._deshacedor.corriendo)

    def _reponer_plataformas(self):
        c = self.colores
        for nombre, clave, rotulo in (("youtube", "yt", "📺  YouTube Shorts"),
                                      ("tiktok", "tt", "🎵  TikTok")):
            viejo = getattr(self, nombre)
            nuevo = _Plataforma(clave, rotulo, self.meta, c,
                                viejo.casilla.isChecked(), viejo.parentWidget())
            self._lay_contenido.replaceWidget(viejo, nuevo)
            viejo.hide()
            viejo.deleteLater()
            setattr(self, nombre, nuevo)

    # ------------------------------------------------------------ armado

    @staticmethod
    def _area_disponible(parent):
        pantalla = None
        if parent is not None and parent.isVisible():
            pantalla = QGuiApplication.screenAt(parent.geometry().center())
        pantalla = pantalla or QGuiApplication.primaryScreen()
        if pantalla is None:
            return (0, 0, 1920, 1040)
        g = pantalla.availableGeometry()
        return (g.x(), g.y(), g.width(), g.height())

    def _armar(self, marcadas):
        c = self.colores
        vw, vh = self.medidas["video"]
        raiz = QHBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        # --- el video y sus controles
        columna = QVBoxLayout()
        columna.setSpacing(0)
        self.marco_video = QFrame(self)
        self.marco_video.setObjectName("marco_video")
        self.marco_video.setStyleSheet("QFrame#marco_video { background: black; }")
        self.marco_video.setMinimumSize(160, 160)
        self.marco_video.resize(vw, vh)
        self.marco_video.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        # VLC dibuja en la ventana nativa de este marco.
        self.marco_video.setAttribute(Qt.WA_NativeWindow, True)
        vv = QVBoxLayout(self.marco_video)
        self.sin_reproductor = QPushButton("▶  Abrir en el reproductor", self.marco_video)
        self.sin_reproductor.clicked.connect(self._abrir_afuera)
        self.sin_reproductor.setVisible(not HAY_VLC)
        vv.addStretch()
        vv.addWidget(self.sin_reproductor, 0, Qt.AlignCenter)
        vv.addStretch()
        columna.addWidget(self.marco_video, 1)
        columna.addWidget(self._armar_controles())
        raiz.addLayout(columna, 1)

        # --- el panel
        panel = QFrame(self)
        panel.setObjectName("panel_revision")
        panel.setFixedWidth(self.medidas["panel"])
        panel.setStyleSheet(
            f"QFrame#panel_revision {{ background: {c['bg_primary']};"
            f" border-left: 1px solid {c['border']}; }}")
        fuera = QVBoxLayout(panel)
        fuera.setContentsMargins(0, 0, 0, 12)
        fuera.setSpacing(10)

        contenido = QWidget()
        contenido.setObjectName("contenido_revision")
        contenido.setStyleSheet(
            f"QWidget#contenido_revision {{ background: {c['bg_primary']}; }}")
        v = QVBoxLayout(contenido)
        v.setContentsMargins(16, 14, 16, 4)
        v.setSpacing(10)
        v.addLayout(self._armar_cabecera(contenido))
        self._armar_otro_juego(contenido, v)
        self._lay_contenido = v

        self.caja_avisos = QVBoxLayout()
        self.caja_avisos.setSpacing(8)
        v.addLayout(self.caja_avisos)

        v.addWidget(_separador(contenido, c))
        self.youtube = _Plataforma("yt", "📺  YouTube Shorts", self.meta, c,
                                   marcadas[0], contenido)
        v.addWidget(self.youtube)
        v.addWidget(_separador(contenido, c))
        self.tiktok = _Plataforma("tt", "🎵  TikTok", self.meta, c,
                                  marcadas[1], contenido)
        v.addWidget(self.tiktok)

        v.addWidget(_rotulo("DESCRIPCIÓN", contenido, c))
        self.descripcion = _TextoAjustado(self.meta.get("DESC_TT", ""), c, contenido)
        v.addWidget(self.descripcion)
        v.addWidget(_rotulo("TAGS", contenido, c))
        self.tags = QLineEdit(self.meta.get("TAGS_TT", ""), contenido)
        # Desde el principio: si no, se veía el final ("…al #codmw4warzone").
        self.tags.setCursorPosition(0)
        v.addWidget(self.tags)
        v.addStretch()

        self.desplazamiento = QScrollArea(panel)
        self.desplazamiento.setWidget(contenido)
        self.desplazamiento.setWidgetResizable(True)
        self.desplazamiento.setFrameShape(QFrame.NoFrame)
        self.desplazamiento.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.desplazamiento.verticalScrollBar().setStyleSheet(
            f"QScrollBar:vertical {{ background: {c['bg_secondary']}; width: 10px;"
            f" margin: 0; border-radius: 5px; }}"
            f"QScrollBar::handle:vertical {{ background: {c['text_secondary']};"
            f" min-height: 40px; border-radius: 5px; }}"
            "QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"
            "QScrollBar::add-page, QScrollBar::sub-page { background: none; }")
        fuera.addWidget(self.desplazamiento, 1)

        abajo = QVBoxLayout()
        abajo.setContentsMargins(16, 0, 16, 0)
        abajo.setSpacing(8)
        self.btn_subir = QPushButton("✅  Subir", panel)
        self.btn_subir.setMinimumHeight(38)
        self.btn_subir.setStyleSheet(
            f"QPushButton {{ font-weight: bold; background: {c['accent_ok']};"
            f" color: white; border-radius: 6px; }}"
            f"QPushButton:hover {{ background: {c['ok_hover']}; }}")
        self.btn_subir.clicked.connect(self._subir)
        abajo.addWidget(self.btn_subir)

        self.btn_despues = QPushButton("⏭  Dejar para después", panel)
        self.btn_despues.setToolTip("Vuelve a la cola mañana. No se sube ni se borra.")
        self.btn_despues.setProperty("btn_role", "secondary")
        self.btn_despues.clicked.connect(self._postergar)
        self.btn_descartar = QPushButton("🗑  Descartar", panel)
        self.btn_descartar.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {c['danger_hover']};"
            f" border: 1px solid rgba(220,38,38,0.5); border-radius: 6px; }}"
            f"QPushButton:hover {{ background: rgba(220,38,38,0.12); }}")
        self.btn_descartar.clicked.connect(self._descartar_preguntando)
        for b in (self.btn_despues, self.btn_descartar):
            b.setMinimumHeight(32)
        # Lado a lado si entran; uno abajo del otro en un panel angosto.
        if self.medidas["panel"] >= 360:
            fila = QHBoxLayout()
            fila.setSpacing(8)
            fila.addWidget(self.btn_despues, 1)
            fila.addWidget(self.btn_descartar, 1)
            abajo.addLayout(fila)
        else:
            abajo.addWidget(self.btn_despues)
            abajo.addWidget(self.btn_descartar)

        self.lbl_cuenta = QLabel("", panel)
        self.lbl_cuenta.setAlignment(Qt.AlignCenter)
        self.lbl_cuenta.setStyleSheet(f"color: {c['text_secondary']};")
        abajo.addWidget(self.lbl_cuenta)
        fuera.addLayout(abajo)
        raiz.addWidget(panel)
        self.panel = panel
        self._pintar_cuenta()

    def _armar_cabecera(self, padre):
        c = self.colores
        v = QVBoxLayout()
        v.setSpacing(2)
        juego = self.info.get("juego") or "Juego sin fijar"
        nombre = QLabel(f"🎮  {juego}", padre)
        f = QFont("Segoe UI", 12)
        f.setBold(True)
        nombre.setFont(f)
        nombre.setStyleSheet(f"color: {c['text_primary']}; background: transparent;")
        v.addWidget(nombre)
        partes = [os.path.basename(self.video_path)]
        if self.duracion:
            partes.append(_hms(self.duracion))
        if self.ancho_video and self.alto_video:
            partes.append(f"{self.ancho_video}×{self.alto_video}")
        datos = QLabel("  ·  ".join(partes), padre)
        self.lbl_datos = datos
        datos.setWordWrap(True)
        datos.setStyleSheet(f"color: {c['text_secondary']}; background: transparent;")
        v.addWidget(datos)
        self.lbl_juego = nombre
        return v

    # ------------------------------------------------- ¿Es otro juego?

    def _armar_otro_juego(self, padre, v):
        """Un botón bajo la cabecera que despliega la lista de juegos, con
        buscador. Primero los del género que vio Gemini; después el resto.
        Elegir uno rehace los títulos y los hashtags."""
        c = self.colores
        self.btn_otro = QPushButton("🎮  ¿Es otro juego?  ▾", padre)
        self.btn_otro.setStyleSheet(
            f"QPushButton {{ padding: 3px 10px; border: 1px solid {c['border']};"
            f" border-radius: 4px; background: {c['bg_secondary']};"
            f" color: {c['text_primary']}; font-weight: bold; }}")
        self.btn_otro.clicked.connect(self._alternar_otro)
        fila = QHBoxLayout()
        fila.addWidget(self.btn_otro)
        fila.addStretch()
        v.addLayout(fila)

        caja = QFrame(padre)
        caja.setObjectName("otro_juego")
        caja.setStyleSheet(
            f"QFrame#otro_juego {{ background: {c['bg_secondary']};"
            f" border: 1px solid {c['border']}; border-radius: 6px; }}")
        cv = QVBoxLayout(caja)
        cv.setContentsMargins(8, 8, 8, 8)
        cv.setSpacing(6)
        self.buscar_juego = QLineEdit(caja)
        self.buscar_juego.setPlaceholderText("Buscar juego…")
        self.buscar_juego.textChanged.connect(lambda _t: self._llenar_otros())
        cv.addWidget(self.buscar_juego)
        self.lista_otros = QListWidget(caja)
        self.lista_otros.setStyleSheet(
            f"QListWidget {{ background: transparent; border: none;"
            f" color: {c['text_primary']}; }}"
            f"QListWidget::item {{ padding: 3px 4px; }}")
        alto_fila = self.lista_otros.fontMetrics().height() + 8
        # Unas seis filas a la vista; el resto, con la rueda.
        self.lista_otros.setFixedHeight(alto_fila * 6 + 4)
        self.lista_otros.itemClicked.connect(self._elegir_otro)
        cv.addWidget(self.lista_otros)
        self.lbl_otro = QLabel("Al elegir uno, rehago los títulos y los hashtags "
                               "con ese juego.", caja)
        self.lbl_otro.setWordWrap(True)
        self.lbl_otro.setStyleSheet(f"color: {c['text_secondary']}; background: transparent;"
                                    f" border: none;")
        cv.addWidget(self.lbl_otro)
        caja.hide()
        self.caja_otro = caja
        v.addWidget(caja)
        self._llenar_otros()

    def _genero_visto(self):
        """El género que vio Gemini; si no miró, el del clip."""
        from pipeline import generos
        vision = self.info.get("vision") or {}
        if vision.get("genero"):
            return generos.normalizar(vision["genero"]), True
        g = self.info.get("genero") or self.info.get("categoria")
        return (generos.normalizar(g) if g else ""), False

    def _llenar_otros(self):
        c = self.colores
        lista = self.lista_otros
        lista.clear()
        buscado = self.buscar_juego.text().strip()
        genero, de_gemini = self._genero_visto()
        grupos = lista_de_otros(self._juegos, genero, self.info.get("juego", ""),
                                buscado)
        negrita = QFont(lista.font())
        negrita.setBold(True)
        for encabezado, juegos in grupos:
            if encabezado:
                texto = encabezado.upper()
                if encabezado == genero:
                    texto += (" · lo que se ve" if de_gemini
                              else " · como este clip")
                item = QListWidgetItem(texto, lista)
                item.setFlags(Qt.NoItemFlags)
                item.setFont(negrita)
                item.setForeground(QColor(c["text_secondary"]))
            for juego in juegos:
                item = QListWidgetItem(("    " if encabezado else "") + juego, lista)
                item.setData(Qt.UserRole, juego)
        # Un juego que no está en ninguna lista: al final, usar lo escrito.
        conocidos = {_sin_tildes(j) for j in self._juegos}
        if buscado and _sin_tildes(buscado) not in conocidos:
            item = QListWidgetItem(f"✏️  Usar «{buscado}»", lista)
            item.setData(Qt.UserRole, buscado)

    def _alternar_otro(self):
        abierto = not self.caja_otro.isVisible()
        self.caja_otro.setVisible(abierto)
        self.btn_otro.setText("🎮  ¿Es otro juego?  " + ("▴" if abierto else "▾"))
        if abierto:
            self.buscar_juego.setFocus()

    def _elegir_otro(self, item):
        juego = item.data(Qt.UserRole)
        if not juego or self._decidido or self._rehacedor.corriendo:
            return
        self._rehacer_con(juego)

    def _estado_otro(self, texto, trabajando=False):
        if not hasattr(self, "lbl_otro"):
            return
        self.lbl_otro.setText(texto)
        self.lista_otros.setEnabled(not trabajando)
        self.buscar_juego.setEnabled(not trabajando)

    def _armar_controles(self):
        c = self.colores
        barra = QFrame(self)
        barra.setObjectName("controles_video")
        barra.setFixedHeight(BARRA_CONTROLES)
        barra.setStyleSheet(f"QFrame#controles_video {{ background: {c['bg_secondary']}; }}")
        h = QHBoxLayout(barra)
        h.setContentsMargins(10, 4, 10, 4)
        h.setSpacing(10)
        self.btn_play = QPushButton("⏸", barra)
        self.btn_play.setFixedSize(34, 30)
        self.btn_play.clicked.connect(self._play_pausa)
        h.addWidget(self.btn_play)
        self.lbl_tiempo = QLabel(f"0:00 / {_hms(self.duracion)}", barra)
        self.lbl_tiempo.setStyleSheet(f"color: {c['text_secondary']};")
        h.addWidget(self.lbl_tiempo)
        self.barra_tiempo = QSlider(Qt.Horizontal, barra)
        self.barra_tiempo.setRange(0, 1000)
        self.barra_tiempo.sliderPressed.connect(lambda: setattr(self, "_arrastrando", True))
        self.barra_tiempo.sliderReleased.connect(self._soltar_barra)
        h.addWidget(self.barra_tiempo, 1)
        h.addWidget(QLabel("🔊", barra))
        self.volumen = QSlider(Qt.Horizontal, barra)
        self.volumen.setRange(0, 100)
        self.volumen.setValue(80)
        self.volumen.setFixedWidth(80)
        self.volumen.valueChanged.connect(self._poner_volumen)
        h.addWidget(self.volumen)
        for w in (self.btn_play, self.barra_tiempo, self.volumen):
            w.setEnabled(HAY_VLC)
        return barra

    # ------------------------------------------------------------ avisos

    def agregar_aviso(self, nivel, texto, botones=()):
        """Un aviso arriba del panel. `botones` son (texto, función)."""
        c = self.colores
        color = {"rojo": c["accent_danger"], "ambar": c["accent_warn"],
                 "verde": c.get("stat_ok", "#22c55e")}.get(nivel, c["accent_primary"])
        fondo = {"rojo": "rgba(220,38,38,0.13)", "ambar": "rgba(212,118,22,0.14)",
                 "verde": "rgba(34,197,94,0.12)"}.get(nivel, "rgba(30,155,255,0.12)")
        caja = QFrame(self)
        caja.setObjectName("aviso")
        caja.setStyleSheet(
            f"QFrame#aviso {{ background: {fondo}; border: 1px solid {color};"
            f" border-left: 4px solid {color}; border-radius: 6px; }}")
        v = QVBoxLayout(caja)
        v.setContentsMargins(10, 7, 10, 7)
        v.setSpacing(5)
        lbl = QLabel(texto, caja)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"color: {c['text_primary']}; background: transparent;"
                          f" border: none;")
        v.addWidget(lbl)
        caja.lbl = lbl
        caja.botones = []
        if botones:
            fila = QHBoxLayout()
            for rotulo, fn in botones:
                b = QPushButton(rotulo, caja)
                b.setStyleSheet(
                    f"QPushButton {{ padding: 3px 10px; border: 1px solid {color};"
                    f" border-radius: 4px; background: transparent;"
                    f" color: {c['text_primary']}; }}")
                b.clicked.connect(fn)
                fila.addWidget(b)
                caja.botones.append(b)
            fila.addStretch()
            v.addLayout(fila)
        self.caja_avisos.addWidget(caja)
        return caja

    def ir_a(self, segundos):
        """Para los avisos: "Ver 0:12" salta a ese momento."""
        self._saltar(lambda p: p.set_time(int(segundos * 1000)))

    # Las órdenes a VLC que pueden colgarse en Windows (14/11: con el clip
    # terminado, mover la barra dejó la ventana «No responde») van a un hilo
    # aparte, en fila: la ventana nunca espera a VLC.
    def _vlc_aparte(self, orden):
        reproductor = self._vlc
        if reproductor is None:
            return
        if getattr(self, "_fila_vlc", None) is None:
            import queue
            self._fila_vlc = queue.Queue()

            def atender(fila):
                while True:
                    p, o = fila.get()
                    if p is None:
                        return
                    try:
                        o(p)
                    except Exception:
                        pass
            threading.Thread(target=atender, args=(self._fila_vlc,), daemon=True,
                             name="ordenes-vlc").start()
        self._fila_vlc.put((reproductor, orden))

    def _saltar(self, mover):
        """Mueve el video; si había terminado, lo vuelve a arrancar antes."""
        def orden(p):
            if p.get_state() == vlc.State.Ended:
                p.stop()
            if not p.is_playing():
                p.play()
                import time
                for _ in range(40):          # hasta 2 s a que arranque
                    if p.is_playing():
                        break
                    time.sleep(0.05)
            mover(p)
        self._vlc_aparte(orden)

    # ------------------------------------------------------------- VLC

    def _arrancar_video(self):
        """Mientras espera debajo de un juego (launcher/primer_plano.py), no
        suena ni gasta: arranca cuando pasa al frente."""
        if getattr(self, "_en_espera", False):
            self._video_pendiente = True
            return
        self._iniciar_vlc()

    def al_frente(self):
        if self._video_pendiente:
            self._video_pendiente = False
            self._iniciar_vlc()

    def _iniciar_vlc(self):
        try:
            self._vlc_instancia = vlc.Instance("--no-xlib", "--quiet")
            self._vlc = self._vlc_instancia.media_player_new()
            self._vlc.set_media(self._vlc_instancia.media_new(self.video_path))
            handle = int(self.marco_video.winId())
            if sys.platform.startswith("win"):
                self._vlc.set_hwnd(handle)
            elif sys.platform == "darwin":
                self._vlc.set_nsobject(handle)
            else:
                self._vlc.set_xwindow(handle)
            self._vlc.audio_set_volume(self.volumen.value())
            self._vlc.play()
            self._reloj_video.start()
        except Exception as e:
            print(f"Error iniciando VLC: {e}")
            self._vlc = None
            self.sin_reproductor.setVisible(True)

    def _play_pausa(self):
        if not self._vlc:
            return
        def orden(p):
            if p.is_playing():
                p.pause()
            else:
                if p.get_state() == vlc.State.Ended:
                    p.stop()
                p.play()
        self._vlc_aparte(orden)

    def _soltar_barra(self):
        self._arrastrando = False
        posicion = self.barra_tiempo.value() / 1000
        self._saltar(lambda p: p.set_position(posicion))

    def _poner_volumen(self, valor):
        if self._vlc:
            try:
                self._vlc.audio_set_volume(int(valor))
            except Exception:
                pass

    def _pintar_tiempo(self):
        if not self._vlc:
            return
        try:
            total = (self._vlc.get_length() or 0) / 1000 or self.duracion
            actual = max(0, (self._vlc.get_time() or 0) / 1000)
            self.lbl_tiempo.setText(f"{_hms(actual)} / {_hms(total)}")
            if not self._arrastrando and total:
                self.barra_tiempo.setValue(int(1000 * actual / total))
            self.btn_play.setText("⏸" if self._vlc.is_playing() else "▶")
        except Exception:
            pass

    # Segundos que se espera a VLC al cerrar. En Windows stop()/release()
    # se pueden colgar (más tras recargar el clip en la misma ventana, 11/11):
    # si no contesta, se abandona y la decisión sigue.
    TOPE_CIERRE_VLC = 3.0

    def _cerrar_vlc(self):
        self._reloj_video.stop()
        if getattr(self, "_fila_vlc", None) is not None:
            self._fila_vlc.put((None, None))      # el hilo de órdenes termina
            self._fila_vlc = None
        reproductor, instancia = self._vlc, self._vlc_instancia
        self._vlc = None
        self._vlc_instancia = None
        if reproductor is None and instancia is None:
            return True
        if reproductor is not None:
            # Despegarlo de la ventana antes de pararlo.
            for metodo in ("set_hwnd", "set_nsobject", "set_xwindow"):
                try:
                    getattr(reproductor, metodo)(0)
                except Exception:
                    pass

        def cerrar():
            for paso in ((reproductor, "stop"), (reproductor, "release"),
                         (instancia, "release")):
                if paso[0] is None:
                    continue
                try:
                    getattr(paso[0], paso[1])()
                except Exception:
                    pass

        hilo = threading.Thread(target=cerrar, daemon=True, name="cerrar-vlc")
        hilo.start()
        hilo.join(self.TOPE_CIERRE_VLC)
        if hilo.is_alive():
            print("VLC no respondió al cerrar; lo dejo y sigo.")
            return False
        return True

    def _abrir_afuera(self):
        if not es_video(self.video_path):
            return
        try:
            os.startfile(self.video_path)
        except Exception:
            try:
                subprocess.Popen(["xdg-open", self.video_path])
            except Exception:
                pass

    # ------------------------------------------------------------ guardar

    def _guardar_meta(self):
        """Lo que se ve en la ventana pasa al _METADATA.txt."""
        meta = dict(self.meta)
        self.youtube.aplicar(meta)
        self.tiktok.aplicar(meta)
        meta["DESC_TT"] = " ".join(self.descripcion.toPlainText().split())
        meta["TAGS_TT"] = " ".join(self.tags.text().split())
        try:
            escribir_meta(self.meta_path, meta)
            self.meta = meta
        except Exception as e:
            print(f"Error guardando los títulos: {e}")

    def _decidir(self, accion, youtube=True, tiktok=True, borrar=False,
                 guardar=True):
        if self._decidido:
            return False
        self._decidido = True
        self._reloj.stop()
        if guardar:
            self._guardar_meta()
        self._cerrar_vlc()
        try:
            escribir_decision(self.video_path, accion, youtube, tiktok, borrar)
        except Exception as e:
            print(f"Error escribiendo la decisión: {e}")
        return True

    # ------------------------------------------------------------ acciones

    def _subir(self):
        if self._deshacedor.corriendo or self._rehacedor.corriendo:
            return
        if self._decidir("subir", self.youtube.casilla.isChecked(),
                         self.tiktok.casilla.isChecked()):
            self.accept()

    def _postergar(self):
        """Vuelve a la cola mañana. Los títulos editados se conservan."""
        if self._decidir("postergar"):
            self.accept()

    def _descartar_preguntando(self):
        if self._decidido:
            return
        eleccion = self._preguntar_destino()
        if eleccion is not None:
            self.descartar(borrar=(eleccion == "borrar"))

    def _preguntar_destino(self):
        """'guardar', 'borrar' o None si se cancela."""
        caja = QMessageBox(self)
        caja.setWindowTitle("Descartar video")
        caja.setIcon(QMessageBox.Question)
        caja.setText("Este video no se va a subir.\n\n¿Qué hago con el archivo?")
        caja.setInformativeText(
            "La grabación original (en Originales) no se toca en ningún caso.")
        carpeta = "Prueba" if self.modo_prueba else "Publicados"
        b_guardar = caja.addButton(f"📁 Guardar en {carpeta}", QMessageBox.AcceptRole)
        b_borrar = caja.addButton("🗑️ Mandar a la papelera", QMessageBox.DestructiveRole)
        b_cancelar = caja.addButton("Cancelar", QMessageBox.RejectRole)
        caja.setDefaultButton(b_guardar)
        caja.exec()
        elegido = caja.clickedButton()
        if elegido is b_cancelar or elegido is None:
            return None
        return "borrar" if elegido is b_borrar else "guardar"

    def descartar(self, borrar=False):
        """Sin preguntar: lo usan las pruebas y el diálogo de arriba."""
        if self._decidir("descartar", borrar=borrar, guardar=False):
            self.reject()

    # -------------------------------------------------------- el reloj

    def _pintar_cuenta(self):
        m, s = divmod(max(0, self._restante if hasattr(self, "_restante")
                          else TIMEOUT_SEGUNDOS), 60)
        self.lbl_cuenta.setText(f"Si no decidís, se posterga sola en {m:02d}:{s:02d}")

    def _tic(self):
        if self._decidido:
            return
        self._restante -= 1
        if self._restante <= 0:
            self._postergar()
            return
        self._pintar_cuenta()

    def closeEvent(self, evento):
        """Cerrar con la X posterga: nunca publica ni borra nada."""
        if not self._decidido:
            self._decidir("postergar")
        super().closeEvent(evento)

    def reject(self):
        """Escape, igual que la X (F7, 15/11: antes cerraba sin decidir y el
        video seguía sonando)."""
        if not self._decidido:
            self._decidir("postergar")
        super().reject()
