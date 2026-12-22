# -*- coding: utf-8 -*-
"""Catalogo de skins del launcher: descubrir, cargar, validar y pintar.

Una skin es una carpeta en `Temas/Launcher/` con un `skin.json` y, si quiere,
un `preview.png`. Declara SOLO lo que cambia: todo lo que no nombre lo hereda
de BASE. Asi una skin de cinco lineas funciona, y una incompleta no puede
romper la interfaz.

Dos reglas que sostienen todo lo demas:

1. Ningun color se inventa. No hay transformaciones automaticas de claro a
   oscuro: un transformador solo conoce el brillo, y el verde de ARRANCAR
   significa "seguro", no "un color medio". Una skin viene en los colores que
   su autor eligio, y si quiere otra variante es otra skin del catalogo.
2. Ningun color literal vive en el QSS. Si un color no sale de la paleta, una
   skin que lo cambie todo igual dejaria botones celestes al pasar el mouse.
   una prueba lo verifica pintando con una paleta centinela.
"""
import os
import re
import json

from shared.paths import TEMAS_LAUNCHER_DIR

ARCHIVO_SKIN = "skin.json"
ARCHIVO_PREVIEW = "preview.png"
SKIN_POR_DEFECTO = "Default"

# La paleta completa. Cualquier color que el launcher necesite tiene que estar
# aca: es la lista de lo que una skin puede cambiar.
BASE = {
    # Fondos
    "bg_primary": "#0d1117",
    "bg_secondary": "#161b22",
    "bg_tertiary": "#1c2333",
    "bg_input": "#0d1117",
    "bg_console": "#080c12",
    "card_bg": "#131920",
    # La barra de titulo tenia el mismo color que las tarjetas. En una skin
    # como la de Afterburner la barra es mas oscura que todo lo demas, y sin
    # token propio la unica salida era vestirla con una imagen.
    "bg_barra": "#161b22",
    # Texto
    "text_primary": "#e6edf3",
    "text_secondary": "#7d8590",
    "text_on_accent": "#ffffff",
    "console_text": "#8b949e",
    # Acentos
    "accent_primary": "#2f81f7",
    "accent_ok": "#2ea043",
    "accent_danger": "#da3633",
    "accent_warn": "#d47616",
    "accent_alt": "#6e40c9",
    # Estados del mouse. Antes estaban escritos a mano adentro del QSS, asi
    # que una skin ambar terminaba con botones que al pasar el mouse se
    # ponian celestes. Los acentos se nombran por su ROL, no por su color:
    # una skin puede pintar accent_primary de verde sin que el nombre mienta.
    "primary_hover": "#388bfd",
    "primary_pressed": "#1f6feb",
    "ok_hover": "#3fb950",
    "danger_hover": "#f85149",
    "alt_hover": "#8b5cf6",
    "warn_soft": "rgba(212,118,22,0.12)",
    # Bordes y superficies
    "border": "rgba(255,255,255,0.08)",
    "border_input": "rgba(255,255,255,0.12)",
    "hover": "#1c2333",
    "btn_secondary_bg": "#21262d",
    "btn_secondary_border": "rgba(255,255,255,0.10)",
    "segmented_inactive": "#161b22",
    "tab_active_border": "#2f81f7",
    # Controles
    "slider_handle": "#ffffff",
    "scrollbar_bg": "#0d1117",
    "scrollbar_handle": "#30363d",
    # Tabla de estadisticas
    "table_bg": "#0d1117",
    "table_header_bg": "#161b22",
    "table_grid": "rgba(255,255,255,0.06)",
    "row_ok": "#c8e6c9",
    "row_fail": "#ffcdd2",
    # Indicadores de estado
    "stat_ok": "#3fb950",
    "stat_info": "#2f81f7",
    "stat_warn": "#d47616",
    # Series de los graficos. NO son los acentos: el verde del proyecto y su
    # naranja colapsan bajo daltonismo (deltaE 5.8, por debajo del piso), asi
    # que un daltonico no distinguiria dos categorias en la torta. La tercera
    # serie se movio a aqua y el juego pasa el validador con 9.3.
    "serie_1": "#2f81f7",
    "serie_2": "#d47616",
    "serie_3": "#199e70",
    # Rampa del calendario, de un solo tono y de menos a mas. El paso mas
    # apagado quedo en 2.48:1 contra la superficie: un dia flojo se distingue
    # de un dia sin nada, que a 1.54:1 no pasaba.
    "cal_vacio": "#1c2333",
    "cal_1": "#2d5990",
    "cal_2": "#3173c6",
    "cal_3": "#4d95f0",
    "cal_4": "#93c8ff",
}

# Los unicos tokens que NO viajan por la hoja de estilos: los aplica el codigo
# al dibujar, porque dependen del dato (el color de una fila segun si la subida
# salio bien, el punto de estado segun lo que este haciendo el bot, el fondo de
# una tarjeta armada a mano). Estan en la paleta igual, porque una skin tiene
# que poder cambiarlos. La lista existe para que el test pueda exigir que
# cualquier OTRO token aparezca en el QSS: un token que nadie usa es una
# perilla que el autor de la skin gira sin que pase nada.
TOKENS_DE_CODIGO = {
    "card_bg", "bg_barra",
    "row_ok", "row_fail",
    "stat_ok", "stat_info", "stat_warn",
    "serie_1", "serie_2", "serie_3",
    "cal_vacio", "cal_1", "cal_2", "cal_3", "cal_4",
}

# Las MEDIDAS, que hasta ahora estaban escritas como numeros fijos adentro de la
# hoja de estilos. Mismo problema que tenian los colores del mouse: una skin
# podia cambiarlo todo y la interfaz seguia teniendo la misma forma. Un tema de
# Afterburner no cambia solo de color, cambia de forma: esquinas, grosores, que
# tan apretado esta todo. Eso se decide aca.
#
# Van en pixeles. El rango de cada una no es decorativo: un radio de 400 no
# redondea mas, deforma; una barra de titulo de 5 pixeles no se puede agarrar
# para mover la ventana.
GEOMETRIA_BASE = {
    # Esquinas
    "radio_tarjeta": 10,
    "radio_boton": 8,
    "radio_input": 8,
    "radio_chico": 6,
    # Trazos
    "grosor_borde": 1,
    "grosor_acento": 3,
    # Densidad: lo que separa una interfaz aireada de una compacta
    "margen_tarjeta": 13,
    "espaciado": 11,
    "padding_boton_v": 8,
    "padding_boton_h": 14,
    "padding_grande_v": 12,
    "padding_grande_h": 24,
    "padding_input_v": 8,
    "padding_input_h": 12,
    "padding_pestana_v": 14,
    "padding_pestana_h": 10,
    "ancho_pestana": 90,
    # Piezas con tamano propio
    "alto_barra": 40,
    # En 0 no hay cabecera. Es el valor de fabrica a proposito: la franja
    # aparece solo si la skin la pide.
    "alto_cabecera": 0,
    # El hueco que se le reserva arriba a la franja de solapas dibujada en el
    # fondo. A diferencia de la cabecera, NO agrega alto a la ventana: se lo
    # saca a las pestanas, porque un arte que ocupa la ventana entera deja de
    # entrar si la ventana crece.
    "alto_franja_arte": 0,
    # Los botones de la ventana. Estaban escritos a mano en la barra de titulo,
    # asi que una skin que dibujara sus marcos no podia hacerlos coincidir.
    "ancho_boton_ventana": 40,
    "alto_boton_ventana": 26,
    "margen_derecho_barra": 4,
    "espacio_botones_ventana": 6,
    "margen_titulo": 14,
    "tamano_titulo": 9,
    "lado_icono_pestana": 20,
    "alto_slider": 6,
    "perilla_slider": 18,
    "ancho_scrollbar": 8,
    "lado_casilla": 18,
}

# Cuanto puede estirar cada medida. Fuera de rango queda la de fabrica y el
# motivo aparece en la consola, igual que con un color invalido.
LIMITES_GEOMETRIA = {
    "radio_tarjeta": (0, 28), "radio_boton": (0, 24), "radio_input": (0, 24),
    "radio_chico": (0, 20),
    "grosor_borde": (0, 6), "grosor_acento": (0, 10),
    "margen_tarjeta": (2, 32), "espaciado": (0, 28),
    "padding_boton_v": (2, 24), "padding_boton_h": (2, 40),
    "padding_grande_v": (4, 30), "padding_grande_h": (4, 60),
    "padding_input_v": (2, 20), "padding_input_h": (2, 30),
    "padding_pestana_v": (4, 30), "padding_pestana_h": (2, 40),
    "ancho_pestana": (40, 220),
    "alto_barra": (24, 80), "alto_cabecera": (0, 320),
    "alto_franja_arte": (0, 320),
    "ancho_boton_ventana": (16, 120), "alto_boton_ventana": (12, 80),
    "margen_derecho_barra": (0, 80), "espacio_botones_ventana": (0, 40),
    "margen_titulo": (0, 120), "tamano_titulo": (6, 30),
    "lado_icono_pestana": (0, 64),
    "alto_slider": (2, 20),
    "perilla_slider": (8, 34), "ancho_scrollbar": (4, 20),
    "lado_casilla": (10, 30),
}

# Las que NO viajan por la hoja de estilos: las lee el codigo al armar las
# pestanas. Son las que deciden si la interfaz respira o esta apretada.
GEOMETRIA_DE_CODIGO = {"margen_tarjeta", "espaciado", "alto_barra",
                       "alto_cabecera", "alto_franja_arte",
                       "ancho_boton_ventana",
                       "alto_boton_ventana", "margen_derecho_barra",
                       "espacio_botones_ventana", "margen_titulo",
                       "tamano_titulo",
                       "lado_icono_pestana"}

# Las IMAGENES. Hasta aca una skin podia cambiar color y forma, pero todo fondo
# seguia siendo un color plano: no habia manera de traer una textura, un panel
# metalico ni un boton dibujado, que es la mitad de lo que hace una skin de
# Afterburner.
#
# Cada ranura dice a que parte de la interfaz va. El archivo se nombra SOLO por
# su nombre, sin carpetas: una skin es contenido de terceros y no tiene por que
# poder apuntar a cualquier lugar del disco.
#
# El modo decide como se estira:
#   "nueve"   - las cuatro esquinas quedan intactas y solo se estiran los lados
#               y el centro. Es lo que hace que un boton de 40 pixeles y otro de
#               300 usen la misma imagen sin deformarse.
#   "estirar" - la imagen entera se deforma hasta llenar. Para fondos grandes.
#   "mosaico" - se repite. Para texturas chicas.
#   "centrar" - se apoya en el medio, sin repetir ni deformar.
RANURAS_IMAGEN = {
    "fondo_ventana": "QMainWindow",
    "fondo_pestanas": "QTabWidget::pane",
    "tarjeta": "QFrame",
    "boton": "QPushButton",
    "boton_encima": "QPushButton:hover",
    "boton_apretado": "QPushButton:pressed",
    "boton_arrancar": 'QPushButton[btn_role="start"]',
    "boton_detener": 'QPushButton[btn_role="stop"]',
    "entrada": "QLineEdit, QComboBox, QSpinBox",
    # La fila de solapas y las solapas mismas. Hasta aca la skin podia pintar
    # el area de contenido pero no la barra donde viven las pestanas, que es
    # justo donde va el arte de cabecera en una skin tipo Afterburner.
    "barra_pestanas": "QTabBar",
    "pestana": "QTabBar::tab",
    "pestana_activa": "QTabBar::tab:selected",
    # Las tres que no salen del QSS: las arma el codigo a mano. Se validan
    # igual y la ventana las aplica.
    "fondo_barra": None,
    # La franja de arte entre la barra de titulo y las pestanas. Existe solo
    # si la skin le da alto (`alto_cabecera`), asi que una skin que no la
    # quiera no paga nada: la ventana queda exactamente como estaba.
    "cabecera": None,
    # Una imagen suelta, apoyada donde la skin diga. Va ENCIMA de todo, asi
    # que se usa con opacidad: es una marca, no un fondo.
    "marca": None,
}

# Las pestanas que pueden traer plantilla. Una plantilla es la otra manera de
# armar una pantalla: en vez de que el codigo acomode los controles con
# layouts, la skin trae UNA imagen con toda la pantalla dibujada y dice en que
# rectangulo va cada control. Es como funcionan las skins de Afterburner.
#
# Las coordenadas van en pixeles de LA IMAGEN, no de la ventana: la imagen se
# escala al ancho que tenga la ventana y los rectangulos se escalan con ella.
PESTANAS_CON_PLANTILLA = ("control", "ajustes", "produccion", "apariencia")

# Los iconos de las solapas. Se nombran por la pestana, no por su orden: si
# manana se agrega una quinta pestana, una skin vieja sigue poniendo los cuatro
# que conoce en su lugar en vez de correrse todo uno.
ICONOS_PESTANA = ("control", "ajustes", "produccion", "apariencia")

# Interruptores de armado. No son medidas ni colores: son decisiones de si algo
# pasa o no. Por ahora una sola, pero el bloque existe para no tener que meter
# un booleano disfrazado de numero en la geometria.
BANDERAS_BASE = {
    # Con las pestanas estiradas, las cuatro se reparten TODO el ancho. Una
    # skin con arte a la derecha (un dragon, un logo) necesita apagarlo para
    # que las solapas se junten a la izquierda y le dejen lugar.
    "pestanas_estiradas": True,
    # El arte de fondo ya trae escrito el titulo de la ventana: el programa no
    # lo escribe encima. Como el fondo se ve en las cuatro pestanas, esto no es
    # cosa de una plantilla: vale para toda la skin.
    "titulo_en_el_arte": False,
}

# Las nueve posiciones donde se puede apoyar la marca.
ANCLAS_MARCA = (
    "arriba-izquierda", "arriba-centro", "arriba-derecha",
    "centro-izquierda", "centro", "centro-derecha",
    "abajo-izquierda", "abajo-centro", "abajo-derecha",
)

MODOS_IMAGEN = ("nueve", "estirar", "mosaico", "centrar")
MODO_POR_DEFECTO = {"fondo_ventana": "estirar", "fondo_pestanas": "estirar",
                    "fondo_barra": "estirar", "cabecera": "estirar",
                    "marca": "centrar"}

# Firmas de archivo. Se mira el contenido y no la extension: un .png que en
# realidad es un .txt renombrado haria que Qt dibuje un rectangulo vacio sin
# decir por que.
FIRMAS_IMAGEN = {
    b"\x89PNG\r\n\x1a\n": "png",
    b"\xff\xd8\xff": "jpg",
    b"GIF87a": "gif",
    b"GIF89a": "gif",
}

# Un fondo de 40 MB no mejora nada y hace que el launcher tarde en abrir.
PESO_MAXIMO_IMAGEN = 8 * 1024 * 1024

TIPOGRAFIA_BASE = {
    "familia": '"Segoe UI", Arial, sans-serif',
    "familia_mono": '"Cascadia Code", "Consolas", monospace',
    "tamano_base": 12,
}

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_FUNC = re.compile(r"^rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*(?:,\s*[\d.]+\s*)?\)$")


# Una familia de letra: nombres separados por comas, con o sin comillas. Nada
# de llaves, punto y coma ni parentesis: el valor va tal cual a la hoja de
# estilos, y con eso una skin cerraba la regla y escribia las suyas (una
# imagen de otra carpeta o de otra PC, lo que `_imagen_valida` no deja).
_FAMILIA = re.compile(r"^[\w \-.,\"']{1,200}$")


def familia_valida(valor):
    return (isinstance(valor, str) and bool(_FAMILIA.match(valor.strip()))
            and valor.count('"') % 2 == 0 and valor.count("'") % 2 == 0)


def color_valido(valor):
    """True si Qt va a entender el color. No adivina ni corrige."""
    if not isinstance(valor, str):
        return False
    valor = valor.strip()
    return bool(_HEX.match(valor) or _FUNC.match(valor))


def _imagen_valida(carpeta, declarado, ranura):
    """Revisa una ranura de imagen. Devuelve (dato, problema).

    `dato` es {"ruta", "modo", "bordes"} listo para pintar, o None si no sirve.
    Nunca levanta: una imagen mal declarada apaga esa ranura y deja el resto
    de la skin en pie.
    """
    if isinstance(declarado, str):
        declarado = {"archivo": declarado}
    if not isinstance(declarado, dict):
        return None, f"'{ranura}' tiene que ser un archivo o un objeto: se ignora"

    archivo = declarado.get("archivo")
    if not isinstance(archivo, str) or not archivo.strip():
        return None, f"'{ranura}' no nombra ningun archivo: se ignora"
    archivo = archivo.strip()

    # Solo un nombre, sin carpetas. Una skin es contenido de terceros: no tiene
    # por que poder leer C:\Windows ni la carpeta de al lado. Las dos barras se
    # rechazan a mano y no con os.path: en Linux la barra invertida no separa
    # nada, asi que un nombre pensado para Windows se colaria hasta el final.
    if (os.path.basename(archivo) != archivo or archivo.startswith(".")
            or "/" in archivo or "\\" in archivo):
        return None, f"'{ranura}': el archivo tiene que estar en la carpeta de la skin"

    if not carpeta:
        return None, f"'{ranura}': esta skin no tiene carpeta propia"

    ruta = os.path.join(carpeta, archivo)
    if not os.path.isfile(ruta):
        return None, f"'{ranura}': no existe {archivo}"

    try:
        peso = os.path.getsize(ruta)
        with open(ruta, "rb") as f:
            cabecera = f.read(8)
    except OSError as e:
        return None, f"'{ranura}': no se pudo leer {archivo} ({e})"

    if peso > PESO_MAXIMO_IMAGEN:
        return None, (f"'{ranura}': {archivo} pesa {peso // 1024} KB, "
                      f"el maximo son {PESO_MAXIMO_IMAGEN // 1024} KB")

    if not any(cabecera.startswith(firma) for firma in FIRMAS_IMAGEN):
        return None, f"'{ranura}': {archivo} no es un PNG, JPG ni GIF"

    modo = declarado.get("modo", MODO_POR_DEFECTO.get(ranura, "nueve"))
    if modo not in MODOS_IMAGEN:
        return None, (f"'{ranura}': modo '{modo}' desconocido "
                      f"(van {', '.join(MODOS_IMAGEN)})")

    bordes = declarado.get("bordes", 12)
    if isinstance(bordes, bool) or not isinstance(bordes, int) or not 0 <= bordes <= 120:
        return None, f"'{ranura}': 'bordes' tiene que ser un entero de 0 a 120"

    return {"ruta": ruta, "modo": modo, "bordes": bordes}, None


def _marca_valida(dato, declarado, ranura="marca"):
    """Los campos que solo tiene la marca: donde se apoya y cuanto se nota.

    Devuelve (dato, problema). El dato viene de `_imagen_valida`, asi que la
    ruta y el formato ya estan revisados: aca se revisa el resto.
    """
    if isinstance(declarado, str):
        declarado = {"archivo": declarado}

    ancla = declarado.get("ancla", "abajo-derecha")
    if ancla not in ANCLAS_MARCA:
        return None, (f"'{ranura}': ancla '{ancla}' desconocida "
                      f"(van {', '.join(ANCLAS_MARCA)})")

    margen = declarado.get("margen", 16)
    if isinstance(margen, bool) or not isinstance(margen, int) or not 0 <= margen <= 200:
        return None, f"'{ranura}': 'margen' tiene que ser un entero de 0 a 200"

    ancho = declarado.get("ancho", 0)
    if isinstance(ancho, bool) or not isinstance(ancho, int) or not 0 <= ancho <= 2000:
        return None, f"'{ranura}': 'ancho' tiene que ser un entero de 0 a 2000 (0 = el de la imagen)"

    opacidad = declarado.get("opacidad", 1.0)
    if isinstance(opacidad, bool) or not isinstance(opacidad, (int, float)):
        return None, f"'{ranura}': 'opacidad' tiene que ser un numero de 0.05 a 1"
    if not 0.05 <= float(opacidad) <= 1.0:
        return None, (f"'{ranura}': opacidad {opacidad} fuera de rango. Va de 0.05 a 1; "
                      f"por debajo no se ve y arriba de 1 no existe")

    dato = dict(dato)
    dato.update(ancla=ancla, margen=margen, ancho=ancho,
                opacidad=float(opacidad))
    return dato, None


def _cajas_validas(declaradas, base, donde):
    """Filtra rectangulos [x, y, ancho, alto] que entren en la imagen.

    Una caja mal escrita se descarta sola y las demas siguen en pie: un numero
    de mas en un rectangulo no puede dejar la pantalla entera sin armar.
    """
    cajas, problemas = {}, []
    for clave, caja in declaradas.items():
        if (not isinstance(caja, (list, tuple)) or len(caja) != 4
                or not all(isinstance(v, int) for v in caja)):
            problemas.append(f"'{donde}.{clave}' tiene que ser "
                             f"[x, y, ancho, alto] en enteros: se ignora")
            continue
        x, y, w, h = caja
        if w <= 0 or h <= 0:
            problemas.append(f"'{donde}.{clave}' tiene ancho o alto "
                             f"en cero: se ignora")
            continue
        if x < 0 or y < 0 or x + w > base[0] or y + h > base[1]:
            problemas.append(f"'{donde}.{clave}' se sale de la "
                             f"imagen ({base[0]}x{base[1]}): se ignora")
            continue
        cajas[clave] = (x, y, w, h)
    return cajas, problemas


# Los botones de la ventana que una franja puede ubicar. Son dos y son estos:
# el arte dibuja sus celdas y el programa pone el glifo adentro.
BOTONES_DE_VENTANA = ("minimizar", "cerrar")


def _franja_valida(declarada):
    """La franja de arriba: donde va cada rotulo y cada boton de la ventana.

    Va al nivel de la skin y no adentro de una plantilla porque la franja no es
    de ninguna pestana: se ve en las cuatro. La plantilla de CONTROL no tiene
    por que decidir como se rotula AJUSTES.
    """
    if not isinstance(declarada, dict):
        return {}, ["'franja' tiene que ser un objeto: se ignora"]

    base = declarada.get("base")
    if (not isinstance(base, (list, tuple)) or len(base) != 2
            or not all(isinstance(v, int) and 16 <= v <= 8000 for v in base)):
        return {}, ["'franja.base' tiene que ser [ancho, alto] en pixeles "
                    "del arte de la ventana: se ignora"]

    problemas = []
    partes = {}
    for clave, permitidos in (("solapas", PESTANAS_CON_PLANTILLA),
                              ("botones", BOTONES_DE_VENTANA)):
        declaradas = declarada.get(clave, {})
        if not isinstance(declaradas, dict):
            problemas.append(f"'franja.{clave}' tiene que ser un objeto: se ignora")
            declaradas = {}
        declaradas = dict(declaradas)
        for nombre in [n for n in declaradas if n not in permitidos]:
            problemas.append(f"'franja.{clave}.{nombre}' no existe "
                             f"(van {', '.join(permitidos)}): se ignora")
            declaradas.pop(nombre)
        cajas, males = _cajas_validas(declaradas, base, f"franja.{clave}")
        problemas.extend(males)
        partes[clave] = cajas

    if not any(partes.values()):
        problemas.append("'franja' no ubica nada: se ignora")
        return {}, problemas
    return {"base": tuple(base), **partes}, problemas


def _plantilla_valida(carpeta, declarada, pestana):
    """Revisa la plantilla de una pestana. Devuelve (dato, problemas).

    Una plantilla mal escrita apaga esa pestana y nada mas: el resto de la
    skin sigue en pie y la pestana se arma con los layouts de siempre.
    """
    problemas = []
    if not isinstance(declarada, dict):
        return None, [f"'plantilla.{pestana}' tiene que ser un objeto: se ignora"]

    base = declarada.get("base")
    if (not isinstance(base, (list, tuple)) or len(base) != 2
            or not all(isinstance(v, int) and 16 <= v <= 8000 for v in base)):
        return None, [f"'plantilla.{pestana}.base' tiene que ser [ancho, alto] "
                      f"en pixeles de la imagen"]

    fondo = None
    if "fondo" in declarada:
        fondo, problema = _imagen_valida(carpeta, declarada["fondo"],
                                         f"plantilla.{pestana}.fondo")
        if problema:
            return None, [problema]

    controles = declarada.get("controles", {})
    if not isinstance(controles, dict):
        return None, [f"'plantilla.{pestana}.controles' tiene que ser un objeto"]

    cajas, males = _cajas_validas(controles, base, f"plantilla.{pestana}")
    problemas.extend(males)

    if not cajas:
        problemas.append(f"'plantilla.{pestana}' no ubica ningun control: se ignora")
        return None, problemas

    ocultar = declarada.get("ocultar", [])
    if not isinstance(ocultar, list) or not all(isinstance(v, str) for v in ocultar):
        problemas.append(f"'plantilla.{pestana}.ocultar' tiene que ser una lista "
                         f"de nombres: se ignora")
        ocultar = []

    return ({"base": tuple(base), "fondo": fondo, "controles": cajas,
             "ocultar": list(ocultar)}, problemas)


def _ruta_qss(ruta):
    """Qt quiere barras normales adentro de url(), tambien en Windows."""
    return os.path.abspath(ruta).replace("\\", "/")


class Skin:
    """Una skin ya resuelta: siempre usable, aunque su archivo estuviera mal.

    `problemas` no es un error: es lo que se ignoro del archivo y por que. La
    skin funciona igual, con el valor de BASE en su lugar, y la interfaz puede
    mostrar la lista para que el autor la corrija.
    """

    def __init__(self, nombre, colores, tipografia, geometria=None,
                 imagenes=None, iconos=None, banderas=None, plantillas=None,
                 franja=None, carpeta=None,
                 preview=None, problemas=None, autor="", descripcion=""):
        self.nombre = nombre
        self.colores = colores
        self.tipografia = tipografia
        self.geometria = geometria or dict(GEOMETRIA_BASE)
        # Vacio = ninguna ranura con imagen, que es el caso normal.
        self.imagenes = imagenes or {}
        self.iconos = iconos or {}
        self.banderas = dict(BANDERAS_BASE, **(banderas or {}))
        # Vacio = ninguna pestana con plantilla, que es el caso normal.
        self.plantillas = plantillas or {}
        # Vacio = no hay franja propia y manda la fila de solapas de Qt.
        self.franja = franja or {}
        # Verdadero cuando la pantalla se apoya sobre el arte de una
        # plantilla. Lo que se marca rellenando una caja tiene que marcarse de
        # otra forma: un relleno tapa el dibujo que la skin vino a mostrar.
        self.sobre_arte = False
        self.carpeta = carpeta
        self.preview = preview
        self.problemas = problemas or []
        self.autor = autor
        self.descripcion = descripcion

    @property
    def valida(self):
        return not self.problemas

    def __repr__(self):
        return f"<Skin {self.nombre!r} problemas={len(self.problemas)}>"


def skin_base(nombre="Default"):
    """La skin de fabrica, sin leer ningun archivo. Es la red de seguridad."""
    return Skin(nombre, dict(BASE), dict(TIPOGRAFIA_BASE), dict(GEOMETRIA_BASE))


def _fusionar(datos, carpeta=None):
    """Aplica lo que declara el archivo sobre la base.

    Devuelve (colores, tipografia, geometria, imagenes, iconos, banderas,
    problemas).
    """
    colores = dict(BASE)
    tipografia = dict(TIPOGRAFIA_BASE)
    geometria = dict(GEOMETRIA_BASE)
    problemas = []

    declarados = datos.get("colores", {})
    if not isinstance(declarados, dict):
        problemas.append("'colores' tiene que ser un objeto; se ignora entero")
        declarados = {}

    for clave, valor in declarados.items():
        if clave not in BASE:
            problemas.append(f"color desconocido '{clave}': se ignora")
            continue
        if not color_valido(valor):
            problemas.append(f"color invalido en '{clave}' ({valor!r}): queda el de fabrica")
            continue
        colores[clave] = valor.strip()

    declarada = datos.get("tipografia", {})
    if not isinstance(declarada, dict):
        problemas.append("'tipografia' tiene que ser un objeto; se ignora entera")
        declarada = {}

    for clave, valor in declarada.items():
        if clave not in TIPOGRAFIA_BASE:
            problemas.append(f"tipografia desconocida '{clave}': se ignora")
            continue
        if clave == "tamano_base":
            if not isinstance(valor, int) or not 8 <= valor <= 20:
                problemas.append(f"tamano_base fuera de rango ({valor!r}): queda el de fabrica")
                continue
        elif not familia_valida(valor):
            problemas.append(f"tipografia invalida en '{clave}': queda la de fabrica")
            continue
        tipografia[clave] = valor

    declaradas = datos.get("geometria", {})
    if not isinstance(declaradas, dict):
        problemas.append("'geometria' tiene que ser un objeto; se ignora entera")
        declaradas = {}

    for clave, valor in declaradas.items():
        if clave not in GEOMETRIA_BASE:
            problemas.append(f"medida desconocida '{clave}': se ignora")
            continue
        if isinstance(valor, bool) or not isinstance(valor, int):
            problemas.append(f"'{clave}' tiene que ser un entero de pixeles ({valor!r}): queda la de fabrica")
            continue
        minimo, maximo = LIMITES_GEOMETRIA[clave]
        if not minimo <= valor <= maximo:
            problemas.append(
                f"'{clave}' fuera de rango ({valor}, va de {minimo} a {maximo}): queda la de fabrica")
            continue
        geometria[clave] = valor

    imagenes = {}
    declaradas_img = datos.get("imagenes", {})
    if not isinstance(declaradas_img, dict):
        problemas.append("'imagenes' tiene que ser un objeto; se ignora entera")
        declaradas_img = {}

    for ranura, valor in declaradas_img.items():
        if ranura not in RANURAS_IMAGEN:
            problemas.append(f"ranura de imagen desconocida '{ranura}': se ignora")
            continue
        dato, problema = _imagen_valida(carpeta, valor, ranura)
        if problema:
            problemas.append(problema)
            continue
        if ranura == "marca":
            dato, problema = _marca_valida(dato, valor, ranura)
            if problema:
                problemas.append(problema)
                continue
        imagenes[ranura] = dato

    iconos = {}
    declarados_ico = datos.get("iconos", {})
    if not isinstance(declarados_ico, dict):
        problemas.append("'iconos' tiene que ser un objeto; se ignora entero")
        declarados_ico = {}

    for pestana, valor in declarados_ico.items():
        if pestana not in ICONOS_PESTANA:
            problemas.append(
                f"pestana desconocida '{pestana}' en 'iconos' "
                f"(van {', '.join(ICONOS_PESTANA)}): se ignora")
            continue
        dato, problema = _imagen_valida(carpeta, valor, f"iconos.{pestana}")
        if problema:
            problemas.append(problema)
            continue
        iconos[pestana] = dato["ruta"]

    banderas = {}
    declaradas_ban = datos.get("banderas", {})
    if not isinstance(declaradas_ban, dict):
        problemas.append("'banderas' tiene que ser un objeto; se ignora entero")
        declaradas_ban = {}

    for clave, valor in declaradas_ban.items():
        if clave not in BANDERAS_BASE:
            problemas.append(f"bandera desconocida '{clave}': se ignora")
            continue
        if not isinstance(valor, bool):
            problemas.append(f"'{clave}' tiene que ser true o false: queda la de fabrica")
            continue
        banderas[clave] = valor

    plantillas = {}
    declaradas_pl = datos.get("plantilla", {})
    if not isinstance(declaradas_pl, dict):
        problemas.append("'plantilla' tiene que ser un objeto; se ignora entera")
        declaradas_pl = {}

    for pestana, valor in declaradas_pl.items():
        if pestana not in PESTANAS_CON_PLANTILLA:
            problemas.append(
                f"pestana desconocida '{pestana}' en 'plantilla' "
                f"(van {', '.join(PESTANAS_CON_PLANTILLA)}): se ignora")
            continue
        dato, males = _plantilla_valida(carpeta, valor, pestana)
        problemas.extend(males)
        if dato:
            plantillas[pestana] = dato

    franja = {}
    if "franja" in datos:
        franja, males = _franja_valida(datos["franja"])
        problemas.extend(males)

    return (colores, tipografia, geometria, imagenes, iconos, banderas,
            plantillas, franja, problemas)


def cargar(nombre, temas_dir=None):
    """Devuelve la skin pedida. SIEMPRE devuelve una skin usable.

    Si la carpeta no existe, el JSON esta roto o el archivo no es un objeto,
    vuelve la de fabrica con el motivo anotado en `problemas`. El launcher no
    puede quedarse sin con que pintarse.
    """
    base_dir = temas_dir or TEMAS_LAUNCHER_DIR
    carpeta = os.path.join(base_dir, nombre)
    ruta = os.path.join(carpeta, ARCHIVO_SKIN)

    if not os.path.isfile(ruta):
        s = skin_base(nombre)
        s.problemas = [f"no se encontro {nombre}/{ARCHIVO_SKIN}: se usa la de fabrica"]
        return s

    try:
        with open(ruta, encoding="utf-8-sig") as f:
            datos = json.load(f)
    except Exception as e:
        s = skin_base(nombre)
        s.problemas = [f"{nombre}/{ARCHIVO_SKIN} ilegible ({e}): se usa la de fabrica"]
        return s

    if not isinstance(datos, dict):
        s = skin_base(nombre)
        s.problemas = [f"{nombre}/{ARCHIVO_SKIN} no es un objeto: se usa la de fabrica"]
        return s

    (colores, tipografia, geometria, imagenes, iconos, banderas,
     plantillas, franja, problemas) = _fusionar(datos, carpeta)
    preview = os.path.join(carpeta, ARCHIVO_PREVIEW)

    return Skin(
        nombre=datos.get("nombre") or nombre,
        colores=colores,
        tipografia=tipografia,
        geometria=geometria,
        imagenes=imagenes,
        iconos=iconos,
        banderas=banderas,
        plantillas=plantillas,
        franja=franja,
        carpeta=carpeta,
        preview=preview if os.path.isfile(preview) else None,
        problemas=problemas,
        autor=datos.get("autor", ""),
        descripcion=datos.get("descripcion", ""),
    )


def listar(temas_dir=None):
    """El catalogo: una entrada por carpeta con skin.json, ordenado por nombre.

    Default va primero siempre, sea cual sea el orden alfabetico: es a la que
    se vuelve cuando algo falla, asi que tiene que estar a la vista.
    """
    base_dir = temas_dir or TEMAS_LAUNCHER_DIR
    if not os.path.isdir(base_dir):
        return []

    entradas = []
    for carpeta in sorted(os.listdir(base_dir)):
        ruta = os.path.join(base_dir, carpeta, ARCHIVO_SKIN)
        if not os.path.isfile(ruta):
            continue
        skin = cargar(carpeta, temas_dir=base_dir)
        entradas.append({
            "carpeta": carpeta,
            "nombre": skin.nombre,
            "autor": skin.autor,
            "preview": skin.preview,
            "problemas": skin.problemas,
        })

    entradas.sort(key=lambda e: (e["carpeta"] != SKIN_POR_DEFECTO, e["carpeta"].lower()))
    return entradas


def _regla_imagen(dato):
    """Las lineas de QSS que ponen una imagen. Sin el selector."""
    url = f"url({_ruta_qss(dato['ruta'])})"
    modo = dato["modo"]

    if modo == "nueve":
        # Las cuatro esquinas quedan intactas: un boton chico y uno ancho
        # comparten la misma imagen sin que se le deformen las puntas.
        #
        # El `border-width` NO es decorativo y no se puede omitir: Qt dibuja
        # los nueve pedazos adentro del area de borde del widget, y si el
        # borde mide 0 no hay donde poner las esquinas ni los lados. Sin esta
        # linea, Qt estira SOLO el pedazo del medio sobre todo el widget y el
        # chaflan, el marco y el brillo desaparecen: el boton sale como un
        # rectangulo de color plano.
        b = dato["bordes"]
        return (f"border-width: {b}px;"
                f" border-image: {url} {b} {b} {b} {b} stretch stretch;"
                f" border-radius: 0px;")
    if modo == "estirar":
        return f"border-image: {url} 0 0 0 0 stretch stretch;"
    if modo == "mosaico":
        return f"background-image: {url}; background-repeat: repeat;"
    return (f"background-image: {url}; background-repeat: no-repeat;"
            f" background-position: center;")


# Los botones cuyo COLOR es lo que dicen. Un boton de arrancar verde no es una
# decision estetica: significa "seguro". La imagen generica de boton no puede
# taparlos, o la skin mas linda del mundo te deja DETENER igual que GUARDAR.
# Cada uno se puede vestir aparte, con su propia ranura, y ahi si manda la skin.
BOTONES_CON_SIGNIFICADO = (
    ('QPushButton[btn_role="start"]', "accent_ok", "boton_arrancar"),
    ('QPushButton[btn_role="stop"]', "accent_danger", "boton_detener"),
    ('QPushButton[btn_role="danger"]', "accent_danger", None),
    ('QPushButton[btn_role="api"]', "accent_alt", None),
    ('QPushButton[segmented="true"]:checked', "accent_primary", None),
)


def capa_de_imagenes(skin):
    """Las reglas de imagen, que van DESPUES de todo lo demas.

    El orden importa: en una hoja de estilos de Qt, a igual especificidad gana
    la ultima regla. Poniendo las imagenes al final, una skin con textura tapa
    el color plano sin tener que repetir todo el resto de la hoja.
    """
    if not skin.imagenes:
        return ""

    lineas = []
    for ranura, selector in RANURAS_IMAGEN.items():
        if selector is None or ranura not in skin.imagenes:
            continue
        lineas.append(f"{selector} {{ {_regla_imagen(skin.imagenes[ranura])} }}")
        if ranura == "tarjeta":
            # QFrame es la clase base de mas cosas de las que uno cree: la
            # consola, el area con barra de desplazamiento y las listas
            # desplegables tambien lo son. Sin este escudo, el panel dibujado
            # se estira encima de la consola y se come su fondo.
            lineas.append(
                "QLabel, QPlainTextEdit, QScrollArea, QAbstractItemView,"
                " QLineEdit, QComboBox, QSpinBox, QCheckBox, QSlider"
                " { border-image: none; border-width: 0px; }")

    # Y ahora se les devuelve el color a los que lo necesitan para decir algo.
    if "boton" in skin.imagenes:
        c = skin.colores
        g = skin.geometria
        for selector, token, ranura_propia in BOTONES_CON_SIGNIFICADO:
            if ranura_propia and ranura_propia in skin.imagenes:
                continue
            if skin.sobre_arte and "segmented" in selector:
                # Sobre el arte, el tramo elegido no se marca rellenando: lo
                # decide `_tramo_elegido`, y volver a ponerle fondo aca seria
                # deshacerlo. El fondo transparente va dicho: esta hoja se
                # pone encima de la opaca, que si lo rellena.
                lineas.append(f"{selector} {{ border-image: none;"
                              f" background-color: rgba(0,0,0,0); }}")
                continue
            lineas.append(
                f"{selector} {{ border-image: none;"
                f" background-color: {c[token]};"
                f" border-radius: {g['radio_boton']}px; }}")

    return "\n    ".join(lineas)


def sin_imagenes_ajenas(skin):
    """Las imágenes que esta skin NO tiene, apagadas. Para la vista previa,
    que se dibuja encima de la hoja de la skin que está puesta: sin esto,
    la imagen de fondo de Dragón aparecía en la vista previa de
    Default (10/10). Una regla a nivel de ventana le gana a la de la
    aplicación solo en lo que dice."""
    return "\n".join(f"{selector} {{ border-image: none; }}"
                     for ranura, selector in RANURAS_IMAGEN.items()
                     if selector and ranura not in skin.imagenes)


# Las superficies que una plantilla tiene que correr para que se vea su
# imagen. No se pueden apagar desde la paleta: los mismos tokens los usan las
# otras pestanas, que no tienen plantilla y quedarian sobre nada.
SUPERFICIES_DE_PLANTILLA = ("bg_primary", "bg_secondary", "bg_barra",
                            "card_bg", "bg_console", "bg_input",
                            "segmented_inactive", "btn_secondary_bg")


def skin_transparente(skin):
    """La misma skin con las superficies corridas, para una pestana con
    plantilla. Todo lo demas —textos, acentos, medidas— queda igual."""
    copia = Skin(skin.nombre, dict(skin.colores), dict(skin.tipografia),
                 dict(skin.geometria), dict(skin.imagenes), dict(skin.iconos),
                 dict(skin.banderas), dict(skin.plantillas), dict(skin.franja),
                 skin.carpeta)
    for token in SUPERFICIES_DE_PLANTILLA:
        copia.colores[token] = "rgba(0,0,0,0)"
    copia.sobre_arte = True
    return copia


def _tramo_elegido(skin):
    """Como se marca el tramo elegido del selector de destino.

    Con el color de fondo de siempre, salvo que abajo haya arte: ahi el
    relleno taparia el dibujo, asi que se marca SOLO con el color del texto.
    Encima de un dibujo, cualquier cosa que se agregue —un relleno, un filo,
    un recuadro— le compite. Y el texto vuelve al acento: iba en
    `text_on_accent` —casi negro— porque se leia SOBRE el acento, y sin
    relleno quedaba negro sobre negro.
    """
    c = skin.colores
    if skin.sobre_arte:
        return (
            'QPushButton[segmented="true"]:checked {'
            f" background-color: rgba(0,0,0,0); color: {c['accent_primary']};"
            " border: none; font-weight: 600; }")
    return (
        'QPushButton[segmented="true"]:checked {'
        f" background-color: {c['accent_primary']}; color: {c['text_on_accent']};"
        f" border-color: {c['accent_primary']}; font-weight: 600;"
        " }")


def _tramo_encima(skin):
    """Que pasa al pasar el mouse por un tramo que no esta elegido.

    Se ilumina la caja, salvo que abajo haya arte: ahi se ilumina la palabra,
    igual que en los rotulos de las solapas. Pintarle un fondo a la caja taparia
    el dibujo justo cuando el ojo esta mirando ahi.
    """
    c = skin.colores
    if skin.sobre_arte:
        # El fondo transparente va dicho: esta hoja se pone encima de la
        # opaca, que al pasar el mouse si ilumina la caja.
        return ('QPushButton[segmented="true"]:hover:!checked'
                f" {{ color: {c['text_primary']}; background-color: rgba(0,0,0,0); }}")
    return ('QPushButton[segmented="true"]:hover:!checked'
            f" {{ background-color: {c['hover']}; }}")


def generar_qss(skin):
    """Arma la hoja de estilos entera desde la skin.

    Ni un color ni una medida literal aca adentro: todo sale de `c`, `t` y `g`.
    Es la condicion para que una skin cambie de verdad el aspecto y no quede a
    medias: mientras los radios y los grosores estuvieron escritos a mano, una
    skin podia pintar de otro color pero todas tenian la misma forma.
    """
    c = skin.colores
    t = skin.tipografia
    g = skin.geometria
    px = t["tamano_base"]

    return f"""
    QMainWindow, QDialog {{ background-color: {c['bg_primary']}; color: {c['text_primary']}; }}
    QWidget {{ color: {c['text_primary']}; font-family: {t['familia']}; font-size: {px}px; }}

    QFrame {{ background-color: {c['bg_secondary']}; border: {g['grosor_borde']}px solid {c['border']}; border-radius: {g['radio_tarjeta']}px; }}
    QLabel {{ background: transparent; border: none; color: {c['text_primary']}; }}

    QTabWidget::pane {{ border: none; background: {c['bg_primary']}; }}
    QTabBar {{ background: transparent; qproperty-expanding: true; }}
    QTabBar::tab {{
        background: transparent; color: {c['text_secondary']};
        padding: {g['padding_pestana_v']}px {g['padding_pestana_h']}px; border: none;
        border-bottom: {g['grosor_acento']}px solid transparent;
        font-size: {px + 1}px; font-weight: 600; min-width: {g['ancho_pestana']}px;
    }}
    QTabBar::tab:selected {{ color: {c['text_primary']}; border-bottom: {g['grosor_acento']}px solid {c['tab_active_border']}; }}
    QTabBar::tab:hover:!selected {{ color: {c['text_primary']}; }}

    QPushButton {{
        background-color: {c['accent_primary']}; color: {c['text_on_accent']};
        border: none; border-radius: {g['radio_boton']}px;
        padding: {g['padding_boton_v']}px {g['padding_boton_h']}px; font-weight: 600; font-size: {px}px;
    }}
    QPushButton:hover {{ background-color: {c['primary_hover']}; }}
    QPushButton:pressed {{ background-color: {c['primary_pressed']}; }}
    QPushButton:disabled {{ background-color: {c['bg_tertiary']}; color: {c['text_secondary']}; }}

    QPushButton[btn_role="icon"] {{
        background-color: {c['btn_secondary_bg']}; color: {c['text_primary']};
        border: {g['grosor_borde']}px solid {c['btn_secondary_border']}; border-radius: {g['radio_chico']}px;
        padding: 0px 2px; font-size: {px + 1}px; font-weight: normal;
        min-width: 0px; min-height: 0px;
    }}
    QPushButton[btn_role="icon"]:hover {{ background-color: {c['hover']}; }}

    QPushButton[btn_role="start"] {{
        background-color: {c['accent_ok']}; font-size: {px + 2}px;
        padding: {g['padding_grande_v']}px {g['padding_grande_h']}px; border-radius: {g['radio_boton']}px;
    }}
    QPushButton[btn_role="start"]:hover {{ background-color: {c['ok_hover']}; }}
    QPushButton[btn_role="stop"] {{
        background-color: {c['accent_danger']}; font-size: {px + 2}px;
        padding: {g['padding_grande_v']}px {g['padding_grande_h']}px; border-radius: {g['radio_boton']}px;
    }}
    QPushButton[btn_role="stop"]:hover {{ background-color: {c['danger_hover']}; }}

    QPushButton[btn_role="fijar"] {{
        background-color: transparent; color: {c['accent_warn']};
        border: {g['grosor_borde']}px solid {c['accent_warn']}; border-radius: {g['radio_boton']}px;
        font-size: {px}px; font-weight: 600; padding: {g['padding_boton_v']}px {g['padding_grande_h'] - 4}px;
    }}
    QPushButton[btn_role="fijar"]:hover {{ background-color: {c['warn_soft']}; }}

    QPushButton[btn_role="secondary"] {{
        background-color: {c['btn_secondary_bg']}; color: {c['text_secondary']};
        border: {g['grosor_borde']}px solid {c['btn_secondary_border']}; border-radius: {g['radio_boton']}px; font-weight: normal;
    }}
    QPushButton[btn_role="secondary"]:hover {{ background-color: {c['hover']}; color: {c['text_primary']}; }}

    QPushButton[btn_role="danger"] {{ background-color: {c['accent_danger']}; border-radius: {g['radio_boton']}px; }}
    QPushButton[btn_role="danger"]:hover {{ background-color: {c['danger_hover']}; }}
    QPushButton[btn_role="danger"]:disabled {{ background-color: {c['bg_tertiary']}; color: {c['text_secondary']}; }}
    QPushButton[btn_role="api"] {{ background-color: {c['accent_alt']}; border-radius: {g['radio_boton']}px; }}
    QPushButton[btn_role="api"]:hover {{ background-color: {c['alt_hover']}; }}

    QPushButton[segmented="true"] {{
        background-color: {c['segmented_inactive']}; color: {c['text_secondary']};
        border: {g['grosor_borde']}px solid {c['border']}; border-radius: 0px;
        padding: {g['padding_boton_v']}px {g['padding_boton_h'] + 4}px; font-weight: normal; font-size: {px}px;
    }}
    {_tramo_elegido(skin)}
    {_tramo_encima(skin)}
    QPushButton[segmented="true"][position="first"] {{ border-top-left-radius: {g['radio_tarjeta']}px; border-bottom-left-radius: {g['radio_tarjeta']}px; }}
    QPushButton[segmented="true"][position="last"] {{ border-top-right-radius: {g['radio_tarjeta']}px; border-bottom-right-radius: {g['radio_tarjeta']}px; }}

    QLineEdit {{
        background-color: {c['bg_input']}; color: {c['text_primary']};
        border: {g['grosor_borde']}px solid {c['border_input']}; border-radius: {g['radio_input']}px;
        padding: {g['padding_input_v']}px {g['padding_input_h']}px; font-size: {px}px;
        selection-background-color: {c['accent_primary']};
    }}
    QLineEdit:focus {{ border-color: {c['accent_primary']}; }}

    QPlainTextEdit {{
        background-color: {c['bg_console']}; color: {c['console_text']};
        border: {g['grosor_borde']}px solid {c['border']}; border-radius: {g['radio_input']}px;
        font-family: {t['familia_mono']}; font-size: {px - 1}px; padding: {g['padding_input_h']}px;
    }}

    QSpinBox, QDoubleSpinBox {{
        background-color: {c['bg_input']}; color: {c['text_primary']};
        border: {g['grosor_borde']}px solid {c['border_input']}; border-radius: {g['radio_input']}px;
        padding: {g['padding_input_v']}px {g['padding_input_h']}px; font-size: {px}px;
        selection-background-color: {c['accent_primary']};
    }}
    QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {c['accent_primary']}; }}
    QSpinBox::up-button, QSpinBox::down-button,
    QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
        background-color: {c['btn_secondary_bg']}; border: none;
        width: {g['padding_grande_h'] - 8}px;
    }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover,
    QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
        background-color: {c['hover']};
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image: none;
        border-left: {g['lado_casilla'] // 4}px solid transparent;
        border-right: {g['lado_casilla'] // 4}px solid transparent;
        border-bottom: {g['lado_casilla'] // 4 + 1}px solid {c['text_secondary']};
        width: 0px; height: 0px;
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image: none;
        border-left: {g['lado_casilla'] // 4}px solid transparent;
        border-right: {g['lado_casilla'] // 4}px solid transparent;
        border-top: {g['lado_casilla'] // 4 + 1}px solid {c['text_secondary']};
        width: 0px; height: 0px;
    }}

    QComboBox {{
        background-color: {c['bg_input']}; color: {c['text_primary']};
        border: {g['grosor_borde']}px solid {c['border_input']}; border-radius: {g['radio_input']}px;
        padding: {g['padding_input_v']}px {g['padding_input_h']}px; font-size: {px}px;
    }}
    QComboBox:hover {{ border-color: {c['accent_primary']}; }}
    QComboBox::drop-down {{ border: none; width: {g['padding_grande_h'] + 4}px; }}
    QComboBox QAbstractItemView {{
        background-color: {c['bg_secondary']}; color: {c['text_primary']};
        border: {g['grosor_borde']}px solid {c['border_input']}; border-radius: {g['radio_chico']}px;
        selection-background-color: {c['accent_primary']}; outline: none;
    }}

    QListView#sugerencias {{
        background-color: {c['bg_tertiary']}; color: {c['text_primary']};
        border: {g['grosor_borde']}px solid {c['border_input']}; border-radius: {g['radio_input']}px;
        selection-background-color: {c['accent_primary']};
        selection-color: {c['text_on_accent']};
        outline: none; padding: 4px;
    }}

    QSlider::groove:horizontal {{ background: {c['bg_tertiary']}; height: {g['alto_slider']}px; border-radius: {g['alto_slider'] // 2}px; }}
    QSlider::handle:horizontal {{
        background: {c['slider_handle']}; width: {g['perilla_slider']}px; height: {g['perilla_slider']}px;
        margin: -{(g['perilla_slider'] - g['alto_slider']) // 2}px 0; border-radius: {g['perilla_slider'] // 2}px;
        border: {g['grosor_borde'] + 1}px solid {c['border']};
    }}
    QSlider::handle:horizontal:hover {{ border-color: {c['accent_primary']}; }}
    QSlider::sub-page:horizontal {{ background: {c['accent_primary']}; border-radius: {g['alto_slider'] // 2}px; }}
    QSlider::add-page:horizontal {{ background: {c['bg_tertiary']}; border-radius: {g['alto_slider'] // 2}px; }}

    QCheckBox {{ spacing: {g['padding_boton_v']}px; color: {c['text_primary']}; }}
    QCheckBox::indicator {{
        width: {g['lado_casilla']}px; height: {g['lado_casilla']}px; border-radius: {g['radio_chico'] - 2}px;
        border: {g['grosor_borde'] + 1}px solid {c['border_input']}; background-color: {c['bg_input']};
    }}
    QCheckBox::indicator:checked {{ background-color: {c['accent_primary']}; border-color: {c['accent_primary']}; }}
    QCheckBox::indicator:hover {{ border-color: {c['accent_primary']}; }}

    QScrollArea {{ border: none; background: transparent; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{ background: {c['scrollbar_bg']}; width: {g['ancho_scrollbar']}px; border-radius: {g['ancho_scrollbar'] // 2}px; }}
    QScrollBar::handle:vertical {{ background: {c['scrollbar_handle']}; min-height: {g['padding_grande_h'] + 6}px; border-radius: {g['ancho_scrollbar'] // 2}px; }}
    QScrollBar::handle:vertical:hover {{ background: {c['accent_primary']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
    QScrollBar:horizontal {{ height: 0px; }}

    QTableWidget {{
        background-color: {c['table_bg']}; color: {c['text_primary']};
        alternate-background-color: {c['table_bg']};
        gridline-color: {c['table_grid']};
        font-family: {t['familia_mono']}; font-size: {px - 2}px;
        border: {g['grosor_borde']}px solid {c['border']}; border-radius: {g['radio_chico']}px;
    }}
    QTableWidget::item {{ padding: 2px 4px; }}
    QTableWidget::item:selected {{ background-color: {c['accent_primary']}; color: {c['text_on_accent']}; }}
    QHeaderView::section {{
        background-color: {c['table_header_bg']}; color: {c['text_secondary']};
        font-weight: bold; font-size: {px - 2}px;
        border: none; border-bottom: {g['grosor_borde']}px solid {c['border']}; padding: 4px;
    }}

    QMessageBox {{ background-color: {c['bg_primary']}; }}
    QMessageBox QLabel {{ color: {c['text_primary']}; }}
    QMessageBox QPushButton {{ padding: {g['padding_boton_v']}px {g['padding_grande_h']}px; }}

    {capa_de_imagenes(skin)}
    """
