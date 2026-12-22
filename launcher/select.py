# -*- coding: utf-8 -*-
"""Select: los clips de Multiclips, para elegir cuáles se unen y en qué orden.

El bot (pipeline/multiclips_agente.py) deja el pedido en Multiclips/select.json
y avisa con SELECT_REQUEST:; acá se contesta en select_respuesta.json
(pipeline/multiclips.responder). Decisiones del usuario (05/10):

  · Los clips en su orden de llegada: uno al lado del otro si son verticales
    o cuadrados; apilados si son anchos. El tamaño sale de la misma cuenta
    que el preview (verticales, 90 % del alto; anchos, 70 % del ancho).
  · Cada uno muestra su primer cuadro. Un clic lo reproduce, con sonido, en
    su lugar; otro clic lo detiene. Hay un solo reproductor: cuatro VLC a
    la vez cerraban el launcher.
  · Se arrastran para cambiar el orden; se unen en el orden de la pantalla.
  · Debajo de cada uno, el juego que vio OBS: si no es el de los demás,
    en naranja.
  · «Procesar» con alguno destildado pregunta qué hacer con él: dejarlo para
    después o descartarlo (a Multiclips/Descartados; no se borra).
  · «Cancelar» o cerrar: todos siguen en espera.
  · Si el bot retira el pedido (se apagó Multiclips), la ventana se cierra.
"""
import os
import sys
import time
import subprocess
import threading

from PySide6.QtCore import Qt, QTimer, QMimeData, QPointF
from PySide6.QtGui import QColor, QDrag, QGuiApplication, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout, QWidget)

from pipeline import multiclips
from shared.paths import programa, SIN_VENTANA
from shared.protocol import sin_etiquetas, es_video
from launcher.revision import HAY_VLC, MARCO, UMBRAL_ANCHO, dimensiones, vlc, _hms

CABEZA, PIE, EXTRA_FILA, SEPARACION = 64, 68, 58, 14
COLUMNA_TEXTO = 190
VOLUMEN = 100
MIME = "application/x-youclips-clip"


def medidas(n, ancho_video, alto_video, ancho_disp, alto_disp):
    """("fila" o "columna", ancho y alto de cada video) para esta pantalla."""
    if not ancho_video or not alto_video:
        ancho_video, alto_video = 1080, 1920
    n = max(1, n)
    r = ancho_video / alto_video
    if r <= UMBRAL_ANCHO:
        vh = 0.90 * alto_disp - MARCO[1] - CABEZA - PIE - EXTRA_FILA
        vw = vh * r
        tope = (0.90 * ancho_disp - MARCO[0] - SEPARACION * (n + 1)) / n
        if vw > tope:
            vw, vh = tope, tope / r
        modo = "fila"
    else:
        vh = (0.90 * alto_disp - MARCO[1] - CABEZA - PIE - SEPARACION * (n + 1)) / n - 16
        vw = vh * r
        tope = 0.70 * ancho_disp - MARCO[0] - COLUMNA_TEXTO - 60
        if vw > tope:
            vw, vh = tope, tope / r
        modo = "columna"
    return modo, max(120, int(vw)), max(90, int(vh))


def miniatura(ruta, segundo=0.0):
    """El primer cuadro del clip. None si no se pudo."""
    try:
        res = subprocess.run(
            [programa("ffmpeg"), "-v", "error", "-ss", f"{segundo:.2f}", "-i", os.path.abspath(ruta),
             "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
            capture_output=True, timeout=15, creationflags=SIN_VENTANA)
        pm = QPixmap()
        return pm if res.stdout and pm.loadFromData(res.stdout) else None
    except Exception:
        return None


def con_play(pixmap, tamano):
    """La miniatura con el ▶ en el medio (o un fondo negro si no hay)."""
    w, h = tamano
    lienzo = QPixmap(w, h)
    lienzo.fill(QColor("black"))
    p = QPainter(lienzo)
    p.setRenderHint(QPainter.Antialiasing)
    if pixmap and not pixmap.isNull():
        foto = pixmap.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap((w - foto.width()) // 2, (h - foto.height()) // 2, foto)
    r = max(18, min(w, h) // 8)
    centro = QPointF(w / 2, h / 2)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 150))
    p.drawEllipse(centro, r, r)
    p.setBrush(QColor("white"))
    p.drawPolygon(QPolygonF([QPointF(w / 2 - r * 0.32, h / 2 - r * 0.5),
                             QPointF(w / 2 - r * 0.32, h / 2 + r * 0.5),
                             QPointF(w / 2 + r * 0.55, h / 2)]))
    p.end()
    return lienzo


def _hoja(c):
    def rgba(hexa, a):
        q = QColor(hexa)
        return f"rgba({q.red()},{q.green()},{q.blue()},{a})"
    return f"""
      QDialog#select {{ background: {c['bg_primary']}; }}
      #select QLabel {{ background: transparent; }}
      #cabeza {{ background: {c['bg_secondary']}; border-bottom: 1px solid {c['border']}; }}
      QLabel#titulo {{ color: {c['text_primary']}; font-size: 17px; font-weight: bold; }}
      QLabel#sub {{ color: {c['text_secondary']}; font-size: 11px; }}
      #tarjeta {{ background: {c['bg_secondary']}; border: 1px solid {c['border']}; border-radius: 8px; }}
      #tarjeta[afuera="true"] {{ border: 1px dashed {c['border']}; }}
      #tarjeta[sonando="true"] {{ border: 2px solid {c['accent_primary']}; }}
      QLabel#nombre {{ color: {c['text_primary']}; font-weight: bold; font-size: 13px; }}
      QLabel#dato {{ color: {c['text_secondary']}; font-size: 11px; }}
      QLabel#otro {{ color: {c['accent_warn']}; font-size: 11px; font-weight: bold; }}
      QLabel#num {{ color: {c['text_on_accent']}; background: {c['accent_primary']};
                    border-radius: 11px; font-weight: bold; }}
      QLabel#num[afuera="true"] {{ color: {c['text_secondary']}; background: {c['bg_tertiary']}; }}
      #video {{ background: #000; }}
      #barra {{ background: {c['accent_primary']}; border-radius: 3px; }}
      QLabel#miniatura {{ background: #000; color: {c['text_secondary']}; }}
      #pie {{ background: {c['bg_secondary']}; border-top: 1px solid {c['border']}; }}
      QLabel#cuenta {{ color: {c['text_primary']}; font-weight: bold; }}
      #select QCheckBox {{ color: {c['text_primary']}; background: transparent; font-weight: bold; }}
      #aviso {{ background: {c['bg_secondary']}; border: 1px solid {c['border']};
                border-top: 3px solid {c['accent_warn']}; border-radius: 10px; }}
      #aviso QLabel {{ background: transparent; border: none; }}
      QLabel#icono {{ background: {rgba(c['accent_warn'], 40)};
                      border: 1px solid {rgba(c['accent_warn'], 120)}; border-radius: 22px;
                      color: {c['accent_warn']}; font-size: 20px; font-weight: bold; }}
      #opcion {{ background: {c['bg_tertiary']}; border: 1px solid {c['border']}; border-radius: 6px; }}
      QLabel#opNombre {{ color: {c['text_primary']}; font-weight: bold; }}
      QLabel#opDesc {{ color: {c['text_secondary']}; font-size: 11px; }}
      #pieAviso {{ background: {c['bg_primary']}; border-top: 1px solid {c['border']};
                   border-bottom-left-radius: 10px; border-bottom-right-radius: 10px; }}
    """


def _repintar(w):
    w.style().unpolish(w)
    w.style().polish(w)


class _Tarjeta(QFrame):
    """Un clip: su primer cuadro, sus datos y el tilde. Un clic en el video
    lo reproduce; arrastrarla la cambia de lugar."""

    def __init__(self, i, clip, mayoria, modo, tamano, padre, al_cambiar, al_clic,
                 al_arrastrar):
        super().__init__(padre)
        self.setObjectName("tarjeta")
        self.clip = clip
        self.llegada = i + 1
        self._al_clic, self._al_arrastrar = al_clic, al_arrastrar
        self._desde = None
        vw, vh = tamano
        self.num = QLabel(str(i + 1), self)
        self.num.setObjectName("num")
        self.num.setFixedSize(22, 22)
        self.num.setAlignment(Qt.AlignCenter)
        nombre = QLabel(f"Clip {i + 1}", self)
        nombre.setObjectName("nombre")
        hora = time.strftime("%H:%M", time.localtime(clip.get("llegada") or time.time()))
        self.texto_dato = f"{hora} · {_hms(clip.get('duracion') or 0)}"
        self.dato = QLabel(self.texto_dato, self)
        self.dato.setObjectName("dato")
        juego = sin_etiquetas(clip.get("juego") or "")
        distinto = bool(mayoria and juego != mayoria)
        self.juego = QLabel(("⚠ " if distinto else "🎮 ") + (juego or "juego sin detectar"), self)
        self.juego.setObjectName("otro" if distinto else "dato")
        self.entra = QCheckBox("Entra", self)
        self.entra.setChecked(True)
        self.entra.toggled.connect(lambda _=False: al_cambiar(self))
        # El video: el marco donde dibuja VLC al reproducir, y encima el
        # primer cuadro mientras no se reproduce.
        self.video = QFrame(self)
        self.video.setObjectName("video")
        self.video.setFixedSize(vw, vh)
        self.video.setCursor(Qt.PointingHandCursor)
        self.foto = QLabel(self.video)
        self.foto.setObjectName("miniatura")
        self.foto.setGeometry(0, 0, vw, vh)
        self.foto.setAlignment(Qt.AlignCenter)
        self.poner_foto(None)
        if modo == "fila":
            lay = QVBoxLayout(self)
            lay.setContentsMargins(8, 8, 8, 8)
            lay.setSpacing(6)
            cab = QHBoxLayout()
            cab.setSpacing(6)
            cab.addWidget(self.num)
            cab.addWidget(nombre)
            cab.addStretch(1)
            cab.addWidget(self.dato)
            lay.addLayout(cab)
            lay.addWidget(self.video)
            pie = QHBoxLayout()
            pie.addWidget(self.juego)
            pie.addStretch(1)
            pie.addWidget(self.entra)
            lay.addLayout(pie)
        else:
            lay = QHBoxLayout(self)
            lay.setContentsMargins(10, 8, 10, 8)
            lay.setSpacing(12)
            textos = QWidget(self)
            textos.setFixedWidth(COLUMNA_TEXTO - 30)
            col = QVBoxLayout(textos)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(4)
            cab = QHBoxLayout()
            cab.setSpacing(6)
            cab.addWidget(self.num)
            cab.addWidget(nombre)
            cab.addStretch(1)
            col.addLayout(cab)
            col.addWidget(self.dato)
            col.addWidget(self.juego)
            col.addStretch(1)
            lay.addWidget(textos)
            lay.addWidget(self.video)
            lay.addWidget(self.entra, 0, Qt.AlignVCenter)

    def marcar(self, propiedad, valor):
        if self.property(propiedad) != valor:
            self.setProperty(propiedad, valor)
            _repintar(self)

    def poner_foto(self, pixmap):
        self.foto.setPixmap(con_play(pixmap, (self.video.width(), self.video.height())))

    # Clic y arrastre: los hijos (el cuadro, los textos) no usan el mouse,
    # así que llega acá.
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._desde = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if (self._desde is not None and e.buttons() & Qt.LeftButton
                and (e.position().toPoint() - self._desde).manhattanLength()
                >= QApplication.startDragDistance()):
            self._desde = None
            self._al_arrastrar(self)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        desde, self._desde = self._desde, None
        if desde is not None and e.button() == Qt.LeftButton and \
                self.video.geometry().contains(desde):
            self._al_clic(self)
        super().mouseReleaseEvent(e)


class _Cuerpo(QWidget):
    """Donde están las tarjetas: recibe la que se arrastra y marca, con una
    barra, dónde va a caer."""

    def __init__(self, ventana, modo):
        super().__init__(ventana)
        self.ventana, self.modo = ventana, modo
        self.setAcceptDrops(True)
        self.barra = QFrame(self)
        self.barra.setObjectName("barra")
        self.barra.hide()

    def lugar(self, punto):
        """En qué lugar cae lo que se suelta en `punto` (0 = primero)."""
        tarjetas = self.ventana.tarjetas
        for i, t in enumerate(tarjetas):
            g = t.geometry()
            medio = g.center().x() if self.modo == "fila" else g.center().y()
            if (punto.x() if self.modo == "fila" else punto.y()) < medio:
                return i
        return len(tarjetas)

    def _mostrar_barra(self, lugar):
        tarjetas = self.ventana.tarjetas
        if not tarjetas:
            return
        primera, ultima = tarjetas[0].geometry(), tarjetas[-1].geometry()
        if self.modo == "fila":
            x = (tarjetas[lugar].geometry().left() - SEPARACION // 2 if lugar < len(tarjetas)
                 else ultima.right() + SEPARACION // 2)
            self.barra.setGeometry(x - 3, primera.top(), 6, primera.height())
        else:
            y = (tarjetas[lugar].geometry().top() - SEPARACION // 2 if lugar < len(tarjetas)
                 else ultima.bottom() + SEPARACION // 2)
            self.barra.setGeometry(primera.left(), y - 3, primera.width(), 6)
        self.barra.show()
        self.barra.raise_()

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            self._mostrar_barra(self.lugar(e.position().toPoint()))
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.barra.hide()

    def dropEvent(self, e):
        self.barra.hide()
        if not e.mimeData().hasFormat(MIME):
            return
        origen = int(bytes(e.mimeData().data(MIME)).decode() or -1)
        self.ventana.mover(origen, self.lugar(e.position().toPoint()))
        e.acceptProposedAction()


class VentanaSelect(QDialog):
    def __init__(self, parent, ruta_pedido, colores, usar_vlc=True, pantalla=None,
                 datos_video=None, foto=miniatura):
        super().__init__(parent)
        self.colores = colores
        self.carpeta = os.path.dirname(ruta_pedido)
        self.pedido = multiclips.leer_pedido(self.carpeta) or {"id": "", "clips": []}
        self.clips = self.pedido["clips"]
        self._decidido = False
        self._vlc_instancia = None
        self._reproductor = None
        self.sonando = None
        self.setObjectName("select")
        self.setWindowTitle("Select · Clips a procesar")
        # Como el preview: si no, Windows la abre debajo de lo que esté al
        # frente. Con un juego al frente, primer_plano.mostrar se lo saca.
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setStyleSheet(_hoja(colores))

        datos = datos_video if datos_video is not None else (
            dimensiones(self.clips[0]["original"]) if self.clips else None)
        ancho, alto = (datos or (0, 0, 0))[:2]
        area = self._area(parent)
        geo = pantalla or (area[2], area[3])
        self.modo, vw, vh = medidas(len(self.clips), ancho, alto, geo[0], geo[1])
        self._armar((vw, vh))
        self.adjustSize()
        if pantalla is None:
            self.move(area[0] + max(0, (area[2] - self.width() - MARCO[0]) // 2),
                      area[1] + max(0, (area[3] - self.height() - MARCO[1]) // 2))

        self._usar_vlc = usar_vlc and HAY_VLC
        if foto:
            for t in self.tarjetas:
                t.poner_foto(foto(t.clip["original"], 0.0))
        self._reloj = QTimer(self)
        self._reloj.timeout.connect(self._pintar_tiempo)
        # Si el bot retira el pedido, no hay a quién contestarle.
        self._vigia = QTimer(self)
        self._vigia.timeout.connect(self._sigue_el_pedido)
        self._vigia.start(1000)

    @staticmethod
    def _area(parent):
        pantalla = None
        if parent is not None and parent.isVisible():
            pantalla = QGuiApplication.screenAt(parent.geometry().center())
        pantalla = pantalla or QGuiApplication.primaryScreen()
        if pantalla is None:
            return (0, 0, 1920, 1040)
        g = pantalla.availableGeometry()
        return (g.x(), g.y(), g.width(), g.height())

    # ------------------------------------------------------------ armado

    def _armar(self, tamano):
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)
        cabeza = QFrame(self)
        cabeza.setObjectName("cabeza")
        cabeza.setFixedHeight(CABEZA)
        ch = QVBoxLayout(cabeza)
        ch.setContentsMargins(18, 8, 18, 8)
        ch.setSpacing(2)
        titulo = QLabel("🎞️  Clips a procesar", cabeza)
        titulo.setObjectName("titulo")
        sub = QLabel(f"Multiclips · {self.pedido.get('razon') or f'{len(self.clips)} clips'}. "
                     f"Clic en un clip para verlo y escucharlo. Arrastralos para cambiar el "
                     f"orden; tildá los que entran.", cabeza)
        sub.setObjectName("sub")
        ch.addWidget(titulo)
        ch.addWidget(sub)
        raiz.addWidget(cabeza)

        self.cuerpo = _Cuerpo(self, self.modo)
        self._fila = (QHBoxLayout if self.modo == "fila" else QVBoxLayout)(self.cuerpo)
        self._fila.setContentsMargins(SEPARACION, SEPARACION, SEPARACION, SEPARACION)
        self._fila.setSpacing(SEPARACION)
        mayoria = multiclips.juego_del_grupo(self.clips)
        self.tarjetas = []
        for i, clip in enumerate(self.clips):
            t = _Tarjeta(i, clip, mayoria, self.modo, tamano, self.cuerpo, self._cambio,
                         self._clic, self._arrastrar)
            self.tarjetas.append(t)
            self._fila.addWidget(t)
        if self.modo == "columna":
            fila = QHBoxLayout()
            fila.addStretch(1)
            fila.addWidget(self.cuerpo)
            fila.addStretch(1)
            raiz.addLayout(fila, 1)
        else:
            raiz.addWidget(self.cuerpo, 1)

        pie = QFrame(self)
        pie.setObjectName("pie")
        pie.setFixedHeight(PIE)
        ph = QHBoxLayout(pie)
        ph.setContentsMargins(18, 12, 18, 12)
        ph.setSpacing(10)
        self.cuenta = QLabel(pie)
        self.cuenta.setObjectName("cuenta")
        nota = QLabel("·  Cancelar los deja en espera", pie)
        nota.setObjectName("sub")
        ph.addWidget(self.cuenta)
        ph.addWidget(nota)
        ph.addStretch(1)
        self.btn_cancelar = QPushButton("Cancelar", pie)
        self.btn_cancelar.setProperty("btn_role", "secondary")
        self.btn_cancelar.setMinimumWidth(130)
        self.btn_cancelar.setFixedHeight(40)
        self.btn_cancelar.clicked.connect(self._cancelar)
        self.btn_procesar = QPushButton(pie)
        self.btn_procesar.setProperty("btn_role", "start")
        self.btn_procesar.setMinimumWidth(190)
        self.btn_procesar.setFixedHeight(40)
        self.btn_procesar.clicked.connect(self._procesar)
        ph.addWidget(self.btn_cancelar)
        ph.addWidget(self.btn_procesar)
        raiz.addWidget(pie)
        self._contar()

    # ----------------------------------------------------------- elegir

    def entran(self):
        """Los tildados, en el orden de la pantalla: así se unen."""
        return [t.clip["original"] for t in self.tarjetas if t.entra.isChecked()]

    def afuera(self):
        return [t for t in self.tarjetas if not t.entra.isChecked()]

    def _contar(self):
        n = len(self.entran())
        self.cuenta.setText(f"{n} de {len(self.tarjetas)} tildados")
        self.btn_procesar.setText(f"▶  Procesar {n} clip{'s' if n != 1 else ''}")
        self.btn_procesar.setEnabled(n > 0)
        # El número es el lugar en el video unido; los que no entran, «–».
        lugar = 0
        for t in self.tarjetas:
            afuera = not t.entra.isChecked()
            if not afuera:
                lugar += 1
            t.num.setText("–" if afuera else str(lugar))

    def _cambio(self, tarjeta):
        afuera = not tarjeta.entra.isChecked()
        tarjeta.marcar("afuera", afuera)
        tarjeta.num.setProperty("afuera", afuera)
        _repintar(tarjeta.num)
        self._contar()

    def mover(self, origen, lugar):
        """La tarjeta `origen` pasa a `lugar` (contado antes de sacarla)."""
        if not 0 <= origen < len(self.tarjetas):
            return
        t = self.tarjetas.pop(origen)
        if lugar > origen:
            lugar -= 1
        self.tarjetas.insert(max(0, min(lugar, len(self.tarjetas))), t)
        for x in self.tarjetas:
            self._fila.removeWidget(x)
        for x in self.tarjetas:
            self._fila.addWidget(x)
        self._contar()

    def _arrastrar(self, tarjeta):
        self._parar()
        drag = QDrag(self)
        datos = QMimeData()
        datos.setData(MIME, str(self.tarjetas.index(tarjeta)).encode())
        drag.setMimeData(datos)
        imagen = tarjeta.grab()
        imagen = imagen.scaled(int(imagen.width() * 0.8), int(imagen.height() * 0.8),
                               Qt.KeepAspectRatio, Qt.SmoothTransformation)
        drag.setPixmap(imagen)
        drag.setHotSpot(imagen.rect().center())
        tarjeta.setEnabled(False)
        try:
            drag.exec(Qt.MoveAction)
        finally:
            tarjeta.setEnabled(True)
            self.cuerpo.barra.hide()

    def _procesar(self):
        if not self.afuera():
            self._contestar("procesar", entran=self.entran())
            return
        self._parar()
        aviso = _Aviso(self, [t.llegada for t in self.afuera()],
                       [t.clip.get("juego") or "" for t in self.afuera()], len(self.entran()))
        eleccion = aviso.exec()
        otros = [t.clip["original"] for t in self.afuera()]
        if eleccion == _Aviso.APARTAR:
            self._contestar("procesar", entran=self.entran(), apartar=otros)
        elif eleccion == _Aviso.DESCARTAR:
            self._contestar("procesar", entran=self.entran(), descartar=otros)

    def _cancelar(self):
        self._contestar("cancelar")

    def _contestar(self, accion, **elegido):
        if self._decidido:
            return
        self._decidido = True
        try:
            multiclips.responder(self.pedido.get("id"), accion, carpeta=self.carpeta, **elegido)
        except Exception as e:
            print(f"⚠️ Select: no se pudo guardar lo elegido ({e}).")
        self._contar_en_consola(accion, elegido)
        self.close()

    def _contar_en_consola(self, accion, elegido):
        padre = self.parent()
        if padre is None or not hasattr(padre, "log"):
            return
        if accion == "cancelar":
            padre.log("🎞️ Select cancelado: los clips siguen en espera.")
            return
        partes = [f"{len(elegido.get('entran') or [])} entran"]
        if elegido.get("apartar"):
            partes.append(f"{len(elegido['apartar'])} para después")
        if elegido.get("descartar"):
            partes.append(f"{len(elegido['descartar'])} a Descartados")
        padre.log(f"🎞️ Select: {', '.join(partes)}.")

    def _sigue_el_pedido(self):
        actual = multiclips.leer_pedido(self.carpeta)
        if not self._decidido and (not actual or actual.get("id") != self.pedido.get("id")):
            self._decidido = True
            self.close()

    def closeEvent(self, evento):
        self._cancelar_si_falta()
        super().closeEvent(evento)

    def reject(self):
        """Escape, igual que la X (F7): cancela y apaga el video."""
        self._cancelar_si_falta()
        super().reject()

    def _cancelar_si_falta(self):
        if not self._decidido:
            self._decidido = True
            try:
                multiclips.responder(self.pedido.get("id"), "cancelar", carpeta=self.carpeta)
            except Exception:
                pass
            self._contar_en_consola("cancelar", {})
        self._vigia.stop()
        self._parar(soltar=True)

    # ------------------------------------------------------------- VLC

    def _clic(self, tarjeta):
        """Clic en un clip: se reproduce ahí, con sonido; otro clic lo para."""
        if tarjeta is self.sonando:
            self._parar()
            return
        self._parar()
        if not self._usar_vlc:
            _abrir_afuera(tarjeta.clip["original"])
            return
        try:
            if self._vlc_instancia is None:
                self._vlc_instancia = vlc.Instance("--no-xlib", "--quiet")
            p = self._vlc_instancia.media_player_new()
            media = self._vlc_instancia.media_new(tarjeta.clip["original"])
            media.add_option(":input-repeat=65535")
            p.set_media(media)
            handle = int(tarjeta.video.winId())
            if sys.platform.startswith("win"):
                p.set_hwnd(handle)
            elif sys.platform == "darwin":
                p.set_nsobject(handle)
            else:
                p.set_xwindow(handle)
            # Que el clic llegue a la tarjeta: si no, VLC se lo queda.
            p.video_set_mouse_input(False)
            p.video_set_key_input(False)
            p.play()
            p.audio_set_volume(VOLUMEN)
        except Exception as e:
            print(f"Select: no arrancó VLC ({e}).")
            _abrir_afuera(tarjeta.clip["original"])
            return
        self._reproductor = p
        self.sonando = tarjeta
        tarjeta.foto.hide()
        tarjeta.marcar("sonando", True)
        self._reloj.start(500)

    def _pintar_tiempo(self):
        t, p = self.sonando, self._reproductor
        if not t or not p:
            return
        try:
            actual = max(0, (p.get_time() or 0) / 1000)
            t.dato.setText(f"🔊 {_hms(actual)} / {_hms(t.clip.get('duracion') or 0)}")
        except Exception:
            pass

    def _parar(self, soltar=False):
        """Detiene el que suena y vuelve a su primer cuadro. El reproductor
        se apaga en otro hilo: apagarlo desde la ventana la puede trabar.
        Con `soltar` (al cerrar), también VLC entero, después."""
        t, p = self.sonando, self._reproductor
        self.sonando, self._reproductor = None, None
        self._reloj.stop()
        if t is not None:
            t.foto.show()
            t.foto.raise_()
            t.dato.setText(t.texto_dato)
            t.marcar("sonando", False)
            # VLC puede dibujar un cuadro más mientras se apaga: se repinta.
            QTimer.singleShot(400, t.video.update)
        if p is not None:
            try:
                p.audio_set_volume(0)
            except Exception:
                pass
        instancia = None
        if soltar:
            instancia, self._vlc_instancia = self._vlc_instancia, None
        if p is not None or instancia is not None:
            _apagar_aparte(self, [p] if p is not None else [], instancia)


# Las ventanas cuyo VLC todavía se está apagando (viven hasta que termina).
_APAGANDO = []


def _apagar_aparte(ventana, reproductores, instancia):
    def apagar():
        for p in reproductores:
            try:
                p.stop()
            except Exception:
                pass
            try:
                p.release()
            except Exception:
                pass
        if instancia is not None:
            try:
                instancia.release()
            except Exception:
                pass
        _APAGANDO.remove(ventana)
    _APAGANDO.append(ventana)
    threading.Thread(target=apagar, daemon=True).start()


def _abrir_afuera(ruta):
    # La ruta llega del bot: solo se abre si es un video. Con «abrir con lo
    # que corresponda», un .exe o un .bat se ejecutaría.
    if not es_video(ruta):
        return
    try:
        os.startfile(ruta)
    except Exception:
        try:
            subprocess.Popen(["xdg-open", ruta])
        except Exception:
            pass


class _Aviso(QDialog):
    """Qué hacer con los que no entran. Es una ventana aparte, no un panel:
    los videos de VLC se dibujan por encima de cualquier cosa de Qt."""
    APARTAR, DESCARTAR = 2, 3

    def __init__(self, padre, numeros, juegos, entran):
        super().__init__(padre)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setObjectName("selectAviso")
        self.setStyleSheet(padre.styleSheet())
        afuera = QVBoxLayout(self)
        afuera.setContentsMargins(0, 0, 0, 0)
        caja = QFrame(self)
        caja.setObjectName("aviso")
        caja.setFixedWidth(520)
        afuera.addWidget(caja)
        v = QVBoxLayout(caja)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        cuerpo = QWidget(caja)
        b = QVBoxLayout(cuerpo)
        b.setContentsMargins(22, 18, 22, 16)
        b.setSpacing(10)
        cab = QHBoxLayout()
        cab.setSpacing(14)
        icono = QLabel("!", cuerpo)
        icono.setObjectName("icono")
        icono.setFixedSize(44, 44)
        icono.setAlignment(Qt.AlignCenter)
        cab.addWidget(icono, 0, Qt.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        if entran == 1:
            arriba = "Va a salir 1 clip solo"
        else:
            arriba = f"Se van a unir {entran} clips"
        titulo = QLabel(arriba, cuerpo)
        titulo.setObjectName("titulo")
        uno = len(numeros) == 1
        if uno:
            quien = f"el Clip {numeros[0]}"
            de_cual = f"El Clip {numeros[0]}" + (f" ({juegos[0]})" if juegos[0] else "")
            pregunta = sin_etiquetas(f"{de_cual} quedó afuera. ¿Qué hago con él?")
        else:
            lista = ", ".join(str(n) for n in numeros[:-1]) + f" y {numeros[-1]}"
            quien = f"los clips {lista}"
            pregunta = f"Los clips {lista} quedaron afuera. ¿Qué hago con ellos?"
        # Lo que pasa con los elegidos es igual en las dos: que se lea (14/11).
        elegidos = ("El elegido sale ahora como clip normal." if entran == 1 else
                    f"Los {entran} elegidos se unen ahora.")
        sub = QLabel(pregunta, cuerpo)
        sub.setObjectName("sub")
        textos.addWidget(titulo)
        textos.addWidget(sub)
        cab.addLayout(textos, 1)
        b.addLayout(cab)

        def opcion(nombre, desc, boton, rol, resultado):
            f = QFrame(cuerpo)
            f.setObjectName("opcion")
            h = QHBoxLayout(f)
            h.setContentsMargins(12, 10, 12, 10)
            h.setSpacing(12)
            col = QVBoxLayout()
            col.setSpacing(1)
            n = QLabel(nombre, f)
            n.setObjectName("opNombre")
            d = QLabel(desc, f)
            d.setObjectName("opDesc")
            d.setWordWrap(True)
            col.addWidget(n)
            col.addWidget(d)
            h.addLayout(col, 1)
            bt = QPushButton(boton, f)
            bt.setFixedSize(150, 34)
            bt.setProperty("btn_role", rol)
            bt.clicked.connect(lambda: self.done(resultado))
            h.addWidget(bt)
            b.addWidget(f)
            return bt

        espera = ("vuelve" if uno else "vuelven")
        self.btn_apartar = opcion(
            "Guardar" + ("lo" if uno else "los") + " para el próximo Multiclips",
            f"{elegidos} Después, {quien} {espera} a aparecer en Select cuando llegue "
            f"otro clip del mismo juego. Si en {multiclips.ESPERA_MAXIMA // 60} min no "
            f"llega ninguno (o apagás Multiclips), sale{'' if uno else 'n'} solo"
            f"{'' if uno else 's'} como clip normal.",
            "Guardar para después", "secondary", self.APARTAR)
        self.btn_descartar = opcion(
            "Descartar" + ("lo" if uno else "los"),
            f"{elegidos} {quien[0].upper() + quien[1:]} "
            f"{'va' if uno else 'van'} a Multiclips\\Descartados: no se borra"
            f"{'' if uno else 'n'}, pero no se usa{'' if uno else 'n'}.",
            "🗑  Descartar", "danger", self.DESCARTAR)
        v.addWidget(cuerpo)
        pie = QFrame(caja)
        pie.setObjectName("pieAviso")
        ph = QHBoxLayout(pie)
        ph.setContentsMargins(22, 12, 22, 12)
        ph.addStretch(1)
        volver = QPushButton("Volver", pie)
        volver.setProperty("btn_role", "secondary")
        volver.setFixedSize(120, 34)
        volver.clicked.connect(self.reject)
        ph.addWidget(volver)
        v.addWidget(pie)
        self.adjustSize()
        g = padre.frameGeometry()
        self.move(g.x() + (g.width() - self.width()) // 2,
                  g.y() + (g.height() - self.height()) // 2)


# --------------------------------------------------------------- el pedido

def atender(ventana, ruta_pedido):
    """Abre Select. Se llama al llegar SELECT_REQUEST: del bot."""
    QTimer.singleShot(100, lambda: _abrir(ventana, ruta_pedido))


def _abrir(ventana, ruta_pedido):
    from launcher import avisos_sonoros, primer_plano
    anterior = getattr(ventana, "_select", None)
    if anterior is not None:
        try:
            anterior._decidido = True
            anterior.close()
        except RuntimeError:
            pass
    try:
        ventana._select = VentanaSelect(ventana, ruta_pedido, ventana.skin.colores)
    except Exception as e:
        # Sin ventana no hay elección: entran todos, como sin el launcher.
        ventana.log(f"⚠️ No se pudo abrir Select ({e}). Se unen todos.")
        pedido = multiclips.leer_pedido(os.path.dirname(ruta_pedido)) or {}
        multiclips.responder(pedido.get("id"), "procesar",
                             entran=[c["original"] for c in pedido.get("clips") or []],
                             carpeta=os.path.dirname(ruta_pedido))
        return
    avisos_sonoros.sonar(avisos_sonoros.SELECT)
    debajo = primer_plano.mostrar(ventana._select, ventana)
    ventana.log("🎞️ Select abierto: elegí los clips del Multiclips"
                + (" (esperando a que abras YouClips)." if debajo else "."))
