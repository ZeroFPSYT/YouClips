# -*- coding: utf-8 -*-
"""Protocolo de verificacion previa a subir.

El bot imprime PREVIEW_REQUEST:<ruta>, el launcher abre el dialogo y escribe
<video>_UPLOAD_DECISION.json. El bot lo lee y lo borra.
"""
import os
import json
import time
import shutil

from shared.protocol import MARCA_PREVIEW, ruta_decision, ruta_postergado, hermanos

TIMEOUT_DEFECTO = 1800  # 30 minutos, igual que el original


def pedir_decision(video_path):
    """Limpia cualquier decision previa y emite la senal para el launcher."""
    decision_file = ruta_decision(video_path)
    if os.path.exists(decision_file):
        try:
            os.remove(decision_file)
        except Exception:
            pass
    print(f"{MARCA_PREVIEW}{video_path}")
    return decision_file


def esperar_decision(video_path, timeout=TIMEOUT_DEFECTO):
    """Espera la decision del launcher. Devuelve el dict, o None si expiro."""
    decision_file = ruta_decision(video_path)
    start_wait = time.time()
    while time.time() - start_wait < timeout:
        if os.path.exists(decision_file):
            try:
                with open(decision_file, 'r', encoding='utf-8') as f:
                    decision = json.load(f)
                os.remove(decision_file)
                return decision
            except Exception:
                pass
        time.sleep(1)
    return None


# ===========================================================================
# ACCIONES
# ===========================================================================

SUBIR = "subir"
POSTERGAR = "postergar"
DESCARTAR = "descartar"

# Pausa antes del siguiente preview cuando NO hubo subida. Evita que al
# revisar una tanda te salten los popups uno encima del otro.
PAUSA_SIN_SUBIDA = 60  # segundos


def normalizar(decision):
    """Traduce cualquier formato de decision al nuevo.

    Acepta el formato viejo {"aprobar": bool} para que una version anterior
    del launcher siga funcionando contra este pipeline.
    """
    if not isinstance(decision, dict):
        return {"accion": POSTERGAR}

    if "accion" in decision:
        d = dict(decision)
    elif "aprobar" in decision:
        # Formato viejo: aprobar=False significaba descartar guardando.
        d = dict(decision)
        d["accion"] = SUBIR if decision.get("aprobar") else DESCARTAR
        d.setdefault("borrar_archivos", False)
    else:
        return {"accion": POSTERGAR}

    d.setdefault("youtube", True)
    d.setdefault("tiktok", True)
    d.setdefault("borrar_archivos", False)
    if d["accion"] not in (SUBIR, POSTERGAR, DESCARTAR):
        d["accion"] = POSTERGAR
    return d


# ---------------------------------------------------------------- postergar

def marcar_postergado(video_path):
    """Deja el marcador con la fecha de hoy.

    El scheduler saltea los videos postergados HOY. Como el marcador guarda la
    fecha, al dia siguiente el video vuelve a ser elegible solo: no hace falta
    limpiar nada ni un proceso que corra a medianoche.
    """
    try:
        with open(ruta_postergado(video_path), 'w', encoding='utf-8') as f:
            json.dump({"fecha": time.strftime("%Y-%m-%d"),
                       "ts": int(time.time())}, f)
        return True
    except Exception as e:
        print(f"⚠️ No se pudo marcar como postergado: {e}")
        return False


def esta_postergado_hoy(video_path):
    """True si el video se postergo hoy. Los de dias anteriores vuelven."""
    marcador = ruta_postergado(video_path)
    if not os.path.exists(marcador):
        return False
    try:
        with open(marcador, encoding='utf-8') as f:
            datos = json.load(f)
        return datos.get("fecha") == time.strftime("%Y-%m-%d")
    except Exception:
        return False   # marcador ilegible: mejor ofrecerlo que perderlo


def limpiar_postergado(video_path):
    """Quita el marcador (al subir o descartar el video)."""
    marcador = ruta_postergado(video_path)
    if os.path.exists(marcador):
        try:
            os.remove(marcador)
        except Exception:
            pass


# ------------------------------------------------------------------ borrar

def _a_papelera(ruta):
    """Manda un archivo a la papelera. Si no se puede, a Clips/Papelera.

    Nunca borra de forma permanente: un boton de borrado al lado de uno de
    subir tiene que ser reversible.
    """
    try:
        from send2trash import send2trash
        send2trash(ruta)
        return "papelera del sistema"
    except Exception:
        pass
    try:
        from shared.paths import CARPETA_PAPELERA
        destino_dir = CARPETA_PAPELERA
        os.makedirs(destino_dir, exist_ok=True)
        destino = os.path.join(destino_dir, os.path.basename(ruta))
        if os.path.exists(destino):
            base, ext = os.path.splitext(destino)
            destino = f"{base}_{int(time.time())}{ext}"
        shutil.move(ruta, destino)
        return "carpeta Papelera"
    except Exception as e:
        print(f"⚠️ No se pudo mover {os.path.basename(ruta)}: {e}")
        return None


def borrar_render(video_path):
    """Borra el render y sus archivos hermanos.

    NO toca Procesados/: la grabacion original de OBS queda siempre. Si mas
    adelante queres re-editar ese clip, el material fuente sigue ahi.
    """
    destino = _a_papelera(video_path)
    borrados = 1 if destino else 0
    for h in hermanos(video_path):
        if os.path.exists(h):
            if _a_papelera(h):
                borrados += 1
    if destino:
        print(f"🗑️ Borrado ({borrados} archivos) → {destino}.")
        print("   El original (en Originales) no se tocó.")
    return borrados
