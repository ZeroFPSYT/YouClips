# -*- coding: utf-8 -*-
"""Generacion de metadatos SEO: con la IA elegida en AJUSTES → IA, o con
Groq, que es la de siempre (pipeline/ia/usos.py).

El texto de los prompts vive en prompts.py para poder editarlo sin tocar esta
logica. El resto es identico al seo_brain.py original.
"""
import requests
import json
import re
import logging

from shared import diagnostico

from pipeline.seo.prompts import (
    MODELOS_GROQ, GROQ_URL, VERSION_PROMPT, prompt_metadatos,
    prompt_titulo_alternativo,
)
from pipeline.seo import memoria as memoria_del_canal
from pipeline.seo import tendencias
from pipeline.seo import plataformas as conocimiento
from pipeline.seo import juego as reglas_juego

# Modelos que ya sabemos que no existen: no se reintentan en esta sesion.
_MODELOS_CAIDOS = set()

# Quien contesto la ultima vez, y que codigos dieron los que no. Sirve para
# decir en la consola con que modelo salio el titulo, o por que no salio.
ULTIMA = {"modelo": "", "key": 0, "errores": [], "ia": "Groq"}

# Los modelos que razonan en voz alta (Qwen) pueden mandar el razonamiento
# pegado a la respuesta. Si ahi adentro hay una llave, el JSON no se lee.
_PENSAMIENTO = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _modelos_disponibles():
    """Modelos a probar, en orden, salteando los que ya fallaron."""
    try:
        from pipeline.config import GLOBAL_CONFIG
        lista = GLOBAL_CONFIG.get("modelos_groq") or MODELOS_GROQ
    except Exception:
        lista = MODELOS_GROQ
    vivos = [m for m in lista if m not in _MODELOS_CAIDOS]
    return vivos or list(lista)


def _pedir_a_groq(prompt, api_keys, modelos=None):
    """Manda el prompt a Groq rotando keys antes que modelos.

    Primero el mejor modelo con TODAS las keys; recien si todas estan sin
    cupo se baja al siguiente. Antes era al reves: con la primera key sin
    cupo se pasaba a un modelo peor aunque la segunda key estuviera libre, y
    el titulo salia de menos calidad sin que nadie se enterara.

    Devuelve el texto de la respuesta, o None si fallaron todas las
    combinaciones. Un modelo que responde 404 se marca como caido y una key
    rechazada (401/403) no se vuelve a usar en esta llamada.
    """
    keys_malas = set()
    ULTIMA.update(modelo="", key=0, errores=[], ia="Groq")
    for modelo in (modelos or _modelos_disponibles()):
        for i, key in enumerate(api_keys):
            if key in keys_malas:
                continue
            try:
                res = requests.post(
                    GROQ_URL,
                    headers={"Authorization": f"Bearer {key}"},
                    json={"model": modelo,
                          "messages": [{"role": "user", "content": prompt}]},
                    timeout=60,
                )
                if res.status_code == 200:
                    texto = res.json()['choices'][0]['message']['content'] or ""
                    ULTIMA.update(modelo=modelo, key=i + 1)
                    return _PENSAMIENTO.sub("", texto).strip()

                ULTIMA["errores"].append(res.status_code)
                if res.status_code == 404 or "model_not_found" in res.text:
                    logger.warning(
                        f"El modelo '{modelo}' ya no existe en Groq. "
                        f"Probando el siguiente.")
                    _MODELOS_CAIDOS.add(modelo)
                    break

                if res.status_code in (401, 403):
                    keys_malas.add(key)
                logger.warning(
                    f"Groq key {i+1} con '{modelo}' respondio "
                    f"{res.status_code}: {res.text[:200]}")
            except Exception as e:
                ULTIMA["errores"].append("red")
                logger.error(f"Error llamando a Groq con key {i+1}: {e}")
                continue

    if len(_MODELOS_CAIDOS) >= len(MODELOS_GROQ):
        logger.error(
            "Ningun modelo de la lista existe en Groq. Revisa los nombres "
            "actuales en https://console.groq.com/docs/models y actualizalos "
            "en pipeline/seo/prompts.py o en config.json (clave modelos_groq).")
    return None

logger = logging.getLogger("clipbot")


def pedir_texto(prompt, api_keys, uso="titulos", config=None):
    """El pedido de texto de cada clip: a la IA elegida para ese uso
    (AJUSTES → IA) y, si no hay o falla con el respaldo prendido, a Groq.

    En la consola no se nombra a la IA; en el registro, sí."""
    from pipeline.ia import usos
    eleccion = usos.elegido(uso, config)
    if eleccion:
        quien = usos.nombre(eleccion)
        try:
            texto = usos.pedir(eleccion, prompt)
            ULTIMA.update(modelo=eleccion["modelo"], key=0, errores=[], ia=quien)
            return texto
        except Exception as e:
            diagnostico.anotar(f"{quien} ({eleccion['modelo']}) no contestó: {e}")
            if not usos.respaldo(config):
                ULTIMA.update(modelo="", key=0, errores=[getattr(e, "codigo", "red")],
                              ia=quien)
                print(f"⚠️ La IA elegida no contestó ({usos.motivo(e)}).")
                return None
            print(f"⚠️ La IA elegida no contestó ({usos.motivo(e)}): sigo con la de siempre.")
    if not api_keys:
        return None
    return _pedir_a_groq(prompt, api_keys)


def motivo_del_fallo(errores=None):
    """Por que no contesto nadie, en criollo y sin nombrar a la IA: el
    detalle queda en youclips.log."""
    errores = ULTIMA["errores"] if errores is None else errores
    return diagnostico.motivo(errores, ULTIMA.get("ia") or "Groq")


def pedir_con_el_mejor(prompt, api_keys, esperas=(30, 60, 90), dormir=None):
    """Solo el mejor modelo, con todas las keys; si estan sin cupo, espera.

    Para lo que no apura y si importa que salga bien, como el resumen de la
    busqueda semanal: bajar a un modelo peor es peor que esperar un minuto.
    Devuelve (texto, motivo): texto None si no se pudo, y motivo dice por que.
    """
    import time
    dormir = dormir or time.sleep
    mejor = _modelos_disponibles()[:1]
    for espera in (0,) + tuple(esperas):
        if espera:
            dormir(espera)
        texto = _pedir_a_groq(prompt, api_keys, modelos=mejor)
        if texto:
            return texto, ""
        # Sin cupo se espera; lo demas no se arregla esperando.
        if 429 not in ULTIMA["errores"] or 413 in ULTIMA["errores"]:
            break
    return None, motivo_del_fallo()

def generar_metadatos(texto, juego, categoria, api_keys, usar_ia=True,
                      generar_alternativo=False, vision=""):
    # 1. Estructura Base (Fallback seguro por si falla la IA)
    meta = {
        "TITULO_YT": f"Clip de {juego}",
        "TITULO_TT": f"Momentazo en {juego}",
        "DESC_TT": f"Increíble clip de {juego}",
        "TAGS_TT": ""
    }

    from pipeline.ia import usos
    elegida = usos.elegido("titulos")
    if not usar_ia or (not api_keys and not elegida):
        if usar_ia:
            print(f"⚠️ Títulos genéricos: {diagnostico.motivo([])}.")
        return _limpieza_final(meta, juego)

    # 2. Prompt Optimizado (Senior + Contexto Dinamico) -> ver prompts.py,
    # con lo que el canal ya sabe de si mismo -> ver memoria.py.
    memoria = memoria_del_canal.armar(juego)
    # Y qué títulos andan hoy en YouTube para este juego (pipeline/seo/
    # tendencias.py): una búsqueda por juego por día.
    de_youtube = ""
    try:
        from pipeline.config import GLOBAL_CONFIG
        if GLOBAL_CONFIG.get("seo_tendencias", True):
            de_youtube = tendencias.bloque(juego, tendencias.titulos(juego))
    except Exception as e:
        logger.warning(f"No se pudieron leer los títulos de YouTube: {e}")
    if de_youtube:
        memoria = f"{memoria}\n\n{de_youtube}" if memoria else de_youtube
    # Y lo que el usuario aprobo sobre como funcionan hoy las plataformas: solo lo
    # aprobado, nunca la propuesta pendiente.
    try:
        datos_plataformas = conocimiento.leer()
        plataformas = conocimiento.bloque_para_prompt(datos_plataformas)
    except Exception as e:
        logger.warning(f"No se pudo leer lo aprobado de las plataformas: {e}")
        datos_plataformas, plataformas = {}, ""
    prompt = prompt_metadatos(texto, juego, categoria, memoria, plataformas,
                              vision)

    # 3. Llamada a la IA: la elegida o Groq (rotación de keys y de modelos)
    content = pedir_texto(prompt, api_keys)
    if content:
        json_match = re.search(r'\{.*\}', content, re.DOTALL)
        if json_match:
            try:
                data = json.loads(json_match.group(0))
                meta.update(data)
                # Que version lo escribio. Solo cuando el modelo escribio de
                # verdad: un titulo generico ("Clip de X") no es de ninguna
                # version y no puede contar a favor ni en contra de un prompt.
                # Sin memoria —todavia no hay analitica— el prompt 2 es el 1.
                version = VERSION_PROMPT if memoria else "1"
                # Con el conocimiento de plataformas, tambien que version de
                # lo aprobado: "2+p2026-09-26". Cada aprobacion cambia lo que
                # el modelo sabe, y tiene que poder separarse al comparar.
                if plataformas:
                    version += "+p" + conocimiento.version_vigente(datos_plataformas)
                # Y si el modelo supo lo que se ve en el clip, no solo lo que
                # se dice: se tiene que poder comparar con y sin.
                if vision:
                    version += "+v"
                # Y si vio los títulos que andan hoy en YouTube.
                if de_youtube:
                    version += "+t"
                meta["VERSION_SEO"] = version
                meta["MODELO_SEO"] = ULTIMA["modelo"]
            except Exception as e:
                diagnostico.anotar(f"{ULTIMA['ia']} ({ULTIMA['modelo']}): JSON que no se lee "
                                   f"({e}): {content[:300]}")
                print("⚠️ Títulos genéricos: la respuesta vino sin el formato pedido.")
        else:
            diagnostico.anotar(f"{ULTIMA['ia']} ({ULTIMA['modelo']}): sin JSON: {content[:300]}")
            print("⚠️ Títulos genéricos: la respuesta vino sin el formato pedido.")
    else:
        print(f"⚠️ Títulos genéricos: {motivo_del_fallo()}.")

    meta = _limpieza_final(meta, juego)
    if meta.get("MODELO_SEO"):
        # En la consola, el título; con qué modelo salió, en el registro.
        diagnostico.anotar(f"Título escrito por {ULTIMA['ia']} ({meta['MODELO_SEO']}"
                           + (f", key {ULTIMA['key']})" if ULTIMA["key"] else ")"))
        print(f"✍️ Título: {meta['TITULO_YT']}")
    
    # 4. A/B Testing — Generar título alternativo
    if generar_alternativo and (api_keys or elegida):
        alt = _generar_titulo_alternativo(texto, juego, categoria, meta, api_keys,
                                          vision)
        if alt:
            meta["ALT_TITULO_YT"] = alt.get("TITULO_YT", "")
            meta["ALT_TITULO_TT"] = alt.get("TITULO_TT", "")
    
    return meta

def _generar_titulo_alternativo(texto, juego, categoria, meta_original, api_keys,
                                vision=""):
    """Genera un titulo alternativo con enfoque distinto al original."""
    prompt = prompt_titulo_alternativo(texto, juego, categoria, meta_original,
                                       vision)

    content = pedir_texto(prompt, api_keys)
    if not content:
        return None
    json_match = re.search(r'\{.*\}', content, re.DOTALL)
    if not json_match:
        return None
    try:
        alt = json.loads(json_match.group(0))
    except Exception:
        return None
    for campo in ("TITULO_YT", "TITULO_TT"):
        alt[campo], _ = reglas_juego.corregir_entrega(
            reglas_juego.texto_seguro(alt.get(campo, "")), juego)
    alt["TITULO_YT"] = reglas_juego.titulo_youtube(alt.get("TITULO_YT", ""), juego)
    diagnostico.anotar(f"Título alternativo escrito por {ULTIMA['ia']} ({ULTIMA['modelo']})")
    print(f"✍️ Título alternativo: {alt['TITULO_YT']}")
    return alt


# Cuantos tags lleva TikTok como mucho: los cuatro fijos y hasta cuatro del
# modelo. Con mas, los ultimos son relleno ("#epic", "#roof").
MAXIMO_TAGS_TT = 8
# Hashtags que son de YouTube y en TikTok no dicen nada.
SOLO_YOUTUBE = {"#shorts", "#youtubeshorts", "#short", "#ytshorts"}


def _juegos_conocidos():
    """Los juegos de las listas del usuario: los unicos que se sabe que son juegos."""
    try:
        from pipeline.config import GLOBAL_CONFIG
        return (list(GLOBAL_CONFIG.get("juegos_shooter", []))
                + list(GLOBAL_CONFIG.get("juegos_aventura", [])))
    except Exception:
        return []


def _limpieza_final(meta, juego, conocidos=None):
    """Lo que devolvio el modelo, con el juego que se fijo y ningun otro.

    Tres cosas que el modelo hacia por su cuenta y que aca se deshacen:
      · Nombrar otra entrega de la saga ("Resident Evil 4" en un clip del 9).
      · Escribir sus propios hashtags en el titulo, a veces con espacios que
        los parten ("#Day Gane").
      · Meter en los tags de TikTok el hashtag de otro juego.
    """
    conocidos = _juegos_conocidos() if conocidos is None else conocidos

    # Antes que nada: ni enlaces ni menciones en lo que se va a publicar.
    for campo in ("TITULO_YT", "TITULO_TT", "DESC_TT", "ALT_TITULO_YT", "ALT_TITULO_TT"):
        if campo in meta:
            meta[campo] = reglas_juego.texto_seguro(meta[campo])

    for campo in ("TITULO_YT", "TITULO_TT", "DESC_TT"):
        texto, cambio = reglas_juego.corregir_entrega(meta.get(campo, ""), juego)
        if cambio:
            logger.warning(f"El modelo nombró otra entrega en {campo}; "
                           f"corregido a {juego}.")
        meta[campo] = texto

    # YouTube: el texto del modelo y los hashtags del programa.
    meta["TITULO_YT"] = reglas_juego.titulo_youtube(meta["TITULO_YT"], juego)

    # TikTok publica "titulo | descripcion tags": los hashtags que el modelo
    # mete en la descripcion salian repetidos al lado de los tags. Se pasan a
    # los tags y la descripcion queda solo con texto.
    desc = str(meta.get("DESC_TT", ""))
    en_desc = re.findall(r"#\w+", desc)
    meta["DESC_TT"] = " ".join(re.sub(r"#\w+", " ", desc).split())

    # TikTok: los tags base primero, despues los del modelo, todos en
    # minusculas (las plataformas no distinguen, y mezclados se veia
    # #codmw4warzone al lado de #CODMW4), sin repetidos, sin los de otros
    # juegos y sin los que son un pedazo del hashtag del juego.
    propio = reglas_juego.hashtag_de(juego).lower()
    tags_base = ["#gaming", "#fyp", "#viral", propio]
    # Los de la descripcion primero: ahi el modelo pone los concretos
    # (#warzone) y en los tags el relleno (#epic), y el tope corta por atras.
    del_modelo = [t.lower() for t in en_desc + str(meta.get("TAGS_TT", "")).split()
                  if t.startswith("#") and len(t) > 2]
    del_modelo = [t for t in del_modelo
                  if t not in SOLO_YOUTUBE and not (t != propio and t in propio)]
    vistos, final = set(), []
    for tag in reglas_juego.filtrar_tags(tags_base + del_modelo, juego, conocidos):
        if tag not in vistos:
            vistos.add(tag)
            final.append(tag)
    meta["TAGS_TT"] = " ".join(final[:MAXIMO_TAGS_TT])
    return meta
