# -*- coding: utf-8 -*-
"""Fase 3: lo que Gemini propone, aplicado al clip.

Tres ediciones, cada una con su interruptor en AJUSTES → EDITOR:

  · RECORTE: saca los tiempos muertos que marcó Gemini. Gemini mira una copia
    a 2 cuadros por segundo, así que sus tiempos pueden errar medio segundo:
    los bordes se ajustan a las palabras de Whisper (exactas a la centésima)
    para no cortar nunca a alguien hablando. Se corta el original antes de
    quemar los subtítulos, y los tiempos de las palabras se corren solos.
  · SUBTÍTULOS: arregla las palabras que Whisper escuchó mal, antes de armar
    los subtítulos. La censura se aplica después, igual que siempre.
  · MÚSICA: el estilo que eligió Gemini (ninguna, suave o intensa) decide la
    carpeta, en vez de la categoría del juego.

Todo queda anotado en el _RENDER_INFO.json («edicion»), con lo necesario para
deshacer cada una desde el preview: se vuelve a renderizar desde el original,
que queda en Procesados.

Sin interfaz y sin red: todo se puede probar con datos de mentira.
"""
import os
import re
import copy
import random

from shared.paths import CARPETA_TEMP

TIPOS = ("recorte", "subtitulos", "musica", "memes", "gancho")
CLAVES = {"recorte": "editor_recorte", "subtitulos": "editor_subtitulos",
          "musica": "editor_musica", "memes": "memes_enabled", "gancho": "gancho_enabled"}
NOMBRES = {"recorte": "recorte", "subtitulos": "subtítulos", "musica": "música",
           "memes": "memes", "gancho": "el gancho"}


def nombre(tipo):
    """Para el preview: «recorte», «música»… o «el meme» (uno puntual)."""
    if str(tipo).startswith("meme@"):
        return "el meme"
    return NOMBRES.get(tipo, tipo)

# Aire que se deja alrededor de lo que se dice: un corte pegado a la última
# sílaba se siente brusco.
MARGEN_VOZ = 0.12
# Cuántas palabras se corrigen como mucho en un clip: más que eso suele ser
# que Gemini entendió otra cosa, no que Whisper se equivocó.
MAXIMO_CORRECCIONES = 3
# Qué tan lejos del segundo que dijo Gemini se busca la palabra.
TOLERANCIA_SEGUNDOS = 1.5

# El estilo de música → la categoría cuya carpeta y volumen se usan
# (Frenetica y el volumen de «intensa»; Relax y el de «suave»).
ESTILO_A_CATEGORIA = {"intensa": "Shooter", "suave": "Charla"}

# Lo que manda el tipo de clip, por encima de lo que sugiera Gemini.
POR_TIPO = {
    "reaccion": ("ninguna", "es una reacción: lo que mirás ya tiene su audio"),
    "charla": ("suave", "charla: música de ambiente, baja"),
}


def prendida(tipo, cfg):
    return bool((cfg or {}).get(CLAVES[tipo], True))


def _hms(segundos):
    m, s = divmod(int(round(segundos)), 60)
    return f"{m}:{s:02d}"


def _normal(texto):
    return " ".join(re.findall(r"\w+", str(texto or "").lower()))


# ------------------------------------------------------------------ recorte

def ajustar_a_palabras(cortes, palabras, margen=MARGEN_VOZ):
    """Achica cada corte para que no empiece ni termine en medio de una
    palabra, con un poco de aire alrededor de la voz.

    Una palabra entera adentro del corte se va con él (Gemini dijo que esa
    parte sobra); una que lo cruza por un borde, se queda.
    """
    orden = sorted(palabras or [], key=lambda p: p.get("start", 0))
    salida = []
    for c in cortes:
        desde, hasta = c["desde"], c["hasta"]
        # El inicio se empuja hacia adelante y el final hacia atrás, en ese
        # orden: con palabras pegadas, correrse de una puede caer en la otra.
        for p in orden:
            ini, fin = p.get("start", 0), p.get("end", 0)
            if ini < desde < fin + margen:      # el corte arranca hablando
                desde = fin + margen
        for p in reversed(orden):
            ini, fin = p.get("start", 0), p.get("end", 0)
            if ini - margen < hasta < fin:      # el corte termina hablando
                hasta = ini - margen
        if hasta > desde:
            salida.append(dict(c, desde=round(desde, 3), hasta=round(hasta, 3)))
    return salida


def cortes_del_clip(analisis, duracion, palabras):
    """Los cortes que se aplican: los de Gemini, ordenados, ajustados a las
    palabras y vueltos a validar (tramos de 1,5 s o más, clip de 10 s o más)."""
    from pipeline.vision import ordenar_cortes
    if not duracion:
        return []
    propuestos = ordenar_cortes((analisis or {}).get("cortar") or [], duracion)
    return ordenar_cortes(ajustar_a_palabras(propuestos, palabras), duracion)


# Un recorte de Gemini no saca más que esto de corrido: uno más largo casi
# siempre se llevaba algo que servía (37 s seguidos en un Multiclips).
CORTE_MAXIMO = 25.0


def limitar_largos(cortes, duracion, palabras, maximo, uniones=()):
    """Los recortes largos, de hasta CORTE_MAXIMO segundos seguidos. Si así
    el clip no entra en la duración máxima, se alargan lo justo: es mejor
    sacar de donde Gemini dijo que no pasa nada que de otro lado.

    Vuelve lo que queda pegado a la jugada que sigue, para que se entienda
    cómo llega; en un corte que va hasta el final del clip, lo de antes."""
    if not cortes or not duracion:
        return list(cortes or [])
    bordes = [0.0] + sorted(float(u) for u in uniones or () if 0 < float(u) < duracion) \
        + [float(duracion)]
    partes = []                      # (corte, cuánto se saca, llega al final)
    for ini, fin in zip(bordes, bordes[1:]):
        propios = [dict(c, desde=max(c["desde"], ini), hasta=min(c["hasta"], fin))
                   for c in cortes if c["hasta"] > ini and c["desde"] < fin]
        quedan = fin - ini - sum(c["hasta"] - c["desde"] for c in propios)
        for c in propios:
            largo = c["hasta"] - c["desde"]
            # Un clip que se iba entero lo resuelve recorte_por_clip.
            tope_corte = largo if quedan < PEDAZO_MINIMO else CORTE_MAXIMO
            partes.append((c, min(largo, tope_corte), c["hasta"] >= fin - 0.05))
    guardado = sum(c["hasta"] - c["desde"] - saca for c, saca, _ in partes)
    if guardado <= 0.05:
        return list(cortes)
    dura = duracion - sum(saca for _, saca, _ in partes)
    falta = min(1.0, max(0.0, dura - maximo) / guardado) if maximo else 0.0
    nuevos = []
    for c, saca, al_final in partes:
        largo = c["hasta"] - c["desde"]
        saca += (largo - saca) * falta
        if largo - saca > 0.05:
            c = dict(c, desde=c["hasta"] - saca) if al_final \
                else dict(c, hasta=c["desde"] + saca)
            nuevos += ajustar_a_palabras([c], palabras)
        else:
            nuevos.append(c)
    return _juntar(nuevos)


# La duración máxima del clip (AJUSTES → EDITOR). Un Short llega hasta 3
# minutos; con más de 1, un reclamo de Content ID lo bloquea en YouTube.
DURACIONES = {"1 minuto": 60, "2 minutos": 120, "3 minutos": 180}
DURACION_POR_DEFECTO = "1 minuto"


def etiqueta_tope(cfg):
    valor = (cfg or {}).get("duracion_clip")
    return valor if valor in DURACIONES else DURACION_POR_DEFECTO


def tope(cfg):
    """La duración máxima elegida, en segundos."""
    return DURACIONES[etiqueta_tope(cfg)]


# El Ending (AJUSTES → EDITOR): una imagen, GIF o video al final, sin
# sonido. Una imagen dura 2 s; lo demás, lo que dure, hasta 3.
IMAGENES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
ENDING_IMAGEN = 2.0
ENDING_MAXIMO = 3.0


def ending(cfg, _info=None):
    """{archivo, duracion, imagen} si está prendido y el archivo está, o None."""
    cfg = cfg or {}
    ruta = str(cfg.get("ending_archivo") or "")
    if not cfg.get("ending_enabled") or not ruta or not os.path.isfile(ruta):
        return None
    if ruta.lower().endswith(IMAGENES):
        return {"archivo": ruta, "duracion": ENDING_IMAGEN, "imagen": True}
    if _info is None:
        from pipeline.memes import info_del_archivo as _info
    duracion, _ = _info(ruta)
    if not duracion:
        return None
    return {"archivo": ruta, "duracion": round(min(duracion, ENDING_MAXIMO), 3),
            "imagen": False}


# El gancho (AJUSTES → EDITOR): el momento más fuerte, al principio, antes
# de que el clip arranque en orden; sin subtítulos y con un flash al pasar al
# clip. Gemini marca dónde empieza y dónde termina, con la reacción (
# 04/10: con 0,5 s después cortaba justo en la kill y no se entendía). Si
# solo da el segundo, 1,5 antes y 1,5 después.
GANCHO_MINIMO = 2.0
GANCHO_MAXIMO = 4.0
GANCHO_ANTES = 1.5
GANCHO_DESPUES = 1.5
# Si al cortar el gancho estás hablando (o empezás enseguida), se estira
# hasta que termina la frase (04/10: «vamos!» después de la kill se
# perdía). La frase sigue mientras las pausas no pasen PAUSA_FRASE, y el
# gancho no pasa GANCHO_CON_FRASE.
PAUSA_FRASE = 0.5
GANCHO_CON_FRASE = 6.0


def _con_la_frase(desde, hasta, palabras, duracion):
    """El gancho sin cortar a nadie: no empieza en medio de una palabra y, si
    se está hablando al final, llega hasta que termina la frase."""
    orden = sorted(palabras or [], key=lambda p: p.get("start", 0))
    for p in orden:
        ini, fin = float(p.get("start", 0)), float(p.get("end", 0))
        if ini < desde < fin:
            desde = max(0.0, ini - MARGEN_VOZ)
    marcado = hasta
    fin_frase = None
    for p in orden:
        ini, fin = float(p.get("start", 0)), float(p.get("end", 0))
        if fin_frase is None:
            # La primera palabra que sigue sonando al cortar, o que empieza
            # apenas después.
            if fin > hasta and ini <= hasta + PAUSA_FRASE:
                fin_frase = fin
        elif ini - fin_frase <= PAUSA_FRASE:
            fin_frase = max(fin_frase, fin)
        else:
            break
    if fin_frase is not None:
        hasta = min(float(duracion), fin_frase + MARGEN_VOZ)
    if hasta - desde > GANCHO_CON_FRASE:
        # Muy larga: hasta la última palabra que entra entera en el tope, sin
        # quedar más corto que lo marcado (si no hay, el tope justo: Whisper a
        # veces estira una palabra sobre un silencio).
        limite = desde + GANCHO_CON_FRASE
        enteras = [min(float(p.get("end", 0)) + MARGEN_VOZ, limite) for p in orden
                   if marcado < float(p.get("end", 0)) <= limite]
        hasta = max(enteras) if enteras else limite
    return round(desde, 3), round(hasta, 3)


def gancho_del_clip(analisis, duracion, cfg, palabras=None):
    """{desde, hasta, segundo} en el reloj del original, o None."""
    if not prendida("gancho", cfg) or not duracion:
        return None
    g = (analisis or {}).get("gancho")
    if isinstance(g, dict):
        try:
            desde, hasta = float(g["desde"]), float(g["hasta"])
        except (KeyError, TypeError, ValueError):
            return None
        if not 0 <= desde < hasta <= duracion:
            return None
        if hasta - desde > GANCHO_MAXIMO:
            desde = hasta - GANCHO_MAXIMO
        if hasta - desde < GANCHO_MINIMO:
            hasta = min(float(duracion), desde + GANCHO_MINIMO)
            desde = max(0.0, hasta - GANCHO_MINIMO)
        t = (desde + hasta) / 2
    elif isinstance(g, (int, float)) and 0 <= g <= duracion:
        t = float(g)
        desde = max(0.0, t - GANCHO_ANTES)
        hasta = min(float(duracion), desde + GANCHO_ANTES + GANCHO_DESPUES)
        desde = max(0.0, hasta - GANCHO_ANTES - GANCHO_DESPUES)
    else:
        return None
    desde, hasta = _con_la_frase(desde, hasta, palabras, duracion)
    return {"desde": round(desde, 3), "hasta": round(hasta, 3), "segundo": round(t, 3)}


def maximo_del_clip(tope_elegido, fin, gancho=None):
    """Lo que puede durar el clip para que, con el gancho y el Ending, entre
    en el tope."""
    extra = (fin or {}).get("duracion") or 0
    if gancho:
        extra += gancho["hasta"] - gancho["desde"]
    return tope_elegido - extra


def _durante(cortes, duracion):
    return float(duracion) - sum(c["hasta"] - c["desde"] for c in cortes or [])


def ajustar_al_tope(cortes, duracion, palabras, maximo):
    """Si con los cortes el clip todavía pasa el tope, se saca del principio
    lo que sobra: el clip se guarda al apretar la tecla de OBS, así que el
    momento está al final. El tramo que queda arranca con una palabra entera,
    nunca en medio de una."""
    if not duracion or not maximo or _durante(cortes, duracion) <= maximo:
        return list(cortes or [])
    orden = sorted(cortes or [], key=lambda c: c["desde"])

    def queda_desde(x):
        # Lo que queda del clip si se corta todo lo anterior a x.
        return sum(max(0.0, b - max(a, x)) for a, b in tramos_que_quedan(orden, duracion))
    # El punto del original desde donde quedan justo `maximo` segundos.
    bajo, alto = 0.0, float(duracion)
    for _ in range(60):
        medio = (bajo + alto) / 2
        if queda_desde(medio) > maximo:
            bajo = medio
        else:
            alto = medio
    x = alto
    for p in sorted(palabras or [], key=lambda p: p.get("start", 0)):
        ini, fin = float(p.get("start", 0)), float(p.get("end", 0))
        if ini < x < fin:                 # cae en medio de una palabra: la saca
            x = fin + MARGEN_VOZ
    corte = {"desde": 0.0, "hasta": round(min(x, float(duracion)), 3),
             "motivo": f"para entrar en {_hms(maximo)}", "tope": True}
    juntos = []
    for c in sorted(orden + [corte], key=lambda c: c["desde"]):
        if juntos and c["desde"] <= juntos[-1]["hasta"]:
            juntos[-1] = dict(juntos[-1], hasta=max(juntos[-1]["hasta"], c["hasta"]))
            continue
        juntos.append(dict(c))
    return juntos


def recorte_por_clip(cortes, duracion, uniones, palabras, maximo):
    """En un Multiclips, el usuario ya eligió los clips y el orden (11/11: el
    recorte sacó 4:31 seguidos, varios clips enteros). Cada corte queda
    adentro de un clip, ninguno se va entero, y si hay que entrar en el tope
    cada clip pierde su parte del principio, en proporción a lo que dura
    (el momento está al final: se guardó al apretar la tecla de OBS)."""
    if not duracion:
        return list(cortes or [])
    bordes = [0.0] + sorted(float(u) for u in uniones or () if 0 < float(u) < duracion) \
        + [float(duracion)]
    clips = []
    for ini, fin in zip(bordes, bordes[1:]):
        propios = [dict(c, desde=max(c["desde"], ini) - ini, hasta=min(c["hasta"], fin) - ini)
                   for c in cortes or [] if c["hasta"] > ini and c["desde"] < fin]
        propios = [c for c in propios if c["hasta"] - c["desde"] > 0.05]
        if _durante(propios, fin - ini) < min(PEDAZO_MINIMO, fin - ini):
            propios = []                  # se lo llevaba entero: queda como está
        clips.append((ini, fin, propios))
    total = sum(_durante(p, fin - ini) for ini, fin, p in clips)
    nuevos = []
    for ini, fin, propios in clips:
        largo = fin - ini
        if maximo and total > maximo:
            parte = max(min(PEDAZO_MINIMO, largo), maximo * _durante(propios, largo) / total)
            locales = [dict(w, start=float(w.get("start", 0)) - ini,
                            end=float(w.get("end", 0)) - ini) for w in palabras or []]
            propios = ajustar_al_tope(propios, largo, locales, parte)
            # La palabra entera nunca se lleva el clip. Solo si pasa: aplicado
            # siempre, borraba el corte del final del clip y el Multiclips
            # se pasaba del tope (61 s de 60, 21/12).
            if _durante(propios, largo) < min(PEDAZO_MINIMO, largo) / 2:
                for c in propios:
                    c["hasta"] = min(c["hasta"], largo - min(PEDAZO_MINIMO, largo) / 2)
            propios = [c for c in propios if c["hasta"] > c["desde"]]
        nuevos += [dict(c, desde=round(c["desde"] + ini, 3), hasta=round(c["hasta"] + ini, 3))
                   for c in propios]
    return nuevos


def tramos_que_quedan(cortes, duracion):
    """Lo que no se corta, como [(desde, hasta), ...]."""
    tramos, inicio = [], 0.0
    for c in sorted(cortes, key=lambda c: c["desde"]):
        if c["desde"] > inicio:
            tramos.append((inicio, c["desde"]))
        inicio = max(inicio, c["hasta"])
    if duracion > inicio:
        tramos.append((inicio, float(duracion)))
    return [(round(a, 3), round(b, 3)) for a, b in tramos if b - a > 0.05]


def mover_tiempo(t, cortes):
    """Dónde queda el segundo `t` del original en el clip recortado, o None
    si cae en una parte cortada."""
    corrido = 0.0
    for c in sorted(cortes, key=lambda c: c["desde"]):
        if t >= c["hasta"]:
            corrido += c["hasta"] - c["desde"]
        elif t >= c["desde"]:
            return None
    return t - corrido


def correr_palabras(palabras, cortes):
    """Las palabras con los tiempos del clip recortado. Las que quedaron en
    una parte cortada se van, con su subtítulo."""
    if not cortes:
        return [dict(p) for p in palabras or []]
    salida = []
    for p in palabras or []:
        medio = (p.get("start", 0) + p.get("end", 0)) / 2
        if mover_tiempo(medio, cortes) is None:
            continue
        desplazado = medio - mover_tiempo(medio, cortes)
        salida.append(dict(p, start=round(p["start"] - desplazado, 3),
                           end=round(p["end"] - desplazado, 3)))
    return salida


# --------------------------------------------------------------- subtítulos

def corregir_palabras(palabras, dudas, maximo=MAXIMO_CORRECCIONES):
    """Reemplaza lo que Whisper escribió por lo que Gemini escuchó.

    Busca, cerca del segundo que dijo Gemini, las palabras seguidas que
    forman lo escrito (o, si no está cerca, en todo el clip, si aparece una
    sola vez); si las encuentra, pone lo escuchado repartido en ese mismo
    tiempo. Devuelve (palabras nuevas, correcciones hechas).
    """
    palabras = [dict(p) for p in palabras or []]
    hechas = []
    for d in dudas or []:
        if len(hechas) >= maximo:
            break
        escrito = _normal(d.get("escrito"))
        escuchado = str(d.get("se_escucha") or "").split()
        if not escrito or not escuchado or escrito == _normal(" ".join(escuchado)):
            continue
        largo = len(escrito.split())
        mejor = None
        for i in range(len(palabras) - largo + 1):
            grupo = palabras[i:i + largo]
            if _normal(" ".join(p["word"] for p in grupo)) != escrito:
                continue
            distancia = abs(grupo[0].get("start", 0) - float(d.get("segundo") or 0))
            if mejor is None or distancia < mejor[1]:
                mejor = (i, distancia)
        # Lejos del segundo que dijo Gemini, solo si en todo el clip aparece
        # una sola vez: si no, no se sabe cuál es.
        if mejor is not None and mejor[1] > TOLERANCIA_SEGUNDOS:
            veces = sum(1 for j in range(len(palabras) - largo + 1)
                        if _normal(" ".join(p["word"] for p in palabras[j:j + largo])) == escrito)
            if veces != 1:
                mejor = None
        if mejor is None:
            continue
        i = mejor[0]
        grupo = palabras[i:i + largo]
        ini, fin = grupo[0]["start"], grupo[-1]["end"]
        paso = (fin - ini) / len(escuchado)
        nuevas = [{"word": w, "start": round(ini + k * paso, 3),
                   "end": round(ini + (k + 1) * paso, 3)}
                  for k, w in enumerate(escuchado)]
        palabras[i:i + largo] = nuevas
        hechas.append({"segundo": round(ini, 2), "de": " ".join(p["word"] for p in grupo).strip(),
                       "a": " ".join(escuchado)})
    return palabras, hechas


def aplicar_correcciones(palabras, hechas):
    """Vuelve a aplicar correcciones ya decididas (para deshacer otra cosa y
    conservar estas)."""
    dudas = [{"segundo": h["segundo"], "escrito": h["de"], "se_escucha": h["a"]}
             for h in hechas or []]
    return corregir_palabras(palabras, dudas, maximo=len(dudas))[0]


# ------------------------------------------------------------------ música

def _musica(estilo, motivo):
    return {"estilo": estilo, "motivo": motivo,
            "categoria": ESTILO_A_CATEGORIA.get(estilo)}


def musica_elegida(analisis):
    """{"estilo", "motivo", "categoria"} según el tipo de clip, o None.

    Una reacción va sin música y una charla con música suave, diga lo que
    diga Gemini. En un clip de juego decide Gemini: si el juego ya tiene
    música propia, ninguna. `categoria` es None cuando el estilo es
    «ninguna»."""
    a = analisis or {}
    if a.get("tipo") in POR_TIPO:
        return _musica(*POR_TIPO[a["tipo"]])
    m = a.get("musica") or {}
    estilo = m.get("sugerida") or ""
    if estilo not in ("ninguna", "suave", "intensa"):
        return None
    return _musica(estilo, m.get("motivo", ""))


def musica_de_reserva(genero):
    """Si Gemini no pudo decidir: shooters y battle royale con música
    intensa; el resto, sin música."""
    from pipeline import generos
    genero = generos.normalizar(genero)
    if genero in generos.CON_MUSICA_INTENSA:
        return _musica("intensa", f"no se pudo mirar el clip; en {genero}, intensa")
    return _musica("ninguna", f"no se pudo mirar el clip; en {genero}, va sin música")


def volumen_de_estilo(estilo, cfg):
    return volumen_de(ESTILO_A_CATEGORIA.get(estilo, "Charla"), cfg)


def volumen_de(categoria, cfg):
    clave = "volumen_musica_shooter" if categoria == "Shooter" else "volumen_musica_charla"
    return (cfg or {}).get(clave, 0.07 if categoria == "Shooter" else 0.05)


def elegir_tema(carpeta, usados=()):
    """Un tema de la carpeta que no se haya usado hace poco, o None."""
    if not carpeta or not os.path.isdir(carpeta):
        return None
    ext = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus")
    temas = [t for t in os.listdir(carpeta) if t.lower().endswith(ext)]
    if not temas:
        return None
    libres = [t for t in temas if t not in set(usados)] or temas
    return os.path.join(carpeta, random.choice(libres))


# ------------------------------------------------------------------- plan

# Lo que queda entre dos cortes tiene que entenderse (05/10: en un
# Multiclips quedó un pedazo de 2 s, mitad de un clip y mitad del otro).
PEDAZO_MINIMO = 3.0
# Gemini marca segundos redondos y los clips se unen en 112,2: de un clip a
# otro quedaba menos de un segundo del vecino pegado.
RESTO_DE_OTRO_CLIP = 2.0


def _juntar(cortes):
    juntos = []
    for c in sorted(cortes, key=lambda c: c["desde"]):
        if juntos and c["desde"] <= juntos[-1]["hasta"] + 0.01:
            ultimo = juntos[-1]
            # El motivo, el del más largo: es el que explica el corte.
            if c["hasta"] - c["desde"] > ultimo["hasta"] - ultimo["desde"]:
                ultimo["motivo"] = c.get("motivo", ultimo.get("motivo", ""))
            ultimo["hasta"] = max(ultimo["hasta"], c["hasta"])
            continue
        juntos.append(dict(c))
    return juntos


def pulir_cortes(cortes, duracion, uniones=()):
    """Que no queden pedazos que no se entienden: el resto de otro clip en
    una unión (menos de RESTO_DE_OTRO_CLIP) y lo suelto entre dos cortes
    (menos de PEDAZO_MINIMO) también se cortan. Sin cortes, nada."""
    if not cortes or not duracion:
        return list(cortes or [])
    nuevos = [dict(c) for c in cortes]
    for a, b in tramos_que_quedan(nuevos, duracion):
        for u in uniones or ():
            if a < u < b:
                if u - a < RESTO_DE_OTRO_CLIP:
                    nuevos.append({"desde": a, "hasta": u, "motivo": "resto del clip anterior"})
                if b - u < RESTO_DE_OTRO_CLIP:
                    nuevos.append({"desde": u, "hasta": b, "motivo": "resto del clip siguiente"})
    nuevos = _juntar(nuevos)
    quedan = tramos_que_quedan(nuevos, duracion)
    sueltos = [(a, b) for a, b in quedan if b - a < PEDAZO_MINIMO]
    if len(sueltos) < len(quedan):          # nunca se lleva todo el clip
        nuevos = _juntar(nuevos + [{"desde": a, "hasta": b, "motivo": "pedazo suelto"}
                                   for a, b in sueltos])
    return [dict(c, desde=round(c["desde"], 3), hasta=round(c["hasta"], 3)) for c in nuevos]


def planear(analisis, palabras, duracion, cfg, _info=None, uniones=()):
    """Qué se edita en este clip. Solo lo prendido y solo si Gemini miró; la
    duración máxima (con el Ending adentro) se respeta siempre. `uniones`:
    dónde empieza cada clip de un Multiclips (menos el primero)."""
    plan = {"duracion_original": duracion, "recorte": [], "subtitulos": [],
            "musica": None, "tope": tope(cfg), "ending": ending(cfg, _info),
            "gancho": None}
    if (analisis or {}).get("ok") and not (analisis or {}).get("bloqueado"):
        plan["gancho"] = gancho_del_clip(analisis, duracion, cfg, palabras)
        if prendida("subtitulos", cfg):
            _, plan["subtitulos"] = corregir_palabras(palabras, analisis.get("subtitulos"))
        if prendida("recorte", cfg):
            plan["recorte"] = cortes_del_clip(analisis, duracion, palabras)
        if prendida("musica", cfg):
            plan["musica"] = musica_elegida(analisis)
    plan["recorte"] = pulir_cortes(plan["recorte"], duracion, uniones)
    maximo = maximo_del_clip(plan["tope"], plan["ending"], plan["gancho"])
    plan["recorte"] = limitar_largos(plan["recorte"], duracion, palabras, maximo, uniones)
    if uniones:
        plan["uniones"] = list(uniones)
        plan["recorte"] = recorte_por_clip(plan["recorte"], duracion, uniones,
                                           palabras, maximo)
    else:
        plan["recorte"] = ajustar_al_tope(plan["recorte"], duracion, palabras, maximo)
        plan["recorte"] = pulir_cortes(plan["recorte"], duracion, uniones)
    # El gancho anuncia algo que después se ve: tiene que salir de lo que
    # queda (05/10: en un Multiclips salió de un clip que se cortó).
    plan["gancho"] = gancho_en_lo_que_queda(plan["gancho"], plan["recorte"], duracion)
    return plan


def gancho_en_lo_que_queda(gancho, cortes, duracion):
    """El gancho dentro de una parte que no se corta: la que tiene su
    segundo. Si toca un corte, se achica hasta el borde; si así no llega a
    GANCHO_MINIMO, se corre para el otro lado. None si no entra."""
    if not gancho:
        return None
    if not cortes:
        return gancho
    tramo = next(((a, b) for a, b in tramos_que_quedan(cortes, duracion or 0)
                  if a <= gancho["segundo"] <= b), None)
    if tramo is None or tramo[1] - tramo[0] < GANCHO_MINIMO:
        return None
    desde, hasta = max(gancho["desde"], tramo[0]), min(gancho["hasta"], tramo[1])
    if hasta - desde < GANCHO_MINIMO:
        falta = GANCHO_MINIMO - (hasta - desde)
        if desde == tramo[0]:
            hasta = min(tramo[1], hasta + falta)
        else:
            desde = max(tramo[0], desde - falta)
    return dict(gancho, desde=round(desde, 3), hasta=round(hasta, 3))


def palabras_finales(palabras, plan):
    """Las palabras con las correcciones y corridas por los cortes."""
    nuevas = aplicar_correcciones(palabras, plan.get("subtitulos"))
    return correr_palabras(nuevas, plan.get("recorte"))


def describir(plan):
    """Las líneas de consola de lo que se editó."""
    lineas = []
    cortes = plan.get("recorte") or []
    if cortes:
        partes = [f"{_hms(c['desde'])}–{_hms(c['hasta'])}"
                  + (f" ({c['motivo']})" if c.get("motivo") else "") for c in cortes]
        dur = plan.get("duracion_original") or 0
        quedo = dur - sum(c["hasta"] - c["desde"] for c in cortes)
        lineas.append(f"✂️ Recorte: saqué {', '.join(partes)}. Quedó en "
                      f"{_hms(quedo)} de {_hms(dur)}.")
    for h in plan.get("subtitulos") or []:
        lineas.append(f"📝 Subtítulos: en {_hms(h['segundo'])}, «{h['de']}» → «{h['a']}».")
    g = plan.get("gancho")
    if g:
        lineas.append(f"🪝 Gancho: el clip arranca con {_hms(g['desde'])}–{_hms(g['hasta'])}.")
    m = plan.get("musica")
    if m:
        lineas.append(f"🎵 Música según el momento: {m['estilo']}"
                      + (f" — {m['motivo']}" if m.get("motivo") else "") + ".")
    return lineas


# ---------------------------------------------------------------- deshacer

class NoSePuede(Exception):
    pass


def rehacer(video_path, info, quitar, cfg=None, _ejecutar=None, _subtitulos=None,
            _elegir_tema=None, carpeta_temp=None):
    """Vuelve a renderizar el clip sin las ediciones de `quitar`.

    Parte del original (en Procesados) con lo que quedó anotado. Escribe en
    un archivo aparte y recién al final reemplaza el clip: si algo falla, el
    clip queda como estaba. Devuelve la info actualizada (ya guardada).
    """
    import json
    from pipeline.media import render
    from pipeline import rutas
    from pipeline.config import GLOBAL_CONFIG
    from shared.protocol import ruta_render_info

    cfg = cfg if cfg is not None else GLOBAL_CONFIG
    ed = copy.deepcopy(info.get("edicion") or {})
    original = ed.get("original", "")
    if not original or not os.path.exists(original):
        raise NoSePuede("no encuentro el original en Procesados")
    quitar = set(quitar)

    if "recorte" in quitar:
        # Sin los tiempos muertos, pero dentro de la duración máxima.
        maximo = (maximo_del_clip(ed["tope"], ed.get("ending"), ed.get("gancho"))
                  if ed.get("tope") else None)
        if ed.get("uniones"):
            ed["recorte"] = recorte_por_clip([], ed.get("duracion_original"),
                                             ed["uniones"], ed.get("palabras"), maximo)
        else:
            ed["recorte"] = ajustar_al_tope(
                [], ed.get("duracion_original"), ed.get("palabras"), maximo)
    from pipeline import memes as memes_mod
    if "memes" in quitar:
        ed["memes"] = []
    else:
        ed["memes"] = [m for m in ed.get("memes") or [] if memes_mod.clave(m) not in quitar]
    if "subtitulos" in quitar:
        ed["subtitulos"] = []
    if "gancho" in quitar:
        ed["gancho"] = None
    musica = ed.get("musica_archivo") or None
    vol_m = ed.get("musica_volumen", 0.05)
    if "musica" in quitar:
        ed["musica"] = None
        # La de reserva: según el género del juego, como si Gemini no
        # hubiera decidido.
        reserva = musica_de_reserva(info.get("genero") or info.get("categoria"))
        musica = None
        if cfg.get("musica_enabled", True) and reserva["categoria"]:
            musica = (_elegir_tema or elegir_tema)(rutas.musica(reserva["categoria"]))
        vol_m = volumen_de_estilo(reserva["estilo"], cfg)
        ed["musica_archivo"], ed["musica_volumen"] = musica, vol_m

    carpeta = carpeta_temp or CARPETA_TEMP
    os.makedirs(carpeta, exist_ok=True)
    base = os.path.splitext(os.path.basename(video_path))[0]
    sub = os.path.join(carpeta, f"{base}_rehecho.ass")
    nuevo = os.path.join(carpeta, f"{base}_rehecho.mp4")
    subs_activos = bool(ed.get("subs_activos")) and bool(ed.get("palabras"))
    if subs_activos:
        palabras = palabras_finales(ed.get("palabras"), ed)
        fuente = ed.get("fuente") or ["Arial", 70]
        generar = _subtitulos
        if generar is None:
            from pipeline.media.subtitles import generar_subtitulos_karaoke as generar
        generar({"words": palabras}, sub, fuente[0], fuente[1],
                cfg.get("censura_enabled", True))
    tramos = (tramos_que_quedan(ed["recorte"], ed.get("duracion_original") or 0)
              if ed.get("recorte") else None)
    dur = ed.get("duracion_original") or 0
    final = dur - sum(c["hasta"] - c["desde"] for c in ed.get("recorte") or [])
    # Sin el recorte, cada meme vuelve a donde se dijo su frase.
    ed["memes"] = memes_mod.reubicar(ed.get("memes"), ed.get("recorte"), final)
    if not ed["memes"]:
        ed["memes_estilo"] = ed["tamano"] = None
    con_memes = memes_mod.duracion_con_memes(final, ed["memes"])
    cmd = render.construir_comando(original, nuevo, musica, sub, subs_activos,
                                   ed.get("video_volumen", 1.0), vol_m, tramos=tramos,
                                   voz=ed.get("voz") or None,
                                   fundido=con_memes if ed.get("fundido") and final > 0 else None,
                                   memes=ed["memes"] or None,
                                   estilo_meme=ed.get("memes_estilo") or "recuadro",
                                   tamano=ed.get("tamano"),
                                   microfono=ed.get("microfono") or None,
                                   duracion_clip=final if final > 0 else None,
                                   ending=ed.get("ending") or None,
                                   gancho=ed.get("gancho") or None,
                                   sonido=render.revisar_sonido(original))
    try:
        (_ejecutar or render.ejecutar)(cmd)
        if not os.path.exists(nuevo):
            raise NoSePuede("el render no dejó el clip")
        # Como en el primer render (23/11): con el audio y la imagen
        # desparejos no se reemplaza el clip; queda el que estaba.
        try:
            g = ed.get("gancho") or None
            render.verificar_salida(
                nuevo, [original],
                render.a_proposito(final, g, ed["memes"], ed.get("ending")),
                g["hasta"] - g["desde"] if g else 0.0,
                float(ed.get("video_volumen", 1.0)) > 0)
        except RuntimeError as e:
            raise NoSePuede(f"el clip nuevo salió mal ({e})")
        os.replace(nuevo, video_path)
    finally:
        # Un render cortado dejaba el .mp4 a medias en la carpeta temporal.
        for tmp in (sub, nuevo):
            try:
                os.remove(tmp)
            except OSError:
                pass

    info = dict(info, edicion=ed,
                music=os.path.basename(musica) if musica else "Sin música")
    with open(ruta_render_info(video_path), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False)
    return info
