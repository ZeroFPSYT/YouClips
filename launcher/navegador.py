# -*- coding: utf-8 -*-
"""Chrome y la sesion de TikTok.

TikTok no tiene API para subir: el bot abre un Chrome y sube como si fueras
vos. Para eso necesita una sesion iniciada, y la guarda en `PerfilChrome`, un
perfil propio que no toca tu Chrome de siempre ni tus cuentas personales.

De ahi que `chrome_path` NO sea "con que navegador subis". El navegador es
siempre Chrome y el perfil es siempre aparte: esa ruta es nada mas donde esta
`chrome.exe`, y se busca sola. El launcher nuevo la mostraba como una eleccion
—un boton "Elegir..." al frente— y eso prometia algo que no existe.
"""
import os
import shutil
import subprocess

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox, QFileDialog

from shared.paths import PERFIL_CHROME, es_chrome

# Donde suele estar Chrome en Windows. El registro sabe mejor, pero no siempre
# esta, asi que se prueban las dos cosas.
RUTAS_HABITUALES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)

# Archivos que Chrome deja cuando una sesion muere mal. Si quedan, la proxima
# vez dice "el perfil esta en uso" y no abre.
CERROJOS = ("SingletonLock", "SingletonCookie", "SingletonSocket")


def buscar_chrome(config):
    """La ruta de chrome.exe, o None. La guarda en la configuracion si aparece.

    Se mira primero lo anotado: si sigue existiendo, no hay nada que buscar.
    """
    guardada = (config.get("chrome_path") or "").strip()
    if es_chrome(guardada):
        return guardada

    candidatos = []
    try:
        import winreg
        for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                clave = winreg.OpenKey(
                    raiz,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion"
                    r"\App Paths\chrome.exe")
                valor, _ = winreg.QueryValueEx(clave, "")
                winreg.CloseKey(clave)
                if valor:
                    candidatos.append(valor)
            except Exception:
                pass
    except ImportError:
        pass  # No es Windows: el registro no existe.

    candidatos.extend(RUTAS_HABITUALES)
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        candidatos.append(os.path.join(
            local, r"Google\Chrome\Application\chrome.exe"))
    for nombre in ("chrome", "google-chrome", "chromium"):
        encontrado = shutil.which(nombre)
        if encontrado:
            candidatos.append(encontrado)

    for c in candidatos:
        if es_chrome(c):
            config["chrome_path"] = c
            return c
    return None


def hay_sesion():
    """True si `PerfilChrome` tiene algo guardado."""
    return os.path.isdir(PERFIL_CHROME) and bool(os.listdir(PERFIL_CHROME))


def peso_sesion():
    """Cuanto ocupa el perfil, en MB. Sirve de senal de que hay algo de verdad:
    una carpeta con cuatro archivos sueltos no es una sesion."""
    total = 0
    for base, _, archivos in os.walk(PERFIL_CHROME):
        for a in archivos:
            try:
                total += os.path.getsize(os.path.join(base, a))
            except Exception:
                pass
    return total / (1024 * 1024)


def elegir_a_mano(ventana):
    """Ultimo recurso: que el usuario senale chrome.exe."""
    ruta, _ = QFileDialog.getOpenFileName(
        ventana, "Señalá chrome.exe", os.path.expanduser("~"),
        "Chrome (chrome.exe);;Todos (*)")
    if ruta and not es_chrome(ruta):
        QMessageBox.warning(ventana, "Eso no es Chrome",
                            "Tiene que ser el archivo chrome.exe de Google Chrome.")
        return None
    if ruta:
        ventana.config["chrome_path"] = ruta
        ventana.log(f"🌐 Chrome: {ruta}")
    return ruta or None


AVISO_TIKTOK = (
    "YouClips no usa una conexión oficial de TikTok: abre Chrome, carga el video "
    "y escribe la descripción por vos. El botón de publicar lo tocás vos.\n\n"
    "TikTok puede limitar o suspender cuentas si considera que eso va contra sus "
    "reglas. Usalo bajo tu responsabilidad.")


def acepta_el_aviso(ventana, _preguntar=None):
    """El riesgo de TikTok, dicho antes de poner la cuenta. Una sola vez:
    aceptado, queda anotado (22/12)."""
    if ventana.config.get("aviso_tiktok_visto"):
        return True
    if not (_preguntar or _preguntar_tiktok)(ventana):
        return False
    ventana.config["aviso_tiktok_visto"] = True
    try:
        ventana._guardar_config(ventana.config)
    except Exception as e:
        ventana.log(f"⚠️ No se pudo guardar que leíste el aviso: {e}")
    return True


def _preguntar_tiktok(ventana):
    caja = QMessageBox(ventana)
    caja.setWindowTitle("Antes de entrar a TikTok")
    caja.setIcon(QMessageBox.Warning)
    caja.setText(AVISO_TIKTOK)
    seguir = caja.addButton("Entiendo, seguir", QMessageBox.AcceptRole)
    cancelar = caja.addButton("Cancelar", QMessageBox.RejectRole)
    caja.setDefaultButton(cancelar)
    caja.exec()
    return caja.clickedButton() is seguir


def iniciar_sesion(ventana, al_terminar=None):
    r"""Abre Chrome con el perfil del bot para que inicies sesion a mano.

    Equivale a correr:  chrome.exe --user-data-dir="<carpeta>\PerfilChrome"

    Chrome crea la carpeta si no esta y queda abierto hasta que lo cierres. Es
    el MISMO perfil que despues usa el uploader, asi que la sesion queda.
    """
    if not acepta_el_aviso(ventana):
        return False
    chrome = buscar_chrome(ventana.config)
    if not chrome:
        QMessageBox.information(
            ventana, "No encuentro Chrome",
            "No pude localizar chrome.exe solo.\n\n"
            "Señalámelo y lo recuerdo para la próxima.")
        chrome = elegir_a_mano(ventana)
        if not chrome:
            return False

    try:
        os.makedirs(PERFIL_CHROME, exist_ok=True)
    except Exception as e:
        QMessageBox.critical(ventana, "Error", f"No pude crear PerfilChrome:\n{e}")
        return False

    for cerrojo in CERROJOS:
        p = os.path.join(PERFIL_CHROME, cerrojo)
        if os.path.exists(p) or os.path.islink(p):
            try:
                os.remove(p)
            except Exception:
                pass

    try:
        subprocess.Popen([
            chrome,
            f"--user-data-dir={PERFIL_CHROME}",
            "--no-first-run",
            "--no-default-browser-check",
            "https://www.tiktok.com/login",
        ])
    except Exception as e:
        QMessageBox.critical(
            ventana, "Error",
            f"No se pudo abrir Chrome:\n{e}\n\nRuta usada: {chrome}")
        return False

    QMessageBox.information(
        ventana, "Iniciar sesión en TikTok",
        "Se abrió Chrome con el perfil de YouClips.\n\n"
        "1. Iniciá sesión en TikTok.\n"
        "2. Cuando estés dentro, CERRÁ esa ventana de Chrome.\n\n"
        "Importante: dejala cerrada. Si queda abierta, YouClips no va a poder "
        "usar el perfil cuando le toque subir.")
    if al_terminar is not None:
        # A los veinte segundos ya hay perfil aunque todavia no hayas entrado:
        # alcanza para que el estado deje de decir que no hay nada.
        QTimer.singleShot(20000, al_terminar)
    return True


def borrar_sesion(ventana, al_terminar=None):
    """Borra `PerfilChrome` para empezar de cero."""
    if not os.path.isdir(PERFIL_CHROME):
        QMessageBox.information(ventana, "PerfilChrome",
                                "No hay ninguna sesión guardada.")
        return False

    r = QMessageBox.question(
        ventana, "Borrar sesión",
        "Esto borra la carpeta PerfilChrome entera.\n\n"
        "Vas a tener que iniciar sesión en TikTok de nuevo.\n\n¿Seguro?",
        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
    if r != QMessageBox.Yes:
        return False

    try:
        shutil.rmtree(PERFIL_CHROME)
        os.makedirs(PERFIL_CHROME, exist_ok=True)
    except Exception as e:
        QMessageBox.critical(
            ventana, "Error",
            f"No se pudo borrar:\n{e}\n\n"
            "Cerrá todas las ventanas de Chrome e intentá de nuevo.")
        return False

    if al_terminar is not None:
        al_terminar()
    ventana.log("🗑️ Sesión de TikTok borrada.")
    return True
