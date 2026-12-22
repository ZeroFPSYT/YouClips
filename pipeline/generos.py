# -*- coding: utf-8 -*-
"""Géneros de juego: reemplazan a las categorías Shooter / Aventura / Charla.

Las categorías se inventaron para que el bot eligiera la música. Desde la
fase 3 la música la decide el tipo de clip (pipeline/edicion.py), así que lo
único que queda es saber **qué clase de juego es**, con los géneros de
siempre. Sirve para el SEO (un título de terror no se escribe como uno de
shooter), para un hashtag más, para ordenar «¿Es otro juego?» en el preview
y, si Gemini no pudo mirar el clip, para la música de reserva.

Compatibilidad: las estadísticas siguen usando la categoría. Por eso cada
género tiene su categoría equivalente (`categoria_de`), y las listas
`juegos_shooter` / `juegos_aventura` del config se siguen escribiendo.
"""
GENEROS = ("Shooter", "Battle royale", "Acción/Aventura", "Terror", "RPG",
           "Supervivencia", "Mundo abierto", "Party", "Deportes", "Carreras",
           "Pelea", "Estrategia", "Simulación", "Otro")

# Las categorías de antes → el género más cercano.
DE_CATEGORIA = {"Shooter": "Shooter", "Aventura": "Acción/Aventura", "Charla": "Otro"}

# Con estos, si Gemini no pudo mirar el clip, va música intensa; con el
# resto, nada.
CON_MUSICA_INTENSA = ("Shooter", "Battle royale")

HASHTAGS = {
    "Shooter": "#fps", "Battle royale": "#battleroyale", "Acción/Aventura": "#aventura",
    "Terror": "#terror", "RPG": "#rpg", "Supervivencia": "#supervivencia",
    "Mundo abierto": "#mundoabierto", "Party": "#partygame", "Deportes": "#deportes",
    "Carreras": "#carreras", "Pelea": "#pelea", "Estrategia": "#estrategia",
    "Simulación": "#simulacion",
}


def normalizar(genero):
    """El género como está en GENEROS, aceptando una categoría vieja, otra
    capitalización o algo desconocido (→ "Otro")."""
    texto = str(genero or "").strip()
    if texto in DE_CATEGORIA:
        return DE_CATEGORIA[texto]
    for g in GENEROS:
        if g.lower() == texto.lower():
            return g
    return "Otro"


def categoria_de(genero):
    """La categoría vieja equivalente (para el launcher viejo y las
    estadísticas): Shooter, Aventura o Charla."""
    genero = normalizar(genero)
    if genero in CON_MUSICA_INTENSA:
        return "Shooter"
    if genero == "Otro":
        return "Charla"
    return "Aventura"


def de_la_libreria(juego, cfg):
    """El género que ese juego tiene guardado, o "" si no está.

    Primero el mapa nuevo (`generos_juegos`); si no, las listas de antes.
    """
    juego_l = str(juego or "").strip().lower()
    if not juego_l:
        return ""
    for nombre, genero in ((cfg or {}).get("generos_juegos") or {}).items():
        if str(nombre).lower() == juego_l:
            return normalizar(genero)
    for lista, genero in (("juegos_shooter", "Shooter"), ("juegos_aventura", "Acción/Aventura")):
        if juego_l in {str(g).lower() for g in (cfg or {}).get(lista, []) or []}:
            return genero
    return ""


def guardar(juego, genero, cfg):
    """Anota el género del juego en el config (en memoria; guardarlo es de
    quien llama) y lo deja solo en la lista vieja que corresponde."""
    juego = str(juego or "").strip()
    if not juego:
        return
    genero = normalizar(genero)
    mapa = cfg.setdefault("generos_juegos", {})
    # Si ya estaba con otras mayúsculas, se queda el nombre de antes.
    for nombre in list(mapa):
        if nombre.lower() == juego.lower():
            juego = nombre
    mapa[juego] = genero
    listas = {"Shooter": "juegos_shooter", "Aventura": "juegos_aventura"}
    lista = listas.get(categoria_de(genero))
    for otra in listas.values():
        guardados = cfg.get(otra)
        if otra != lista and isinstance(guardados, list):
            guardados[:] = [g for g in guardados if str(g).lower() != juego.lower()]
    if lista:
        guardados = cfg.setdefault(lista, [])
        if isinstance(guardados, list) and juego.lower() not in {str(g).lower() for g in guardados}:
            guardados.append(juego)


def todos(cfg):
    """{juego: género} de toda la librería del fijador."""
    salida = {}
    for lista, genero in (("juegos_shooter", "Shooter"), ("juegos_aventura", "Acción/Aventura")):
        for j in (cfg or {}).get(lista, []) or []:
            salida.setdefault(str(j), genero)
    for nombre, genero in ((cfg or {}).get("generos_juegos") or {}).items():
        salida[str(nombre)] = normalizar(genero)
    return salida


def hashtag(genero):
    return HASHTAGS.get(normalizar(genero), "")


# Los hashtags que se pueden reemplazar si ya no entra otro.
GENERICOS = ("#viral", "#fyp", "#parati", "#foryou")


def sumar_hashtag(tags, genero, maximo=8):
    """Los tags con el del género sumado, si no estaba. Si ya hay `maximo`,
    reemplaza uno genérico (#viral, #fyp); si no hay ninguno, no lo suma."""
    nuevo = hashtag(genero)
    lista = str(tags or "").split()
    if not nuevo or nuevo.lower() in {t.lower() for t in lista}:
        return " ".join(lista)
    if len(lista) < maximo:
        return " ".join(lista + [nuevo])
    for i in range(len(lista) - 1, -1, -1):
        if lista[i].lower() in GENERICOS:
            lista[i] = nuevo
            return " ".join(lista)
    return " ".join(lista)
