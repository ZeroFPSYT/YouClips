# -*- coding: utf-8 -*-
"""El juez: ¿sabe Gemini qué clip va a funcionar antes de publicarlo?

Fase 2, en prueba. Se le muestran a Gemini los Shorts que el usuario ya publicó
(directo desde YouTube, por su dirección pública) con el título con que
salieron, y se le pide una nota del 1 al 10 SIN decirle cómo les fue. Después
se compara esa nota con las vistas reales a los 7 días.

Si la nota acompaña a las vistas, el juez sirve para decidir entre dos
títulos o para avisar que un clip viene flojo. Si no, se descarta: mejor
saberlo con 93 videos que ya tienen resultado que confiar a ciegas.

Una llamada por video, con los modelos más baratos (orden_barato): el cupo
del mejor queda para los clips. El plan gratis tiene tope por minuto y por
día: se espera entre llamadas y, si se acaba el cupo, se corta y se sigue otro día
desde donde quedó (juez.json guarda las notas).
"""
import os
import json
import time
from datetime import datetime

from shared.paths import JUEZ_FILE
from pipeline import vision

ARCHIVO = JUEZ_FILE
VERSION = "2"      # 2: con los modelos baratos. Las notas de la 1 las puso
                   # otro modelo y no se mezclan: se vuelven a puntuar.
ESPERA_ENTRE_LLAMADAS = 7      # segundos: el plan gratis ronda 10 por minuto


def prompt_juez(titulo):
    return f"""Sos un analista de YouTube Shorts de videojuegos. Mirá este Short
tal como lo ve la gente, con su título:

TÍTULO: "{titulo}"

Sin saber cómo le fue, puntuá del 1 al 10 qué tanto creés que funciona:
- gancho: si los primeros 2 segundos hacen que alguien se quede
- claridad: si se entiende qué pasa sin contexto
- titulo: si el título da ganas de verlo y no engaña
- nota: tu predicción general de rendimiento

Respondé SOLO con JSON:
{{"gancho": 0, "claridad": 0, "titulo": 0, "nota": 0,
  "motivo": "una oración con lo que más pesa"}}"""


def leer(ruta=None):
    try:
        with open(ruta or ARCHIVO, encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except Exception:
        return {}


def guardar(datos, ruta=None):
    ruta = ruta or ARCHIVO
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=2, ensure_ascii=False)
    os.replace(tmp, ruta)


def pendientes(videos, datos):
    """Los videos publicados que el juez todavía no puntuó (esta versión)."""
    notas = (datos or {}).get("notas") or {}
    return [vid for vid in videos
            if (notas.get(vid) or {}).get("version") != VERSION]


def _numero(valor):
    try:
        return max(0.0, min(10.0, float(valor)))
    except (TypeError, ValueError):
        return None


def interpretar(texto):
    datos = vision.interpretar_json(texto)
    if not datos:
        return None
    nota = _numero(datos.get("nota"))
    if nota is None:
        return None
    return {"nota": nota,
            "gancho": _numero(datos.get("gancho")),
            "claridad": _numero(datos.get("claridad")),
            "titulo": _numero(datos.get("titulo")),
            "motivo": " ".join(str(datos.get("motivo") or "").split())}


def orden_barato(lista):
    """Los modelos para el juez: primero los Lite (los de más cupo diario),
    después los demás del más viejo al más nuevo, y nunca el primero de la
    lista, que es el que usa el bot para mirar los clips. El juez puede
    esperar a mañana; un clip, no."""
    if len(lista) <= 1:
        return list(lista)
    resto = lista[1:]
    lite = [m for m in resto if "lite" in m]
    return lite + [m for m in reversed(resto) if "lite" not in m]


def puntuar(video_id, titulo, keys, _post=None, _get=None):
    """La nota de un video publicado. Devuelve (resultado, error)."""
    cuerpo = {
        "contents": [{"role": "user", "parts": [
            {"fileData": {"fileUri": f"https://www.youtube.com/watch?v={video_id}"}},
            {"text": prompt_juez(titulo)},
        ]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }

    def leer(respuesta, modelo):
        resultado = interpretar(vision._texto_de(respuesta))
        return None if resultado is None else dict(resultado, modelo=modelo)

    resultado, errores = vision.pedir(keys, cuerpo, leer, orden=orden_barato,
                                      _post=_post, _get=_get)
    return (resultado, "") if resultado else (None, vision._motivo(errores))


def correr(videos, keys, ruta=None, maximo=None, al_avanzar=None,
           _puntuar=None, _dormir=None, ahora=None):
    """Puntúa lo que falta, guardando después de cada video.

    Corta si se acaba el cupo o no hay conexión: la próxima vez sigue desde
    ahí. `al_avanzar(hechos, total)` avisa el progreso. Devuelve un dict con
    hechos, quedan y, si cortó, por qué.
    """
    _puntuar = _puntuar or puntuar
    _dormir = _dormir if _dormir is not None else time.sleep
    datos = leer(ruta)
    datos.setdefault("notas", {})
    faltan = pendientes(videos, datos)
    if maximo is not None:
        faltan = faltan[:maximo]
    hechos, corte = 0, ""
    for i, vid in enumerate(faltan):
        if i:
            _dormir(ESPERA_ENTRE_LLAMADAS)
        resultado, error = _puntuar(vid, videos[vid].get("titulo", ""), keys)
        if resultado is None:
            if "sin cupo" in error or "conexión" in error or "no funciona" in error:
                corte = error
                break
            # Ese video no se pudo (privado, borrado, formato): se anota y sigue.
            datos["notas"][vid] = {"version": VERSION, "error": error}
        else:
            datos["notas"][vid] = dict(
                resultado, version=VERSION,
                fecha=(ahora or datetime.now()).strftime("%Y-%m-%d %H:%M"))
            hechos += 1
        guardar(datos, ruta)
        if al_avanzar:
            al_avanzar(hechos, len(faltan))
    return {"hechos": hechos, "quedan": len(pendientes(videos, datos)),
            "corte": corte}


# ----------------------------------------------------------- comparar

def _rangos(valores):
    """Rangos promedio (los empates comparten rango)."""
    orden = sorted(range(len(valores)), key=lambda i: valores[i])
    rangos = [0.0] * len(valores)
    i = 0
    while i < len(orden):
        j = i
        while j + 1 < len(orden) and valores[orden[j + 1]] == valores[orden[i]]:
            j += 1
        for k in range(i, j + 1):
            rangos[orden[k]] = (i + j) / 2.0 + 1
        i = j + 1
    return rangos


def spearman(xs, ys):
    """Correlación de Spearman, o None con menos de tres pares."""
    if len(xs) < 3:
        return None
    rx, ry = _rangos(xs), _rangos(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if not vx or not vy:
        return None
    return cov / (vx * vy) ** 0.5


def comparar(vistas, datos):
    """Qué tan bien predijo. `vistas` es {id: vistas a los 7 días}.

    Devuelve None si todavía hay muy pocos videos con nota y vistas.
    """
    # Solo las de esta versión: las viejas las puso otro modelo y mezclarlas
    # ensucia la comparación (AJUSTES decía "con 8 videos" usando esas).
    notas = {vid: n["nota"] for vid, n in ((datos or {}).get("notas") or {}).items()
             if "nota" in n and n.get("version") == VERSION and vid in vistas}
    if len(notas) < 8:
        return None
    ids = list(notas)
    rho = spearman([notas[i] for i in ids], [vistas[i] for i in ids])
    # De los que más le gustaron, cuántos estuvieron de verdad en la mitad
    # de arriba: más fácil de leer que un coeficiente.
    tope = max(3, len(ids) // 5)
    preferidos = sorted(ids, key=lambda i: notas[i], reverse=True)[:tope]
    mediana = sorted(vistas[i] for i in ids)[len(ids) // 2]
    aciertos = sum(1 for i in preferidos if vistas[i] >= mediana)
    return {"n": len(ids), "rho": rho, "preferidos": tope, "aciertos": aciertos}


def explicar(resultado):
    if not resultado:
        return ""
    rho = resultado["rho"]
    if rho is None:
        fuerza = "no se puede calcular"
    elif rho >= 0.5:
        fuerza = "acompaña bien a las vistas"
    elif rho >= 0.3:
        fuerza = "acompaña algo a las vistas"
    elif rho > -0.3:
        fuerza = "no tiene relación con las vistas"
    else:
        fuerza = "va al revés de las vistas"
    texto_rho = f"{rho:+.2f}".replace(".", ",") if rho is not None else "—"
    return (f"Con {resultado['n']} videos, la nota del juez {fuerza} "
            f"(Spearman {texto_rho}). De los {resultado['preferidos']} que más "
            f"le gustaron, {resultado['aciertos']} estuvieron en la mitad de "
            f"arriba de verdad.")
