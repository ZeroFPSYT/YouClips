# -*- coding: utf-8 -*-
"""Dialogo de autorizacion OAuth 2.0 de YouTube Data API v3."""
import os
import threading
import webbrowser

from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QMessageBox,
    QLineEdit, QPlainTextEdit, QApplication,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont

from shared.paths import ENV_FILE
from pipeline import claves

REVOCAR_URL = "https://oauth2.googleapis.com/revoke"


def revocar_en_google(token, _post=None, timeout=10):
    """True si Google confirmó que ese permiso ya no vale. Nunca lanza."""
    try:
        if _post is None:
            import requests
            _post = requests.post
        r = _post(REVOCAR_URL, data={"token": token}, timeout=timeout)
        return r.status_code == 200
    except Exception:
        return False


class YouTubeAuthWindow(QDialog):
    """Modal para configurar las credenciales de YouTube API y autorizar la cuenta vía OAuth.

    El flujo OAuth bloquea —levanta un servidor local y espera a que Google le
    hable— asi que corre en un hilo aparte. Todo lo que ese hilo quiere mostrar
    en pantalla vuelve por estas señales: un hilo secundario no puede tocar
    widgets, y `QTimer.singleShot` desde ahi tampoco sirve, porque el timer
    nace en el hilo que lo crea y ese hilo no tiene bucle de eventos que lo
    dispare. Con señales, Qt hace la cola solo y el destino es el hilo de la
    interfaz.
    """

    # Una linea para la caja de log.
    aviso = Signal(str)
    # La URL de Google, apenas se sabe cual es.
    enlace = Signal(str)
    # Termino: si salio bien y el motivo si salio mal.
    termino = Signal(bool, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Configurar YouTube API")
        self.setFixedSize(560, 530)
        self.setParent(parent)
        self.setModal(True)
        self.parent = parent

        # Cargar credenciales actuales si existen
        self.current_creds = self._load_youtube_creds()

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(20, 15, 20, 15)

        # Title
        lbl_title = QLabel("📺 CREDENCIALES DE YOUTUBE", self)
        lbl_title.setFont(QFont("Arial", 13, QFont.Bold))
        lbl_title.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(lbl_title)

        # Description
        lbl_desc = QLabel(
            "Crea un proyecto en Google Cloud Console, habilita\n"
            "YouTube Data API v3, y genera credenciales tipo 'Desktop app'.",
            self)
        lbl_desc.setFont(QFont("Arial", 10))
        lbl_desc.setStyleSheet("color: #7d8590;")
        lbl_desc.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(lbl_desc)

        # Client ID row
        row_id = QHBoxLayout()
        lbl_id = QLabel("Client ID:", self)
        lbl_id.setFixedWidth(110)
        self.entry_client_id = QLineEdit(self)
        self.entry_client_id.setText(self.current_creds.get("client_id", ""))
        self.entry_client_id.setFixedWidth(400)
        row_id.addWidget(lbl_id)
        row_id.addWidget(self.entry_client_id, 1)
        main_layout.addLayout(row_id)

        # Client Secret row
        row_secret = QHBoxLayout()
        lbl_secret = QLabel("Client Secret:", self)
        lbl_secret.setFixedWidth(110)
        self.entry_client_secret = QLineEdit(self)
        self.entry_client_secret.setText(self.current_creds.get("client_secret", ""))
        self.entry_client_secret.setEchoMode(QLineEdit.Password)
        self.entry_client_secret.setFixedWidth(400)
        row_secret.addWidget(lbl_secret)
        row_secret.addWidget(self.entry_client_secret, 1)
        main_layout.addLayout(row_secret)

        # Status label
        self.lbl_status = QLabel(self._estado_text(), self)
        self.lbl_status.setFont(QFont("Arial", 11, QFont.Bold))
        self.lbl_status.setStyleSheet(f"color: {self._estado_color()};")
        self.lbl_status.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self.lbl_status)

        # Authorize button
        self.btn_authorize = QPushButton("🔐 Autorizar cuenta de YouTube", self)
        self.btn_authorize.setStyleSheet("background-color: #D50000;")
        self.btn_authorize.setFixedHeight(38)
        self.btn_authorize.clicked.connect(self.authorize_account)
        main_layout.addWidget(self.btn_authorize)

        # Revoke button
        btn_revoke = QPushButton("🗑️ Borrar autorización", self)
        btn_revoke.setStyleSheet("background-color: #455A64;")
        btn_revoke.setFixedHeight(30)
        btn_revoke.clicked.connect(self.revoke_local)
        main_layout.addWidget(btn_revoke)

        # Log text area
        self.txt_log = QPlainTextEdit(self)
        self.txt_log.setReadOnly(True)
        self.txt_log.setPlainText("Listo para autorizar.\n")
        self.txt_log.setFixedSize(520, 80)
        main_layout.addWidget(self.txt_log, alignment=Qt.AlignCenter)

        # El enlace de Google, a mano. Si el navegador no abre solo —pasa bajo
        # pythonw, con Chrome como predeterminado raro, o con el antivirus de
        # por medio— esto es la diferencia entre "no funciona" y pegar la URL.
        self.caja_enlace = QWidget(self)
        fila_enlace = QHBoxLayout(self.caja_enlace)
        fila_enlace.setContentsMargins(0, 0, 0, 0)
        self.entry_enlace = QLineEdit(self.caja_enlace)
        self.entry_enlace.setReadOnly(True)
        self.entry_enlace.setPlaceholderText("El enlace de Google aparece acá")
        btn_copiar = QPushButton("Copiar enlace", self.caja_enlace)
        btn_copiar.setFixedWidth(120)
        btn_copiar.clicked.connect(self._copiar_enlace)
        fila_enlace.addWidget(self.entry_enlace, 1)
        fila_enlace.addWidget(btn_copiar)
        self.caja_enlace.setVisible(False)
        main_layout.addWidget(self.caja_enlace)

        # Todo lo que el hilo quiere decir, entra por acá.
        self.aviso.connect(self._log_msg)
        self.enlace.connect(self._mostrar_enlace)
        self.termino.connect(self._al_terminar)

        # Bottom buttons
        btn_frame_bottom = QWidget(self)
        btn_layout_bottom = QHBoxLayout(btn_frame_bottom)
        btn_layout_bottom.setContentsMargins(0, 10, 0, 5)

        btn_cancel = QPushButton("Cancelar", self)
        btn_cancel.setStyleSheet("background-color: #455A64;")
        btn_cancel.clicked.connect(self.reject)
        btn_layout_bottom.addWidget(btn_cancel)

        btn_save_close = QPushButton("Guardar y Cerrar", self)
        btn_save_close.setStyleSheet("background-color: #00C853;")
        btn_save_close.clicked.connect(self.save_and_close)
        btn_layout_bottom.addWidget(btn_save_close)

        main_layout.addWidget(btn_frame_bottom)

    def _load_youtube_creds(self):
        """Lee las credenciales actuales del .env si existen."""
        creds = {"client_id": "", "client_secret": "", "refresh_token": ""}
        try:
            for campo in creds:
                creds[campo] = claves.leer_variable("YOUTUBE_" + campo.upper(), ENV_FILE)
        except Exception:
            pass
        return creds

    def _estado_text(self):
        if self.current_creds.get("refresh_token"):
            return "✅ Cuenta autorizada"
        return "⚠️ Sin autorizar"

    def _estado_color(self):
        if self.current_creds.get("refresh_token"):
            return "#00C853"
        return "#FF9800"

    def _refresh_status(self):
        self.current_creds = self._load_youtube_creds()
        self.lbl_status.setText(self._estado_text())
        self.lbl_status.setStyleSheet(f"color: {self._estado_color()};")

    def _log_msg(self, msg):
        self.txt_log.appendPlainText(msg + "\n")
        QApplication.processEvents()

    def _save_youtube_creds(self, client_id=None, client_secret=None, refresh_token=None):
        """Escribe las credenciales en el .env sin tocar las claves de Groq u otras."""
        try:
            keys_to_set = {}
            if client_id is not None:
                keys_to_set["YOUTUBE_CLIENT_ID"] = client_id
            if client_secret is not None:
                keys_to_set["YOUTUBE_CLIENT_SECRET"] = client_secret
            if refresh_token is not None:
                keys_to_set["YOUTUBE_REFRESH_TOKEN"] = refresh_token
            # Por el mismo lugar que las keys: un solo escritor del .env.
            claves.escribir_variables(keys_to_set, ENV_FILE)
        except Exception as e:
            self._log_msg(f"❌ Error guardando .env: {e}")

    # ------------------------------------------------- lo que ve el usuario

    def _mostrar_enlace(self, url):
        self.caja_enlace.setVisible(True)
        self.entry_enlace.setText(url)

    def _copiar_enlace(self):
        QApplication.clipboard().setText(self.entry_enlace.text())
        self._log_msg("📋 Enlace copiado. Pegalo en el navegador.")

    def _al_terminar(self, salio_bien, motivo):
        self.btn_authorize.setEnabled(True)
        self.btn_authorize.setText("🔐 Autorizar cuenta de YouTube")
        self._refresh_status()
        if salio_bien:
            self._log_msg("✅ Cuenta autorizada correctamente.")
            QMessageBox.information(self, "Listo",
                                    "La cuenta quedó autorizada.")
            return
        self._log_msg(f"❌ {motivo}")
        # Un cartel y no solo el log: el usuario está mirando la pantalla
        # esperando que aparezca el navegador, no una caja de ochenta píxeles.
        QMessageBox.critical(self, "No se pudo autorizar", motivo)

    # ------------------------------------------------------ abrir el navegador

    @staticmethod
    def _abrir_navegador(url, original):
        """Abre la URL probando por orden, y dice si alguno anduvo.

        `os.startfile` primero porque es lo que Windows usa para "abrí esto con
        lo que corresponda" y es el único que no depende de que el proceso
        tenga consola: bajo pythonw.exe los otros caminos se apoyan en tuberías
        que no existen.
        """
        if hasattr(os, "startfile"):
            try:
                os.startfile(url)
                return True
            except Exception:
                pass
        try:
            # El de verdad, no el espía: llamarse a sí mismo no termina nunca.
            return bool(original(url, new=1, autoraise=True))
        except Exception:
            return False

    def authorize_account(self):
        """Lanza el flujo OAuth con run_local_server. Bloqueante en un hilo."""
        client_id = self.entry_client_id.text().strip()
        client_secret = self.entry_client_secret.text().strip()

        if not client_id or not client_secret:
            QMessageBox.warning(self, "Faltan datos",
                                "Completá Client ID y Client Secret antes de "
                                "autorizar.")
            return

        # Guardar las credenciales primero para que persistan aunque el usuario cierre el modal
        self._save_youtube_creds(client_id=client_id, client_secret=client_secret)

        # Verificar dependencias
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow
        except ImportError as e:
            falta = ("Falta la librería google-auth-oauthlib.\n\n"
                     "Instalala con:\n"
                     "pip install google-auth google-auth-oauthlib "
                     "google-api-python-client\n\n"
                     f"({e})")
            self._log_msg("❌ " + falta)
            QMessageBox.critical(self, "Falta una librería", falta)
            return

        self._log_msg("🌐 Abriendo navegador para autorización...")
        self._log_msg("   Iniciá sesión y aceptá los permisos.")
        self.btn_authorize.setEnabled(False)
        self.btn_authorize.setText("Autorizando...")

        def run_flow():
            try:
                client_config = {
                    "installed": {
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": "https://oauth2.googleapis.com/token",
                        "redirect_uris": ["http://localhost"]
                    }
                }
                # Los mismos tres que usa el uploader, del unico lugar donde
                # estan escritos. Si aca se pidiera solo el de subir, el token
                # naceria corto y las consultas fallarian sin decir por que.
                from shared.youtube import PERMISOS
                flow = InstalledAppFlow.from_client_config(
                    client_config, scopes=list(PERMISOS))

                # run_local_server abre el navegador con webbrowser.open y no
                # devuelve la URL a nadie. Se la interceptamos: así la podemos
                # mostrar para copiar a mano y además la abrimos por un camino
                # que sí funciona sin consola.
                original = webbrowser.open

                def espia(url, *a, **kw):
                    self.enlace.emit(url)
                    if self._abrir_navegador(url, original):
                        self.aviso.emit("🌐 Navegador abierto. Esperando que "
                                        "aceptes los permisos…")
                        return True
                    self.aviso.emit("⚠️ No se pudo abrir el navegador solo. "
                                    "Copiá el enlace de abajo y pegalo vos.")
                    return False

                webbrowser.open = espia
                try:
                    creds = flow.run_local_server(
                        port=0, open_browser=True,
                        success_message="Autorización completada. Podés cerrar "
                                        "esta pestaña.")
                finally:
                    webbrowser.open = original

                if creds and creds.refresh_token:
                    self._save_youtube_creds(refresh_token=creds.refresh_token)
                    self.termino.emit(True, "")
                else:
                    self.termino.emit(False, (
                        "Google no devolvió un refresh_token.\n\n"
                        "Entrá a myaccount.google.com/permissions, quitale el "
                        "acceso a esta app y volvé a autorizar."))
            except Exception as e:
                self.termino.emit(False, f"{type(e).__name__}: {e}")

        threading.Thread(target=run_flow, daemon=True).start()

    def revoke_local(self):
        """Revoca el permiso en Google y borra el refresh_token de esta PC.

        Borrarlo solo de acá no alcanzaba: si alguien ya se lo había copiado,
        le seguía sirviendo para subir videos al canal.
        """
        token = self._load_youtube_creds().get("refresh_token", "")
        revocado = bool(token) and revocar_en_google(token)
        self._save_youtube_creds(refresh_token="")
        self._refresh_status()
        if revocado or not token:
            self._log_msg("🗑️ Autorización borrada. Reautorizá cuando quieras.")
        else:
            self._log_msg("🗑️ Autorización borrada de esta PC, pero Google no "
                          "confirmó que la revocó.")
            QMessageBox.warning(
                self, "Falta revocar en Google",
                "El permiso se borró de esta PC, pero no pude revocarlo en "
                "Google (sin conexión, o ya no valía).\n\n"
                "Para estar seguro, entrá a myaccount.google.com/permissions "
                "y quitale el acceso a esta app.")

    def save_and_close(self):
        """Guarda Client ID/Secret y cierra. El refresh_token solo se guarda al autorizar."""
        client_id = self.entry_client_id.text().strip()
        client_secret = self.entry_client_secret.text().strip()
        self._save_youtube_creds(client_id=client_id, client_secret=client_secret)
        self.accept()
