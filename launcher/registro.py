# -*- coding: utf-8 -*-
"""Registro de componentes: la capa que desacopla la interfaz del resto.

En el launcher viejo, guardar la configuracion significa leer widgets por su
nombre de atributo desde otro archivo:

    self.config_data["minimize_to_tray"] = self.toggle_tray.isChecked()

Eso ata 49 widgets a codigo que vive lejos de donde nacieron, y da por sentado
que cada uno existe siempre, con ese nombre exacto y de ese tipo exacto. Con
skins que pueden mover o reemplazar cosas, esa suposicion se cae.

Aca la interfaz no se consulta por nombre de atributo sino por CLAVE DE
CONFIGURACION. Quien guarda pide "el valor de minimize_to_tray" y no le importa
si atras hay un interruptor, un desplegable o nada.

`obligatorio` es el contrato: una skin que no dibuje el boton de DETENER deja
al usuario sin poder frenar el bot. Eso no es un problema estetico, asi que se
valida al cargar y se rechaza antes de mostrar nada.
"""


class Registro:
    def __init__(self):
        self._entradas = {}

    def registrar(self, clave, widget, leer=None, escribir=None, obligatorio=False):
        """Ata un componente a una clave.

        `leer` y `escribir` son funciones sin nombre de widget adentro: el que
        registra sabe como se lee lo suyo, y nadie mas necesita saberlo.

        Sin `leer`, el componente existe pero no es un ajuste: es el caso de la
        consola o de un boton. Se lo puede pedir por nombre y se lo puede
        exigir en el contrato, pero no viaja al config.json.
        """
        if clave in self._entradas:
            raise ValueError(f"la clave {clave!r} ya estaba registrada")
        self._entradas[clave] = {
            "widget": widget,
            "leer": leer,
            "escribir": escribir,
            "obligatorio": obligatorio,
        }

    def existe(self, clave):
        return clave in self._entradas

    def claves(self):
        return sorted(self._entradas)

    def widget(self, clave):
        entrada = self._entradas.get(clave)
        return entrada["widget"] if entrada else None

    def valor(self, clave, por_defecto=None):
        """Lee. Una clave que la skin no dibujo devuelve el valor por defecto.

        No revienta a proposito: guardar la configuracion no puede fallar
        porque una skin decidio no mostrar un control.
        """
        entrada = self._entradas.get(clave)
        if entrada is None or entrada["leer"] is None:
            return por_defecto
        return entrada["leer"]()

    def poner(self, clave, valor):
        """Escribe. Devuelve True si habia donde escribir."""
        entrada = self._entradas.get(clave)
        if entrada is None or entrada["escribir"] is None:
            return False
        entrada["escribir"](valor)
        return True

    def volcar(self, config):
        """Pasa al dict de configuracion todo lo que la interfaz tenga hoy.

        Reemplaza al `save_config` que nombraba widget por widget: lo que esta
        dibujado se guarda, lo que no, conserva el valor que ya tenia.
        """
        for clave, entrada in self._entradas.items():
            if entrada["leer"] is not None:
                config[clave] = entrada["leer"]()
        return config

    def cargar(self, config):
        """Al reves: mete en la interfaz lo que diga la configuracion."""
        for clave, entrada in self._entradas.items():
            if clave in config and entrada["escribir"] is not None:
                entrada["escribir"](config[clave])

    def faltan(self, requeridas):
        """Cuales de las claves pedidas no estan. Vacio = la skin cumple."""
        return sorted(c for c in requeridas if c not in self._entradas)
