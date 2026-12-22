# -*- coding: utf-8 -*-
"""Cuentas para la pestana PRODUCCION.

No inventa ni un dato: todo sale de `stats_log.json`, que el pipeline ya
escribe con un registro por video publicado (fecha, juego, categoria, fuente,
musica y como le fue en cada plataforma). Lo que queda es la constancia: la
tira de semanas y la racha.

Se separa del dibujo a proposito: asi las cuentas se pueden probar sin abrir
una ventana, que es donde de verdad se esconden los errores.
"""
import json
from collections import Counter
from datetime import datetime, timedelta

from shared.paths import STATS_FILE

FORMATO_FECHA = "%Y-%m-%d %H:%M"
# Cuantas semanas entran en la tira de constancia.
SEMANAS_TIRA = 26


def leer_registros(ruta=None):
    """Los registros del log, del mas viejo al mas nuevo. Nunca revienta."""
    destino = ruta or STATS_FILE
    try:
        with open(destino, encoding="utf-8") as f:
            datos = json.load(f)
    except Exception:
        return []
    if not isinstance(datos, list):
        return []
    return [r for r in datos if isinstance(r, dict)]


def _fecha(registro):
    try:
        return datetime.strptime(registro.get("fecha", ""), FORMATO_FECHA)
    except Exception:
        return None


def por_semana(registros=None, hoy=None, semanas=SEMANAS_TIRA):
    """Una barra por semana, de la mas vieja a la mas nueva.

    Devuelve `(lunes, cantidad)`. El lunes viaja con el dato porque la tira se
    puede tocar: sin el, la barra sabe cuanto mide pero no de que semana es.

    Semanas y no dias: a la escala de medio ano un dia es una columna de dos
    pixeles, y la pregunta que contesta esta tira —si mantuve el ritmo— se lee
    en la forma del conjunto, no en el dia suelto.
    """
    registros = leer_registros() if registros is None else registros
    hoy = (hoy or datetime.now()).date()

    cuenta = Counter()
    for r in registros:
        f = _fecha(r)
        if f:
            cuenta[f.date()] += 1

    # La ultima barra es la semana en curso, aunque este a medio llenar: es
    # justamente la que se quiere mirar.
    ultimo = hoy - timedelta(days=hoy.weekday())
    salida = []
    for i in range(semanas):
        lunes = ultimo - timedelta(weeks=semanas - 1 - i)
        total = sum(cuenta.get(lunes + timedelta(days=d), 0) for d in range(7))
        salida.append((lunes, total))
    return salida


def de_la_semana(lunes, registros=None):
    """Los siete dias de esa semana: `(fecha, cantidad)`, de lunes a domingo.

    Los dias en cero van igual: un hueco en la semana es informacion, y una
    lista que salteara los vacios mentiria sobre la forma de la semana.
    """
    registros = leer_registros() if registros is None else registros
    cuenta = Counter()
    for r in registros:
        f = _fecha(r)
        if f:
            cuenta[f.date()] += 1
    return [(lunes + timedelta(days=d), cuenta.get(lunes + timedelta(days=d), 0))
            for d in range(7)]


def racha(registros=None, hoy=None):
    """Dias seguidos publicando, contando hacia atras desde hoy o ayer.

    Se permite arrancar desde ayer para que la racha no se corte sola a las
    00:00 antes de haber subido el primero del dia.
    """
    registros = leer_registros() if registros is None else registros
    hoy = (hoy or datetime.now()).date()

    dias = {f.date() for f in (_fecha(r) for r in registros) if f}
    if not dias:
        return 0

    cursor = hoy if hoy in dias else hoy - timedelta(days=1)
    total = 0
    while cursor in dias:
        total += 1
        cursor -= timedelta(days=1)
    return total


