# -*- coding: utf-8 -*-
"""Armar una pestana desde una imagen, en vez de con layouts.

Es la otra forma de hacer una skin, y es como funcionan las de Afterburner: la
skin trae UNA imagen con toda la pantalla dibujada —los paneles, los marcos,
los titulos, los iconos— y dice en que rectangulo va cada control. El programa
no dibuja nada: solo apoya los controles encima, transparentes.

Por que no se arman los controles de cero aca: la pestana ya se construyo con
sus layouts, y cada control quedo anotado en el `Registro` con su nombre. Asi
que alcanza con sacarlos del layout, pegarlos a la pestana y moverlos al lugar
que diga la plantilla. La pestana sigue funcionando igual sin plantilla, y el
codigo que la arma no se entera de que esto existe.

Las coordenadas de la plantilla van en pixeles de LA IMAGEN. La imagen se
estira al ancho de la ventana, asi que los rectangulos se escalan con ella y
la misma plantilla sirve para las tres medidas de ventana.
"""
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QWidget, QPushButton


def hay(skin, pestana):
    return bool(skin.plantillas.get(pestana))


def fondo_de(skin, pestana):
    """La imagen de fondo de esa pestana, o None."""
    plantilla = skin.plantillas.get(pestana)
    return plantilla.get("fondo") if plantilla else None


def sincronizar_ocultos(ventana, pestana_activa):
    """Esconde lo que el arte de la pestana que se esta mirando ya dibuja, y
    devuelve lo que escondia otra.

    Sin esto, el titulo de la ventana desaparecia para siempre en cuanto se
    abria CONTROL una vez: lo esconde su plantilla porque la imagen lo trae
    dibujado, pero las otras pestanas no tienen imagen y quedaban con la barra
    vacia.
    """
    activos = set()
    plantilla = ventana.skin.plantillas.get(pestana_activa) or {}
    activos.update(plantilla.get("ocultar", ()))

    for otra in ventana.skin.plantillas.values():
        for nombre in otra.get("ocultar", ()):
            widget = ventana.registro.widget(nombre)
            if widget is not None:
                widget.setVisible(nombre not in activos)


def aplicar(ventana, tab, pestana):
    """Reacomoda la pestana segun la plantilla de la skin.

    Devuelve los nombres que la plantilla nombra y el registro no conoce. No es
    un error fatal —la pantalla se arma igual— pero es lo primero que hay que
    mirar cuando un control no aparece donde deberia.
    """
    plantilla = ventana.skin.plantillas.get(pestana)
    if not plantilla:
        return []

    # Todo lo que la pestana dibujo con layouts se esconde: las tarjetas, los
    # rotulos y los marcos ya estan en la imagen. Lo que la plantilla nombre
    # vuelve a aparecer, pegado a la pestana y en su lugar.
    if tab.layout() is not None:
        for hijo in tab.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            hijo.hide()

        # Y hay que SACARLE el layout a la pestana, no solo esconder cosas.
        # Mientras el layout siga vivo vuelve a acomodar a sus widgets en la
        # proxima pasada y se lleva puesto todo lo que ubico la plantilla. En
        # una imagen generada no se notaba —no hay segunda pasada— pero en la
        # ventana de verdad los controles saltaban a su lugar viejo.
        #
        # Qt no deja quitar un layout: se lo pasa a un widget descartable, que
        # queda guardado en la pestana para que el recolector no se lo lleve
        # con el layout adentro.
        # Con la pestana de duena (escondido): sin duena en Qt, ese widget lo
        # liberaba Python y Qt volvia a liberar lo de adentro al cerrar la
        # ventana («free(): invalid pointer», un crash al azar).
        tab._layout_jubilado = QWidget(tab)
        tab._layout_jubilado.hide()
        tab._layout_jubilado.setLayout(tab.layout())

    # Lo que el arte ya dibuja no se dibuja dos veces. Son cosas que viven
    # fuera de la pestana —el titulo de la ventana, por ejemplo— asi que no
    # alcanza con esconder los hijos de arriba.
    for nombre in plantilla.get("ocultar", ()):
        widget = ventana.registro.widget(nombre)
        if widget is not None:
            widget.hide()

    faltan = []
    for nombre in plantilla["controles"]:
        widget = ventana.registro.widget(nombre)
        if widget is None:
            faltan.append(nombre)
            continue
        widget.setParent(tab)
        _transparentar(widget, nombre, ventana.skin.colores)
        widget.show()

    ubicar(ventana, tab, pestana)
    return faltan


def _transparentar(widget, nombre, colores=None):
    """Le saca el fondo y el marco al control: el arte ya los dibujo.

    Se pinta EN EL WIDGET y no en la paleta, porque los mismos colores los
    usan las otras pestanas, que no tienen plantilla y quedarian sobre nada.

    La regla lleva el objectName a proposito. Una hoja puesta en un widget vale
    tambien para sus hijos, asi que un `QWidget { background: transparent }` en
    el selector de destino —que es un QWidget con tres botones adentro— les
    borraba el fondo a los tres, y el tramo elegido dejaba de distinguirse.

    Lo que el control ya traia puesto se conserva: hay etiquetas que se pintan
    su propio color al armarse —la cuenta regresiva va en el acento, el
    detalle en el gris— y borrarles la hoja las dejaba a todas del mismo
    color. Si esa hoja venia sin selector se la envuelve, porque Qt no entiende
    una hoja que mezcle declaraciones sueltas con reglas.
    """
    if not widget.objectName():
        widget.setObjectName(f"plantilla_{nombre}")
    tipo = type(widget).__name__
    selector = f"{tipo}#{widget.objectName()}"

    propio = (widget.styleSheet() or "").strip()
    if propio and "{" not in propio:
        propio = f"{selector} {{ {propio} }}"
    # La regla propia va primero: con la misma especificidad gana la ultima, y
    # la que tiene que ganar es la del fondo transparente.
    reglas = f"{propio}\n{selector} {{ background: transparent; border: none; }}"

    # Un boton apoyado en el arte se enciende como las solapas: cambiando el
    # color del texto. El hover de fabrica cambia el FONDO, y el fondo es
    # justo lo que la regla de arriba deja transparente —y por ser del propio
    # widget, le gana a la de la aplicacion—: INICIAR, DETENER y FIJAR habian
    # quedado sin ninguna respuesta al pasarles el mouse.
    # Sin :disabled —un boton que no hace nada no invita a tocarlo— y sin
    # :checked, que el tramo elegido del selector conserva su color.
    if isinstance(widget, QPushButton) and colores:
        reglas += (f"\n{selector}:hover:!disabled:!checked"
                   f" {{ color: {colores['text_primary']}; }}")
    widget.setStyleSheet(reglas.strip())


def ubicar(ventana, tab, pestana):
    """Pone cada control en su rectangulo. Se vuelve a llamar al cambiar de
    tamano: la imagen se estira y los controles tienen que seguirla."""
    plantilla = ventana.skin.plantillas.get(pestana)
    if not plantilla or not tab.width():
        return

    ancho_base, alto_base = plantilla["base"]
    # La imagen se estira sobre la VENTANA entera, no sobre la pestana. Asi que
    # la escala sale del ancho de la ventana, y el desplazamiento de donde
    # empieza la pestana adentro de ella: asi los controles caen sobre el arte
    # sin importar cuanto mida la barra de titulo ni la fila de solapas.
    escala_x = ventana.width() / ancho_base
    escala_y = ventana.height() / alto_base
    origen = tab.mapTo(ventana, QPoint(0, 0))

    for nombre, (x, y, w, h) in plantilla["controles"].items():
        widget = ventana.registro.widget(nombre)
        if widget is None or widget.parent() is not tab:
            continue
        widget.setGeometry(round(x * escala_x) - origen.x(),
                           round(y * escala_y) - origen.y(),
                           round(w * escala_x), round(h * escala_y))
