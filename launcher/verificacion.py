# -*- coding: utf-8 -*-
"""El pedido de verificacion del bot, atendido.

Con "Revisar cada video antes de publicar" encendido, el bot renderiza, avisa
por su salida con `PREVIEW_REQUEST:` y se queda esperando una decision escrita
en un archivo. Si nadie le contesta, se cansa y posterga el clip para manana.

El launcher nuevo recibia ese aviso y lo tiraba: se comia la linea para que no
apareciera en la consola y no abria nada. La opcion figuraba encendida en
AJUSTES y el bot no subia nada, sin decir por que.

Se abre la ventana nueva (launcher/revision.py): el clip lo más grande que
entre en la pantalla y los títulos A/B que se suben de verdad. Si no abre, la
del launcher viejo, que habla con el bot igual.
"""
import os
import json

from PySide6.QtCore import QTimer

from shared.protocol import ruta_metadata, ruta_decision
from pipeline import modo_prueba


def atender(ventana, ruta_video):
    """Abre la verificacion de ese video. Se llama al llegar el marcador.

    Va con un respiro: el bot escribe el aviso ni bien termina de renderizar y
    el archivo puede estar todavia cerrandose.
    """
    QTimer.singleShot(100, lambda: _abrir(ventana, ruta_video))


def _abrir(ventana, ruta_video):
    try:
        ventana._verificacion = _ventana_nueva(ventana, ruta_video)
    except Exception as e:
        # La nueva no abrió: la vieja hace lo mismo con el bot, más chica.
        ventana.log(f"⚠️ La verificación nueva no abrió ({e}). Uso la anterior.")
        try:
            ventana._verificacion = _ventana_vieja(ventana, ruta_video)
        except Exception as e2:
            # Si ninguna abre, la decision por defecto es NO subir. Subir a
            # ciegas seria lo contrario de lo que pidio el que encendio la
            # opcion. El clip no se pierde: vuelve manana.
            ventana.log(f"❌ No se pudo abrir la verificación: {e2}")
            ventana.log("   El video queda POSTERGADO. No se sube ni se borra.")
            try:
                with open(ruta_decision(ruta_video), "w", encoding="utf-8") as f:
                    json.dump({"accion": "postergar", "aprobar": False}, f)
            except Exception:
                pass
            return
    # Queda guardado en la ventana para que el recolector no se lo lleve
    # apenas termina esta funcion: el dialogo NO es modal a proposito, asi
    # el launcher sigue respondiendo mientras vos mirás el clip.
    # Con un juego al frente en esta PC, suena y espera debajo hasta que se
    # abra YouClips (launcher/primer_plano.py).
    from launcher import avisos_sonoros, primer_plano
    avisos_sonoros.sonar(avisos_sonoros.PREVIEW)
    debajo = primer_plano.mostrar(ventana._verificacion, ventana)
    ventana.log(f"👁️ Verificación abierta: {os.path.basename(ruta_video)}"
                + (" (esperando a que abras YouClips)." if debajo else ""))


def _guardado(ventana, clave, por_defecto):
    """Lo guardado en AJUSTES, no lo que esté tocado sin guardar."""
    guardados = getattr(ventana, "ajustes_guardados", {}) or {}
    if clave in guardados:
        return guardados[clave]
    return ventana.config.get(clave, por_defecto)


def _ventana_nueva(ventana, ruta_video):
    from launcher.revision import VentanaRevision
    # Así vienen tildadas las casillas: lo que diga AJUSTES → Plataformas.
    marcadas = (bool(_guardado(ventana, "plataforma_youtube", True)),
                bool(_guardado(ventana, "plataforma_tiktok", True)))
    from launcher.tabs import control
    return VentanaRevision(
        ventana, ruta_video, ventana.skin.colores, marcadas=marcadas,
        modo_prueba=modo_prueba.activo(),
        al_adoptar=lambda e, o: control.adoptar_nombre_oficial(ventana, e, o))


def _ventana_vieja(ventana, ruta_video):
    from launcher.preview_respaldo import PreviewDialog
    dlg = PreviewDialog(ventana, ruta_video, ruta_metadata(ruta_video))
    if modo_prueba.activo():
        # La de respaldo no tiene franja de prueba: el aviso va en
        # el titulo, que es lo unico que se le puede poner desde afuera.
        dlg.setWindowTitle(f"🧪 MODO PRUEBA · no se publica · {dlg.windowTitle()}")
    return dlg
