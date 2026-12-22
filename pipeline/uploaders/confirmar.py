# -*- coding: utf-8 -*-
"""¿Se publicó de verdad? Para los uploaders por navegador (F1, 15/11).

Antes, al cerrarse Chrome se daba la subida por buena: si se cerraba sin
publicar, o Chrome se colgaba, el clip quedaba anotado como subido y se
archivaba. Ahora, mientras la ventana está abierta, se mira si la página
muestra que se publicó. Si se cierra sin haberlo visto, se pregunta.
"""
import sys
import time

# Código de salida: se cerró sin publicar (o no se pudo confirmar y dijo que no).
NO_PUBLICADO = 5

MARCAS = {
    "tiktok": {
        "url": ("tiktokstudio/content", "/manage", "creator-center/content"),
        "texto": ("tu video se publicó", "tu video se está publicando",
                  "video publicado", "your video has been posted",
                  "your video has been uploaded", "your video is being uploaded"),
    },
    "youtube": {
        "url": (),
        "texto": ("video publicado", "vídeo publicado", "video published"),
    },
}


def vio_publicado(driver, plataforma):
    """True si la página muestra que se publicó. Nunca lanza."""
    marcas = MARCAS[plataforma]
    try:
        url = (driver.current_url or "").lower()
        if any(m in url for m in marcas["url"]):
            return True
        texto = (driver.page_source or "").lower()
        return any(m in texto for m in marcas["texto"])
    except Exception:
        return False


def esperar_cierre(driver, plataforma, cada=2.0, _dormir=time.sleep):
    """Espera a que se cierre Chrome. Devuelve si en algún momento vio que se
    publicó."""
    visto = False
    while True:
        try:
            if not driver.window_handles:
                break
        except Exception:
            break
        if not visto and vio_publicado(driver, plataforma):
            visto = True
            print("✅ Vi que se publicó. Ya podés cerrar el navegador.")
        _dormir(cada)
    return visto


def preguntar(plataforma, _caja=None):
    """Se cerró sin ver la confirmación: se pregunta. Sin respuesta posible
    (otro sistema, sin ventana), se toma como no publicado: así no se
    archiva un clip que no salió."""
    nombre = {"tiktok": "TikTok", "youtube": "YouTube"}[plataforma]
    texto = (f"No vi la confirmación de {nombre}.\n\n"
             f"¿Publicaste el video?\n\n"
             f"Sí: se anota como subido.\nNo: queda para volver a intentar.")
    if _caja is not None:
        return bool(_caja(texto, f"YouClips · {nombre}"))
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        # MB_YESNO | MB_ICONQUESTION | MB_TOPMOST | MB_SETFOREGROUND
        r = ctypes.windll.user32.MessageBoxW(0, texto, f"YouClips · {nombre}",
                                             0x4 | 0x20 | 0x40000 | 0x10000)
        return r == 6        # IDYES
    except Exception:
        return False


def resultado(driver, plataforma, exito, _caja=None, _dormir=time.sleep):
    """Espera el cierre y devuelve el código: `exito` o NO_PUBLICADO."""
    if esperar_cierre(driver, plataforma, _dormir=_dormir):
        return exito
    if preguntar(plataforma, _caja):
        return exito
    print(f"⚠️ No se publicó en {plataforma}: queda para volver a intentar.")
    return NO_PUBLICADO
