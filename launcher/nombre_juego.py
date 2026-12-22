# -*- coding: utf-8 -*-
"""El nombre oficial de un juego, preguntado una sola vez y con permiso.

Lo que se escribe en FIJAR DATOS termina en el titulo, en el hashtag y en las
estadisticas. En el canal del usuario se escribio "palword" y despues "palworld":
dos hashtags distintos —y el primero no lo busca nadie— y dos juegos distintos
en PRODUCCION. Y "Day Gane", que ni siquiera es un juego.

El modelo sabe como se llama cada juego. Pero no se le deja decidir solo: si
propone otro nombre, el usuario confirma. Un modelo que "corrige" el nombre de una
serie de videos propia (Reaccionando a Memes) por el de un juego real seria
peor que el error de tipeo.

Cada nombre se revisa UNA vez: queda anotado en `juegos_verificados` y no se
vuelve a preguntar. Si el usuario acepta el cambio, el nombre viejo queda como alias
del nuevo, y los clips ya subidos con el viejo se cuentan juntos.
"""
import json
import re
import threading
import difflib

from PySide6.QtCore import QObject, Signal

from shared.protocol import sin_etiquetas


def prompt_nombre(nombre):
    return f"""Te paso el nombre de un videojuego tal como lo escribió una persona,
quizás con errores de tipeo o sin mayúsculas: "{nombre}".

Si reconocés CON SEGURIDAD a qué videojuego real se refiere, devolvé su nombre
oficial, escrito como lo escribe su editora: mayúsculas, números y subtítulo.
Si no es un videojuego, o no estás seguro, devolvé exactamente el mismo texto
que te pasé, sin cambiarle nada.

Respondé SOLO con JSON: {{"oficial": "..."}}"""


def _clave(texto):
    return " ".join(str(texto or "").lower().split())


def interpretar(respuesta, escrito):
    """El nombre oficial que propone el modelo, o None si no propone nada útil.

    Tres filtros antes de molestar a nadie con una pregunta:
      · Que haya JSON y un nombre razonable (ni vacio ni un parrafo).
      · Que sea distinto de lo escrito. Si solo cambian mayusculas o espacios
        igual se propone: "resident evil 9 Requiem" y "Resident Evil Requiem"
        no son el mismo hashtag.
      · Que se parezca a lo escrito. Un modelo que devuelve un juego que no
        tiene nada que ver no esta corrigiendo un tipeo, esta adivinando.
    """
    if not respuesta:
        return None
    m = re.search(r"\{.*\}", str(respuesta), re.DOTALL)
    if not m:
        return None
    try:
        # Sin «<» ni «>»: se muestra en un cartel que los leería como formato.
        oficial = sin_etiquetas(str(json.loads(m.group(0)).get("oficial") or "")).strip()
    except Exception:
        return None
    if not oficial or len(oficial) > 80 or "\n" in oficial:
        return None
    if oficial == str(escrito).strip():
        return None
    a, b = _clave(oficial), _clave(escrito)
    parecido = difflib.SequenceMatcher(None, a, b).ratio()
    if parecido < 0.6 and a not in b and b not in a:
        return None
    return oficial


def ya_verificado(config, nombre):
    return _clave(nombre) in {_clave(n) for n in config.get("juegos_verificados", [])}


def anotar_verificado(config, *nombres):
    lista = config.setdefault("juegos_verificados", [])
    vistos = {_clave(n) for n in lista}
    for n in nombres:
        if _clave(n) not in vistos:
            lista.append(str(n).strip())
            vistos.add(_clave(n))


def adoptar(config, escrito, oficial, listas):
    """Cambia el nombre en todas las listas y deja el viejo como alias.

    `listas` son las claves de config donde viven los juegos. El nombre viejo
    se saca de TODAS —un tipeo puede haberse aprendido en Shooter y en
    Aventura— y el oficial queda una sola vez, en las mismas listas.
    """
    for clave in listas:
        juegos = config.get(clave)
        if not isinstance(juegos, list):
            continue
        tenia = any(_clave(j) == _clave(escrito) for j in juegos)
        juegos[:] = [j for j in juegos if _clave(j) != _clave(escrito)]
        if tenia and not any(_clave(j) == _clave(oficial) for j in juegos):
            juegos.append(oficial)
    # El género (pipeline/generos.py) pasa al nombre nuevo.
    mapa = config.get("generos_juegos")
    if isinstance(mapa, dict):
        for nombre in list(mapa):
            if _clave(nombre) == _clave(escrito):
                genero = mapa.pop(nombre)
                if not any(_clave(n) == _clave(oficial) for n in mapa):
                    mapa[oficial] = genero
    alias = config.setdefault("alias_juegos", {})
    alias[_clave(escrito)] = oficial
    anotar_verificado(config, escrito, oficial)


class Verificador(QObject):
    """Pregunta en un hilo aparte y avisa por señales.

    Por señales y no por QTimer: un timer creado en un hilo sin bucle de
    eventos no dispara nunca, y la respuesta se perderia en silencio.
    """

    # (lo escrito, lo que propone el modelo)
    propone = Signal(str, str)
    # Nada que proponer. El bool dice si el modelo contesto: si no contesto
    # —sin keys, sin internet— el nombre NO queda como revisado, y se vuelve a
    # preguntar la proxima vez que se fije.
    nada = Signal(str, bool)

    def __init__(self, pedir, padre=None):
        super().__init__(padre)
        # `pedir(prompt)` devuelve el texto de la respuesta o None. Llega de
        # afuera para poder probar esto sin red.
        self._pedir = pedir

    def revisar(self, nombre):
        threading.Thread(target=self._trabajo, args=(nombre,),
                         daemon=True).start()

    def _trabajo(self, nombre):
        try:
            respuesta = self._pedir(prompt_nombre(nombre))
        except Exception:
            respuesta = None
        if respuesta is None:
            self.nada.emit(nombre, False)
            return
        oficial = interpretar(respuesta, nombre)
        if oficial:
            self.propone.emit(nombre, oficial)
        else:
            self.nada.emit(nombre, True)


def pedir_a_groq(prompt):
    """La llamada de verdad: la IA elegida para los títulos (AJUSTES → IA)
    o Groq, con las keys y modelos que ya usa el SEO."""
    from pipeline.config import cargar_configuracion
    from pipeline.seo.brain import pedir_texto
    # El config recién leído: lo elegido en AJUSTES → IA pudo cambiar con el
    # launcher abierto.
    config = cargar_configuracion()
    return pedir_texto(prompt, config.get("api_keys_groq") or [], config=config)
