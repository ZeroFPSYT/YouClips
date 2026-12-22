# -*- coding: utf-8 -*-
"""Como le fue a cada clip, comparado con los demas.

La cuenta que importa no es cuantas vistas tiene un clip: es cuantas tenia a
la misma edad que los otros. Un clip de marzo tuvo seis meses para juntar
vistas y uno de ayer tuvo un dia; ordenarlos por vistas crudas dice siempre
que lo viejo es mejor, y eso no es un dato, es un artefacto del calendario.

Asi que todo se compara a los `EDAD_DE_CORTE` dias de publicado: cuantas
vistas llevaba este clip en su primera semana contra cuantas llevaban los
tuyos en la suya. Es lo mismo que hace YouTube Studio y es la unica forma de
que la comparacion signifique algo.

Aca no se habla con ninguna API: esto recibe lo que `pipeline.analitica` ya
trajo y guardo. Por eso se puede probar entero sin credenciales y sin red.
"""
from datetime import datetime, timedelta
from functools import lru_cache

FORMATO_DIA = "%Y-%m-%d"

# A que edad se compara. Siete dias porque es cuando un Short ya mostro lo que
# iba a mostrar: despues sigue sumando, pero el orden entre clips casi no
# cambia, y esperar mas seria no poder decir nada del clip de anteayer.
EDAD_DE_CORTE = 7

# Cuantos clips comparables hacen falta para animarse a un veredicto. Con
# cinco, el percentil de uno se mueve veinte puntos porque subio otro: eso no
# es una medicion, es ruido con forma de numero.
MINIMO_MUESTRA = 8

# Los escalones, de mejor a peor. El texto va SIEMPRE, no solo el color: un
# estado que se dice nada mas con color no lo lee ni el que no distingue
# colores ni el que imprime la pantalla.
ESCALONES = (
    (80, "arriba", "stat_ok",
     "Superó el umbral. Seguí por acá."),
    (50, "bien", "stat_ok",
     "Le está yendo bien."),
    (20, "normal", "stat_info",
     "Anduvo normal."),
    (0, "flojo", "stat_warn",
     "Le fue flojo comparado con los tuyos."),
)


def _dia(texto):
    return _dia_de(str(texto)[:10])


@lru_cache(maxsize=8192)
def _dia_de(texto):
    """La fecha de un "AAAA-MM-DD", recordada.

    strptime es lento —consulta el idioma del sistema en cada llamada— y aca
    se piden las mismas pocas centenas de fechas una y otra vez. Sin memoria,
    armar el ranking de 110 clips hacia 1.2 millones de conversiones.
    """
    try:
        return datetime.strptime(texto, FORMATO_DIA).date()
    except Exception:
        return None


# Cuantos dias de atraso tienen los datos de YouTube Analytics. El mismo
# numero que usa pipeline.analitica para pedirlos; se repite aca en vez de
# importarlo para que las cuentas no dependan de la capa que habla con la red.
DIAS_DE_ATRASO = 3


def arranque(video):
    """El primer dia del clip en el calendario de las vistas.

    NO es siempre la fecha de publicacion. YouTube anota la publicacion en
    hora UTC y cuenta las vistas por dia en otra zona horaria: un clip subido
    de noche tiene su primer dia —casi siempre el mas fuerte— anotado un dia
    ANTES de su "publicacion". En el canal del usuario pasaba en 84 de 93 clips y
    era el 46% de todas las vistas. Contar desde la fecha de publicacion se
    salteaba justo ese dia: el clip mas visto del canal, 1566 vistas, quedaba
    contado con 103 y en el puesto 44 de 93.

    Un clip no puede tener vistas antes de existir, asi que si el dia anterior
    tiene vistas, el clip arranco ahi. Mas de un dia no se corre nunca: la
    diferencia entre zonas horarias no llega a un dia entero.
    """
    publicado = _dia(video.get("publicado"))
    if publicado is None:
        return None
    serie = video.get("por_dia") or {}
    anterior = publicado - timedelta(days=1)
    if int(serie.get(anterior.strftime(FORMATO_DIA)) or 0) > 0:
        return anterior
    return publicado


def _corte(hoy=None, corte=None):
    """El ultimo dia con datos de YouTube. El del archivo si se sabe."""
    if corte is not None:
        return corte if not isinstance(corte, str) else _dia(corte)
    return (hoy or datetime.now()).date() - timedelta(days=DIAS_DE_ATRASO)


def dias_con_datos(video, hoy=None, corte=None):
    """Cuantos dias de la vida del clip ya estan en los datos. None si no se
    sabe cuando arranco.

    No es la edad. Los datos llegan con dias de atraso: un clip subido hace
    ocho dias tiene seis dias de datos, no ocho. Juzgarlo como si tuviera su
    semana completa lo hundia al fondo por una razon que no es el clip.
    """
    inicio = arranque(video)
    if inicio is None:
        return None
    ultimo = _corte(hoy, corte)
    if ultimo is None:
        return None
    return (ultimo - inicio).days + 1


def vistas_a_los(video, dias=EDAD_DE_CORTE):
    """Las vistas que llevaba en sus primeros `dias` dias.

    Sale de la serie diaria. Sin serie no se puede saber —el total de hoy no
    dice cuanto tenia entonces— y devuelve None en vez de inventar un numero.
    """
    inicio = arranque(video)
    serie = video.get("por_dia") or {}
    if inicio is None or not serie:
        return None
    # Se buscan los `dias` dias que importan en vez de recorrer la serie
    # entera: un clip viejo trae cuatrocientos dias de historia, y convertir
    # cada uno a fecha para quedarse con siete era la mitad del costo.
    total = 0
    for i in range(dias):
        clave = (inicio + timedelta(days=i)).strftime(FORMATO_DIA)
        total += int(serie.get(clave) or 0)
    return total


def comparables(videos, dias=EDAD_DE_CORTE, hoy=None, corte=None):
    """Los clips que ya vivieron lo suficiente como para entrar en la cuenta.

    Uno de anteayer no se puede meter en la muestra: su primera semana todavia
    no termino, y contarlo como si hubiera terminado lo hunde al fondo del
    ranking por una razon que no tiene nada que ver con el clip.
    """
    salida = {}
    for clave, v in videos.items():
        if (dias_con_datos(v, hoy, corte) or 0) < dias:
            continue
        valor = vistas_a_los(v, dias)
        if valor is not None:
            salida[clave] = valor
    return salida


def percentil(valor, muestra):
    """Que porcentaje de la muestra quedo por debajo de este valor.

    Se cuenta la mitad de los empates para cada lado, que es la definicion
    habitual: si todos los clips tienen las mismas vistas, todos quedan en 50
    y no uno en 100 y el resto en 0.
    """
    if not muestra:
        return None
    debajo = sum(1 for v in muestra if v < valor)
    iguales = sum(1 for v in muestra if v == valor)
    return round(100.0 * (debajo + iguales / 2.0) / len(muestra), 1)


def veredicto(clave, videos, dias=EDAD_DE_CORTE, hoy=None, muestra=None,
              corte=None):
    """Como le fue a ese clip, en palabras.

    Devuelve siempre un dict con `texto`: no hay caso en que el tablero se
    quede mudo. Lo que cambia es si ademas hay `percentil` o no.
    """
    video = videos.get(clave)
    if video is None:
        return {"clave": "sin_datos", "estado": "text_secondary",
                "texto": "Sin datos de YouTube.", "percentil": None}

    dias_vividos = dias_con_datos(video, hoy, corte)
    if dias_vividos is None:
        return {"clave": "sin_fecha", "estado": "text_secondary",
                "texto": "No sé cuándo se publicó.", "percentil": None}
    if dias_vividos < dias:
        # Los que faltan incluyen el atraso de YouTube: es cuanto hay que
        # esperar de verdad, no cuantos dias le faltan al clip para cumplir.
        # Puede ser mas que `dias`: uno subido ayer todavia no tiene ningun
        # dia de datos, y hay que esperar los siete mas el atraso.
        faltan = dias - dias_vividos
        return {"clave": "pronto", "estado": "stat_info", "percentil": None,
                "texto": (f"Todavía es pronto: se compara con {dias} días de "
                          f"datos (faltan {faltan}).")}

    # `muestra` llega hecha cuando se juzga a todos de una (el ranking):
    # recalcularla para cada clip es la misma cuenta ciento diez veces.
    if muestra is None:
        muestra = comparables(videos, dias, hoy, corte)
    # El clip no se compara contra si mismo: con pocos clips, incluirse
    # empuja el propio percentil hacia arriba.
    otros = [v for c, v in muestra.items() if c != clave]
    if len(otros) < MINIMO_MUESTRA:
        return {"clave": "poca_muestra", "estado": "text_secondary",
                "percentil": None,
                "texto": (f"Hacen falta al menos {MINIMO_MUESTRA + 1} clips "
                          f"con una semana cumplida para poder comparar.")}

    mio = muestra.get(clave)
    if mio is None:
        return {"clave": "sin_serie", "estado": "text_secondary",
                "texto": "Sin datos diarios para comparar.", "percentil": None}

    p = percentil(mio, otros)
    for corte, nombre, estado, texto in ESCALONES:
        if p >= corte:
            return {"clave": nombre, "estado": estado, "texto": texto,
                    "percentil": p, "vistas_al_corte": mio}
    return {"clave": "flojo", "estado": "stat_warn", "texto": ESCALONES[-1][3],
            "percentil": p, "vistas_al_corte": mio}


def ranking(videos, dias=EDAD_DE_CORTE, hoy=None, corte=None):
    """Los clips ordenados por como les fue, del mejor al peor.

    Los que todavia no cumplieron la edad van al final y sin puesto: no se los
    puede ordenar contra los demas sin mentir.
    """
    muestra = comparables(videos, dias, hoy, corte)
    con_nota, sin_nota = [], []
    for clave, v in videos.items():
        fila = dict(v)
        fila["id"] = clave
        fila["veredicto"] = veredicto(clave, videos, dias, hoy, muestra,
                                      corte)
        if clave in muestra and fila["veredicto"]["percentil"] is not None:
            fila["vistas_al_corte"] = muestra[clave]
            con_nota.append(fila)
        else:
            sin_nota.append(fila)
    con_nota.sort(key=lambda f: f["veredicto"]["percentil"], reverse=True)
    sin_nota.sort(key=lambda f: str(f.get("publicado") or ""), reverse=True)
    return con_nota + sin_nota


def por_grupo(videos, campo, dias=EDAD_DE_CORTE, hoy=None, minimo=3,
              corte=None, alias=None):
    """Como le va a cada juego o categoria, por la MEDIANA de sus clips.

    Mediana y no promedio: un solo clip que explota le levanta el promedio a
    todo un juego y te hace creer que ese juego rinde, cuando lo que rindio
    fue ese clip. La mediana no se deja arrastrar por un caso.

    Los grupos con menos de `minimo` clips quedan afuera: con uno o dos, la
    mediana es el clip mismo.

    Los nombres se juntan sin mirar mayusculas —"battlefield" y "Battlefield"
    son el mismo juego— y pasando por `alias`: cuando el usuario acepta el nombre
    oficial de un juego mal tipeado, "palword" queda como alias de "Palworld"
    y los clips viejos se cuentan con los nuevos en vez de partir el juego en
    dos grupos chicos que no llegan al minimo.
    """
    alias = {" ".join(str(k).lower().split()): v
             for k, v in (alias or {}).items()}
    muestra = comparables(videos, dias, hoy, corte)
    otros_por_clave = {c: [v for c2, v in muestra.items() if c2 != c]
                       for c in muestra}

    grupos, nombres = {}, {}
    for clave, valor in muestra.items():
        nombre = (videos[clave].get(campo) or "").strip() or "Sin dato"
        nombre = alias.get(" ".join(nombre.lower().split()), nombre)
        llave = " ".join(nombre.lower().split())
        p = percentil(valor, otros_por_clave[clave])
        if p is not None:
            grupos.setdefault(llave, []).append(p)
            nombres.setdefault(llave, []).append(nombre)

    salida = []
    for llave, valores in grupos.items():
        if len(valores) < minimo:
            continue
        # Se muestra como se escribio mas veces.
        escritos = nombres[llave]
        nombre = max(set(escritos), key=escritos.count)
        salida.append({"nombre": nombre, "clips": len(valores),
                       "mediana": mediana(valores)})
    salida.sort(key=lambda g: g["mediana"], reverse=True)
    return salida


def mediana(valores):
    if not valores:
        return None
    orden = sorted(valores)
    medio = len(orden) // 2
    if len(orden) % 2:
        return round(orden[medio], 1)
    return round((orden[medio - 1] + orden[medio]) / 2.0, 1)


def resumen(videos, dias=EDAD_DE_CORTE, hoy=None, corte=None):
    """Los numeros de arriba del tablero, ya en su forma final."""
    totales = {"vistas": 0, "likes": 0, "comentarios": 0}
    for v in videos.values():
        for campo in totales:
            totales[campo] += int(v.get(campo) or 0)

    muestra = comparables(videos, dias, hoy, corte)
    mejor = None
    if muestra:
        clave = max(muestra, key=muestra.get)
        mejor = {"id": clave, "titulo": videos[clave].get("titulo", ""),
                 "vistas": muestra[clave]}

    retenciones = [float(v["retencion"]) for v in videos.values()
                   if v.get("retencion") is not None]
    return {
        "clips": len(videos),
        "vistas": totales["vistas"],
        "likes": totales["likes"],
        "comentarios": totales["comentarios"],
        "vistas_por_clip": round(totales["vistas"] / len(videos)) if videos else 0,
        "retencion": (round(sum(retenciones) / len(retenciones), 3)
                      if retenciones else None),
        "mejor": mejor,
        "comparables": len(muestra),
    }


def vistas_por_dia(video, dias=EDAD_DE_CORTE):
    """Las vistas de cada uno de sus primeros dias, en orden.

    Devuelve una lista de largo `dias`, con cero en los dias que YouTube no
    reporto. Cero y no None porque un dia sin vistas es un dato: el clip
    existia y no lo vio nadie.
    """
    inicio = arranque(video)
    serie = video.get("por_dia") or {}
    if inicio is None or not serie:
        return []
    return [int(serie.get((inicio + timedelta(days=i)).strftime(FORMATO_DIA),
                          0) or 0) for i in range(dias)]


def curva(clave, videos, dias=EDAD_DE_CORTE, hoy=None, corte=None):
    """Su primera semana contra la mediana de las de los demas, dia por dia.

    Es lo que convierte "le fue mejor que al 80%" en algo que se ve. La
    mediana se arma con los clips que ya cumplieron la edad —los demas
    todavia estan a mitad de camino y la hundirian— y sin el clip mismo, por
    lo mismo que no se compara contra si mismo en el percentil.
    """
    video = videos.get(clave)
    if video is None:
        return {"mio": [], "mediana": []}

    mio = vistas_por_dia(video, dias)
    series = []
    for c, v in videos.items():
        if c == clave or (dias_con_datos(v, hoy, corte) or 0) < dias:
            continue
        otra = vistas_por_dia(v, dias)
        if otra:
            series.append(otra)

    med = []
    for i in range(dias):
        valores = [s[i] for s in series if i < len(s)]
        med.append(mediana(valores) or 0)
    return {"mio": mio, "mediana": med if series else []}


def frase_comparacion(ver):
    """El percentil dicho para el lado que corresponde.

    "Le fue mejor que al 0% de tus clips" es cierto y no lo dice nadie: a un
    clip que anduvo mal se le dice por debajo de cuantos quedo. La misma cifra
    contada al derecho en vez de al reves.
    """
    p = (ver or {}).get("percentil")
    if p is None:
        return ""
    if p >= 50:
        return f"Le fue mejor que al {p:.0f}% de tus clips a la misma edad."
    return f"Quedó por debajo del {100 - p:.0f}% de tus clips a la misma edad."
