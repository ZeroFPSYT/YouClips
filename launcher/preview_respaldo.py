# -*- coding: utf-8 -*-
"""Verificacion antes de subir, de respaldo.

La que se usa es launcher/revision.py; esta se abre solo si aquella falla
(launcher/verificacion.py), mas chica pero con el mismo trato con el agente:
  · el formato de <video>_METADATA.txt que lee y escribe
  · el formato de <video>_UPLOAD_DECISION.json
  · a los 30 minutos sin decidir, posterga (no publica nada)
"""
import os
import json
import subprocess
import sys

from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QFrame, QCheckBox, QMessageBox,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont

from shared.protocol import ruta_decision, es_video
from launcher.controles import create_segmented_button, ToggleSwitch

# VLC es opcional: si no esta, se ofrece abrir el video en el reproductor del
# sistema. Tiene que ser de los mismos bits que Python (launcher/reproductor.py).
from launcher import reproductor
reproductor.preparar()

try:
    import vlc
    HAS_VLC = True
except Exception:
    HAS_VLC = False

TIMEOUT_SEGUNDOS = 1800  # 30 minutos, igual que el original

CLAVES_META = ["TITULO_YT", "TITULO_TT", "DESC_TT", "TAGS_TT",
               "ALT_TITULO_YT", "ALT_TITULO_TT"]


class PreviewDialog(QDialog):
    """Verificacion antes de subir. No modal: el launcher sigue respondiendo."""

    def __init__(self, parent, video_path, meta_path):
        super().__init__(parent)
        self.setWindowTitle("👁️ Preview — Verificar antes de subir")
        self.setFixedSize(750, 660)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        self.video_path = video_path
        self.meta_path = meta_path
        self._current_platform = "yt"
        self._using_alt = False
        self._decision_file = ruta_decision(video_path)
        self._decidido = False
        self._vlc_instance = None
        self._vlc_player = None

        self.meta = self._load_meta()
        self._construir_ui()

        self._timeout_remaining = TIMEOUT_SEGUNDOS
        self._tick_timer = QTimer(self)
        self._tick_timer.timeout.connect(self._tick_timeout)
        self._tick_timer.start(1000)

        self._load_platform_data()

        if HAS_VLC:
            QTimer.singleShot(200, self._init_vlc)

    # ------------------------------------------------------------------ UI

    def _construir_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(15, 10, 15, 10)
        root.setSpacing(6)

        # --- Reproductor ---
        marco_video = QFrame()
        marco_video.setObjectName("card")
        lay_video = QVBoxLayout(marco_video)

        if HAS_VLC:
            self.video_frame = QFrame()
            self.video_frame.setFixedHeight(220)
            self.video_frame.setStyleSheet("background-color: black;")
            lay_video.addWidget(self.video_frame)

            fila = QHBoxLayout()
            for texto, slot, color in (("▶", self._play, "#00C853"),
                                       ("⏸", self._pause, "#546E7A"),
                                       ("⏹", self._stop, "#546E7A")):
                b = QPushButton(texto)
                b.setFixedWidth(40)
                b.setStyleSheet(f"background-color: {color};")
                b.clicked.connect(slot)
                fila.addWidget(b)
            fila.addStretch()
            lbl = QLabel(os.path.basename(self.video_path))
            lbl.setFont(QFont("Consolas", 9))
            fila.addWidget(lbl)
            lay_video.addLayout(fila)
        else:
            aviso = QLabel("⚠️ VLC 64-bit no detectado. Instalalo para ver el video aquí.")
            lay_video.addWidget(aviso)
            fila = QHBoxLayout()
            lbl = QLabel(os.path.basename(self.video_path))
            lbl.setFont(QFont("Consolas", 9))
            fila.addWidget(lbl)
            fila.addStretch()
            b = QPushButton("▶ Abrir en reproductor")
            b.setFixedWidth(180)
            b.setStyleSheet("background-color: #00C853;")
            b.clicked.connect(self._play_external)
            fila.addWidget(b)
            lay_video.addLayout(fila)

        root.addWidget(marco_video)

        # --- Selector de plataforma ---
        self.seg_platform = create_segmented_button(
            self, ["📺 YouTube", "🎵 TikTok"], self._switch_platform)
        root.addWidget(self.seg_platform)

        # --- Metadata ---
        marco_meta = QFrame()
        marco_meta.setObjectName("card")
        lay_meta = QVBoxLayout(marco_meta)

        lay_meta.addWidget(QLabel("TÍTULO"))
        self.entry_title = QLineEdit()
        self.entry_title.setMinimumHeight(35)
        lay_meta.addWidget(self.entry_title)

        fila_alt = QHBoxLayout()
        fila_alt.addWidget(QLabel("Título alternativo (A/B):"))
        fila_alt.addStretch()
        self.switch_alt = ToggleSwitch()
        self.switch_alt.stateChanged.connect(self._toggle_alt_title)
        fila_alt.addWidget(self.switch_alt)
        lay_meta.addLayout(fila_alt)

        lay_meta.addWidget(QLabel("DESCRIPCIÓN"))
        self.entry_desc = QLineEdit()
        lay_meta.addWidget(self.entry_desc)

        lay_meta.addWidget(QLabel("TAGS"))
        self.entry_tags = QLineEdit()
        lay_meta.addWidget(self.entry_tags)

        root.addWidget(marco_meta)

        # --- Plataformas + acciones ---
        fila_acc = QHBoxLayout()
        self.chk_yt = QCheckBox("📺 YouTube")
        self.chk_yt.setChecked(True)
        self.chk_tt = QCheckBox("🎵 TikTok")
        self.chk_tt.setChecked(True)
        fila_acc.addWidget(self.chk_yt)
        fila_acc.addWidget(self.chk_tt)
        fila_acc.addStretch()

        b_ok = QPushButton("✅ Subir")
        b_ok.setFixedWidth(120)
        b_ok.setStyleSheet("background-color: #00C853;")
        b_ok.clicked.connect(self._approve)
        fila_acc.addWidget(b_ok)

        b_luego = QPushButton("⏭️ Dejar para después")
        b_luego.setFixedWidth(170)
        b_luego.setStyleSheet("background-color: #546E7A;")
        b_luego.setToolTip("Vuelve a la cola mañana. No se sube ni se borra.")
        b_luego.clicked.connect(self._postpone)
        fila_acc.addWidget(b_luego)

        b_no = QPushButton("🗑️ Descartar")
        b_no.setFixedWidth(120)
        b_no.setStyleSheet("background-color: #D50000;")
        b_no.clicked.connect(self._reject)
        fila_acc.addWidget(b_no)
        root.addLayout(fila_acc)

        self.lbl_timeout = QLabel("Se posterga en 30:00")
        self.lbl_timeout.setAlignment(Qt.AlignCenter)
        root.addWidget(self.lbl_timeout)

    # ----------------------------------------------------------------- VLC

    def _init_vlc(self):
        try:
            self._vlc_instance = vlc.Instance("--no-xlib", "--quiet")
            self._vlc_player = self._vlc_instance.media_player_new()
            self._vlc_player.set_media(self._vlc_instance.media_new(self.video_path))
            handle = int(self.video_frame.winId())
            if sys.platform.startswith("win"):
                self._vlc_player.set_hwnd(handle)
            elif sys.platform == "darwin":
                self._vlc_player.set_nsobject(handle)
            else:
                self._vlc_player.set_xwindow(handle)
        except Exception as e:
            print(f"Error inicializando VLC: {e}")

    def _play(self):
        if self._vlc_player:
            try:
                self._vlc_player.play()
            except Exception:
                pass

    def _pause(self):
        if self._vlc_player:
            try:
                self._vlc_player.pause()
            except Exception:
                pass

    def _stop(self):
        if self._vlc_player:
            try:
                self._vlc_player.stop()
            except Exception:
                pass

    def _cleanup_vlc(self):
        if self._vlc_player:
            try:
                self._vlc_player.stop()
                self._vlc_player.release()
            except Exception:
                pass
            self._vlc_player = None
        if self._vlc_instance:
            try:
                self._vlc_instance.release()
            except Exception:
                pass
            self._vlc_instance = None

    def _play_external(self):
        if not es_video(self.video_path):
            return
        try:
            os.startfile(self.video_path)
        except Exception:
            subprocess.Popen(["xdg-open", self.video_path])

    # ------------------------------------------------------------ Metadata

    def _load_meta(self):
        """Lee <video>_METADATA.txt. Mismo formato CLAVE: valor del original."""
        meta = {k: "" for k in CLAVES_META}
        if os.path.exists(self.meta_path):
            try:
                with open(self.meta_path, "r", encoding="utf-8") as f:
                    for line in f:
                        for key in meta:
                            if line.startswith(f"{key}:"):
                                meta[key] = line.split(":", 1)[1].strip()
            except Exception:
                pass
        return meta

    def _save_meta(self):
        if self._current_platform == "yt":
            key = "ALT_TITULO_YT" if self._using_alt else "TITULO_YT"
            self.meta[key] = self.entry_title.text()
        else:
            key = "ALT_TITULO_TT" if self._using_alt else "TITULO_TT"
            self.meta[key] = self.entry_title.text()
            self.meta["DESC_TT"] = self.entry_desc.text()
            self.meta["TAGS_TT"] = self.entry_tags.text()

        try:
            with open(self.meta_path, "w", encoding="utf-8") as f:
                f.write(f"TITULO_YT: {self.meta['TITULO_YT']}\n")
                f.write(f"TITULO_TT: {self.meta['TITULO_TT']}\n")
                f.write(f"DESC_TT: {self.meta['DESC_TT']}\n")
                f.write(f"TAGS_TT: {self.meta['TAGS_TT']}\n")
                if self.meta.get("ALT_TITULO_YT"):
                    f.write(f"ALT_TITULO_YT: {self.meta['ALT_TITULO_YT']}\n")
                    f.write(f"ALT_TITULO_TT: {self.meta.get('ALT_TITULO_TT', '')}\n")
        except Exception:
            pass

    def _write_decision(self, accion, youtube=True, tiktok=True,
                        borrar_archivos=False):
        """Escribe la decisión para el bot.

        Se manda también la clave vieja `aprobar` para que un pipeline anterior
        siga entendiendo el archivo.
        """
        decision = {
            "accion": accion,
            "youtube": youtube,
            "tiktok": tiktok,
            "borrar_archivos": borrar_archivos,
            "aprobar": accion == "subir",
        }
        try:
            with open(self._decision_file, 'w') as f:
                json.dump(decision, f)
        except Exception as e:
            print(f"Error escribiendo decisión: {e}")

    # --------------------------------------------------- Cambio de plataforma

    def _switch_platform(self, value):
        self._save_meta()
        self._current_platform = "yt" if "YouTube" in value else "tt"
        self._using_alt = False
        self.switch_alt.blockSignals(True)
        self.switch_alt.setChecked(False)
        self.switch_alt.blockSignals(False)
        self._load_platform_data()

    def _load_platform_data(self):
        self.entry_title.clear()
        self.entry_desc.clear()
        self.entry_tags.clear()

        if self._current_platform == "yt":
            titulo = self.meta.get("ALT_TITULO_YT", "") if self._using_alt else self.meta.get("TITULO_YT", "")
            self.entry_title.setText(titulo)
            self.entry_desc.setEnabled(False)
            self.entry_desc.setPlaceholderText("N/A en YouTube")
            self.entry_tags.setEnabled(False)
            self.entry_tags.setPlaceholderText("N/A en YouTube")
        else:
            titulo = self.meta.get("ALT_TITULO_TT", "") if self._using_alt else self.meta.get("TITULO_TT", "")
            self.entry_title.setText(titulo)
            self.entry_desc.setEnabled(True)
            self.entry_desc.setPlaceholderText("")
            self.entry_desc.setText(self.meta.get("DESC_TT", ""))
            self.entry_tags.setEnabled(True)
            self.entry_tags.setPlaceholderText("")
            self.entry_tags.setText(self.meta.get("TAGS_TT", ""))

        has_alt = bool(self.meta.get("ALT_TITULO_YT") or self.meta.get("ALT_TITULO_TT"))
        self.switch_alt.setEnabled(has_alt)

    def _toggle_alt_title(self):
        self._save_meta()
        self._using_alt = self.switch_alt.isChecked()
        self._load_platform_data()

    # ------------------------------------------------------ Timeout y cierre

    def _tick_timeout(self):
        if self._decidido:
            return
        if self._timeout_remaining <= 0:
            # Antes auto-aprobaba: si te alejabas de la PC se publicaba todo
            # sin revisar. Postergar no publica nada y no pierde nada.
            self._postpone()
            return
        mins, secs = divmod(self._timeout_remaining, 60)
        self.lbl_timeout.setText(f"Se posterga en {mins:02d}:{secs:02d}")
        self._timeout_remaining -= 1

    def _approve(self):
        """Subir. Es la única acción que mueve el reloj y consume cupo diario."""
        if self._decidido:
            return
        self._decidido = True
        self._tick_timer.stop()
        self._save_meta()
        self._cleanup_vlc()
        self._write_decision("subir", self.chk_yt.isChecked(),
                             self.chk_tt.isChecked())
        self.accept()

    def _postpone(self):
        """Dejar para después: vuelve a la cola mañana. Guarda los cambios."""
        if self._decidido:
            return
        self._decidido = True
        self._tick_timer.stop()
        self._save_meta()      # conserva las ediciones de título y tags
        self._cleanup_vlc()
        self._write_decision("postergar")
        self.accept()

    def _reject(self):
        """Descartar. Pregunta si guardar el archivo o mandarlo a la papelera.

        La pregunta y la decisión están separadas a propósito: `_descartar`
        se puede llamar directamente sin abrir ningún diálogo, que es lo que
        hacen las pruebas automáticas.
        """
        if self._decidido:
            return
        eleccion = self._preguntar_destino()
        if eleccion is None:
            return          # canceló: sigue abierto y el temporizador corriendo
        self._descartar(borrar=(eleccion == "borrar"))

    def _preguntar_destino(self):
        """Devuelve 'guardar', 'borrar', o None si canceló."""
        caja = QMessageBox(self)
        caja.setWindowTitle("Descartar video")
        caja.setIcon(QMessageBox.Question)
        caja.setText("Este video no se va a subir.\n\n¿Qué hago con el archivo?")
        caja.setInformativeText(
            "La grabación original (en Originales) no se toca en ningún caso.")
        b_guardar = caja.addButton("📁 Guardar en Publicados",
                                   QMessageBox.AcceptRole)
        b_borrar = caja.addButton("🗑️ Mandar a la papelera",
                                  QMessageBox.DestructiveRole)
        b_cancelar = caja.addButton("Cancelar", QMessageBox.RejectRole)
        caja.setDefaultButton(b_guardar)
        caja.exec()

        elegido = caja.clickedButton()
        if elegido is b_cancelar:
            return None
        return "borrar" if elegido is b_borrar else "guardar"

    def _descartar(self, borrar=False):
        """Escribe la decisión de descarte. Sin interfaz."""
        if self._decidido:
            return
        self._decidido = True
        self._tick_timer.stop()
        self._cleanup_vlc()
        self._write_decision("descartar", borrar_archivos=borrar)
        self.reject()

    def closeEvent(self, event):
        """Cerrar con la X posterga: es la salida que no destruye nada.

        Descartar y borrar tienen que ser decisiones explícitas, nunca el
        resultado de cerrar una ventana sin querer.
        """
        self._postergar_si_falta()
        super().closeEvent(event)

    def reject(self):
        """Escape, igual que la X (F7)."""
        self._postergar_si_falta()
        super().reject()

    def _postergar_si_falta(self):
        if not self._decidido:
            self._decidido = True
            self._tick_timer.stop()
            self._cleanup_vlc()
            self._write_decision("postergar")
