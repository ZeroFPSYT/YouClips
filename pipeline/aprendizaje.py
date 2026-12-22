# -*- coding: utf-8 -*-
"""Aprender qué ediciones funcionan: paso 1, juntar los datos.

Decisión del usuario (06/10): los 👍/👎 del preview existen para esto. Al subir
cada clip, queda en stats_log.json un resumen de lo que se le editó y lo
que el usuario dijo de cada edición; PRODUCCIÓN (pipeline/analitica.py) lo cruza
con las vistas y la retención de YouTube. Con unos 30 videos se puede ver
qué funciona (paso 2) y proponer ajustes que el usuario apruebe (paso 3). Nada se
cambia solo.

Sin interfaz: todo se puede probar con datos de mentira.
"""


def resumen(info):
    """Lo editado en un clip, en pocos números, a partir de su RENDER_INFO.
    {} si el clip no pasó por el editor."""
    ed = (info or {}).get("edicion") or {}
    if not ed:
        return {}
    original = float(ed.get("duracion_original") or 0)
    cortado = sum(float(c.get("hasta", 0)) - float(c.get("desde", 0))
                  for c in ed.get("recorte") or [])
    gancho = ed.get("gancho") or {}
    largo_gancho = (float(gancho.get("hasta", 0)) - float(gancho.get("desde", 0))
                    if gancho else 0.0)
    ending = ed.get("ending") or {}
    memes = ed.get("memes") or []
    multi = (info or {}).get("multiclips") or {}
    return {
        "duracion_original": round(original, 1),
        "duracion_final": round(original - cortado + largo_gancho
                                + float(ending.get("duracion") or 0), 1),
        "recorte_pct": round(100 * cortado / original) if original else 0,
        "cortes": len(ed.get("recorte") or []),
        "gancho": round(largo_gancho, 1),
        "musica": ((ed.get("musica") or {}).get("estilo") or "")
        if ed.get("musica_archivo") else "",
        "memes_frase": sum(1 for m in memes if not m.get("sugerido")),
        "memes_sugeridos": sum(1 for m in memes if m.get("sugerido")),
        "subtitulos_corregidos": len(ed.get("subtitulos") or []),
        "ending": bool(ending),
        "multiclips": len(multi.get("clips") or []),
    }


def juicios(clip, ruta=None):
    """{tipo: True/False} de los 👍/👎 que el usuario dio en el preview de `clip`
    (el nombre del archivo)."""
    from pipeline import sombra
    datos = sombra.leer(ruta)
    return {tipo: bool(por_clip[clip].get("bien"))
            for tipo, por_clip in datos.items()
            if isinstance(por_clip, dict) and isinstance(por_clip.get(clip), dict)}
