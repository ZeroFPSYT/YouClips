# -*- coding: utf-8 -*-
"""Lo mínimo del WebSocket de OBS (protocolo 5, el que trae OBS desde la 28).

Solo hace lo que YouClips necesita: conectarse con contraseña y leer los
ajustes de una fuente, donde el script de la PC del juego deja qué programa
está al frente. Usa websocket-client (INSTALAR.bat lo instala).

Todos los errores salen como ErrorOBS con un motivo que se puede mostrar tal
cual: qué falló y qué hacer.
"""
import json
import base64
import hashlib

PUERTO = 4455
OP_HELLO, OP_IDENTIFY, OP_IDENTIFIED, OP_REQUEST, OP_RESPONSE = 0, 1, 2, 6, 7
OPCODE_TEXTO, OPCODE_CIERRE = 0x1, 0x8
CIERRE_CONTRASENA = 4009
NO_EXISTE = 600
LARGO_EXE, LARGO_TITULO = 260, 200


class ErrorOBS(Exception):
    pass


def separar(direccion):
    """"192.168.1.20" o "192.168.1.20:4456" → (host, puerto)."""
    direccion = str(direccion or "").strip()
    host, _, puerto = direccion.partition(":")
    try:
        puerto = int(puerto) if puerto else PUERTO
    except ValueError:
        puerto = PUERTO
    return host.strip(), puerto


def respuesta_de_auth(password, sal, desafio):
    """Lo que OBS pide para autenticarse (documentado en obs-websocket)."""
    secreto = base64.b64encode(
        hashlib.sha256((password + sal).encode("utf-8")).digest()).decode("ascii")
    return base64.b64encode(
        hashlib.sha256((secreto + desafio).encode("utf-8")).digest()).decode("ascii")


def _conectar_de_verdad(url, timeout):
    try:
        import websocket
    except ImportError:
        raise ErrorOBS("falta websocket-client: corré INSTALAR.bat")
    return websocket.create_connection(url, timeout=timeout)


class Cliente:
    def __init__(self, direccion, password="", timeout=4, _conectar=None):
        self.host, self.puerto = separar(direccion)
        self.password = password or ""
        self.timeout = timeout
        self._conectar = _conectar or _conectar_de_verdad
        self._ws = None
        self._n = 0
        self.version = ""

    # ----------------------------------------------------------- conexión

    def conectar(self):
        if not self.host:
            raise ErrorOBS("falta la IP de la PC del juego")
        url = f"ws://{self.host}:{self.puerto}"
        try:
            self._ws = self._conectar(url, self.timeout)
        except ErrorOBS:
            raise
        except Exception:
            raise ErrorOBS(f"OBS no responde en {self.host}:{self.puerto}. Revisá "
                           f"que el servidor WebSocket esté activado y que el "
                           f"firewall de esa PC lo deje pasar")
        hola = self._recibir()
        if hola.get("op") != OP_HELLO:
            self.cerrar()
            raise ErrorOBS("lo que respondió no es OBS")
        d = hola.get("d") or {}
        self.version = d.get("obsWebSocketVersion", "")
        identificar = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = d.get("authentication")
        if auth:
            if not self.password:
                self.cerrar()
                raise ErrorOBS("OBS pide contraseña y no hay ninguna puesta")
            identificar["authentication"] = respuesta_de_auth(
                self.password, auth.get("salt", ""), auth.get("challenge", ""))
        elif self.password:
            # Con contraseña puesta, uno que no la pide no es el OBS que se
            # configuró: cualquiera en la red puede contestar en ese puerto.
            self.cerrar()
            raise ErrorOBS("OBS no pidió la contraseña que hay puesta. Activá "
                           "la autenticación en su servidor WebSocket, o borrá "
                           "la contraseña acá si de verdad no usa")
        self._enviar({"op": OP_IDENTIFY, "d": identificar})
        listo = self._recibir()
        if listo.get("op") != OP_IDENTIFIED:
            self.cerrar()
            raise ErrorOBS("OBS no aceptó la conexión")
        return self

    def cerrar(self):
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass
        self._ws = None

    @property
    def conectado(self):
        return self._ws is not None

    # ------------------------------------------------------------ mensajes

    def _enviar(self, mensaje):
        try:
            self._ws.send(json.dumps(mensaje))
        except Exception:
            self.cerrar()
            raise ErrorOBS("se cortó la conexión con OBS")

    def _recibir(self):
        while True:
            try:
                opcode, datos = self._ws.recv_data(control_frame=True)
            except Exception:
                self.cerrar()
                raise ErrorOBS("se cortó la conexión con OBS")
            if opcode == OPCODE_CIERRE:
                codigo = int.from_bytes(datos[:2], "big") if len(datos) >= 2 else 0
                self.cerrar()
                if codigo == CIERRE_CONTRASENA:
                    raise ErrorOBS("la contraseña del WebSocket de OBS no es esa")
                raise ErrorOBS(f"OBS cerró la conexión ({codigo})")
            if opcode != OPCODE_TEXTO:
                continue
            try:
                return json.loads(datos.decode("utf-8") if isinstance(datos, bytes) else datos)
            except ValueError:
                continue

    def pedir(self, tipo, datos=None):
        if self._ws is None:
            self.conectar()
        self._n += 1
        pedido = str(self._n)
        self._enviar({"op": OP_REQUEST, "d": {"requestType": tipo, "requestId": pedido,
                                              "requestData": datos or {}}})
        while True:
            r = self._recibir()
            d = r.get("d") or {}
            if r.get("op") == OP_RESPONSE and d.get("requestId") == pedido:
                estado = d.get("requestStatus") or {}
                if not estado.get("result"):
                    raise ErrorOBS(_motivo_pedido(estado))
                return d.get("responseData") or {}

    # ---------------------------------------------------------------- uso

    def lectura(self, fuente):
        """Lo que dejó el script: exe, titulo, completa y tick."""
        try:
            ajustes = self.pedir("GetInputSettings", {"inputName": fuente}).get(
                "inputSettings") or {}
        except ErrorOBS as e:
            if "no existe" in str(e):
                raise ErrorOBS(f"OBS responde, pero no encuentro la fuente «{fuente}»: "
                               f"falta cargar el script en el OBS de la PC del juego")
            raise
        tick = ajustes.get("youclips_tick", 0)
        return {"exe": _renglon(ajustes.get("youclips_exe", ""), LARGO_EXE),
                "titulo": _renglon(ajustes.get("youclips_titulo", ""), LARGO_TITULO),
                "completa": bool(ajustes.get("youclips_completa")),
                "tick": tick if isinstance(tick, int) else 0}


def _renglon(valor, largo):
    """Lo que llega por la red, como un renglón de texto y no más: sin saltos
    ni caracteres de control, y con tope de largo."""
    texto = "".join(c if c.isprintable() else " " for c in str(valor or ""))
    return " ".join(texto.split())[:largo]


def _motivo_pedido(estado):
    if estado.get("code") == NO_EXISTE:
        return "eso no existe en OBS"
    return f"OBS respondió con error ({estado.get('code')}: {estado.get('comment', '')})"
