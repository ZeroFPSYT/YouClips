# -*- coding: utf-8 -*-
"""Arranque del launcher nuevo: elegir skin, validar el contrato y abrir.

Se separa del .pyw para que se pueda probar sin abrir una ventana.
"""
import os
import re
import sys
import json
import time
import argparse

from shared.paths import BASE_DIR, CONFIG_FILE, CARPETA_GRABACIONES, asegurar_carpetas
from launcher import skins
from launcher import instancia


def leer_config(ruta=None):
    ruta = ruta or CONFIG_FILE
    try:
        with open(ruta, encoding="utf-8-sig") as f:
            datos = json.load(f)
        if isinstance(datos, dict):
            return datos
    except FileNotFoundError:
        return {}
    except Exception:
        pass
    # Roto (una coma de más al editarlo a mano): el launcher arranca con lo
    # de fábrica y al cerrar lo guarda encima. Antes se perdían todos los
    # ajustes; ahora queda una copia al lado para recuperarlos.
    import shutil
    from datetime import datetime
    copia = ruta.replace(".json", f".roto-{datetime.now():%Y%m%d-%H%M%S}.json")
    try:
        shutil.copy2(ruta, copia)
        aviso = f"config.json no se pudo leer: quedó una copia en {os.path.basename(copia)}"
    except OSError as e:
        aviso = f"config.json no se pudo leer ni copiar ({e})"
    print(f"⚠️ {aviso}")
    from shared import diagnostico
    diagnostico.anotar(aviso)
    return {}


def guardar_config(config):
    # Entero o nada: si se cortaba a mitad de la escritura, config.json
    # quedaba roto, el launcher arrancaba vacío y el próximo Guardar pisaba
    # todos los ajustes (juegos, alias, géneros) con los de fábrica.
    from pipeline.state import escribir_json
    escribir_json(CONFIG_FILE, config, indent=4, ensure_ascii=False)


def parsear(argv=None):
    p = argparse.ArgumentParser(
        prog="YouClips",
        description="Launcher de YouClips con skins.")
    p.add_argument("--skin", default=None,
                   help="carpeta de la skin en Temas/Launcher (por defecto, la guardada)")
    p.add_argument("--listar-skins", action="store_true",
                   help="muestra el catalogo y sale")
    # Lo pone APARIENCIA al reabrir el launcher con otra skin: el anterior se
    # esta yendo y puede tener el cerrojo un momento mas.
    p.add_argument("--relanzado", action="store_true",
                   help=argparse.SUPPRESS)
    return p.parse_args(argv if argv is not None else sys.argv[1:])


def carpeta_de_skin(args, config):
    """La CARPETA de la skin a abrir. El argumento gana; si no, la guardada.

    La carpeta y el nombre no son lo mismo: la carpeta es `DragonPlantilla` y
    el nombre es "Dragón". `cargar` solo sabe abrir carpetas.
    """
    pedida = args.skin or config.get("skin_launcher") or skins.SKIN_POR_DEFECTO
    catalogo = skins.listar()
    if any(e["carpeta"] == pedida for e in catalogo):
        return pedida

    # Hubo una version que anotaba el NOMBRE donde iba la carpeta. El efecto
    # era desconcertante: el launcher abria con la de fabrica mientras
    # APARIENCIA seguia marcando la otra como "en uso", porque la lista
    # comparaba contra el nombre y el que abre compara contra la carpeta. Se
    # traduce al vuelo para que una configuracion vieja se arregle sola.
    for entrada in catalogo:
        if entrada["nombre"] == pedida:
            return entrada["carpeta"]

    # Una carpeta que no esta en el catalogo sigue de largo: `cargar` vuelve
    # con la de fabrica y el motivo escrito, que es lo que hay que mostrar.
    return pedida


def elegir_skin(args, config):
    """Que skin abrir.

    Una skin que no carga no impide abrir: se vuelve a la de fabrica y el
    motivo queda en `problemas` para mostrarlo en la interfaz.
    """
    return skins.cargar(carpeta_de_skin(args, config))


def preparar(args, config):
    """Elige la skin y deja anotada su carpeta en la configuracion.

    Aparte de `main` para poder probar la decision entera sin abrir ninguna
    ventana. Lo que se anota tiene que poder volver a abrirse tal cual: si la
    skin ni siquiera existe, se anota la de fabrica en vez de dejar escrito un
    nombre que el proximo arranque tampoco va a encontrar.
    """
    carpeta = carpeta_de_skin(args, config)
    skin = skins.cargar(carpeta)
    config["skin_launcher"] = carpeta if skin.carpeta else skins.SKIN_POR_DEFECTO
    return skin


VIDEOS = (".mkv", ".mp4", ".mov", ".avi", ".flv", ".ts")


# Como nombra OBS sus grabaciones: «2026-08-28 23-18-11.mkv», con o sin
# «Replay» adelante. Solo esas se mueven solas: con cualquier video, a quien
# descomprimiera YouClips en Descargas se le iban sus videos personales a
# Grabaciones y de ahí a las IA (22/12).
_DE_OBS = re.compile(r"^(?:.*\breplay[ _-]+)?\d{4}-\d{2}-\d{2}[ _]\d{2}-\d{2}-\d{2}"
                     r"(?: ?\(\d+\))?$", re.IGNORECASE)


def rescatar_grabaciones(base=None, destino=None):
    """Las grabaciones que OBS siga dejando en la carpeta del programa van a
    Grabaciones: desde el 10/10 lo tuyo vive en Documentos\\YouClips y el
    agente ya no mira acá. Devuelve cuántos movió.

    Uno que OBS todavía está grabando queda: Windows no deja moverlo, y en
    otro disco la copia se descarta si el original no se puede borrar. Uno
    que ya está en Grabaciones con el mismo nombre no se pisa.
    """
    import errno
    import shutil
    base = base or BASE_DIR
    destino = destino or CARPETA_GRABACIONES
    try:
        nombres = sorted(os.listdir(base))
    except OSError:
        return 0
    movidos = 0
    for nombre in nombres:
        origen = os.path.join(base, nombre)
        final = os.path.join(destino, nombre)
        if not nombre.lower().endswith(VIDEOS) or not os.path.isfile(origen) \
                or not _DE_OBS.match(os.path.splitext(nombre)[0]) or os.path.exists(final):
            continue
        try:
            os.makedirs(destino, exist_ok=True)
            try:
                os.replace(origen, final)            # mismo disco: al instante
            except OSError as e:
                if e.errno != errno.EXDEV:
                    raise
                # Otro disco: con otro nombre hasta que el original se borra,
                # así el agente no agarra una copia a medias.
                copia = final + ".copiando"
                shutil.copy2(origen, copia)
                try:
                    os.remove(origen)
                except OSError:
                    os.remove(copia)
                    raise
                os.replace(copia, final)
            movidos += 1
        except OSError:
            pass
    return movidos


def revisar_contrato(registro, obligatorios):
    """Que componentes obligatorios no dibujo la skin. Vacio = cumple."""
    return registro.faltan(obligatorios)


# Cuanto espera un launcher reabierto por APARIENCIA a que el anterior suelte
# el cerrojo. Soltarlo es lo primero que hace el anterior; esto es margen.
ESPERA_AL_RELANZAR = 8000

# El nombre con el que Windows agrupa la ventana en la barra de tareas.
# Formato Empresa.Producto.Parte, como pide Microsoft; lo unico que importa es
# que sea siempre el mismo y que no lo use nadie mas.
ID_DE_APLICACION = "ZeroFPS.YouClips.Launcher"


def identidad_en_windows():
    """Le dice a Windows que esta es una aplicacion propia y no "Python".

    Sin esto, Windows agrupa la ventana bajo el proceso que la lanzo
    —pythonw.exe— y en la barra de tareas muestra el icono de Python, por mas
    icono que tenga la ventana. La bandeja salia bien porque ahi el icono se
    pone a mano; la barra de tareas mira primero quien es el proceso.

    Tiene que llamarse ANTES de crear la primera ventana. Fuera de Windows no
    hace nada.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            ID_DE_APLICACION)
        return True
    except Exception:
        # Un Windows viejo sin la funcion: queda el icono de Python, que es
        # feo pero no es motivo para no abrir.
        return False


def poner_icono(app):
    """El mismo icono que la bandeja, para todas las ventanas del programa."""
    from PySide6.QtGui import QIcon
    from shared.paths import ICONO
    if os.path.exists(ICONO):
        app.setWindowIcon(QIcon(ICONO))
        return True
    return False


ARCHIVO_CAIDA = "launcher_crash.log"
_CAIDAS = None


def registrar_caidas(carpeta=None):
    """El launcher corre sin consola: si se cae, que quede escrito por qué.

    faulthandler anota las caídas de verdad (las de VLC o Qt, que se llevan
    todo); excepthook, los errores de Python que no atrapó nadie. Va a
    launcher_crash.log, en Documentos\\YouClips\\Registros. Devuelve el
    archivo abierto.
    """
    import faulthandler
    import traceback
    from shared.paths import REGISTROS_DIR
    ruta = os.path.join(carpeta or REGISTROS_DIR, ARCHIVO_CAIDA)
    try:
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        archivo = open(ruta, "a", encoding="utf-8")
    except OSError:
        return None
    archivo.write(f"\n=== Launcher abierto: {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
    archivo.flush()
    faulthandler.enable(archivo, all_threads=True)
    anterior = sys.excepthook

    def anotar(tipo, valor, tb):
        try:
            archivo.write(f"--- {time.strftime('%H:%M:%S')} error sin atrapar ---\n")
            archivo.write("".join(traceback.format_exception(tipo, valor, tb)))
            archivo.flush()
        except Exception:
            pass
        anterior(tipo, valor, tb)
    sys.excepthook = anotar
    return archivo


def main(argv=None):
    from shared.certificados import usar_certificados_de_windows
    usar_certificados_de_windows()
    args = parsear(argv)
    # Se guarda en el módulo: si el archivo se cierra, faulthandler no escribe.
    global _CAIDAS
    _CAIDAS = registrar_caidas()

    if args.listar_skins:
        for entrada in skins.listar():
            marca = "!" if entrada["problemas"] else " "
            print(f" {marca} {entrada['carpeta']:<16} {entrada['nombre']}")
            for p in entrada["problemas"]:
                print(f"      · {p}")
        return 0

    from PySide6.QtWidgets import QApplication
    from launcher.ventana import VentanaLauncher, COMPONENTES_OBLIGATORIOS

    identidad_en_windows()
    app = QApplication.instance() or QApplication(sys.argv)

    # Uno solo por vez: con dos abiertos, los dos pueden arrancar el bot. El
    # segundo le pide al primero que se muestre y se va sin abrir nada.
    unica = instancia.Unica()
    if not unica.tomar(ESPERA_AL_RELANZAR if args.relanzado else 0):
        unica.avisar_al_otro()
        return 0
    instancia.ACTUAL = unica
    poner_icono(app)

    rescatadas = rescatar_grabaciones()

    # Las carpetas de Documentos\YouClips: si abris el launcher sin arrancar
    # el agente, los botones de carpeta tienen que apuntar a algo que existe.
    asegurar_carpetas()

    # Las claves que hayan quedado en texto plano en el .env (de una versión
    # anterior, o escritas a mano) se cifran ahora.
    try:
        from pipeline import claves
        claves.proteger_archivo()
    except Exception:
        pass

    config = leer_config()
    # Antes de armar la ventana: APARIENCIA marca "en uso" leyendo esto, y si
    # se anota despues, la lista arranca senalando a otra.
    skin = preparar(args, config)

    ventana = VentanaLauncher(skin, config, guardar_config)

    faltan = revisar_contrato(ventana.registro, COMPONENTES_OBLIGATORIOS)
    if faltan:
        # No se abre una ventana a la que le falta con que detener el bot.
        print(f"La skin {skin.nombre!r} no dibuja: {', '.join(faltan)}")
        base = skins.skin_base()
        ventana.close()
        ventana = VentanaLauncher(base, config, guardar_config)
        ventana.log(f"⚠️ La skin {skin.nombre!r} no dibuja "
                    f"{', '.join(faltan)}. Se abrió con la de fábrica.")
        config["skin_launcher"] = skins.SKIN_POR_DEFECTO

    for problema in skin.problemas:
        ventana.log(f"⚠️ Skin {skin.nombre!r}: {problema}")
    if rescatadas:
        ventana.log(f"⚠️ OBS grabó {rescatadas} video(s) en la carpeta del programa: "
                    "los pasé a Grabaciones. Cambiá en OBS la ruta de grabación a "
                    f"{CARPETA_GRABACIONES}")

    # Otro clic en el acceso directo: aparece este, venga de la bandeja, del
    # widget o de abajo de otras ventanas.
    unica.despertar.connect(ventana.restaurar_desde_widget)

    ventana.show()
    # Cuando este launcher lo reabrio el anterior —al aplicar una skin— la
    # ventana nace detras de todo: Windows no deja que un proceso recien
    # nacido se ponga adelante. El que se fue ya le cedio el permiso; esto es
    # tomarlo. Sin esto parecia que el launcher se habia minimizado solo.
    ventana.traer_al_frente()
    return app.exec()
