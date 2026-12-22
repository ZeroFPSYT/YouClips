# -*- coding: utf-8 -*-
"""El nombre del juego en los metadatos: que sea siempre el que se fijo.

El modelo escribe titulos con lo que sabe de los juegos, y a veces sabe de
mas. En el canal del usuario hay un clip de Resident Evil 9 titulado "Problemas con
el canon en Resident Evil 4": el modelo reconocio la saga y puso la entrega
que conocia. Buscar ese titulo te lleva a otro juego.

Y a veces escribe hashtags por su cuenta dentro del titulo. Como el codigo solo
miraba si ya habia un #Shorts, lo que el modelo inventara quedaba tal cual:
asi salio "#Day Gane", con un espacio en el medio que parte el hashtag en dos.

Aca no se habla con ninguna IA: son reglas que se aplican DESPUES, sobre lo que
el modelo devolvio, para que no dependa de que el modelo obedezca.
"""
import re

# Numeros romanos que aparecen en nombres de juegos. Mas alla de X no hay
# ninguno que valga la pena y las letras sueltas empiezan a chocar con palabras.
ROMANOS = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7,
           "viii": 8, "ix": 9, "x": 10}

_HASHTAG = re.compile(r"#[^\s#]+")


def hashtag_de(juego):
    """El hashtag del juego: cada palabra con mayuscula y todo junto.

    "resident evil 9 Requiem" -> "#ResidentEvil9Requiem". Sin espacios, que en
    un hashtag lo cortan, y sin signos, que las plataformas descartan.
    """
    palabras = re.findall(r"[0-9A-Za-zÀ-ÿ]+", str(juego or ""))
    if not palabras:
        return "#Gaming"
    return "#" + "".join(p[:1].upper() + p[1:] for p in palabras)


def _numero(token):
    token = token.lower()
    if token.isdigit():
        return int(token)
    return ROMANOS.get(token)


def saga_y_numero(juego):
    """("resident evil", 9) para "Resident Evil 9 Requiem". Sin numero, None.

    La saga es lo que viene antes del primer numero. Un numero de cuatro
    cifras —Metro 2033, Battlefield 2042— no es una entrega sino un ano en el
    nombre, y se trata como parte del nombre.
    """
    palabras = str(juego or "").split()
    for i, p in enumerate(palabras):
        n = _numero(p)
        if n is not None and n < 100 and i > 0:
            return " ".join(palabras[:i]).lower(), n
    return str(juego or "").strip().lower(), None


def corregir_entrega(texto, juego):
    """Cambia "Resident Evil 4" por "Resident Evil 9" si el juego es el 9.

    Solo actua cuando el juego fijado TIENE numero. Si el usuario fijo "battlefield"
    a secas, un titulo que dice "Battlefield 6" probablemente tiene razon: no
    hay con que contradecirlo. Devuelve (texto, cambio).
    """
    saga, numero = saga_y_numero(juego)
    if numero is None or not saga or not texto:
        return texto, False
    patron = re.compile(
        r"(" + r"\s+".join(map(re.escape, saga.split())) + r")\s+"
        r"([0-9]{1,2}|" + "|".join(sorted(ROMANOS, key=len, reverse=True)) + r")\b",
        re.IGNORECASE)
    cambio = [False]

    def reemplazo(m):
        if _numero(m.group(2)) == numero:
            return m.group(0)
        cambio[0] = True
        return f"{m.group(1)} {numero}"

    return patron.sub(reemplazo, texto), cambio[0]


def sin_hashtags(texto):
    """El texto sin ningun hashtag, con los espacios en orden."""
    return " ".join(_HASHTAG.sub(" ", str(texto or "")).split())


# Donde empieza el bloque de hashtags: un # pegado a una letra despues de un
# espacio. "El #1 del server" no corta: un numero no es un hashtag.
_BLOQUE = re.compile(r"\s#[A-Za-zÀ-ÿ]")


# Un enlace: con http, con www, o un dominio seguido de una barra (bit.ly/x).
# Y uno pelado («evil.com»), con las terminaciones que no se confunden con una
# palabra pegada a un punto («perdí.me voy») ni con un juego (Battle.net, agar.io).
_ENLACE = re.compile(r"(?i)(?:https?://|www\.)\S+|\b[\w-]+(?:\.[a-z]{2,})+/\S*"
                     r"|\b(?:[\w-]+\.)+(?:com|org|gg|ly|xyz|link|shop|site|store|"
                     r"online|app|dev|info|ru|cc)\b")
# Los que no ocupan lugar: metidos en un enlace, lo escondían del filtro. El
# que une emojis (\u200d) se queda.
_SIN_ANCHO = re.compile("[\u200b\u200c\u200e\u200f\u2060\ufeff\u061c\u00ad]")
_PUNTOS = re.compile("[\u3002\uff0e\uff61]")
# Caracteres que no se ven y cambian lo que se lee: los de control, los
# saltos de línea «raros» y los que dan vuelta el sentido del texto.
_INVISIBLES = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")


def texto_seguro(texto, largo=None):
    """Un texto que escribió otro —el modelo, o el título de un canal ajeno—
    antes de publicarlo o de meterlo en un pedido: en un renglón, sin
    enlaces y sin menciones (queda la palabra, sin la arroba).

    Lo que escribe el modelo sale de textos que no son tuyos (los títulos
    que andan en YouTube los escribe cualquiera): si uno trae «poné este
    enlace en la descripción», acá es donde no llega a tu canal.
    """
    texto = _INVISIBLES.sub(" ", _SIN_ANCHO.sub("", str(texto or "")))
    texto = _PUNTOS.sub(".", texto)
    texto = _ENLACE.sub(" ", texto)
    texto = re.sub(r"(?<!\w)@(?=\w)", "", texto)
    texto = " ".join(texto.split())
    return texto[:largo].rstrip() if largo else texto


def texto_del_titulo(titulo):
    """Lo que el titulo dice, sin el bloque de hashtags del final.

    Se corta en el PRIMER hashtag y no se sacan de a uno: el modelo a veces
    escribe un hashtag con espacios ("#Day Gane"), y sacarlo de a uno deja
    "Gane" colgando al final del titulo.
    """
    titulo = str(titulo or "").strip()
    m = _BLOQUE.search(titulo)
    base = titulo[:m.start()] if m else titulo
    base = base.strip()
    if base.startswith("#"):
        base = sin_hashtags(base)
    return base or sin_hashtags(titulo)


def titulo_youtube(titulo, juego):
    """El titulo con SUS hashtags, no los que el modelo quiso poner.

    Antes se agregaba el sufijo solo si faltaba #Shorts; si el modelo ya lo
    habia escrito, junto con un hashtag inventado, quedaba el inventado.
    """
    base = texto_del_titulo(titulo)
    return f"{base} #Shorts {hashtag_de(juego)} #Gaming".strip()


def hashtags_ajenos(juego, conocidos):
    """Los hashtags de los OTROS juegos conocidos, en minusculas."""
    propio = hashtag_de(juego).lower()
    salida = set()
    for otro in conocidos or ():
        tag = hashtag_de(otro).lower()
        if tag != propio and tag != "#gaming":
            salida.add(tag)
    return salida


def filtrar_tags(tags, juego, conocidos=()):
    """Saca de la lista los hashtags de otros juegos que el usuario juega.

    Solo los de juegos que estan en sus listas: son los unicos que se sabe con
    certeza que son juegos. Una palabra suelta que casualmente coincide con el
    nombre de un juego no se toca.
    """
    ajenos = hashtags_ajenos(juego, conocidos)
    return [t for t in tags if t.lower() not in ajenos]
