# -*- coding: utf-8 -*-
"""Lo que el SEO sabe del canal antes de escribir.

Hasta ahora cada titulo se escribia de cero: el modelo no sabia que titulos de
El usuario habian andado bien, cuales no, ni cuales ya habia usado. Se notaba en los
datos: "Batalla epica en Battlefield" salio tres veces, "Victoria epica en
Battlefield" dos, y los titulos con adjetivos genericos (epico, intenso,
batalla, accion) rindieron menos que los que nombran algo concreto ("Mamut vs
Mamut", "El Regreso de Mr. X", "Wifi vs Cable").

Esto arma un bloque de texto para el prompt con dos cosas:

  · Como anduvieron sus titulos. Los mejores y los peores del canal, y los
    mejores del juego del clip, con las vistas de su primera semana. Sale de
    `analitica.json`, que ya esta en la PC: no hay ninguna llamada a la red.
  · Que titulos ya se usaron, para no repetirlos. Sale de `stats_log.json`,
    que tiene tambien los clips que YouTube todavia no conto.

Lo que NO hace es decirle al modelo que copie. Un titulo anda bien sobre todo
porque el clip era bueno; con noventa clips los patrones son ruidosos. Por eso
el bloque lo dice explicitamente: aprende el estilo, no copies.

Las cuentas de "como le fue" son las mismas de PRODUCCION —`launcher.
rendimiento`—, que no depende de Qt y se puede usar desde aca. Si el ranking
de la pestana y el que ve el modelo salieran de cuentas distintas, podrian
contradecirse.
"""
import json
import logging

from pipeline.seo.juego import texto_del_titulo

logger = logging.getLogger("clipbot")

CUANTOS_BUENOS = 5
CUANTOS_MALOS = 5
CUANTOS_DEL_JUEGO = 3
# Los ultimos titulos que se muestran para no repetir. Del juego del clip se
# muestran mas, porque las repeticiones pasaron dentro del mismo juego.
CUANTOS_RECIENTES = 10
CUANTOS_RECIENTES_DEL_JUEGO = 15


def _clave(texto):
    return " ".join(str(texto or "").lower().split())


def _mismo_juego(a, b, alias):
    alias = {_clave(k): v for k, v in (alias or {}).items()}
    return _clave(alias.get(_clave(a), a)) == _clave(alias.get(_clave(b), b))


def _renglon(fila, alias=None):
    titulo = texto_del_titulo(fila.get("titulo", ""))
    vistas = int(fila.get("vistas_al_corte") or 0)
    juego = fila.get("juego") or ""
    juego = {_clave(k): v for k, v in (alias or {}).items()}.get(_clave(juego), juego)
    extra = f" ({juego})" if juego and juego.lower() != "desconocido" else ""
    palabra = "vista" if vistas == 1 else "vistas"
    return f'- "{titulo}" — {vistas} {palabra} en su primera semana{extra}'


def rendimiento_del_canal(juego, datos, alias=None, hoy=None):
    """Los renglones de "como anduvieron". Vacio si no hay con que opinar.

    Con menos clips juzgables que los que pide PRODUCCION para dar un
    veredicto, no se muestra nada: tres ejemplos no son un patron.
    """
    from launcher import rendimiento as ren

    videos = (datos or {}).get("videos") or {}
    if not videos:
        return ""
    ranking = ren.ranking(videos, hoy=hoy, corte=(datos or {}).get("corte"))
    con_nota = [f for f in ranking
                if f["veredicto"].get("percentil") is not None]
    if len(con_nota) < ren.MINIMO_MUESTRA + 1:
        return ""

    buenos = con_nota[:CUANTOS_BUENOS]
    malos = [f for f in con_nota[-CUANTOS_MALOS:] if f not in buenos]
    ya = {f["id"] for f in buenos + malos}
    del_juego = [f for f in con_nota
                 if _mismo_juego(f.get("juego"), juego, alias)
                 and f["id"] not in ya][:CUANTOS_DEL_JUEGO]

    partes = [
        "CÓMO ANDUVIERON LOS TÍTULOS DE ESTE CANAL",
        "(vistas en la primera semana; dependen sobre todo del clip y no solo",
        "del título: usalos para entender qué estilo funciona acá, NO los copies)",
        "",
        "Los que mejor anduvieron:",
    ] + [_renglon(f, alias) for f in buenos] + [
        "",
        "Los que peor anduvieron:",
    ] + [_renglon(f, alias) for f in malos]
    if del_juego:
        partes += ["", f"Los que mejor anduvieron de {juego}:"]
        partes += [_renglon(f, alias) for f in del_juego]
    return "\n".join(partes)


def titulos_usados(juego, registros, alias=None):
    """Los titulos que ya se usaron, sin hashtags y sin repetir, del mas nuevo
    al mas viejo: primero los del juego del clip, despues el resto."""
    ordenados = sorted((r for r in registros or [] if r.get("titulo")),
                       key=lambda r: str(r.get("fecha") or ""), reverse=True)
    vistos, del_juego, otros = set(), [], []
    for r in ordenados:
        titulo = texto_del_titulo(r["titulo"])
        if not titulo or _clave(titulo) in vistos:
            continue
        vistos.add(_clave(titulo))
        if _mismo_juego(r.get("juego"), juego, alias):
            if len(del_juego) < CUANTOS_RECIENTES_DEL_JUEGO:
                del_juego.append(titulo)
        elif len(otros) < CUANTOS_RECIENTES:
            otros.append(titulo)
    return del_juego + otros


def armar(juego, datos=None, registros=None, alias=None, hoy=None):
    """El bloque entero para el prompt. Nunca revienta: sin datos, vacio.

    Un error aca no puede dejar un clip sin titulo: el SEO sigue sin memoria,
    como antes, y queda anotado en el log.
    """
    try:
        if datos is None:
            from pipeline import analitica
            datos = analitica.leer()
        if registros is None:
            registros = _leer_registros()
        if alias is None:
            alias = _alias()

        partes = []
        rendimiento = rendimiento_del_canal(juego, datos, alias, hoy)
        if rendimiento:
            partes.append(rendimiento)
        usados = titulos_usados(juego, registros, alias)
        if usados:
            partes.append(
                "TÍTULOS QUE YA USASTE EN ESTE CANAL\n"
                "(no repitas ninguno ni escribas uno casi igual: si el clip se "
                "parece, buscá otra cosa concreta que decir)\n"
                + "\n".join(f'- "{t}"' for t in usados))
        return "\n\n".join(partes)
    except Exception as e:
        logger.warning(f"No se pudo armar la memoria del canal: {e}")
        return ""


def _leer_registros():
    from shared.paths import STATS_FILE
    try:
        with open(STATS_FILE, encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, list) else []
    except Exception:
        return []


def _alias():
    try:
        from pipeline.config import GLOBAL_CONFIG
        return GLOBAL_CONFIG.get("alias_juegos") or {}
    except Exception:
        return {}
