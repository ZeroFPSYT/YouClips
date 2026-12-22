# -*- coding: utf-8 -*-
"""El asistente de instalación, en la consola. Lo abre INSTALAR.bat.

Usa solo lo que trae Python: corre antes de que estén los paquetes. Cada paso
es una función que devuelve (estado, texto) y avisa cómo va; el dibujo está
aparte (`Pantalla`), así que se puede ver sin instalar nada:

    python -m launcher.instalador --simular
"""
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUISITOS = os.path.join(RAIZ, "requirements.txt")
PYTHON_MINIMO = (3, 12)
BIEN, FALTA, MAL = "bien", "falta", "mal"
SALIDA = {}          # por qué falló cada paso, para el final

# ------------------------------------------------------------------ dibujo

ANCHO = 74
_LETRAS = {
    "Y": ["██╗   ██╗", "╚██╗ ██╔╝", " ╚████╔╝ ", "  ╚██╔╝  ", "   ██║   ", "   ╚═╝   "],
    "O": [" ██████╗ ", "██╔═══██╗", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    "U": ["██╗   ██╗", "██║   ██║", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    "C": [" ██████╗", "██╔════╝", "██║     ", "██║     ", "╚██████╗", " ╚═════╝"],
    "L": ["██╗     ", "██║     ", "██║     ", "██║     ", "███████╗", "╚══════╝"],
    "I": ["██╗", "██║", "██║", "██║", "██║", "╚═╝"],
    "P": ["██████╗ ", "██╔══██╗", "██████╔╝", "██╔═══╝ ", "██║     ", "╚═╝     "],
    "S": ["███████╗", "██╔════╝", "███████╗", "╚════██║", "███████║", "╚══════╝"],
}
LOGO = [("".join(_LETRAS[c][i] for c in "YOU"), "".join(_LETRAS[c][i] for c in "CLIPS"))
        for i in range(6)]
AZUL, VERDE, AMBAR, ROJO = (62, 146, 255), (70, 205, 110), (245, 180, 60), (240, 70, 75)
GRIS, CLARO, BLANCO = (110, 120, 140), (185, 196, 214), (255, 255, 255)
# Con letras que tiene cualquier consola: en la de Windows 10, «✔» salía cortado.
GIRO = "▌▀▐▄"
MARCAS = {BIEN: ("√", VERDE), FALTA: ("!", AMBAR), MAL: ("X", ROJO)}
FIN = "\x1b[0m"


def c(texto, color, negrita=False):
    return f"\x1b[{'1;' if negrita else ''}38;2;{color[0]};{color[1]};{color[2]}m{texto}{FIN}"


def _mezcla(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def largo(texto):
    return len(re.sub(r"\x1b\[[0-9;]*m", "", texto))


def _logo(t):
    """El nombre: aparece de izquierda a derecha y cada tanto pasa un brillo."""
    lineas, total = [], len(LOGO[0][0] + LOGO[0][1])
    brillo = (t * 34) % (total + 60) - 10
    for i, (you, clips) in enumerate(LOGO):
        s = ""
        for x, letra in enumerate(you + clips):
            if x > t * 80 - i * 2:
                s += " "
                continue
            base = (_mezcla(BLANCO, (170, 180, 196), i / 6) if x < len(you)
                    else _mezcla((255, 62, 62), (170, 14, 26), i / 6))
            s += c(letra, _mezcla(base, BLANCO, 1 - abs(x - i - brillo) / 5)) if letra != " " else " "
        lineas.append(" " * ((ANCHO - total) // 2 + 2) + s)
    firma = "BY ZEROFPSYT"
    borde = (ANCHO - total) // 2 + 2 + total          # donde termina el nombre
    lineas.append(" " * (borde - len(firma) - 1) + c("BY ", GRIS) + c(firma[3:], CLARO, True)
                  if t > 1 else "")
    return lineas


def _barra(parte, ancho, t):
    llenos = parte * ancho
    s = ""
    for x in range(ancho):
        if x < int(llenos):
            color = _mezcla((225, 38, 48), AZUL, x / ancho)
            s += c("█", _mezcla(color, BLANCO, 0.55 * (1 - abs(x - (t * 26) % (ancho + 24)) / 4)))
        elif x < llenos:
            s += c("▌", _mezcla((225, 38, 48), AZUL, x / ancho))
        else:
            s += c("░", (52, 60, 78))
    return s


class Paso:
    def __init__(self, nombre, funcion):
        self.nombre, self.funcion = nombre, funcion
        self.estado, self.texto, self.avance = "", "", 0.0


class Pantalla:
    """Junta el estado de los pasos y lo dibuja entero en cada vuelta."""

    def __init__(self, pasos):
        self.pasos, self.inicio, self.mostrado = pasos, time.time(), 0.0
        self.pregunta, self.cierre = "", []

    def lineas(self, t):
        real = sum(1.0 if p.estado in (BIEN, FALTA, MAL) else p.avance for p in self.pasos) / len(self.pasos)
        self.mostrado += (real - self.mostrado) * 0.22
        if abs(real - self.mostrado) < 0.004:
            self.mostrado = real
        s = [""] + _logo(t) + [
            "", c("A S I S T E N T E   D E   I N S T A L A C I Ó N".center(ANCHO + 2), GRIS), ""]
        for n, p in enumerate(self.pasos, 1):
            if p.estado == "corre":
                marca, nombre = c(GIRO[int(t * 12) % len(GIRO)], AZUL, True), c(p.nombre, BLANCO, True)
            elif p.estado:
                marca = c(*MARCAS[p.estado], True)
                nombre = c(p.nombre, CLARO)
            else:
                marca, nombre = c("·", GRIS), c(p.nombre, GRIS)
            color = {"corre": AZUL, BIEN: GRIS, FALTA: AMBAR, MAL: ROJO}.get(p.estado, GRIS)
            izq = f"   {marca}  {c(str(n), GRIS)}  {nombre}"
            detalle = p.texto[:ANCHO - 34]
            s.append(izq + " " * max(1, 34 - largo(izq)) + c(detalle, color))
            if n < len(self.pasos) and not (self.cierre and SALIDA):
                s.append("")          # con cosas para contar, sin renglones de aire
        s += ["", "   " + _barra(self.mostrado, ANCHO - 12, t)
              + c(f"  {int(round(self.mostrado * 100)):3d} %", BLANCO, True), ""]
        return s + (["   " + self.pregunta] if self.pregunta else []) + self.cierre


class Consola:
    """Escribe los cuadros en el mismo lugar, sin parpadeo."""

    def __init__(self, pantalla):
        self.p, self.vivo, self.previas = pantalla, True, 0
        self.candado = threading.Lock()

    def cuadro(self):
        with self.candado:
            lineas = self.p.lineas(time.time() - self.p.inicio)
            alto = shutil.get_terminal_size((80, 34)).lines
            if len(lineas) >= alto:            # no entra: sin el nombre grande
                lineas = lineas[8:]
            sobran = max(0, self.previas - len(lineas))
            sys.stdout.write("\x1b[H" + "".join(l + "\x1b[K\n" for l in lineas) + "\x1b[K\n" * sobran)
            sys.stdout.flush()
            self.previas = len(lineas)

    def animar(self):
        while self.vivo:
            self.cuadro()
            time.sleep(1 / 20)


# ------------------------------------------------------------------- pasos

def _correr(orden, al_leer=None):
    """Corre un programa y le pasa cada línea a `al_leer`. (código, líneas)."""
    lineas = []
    try:
        p = subprocess.Popen(orden, cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        return 1, [str(e)]
    for linea in p.stdout:
        linea = linea.strip()
        if linea:
            lineas.append(linea)
            if al_leer:
                al_leer(linea)
    return p.wait(), lineas


def paso_python(paso):
    v = ".".join(str(x) for x in sys.version_info[:3])
    if sys.version_info < PYTHON_MINIMO:
        SALIDA["Python"] = ["Instalá Python 3.12 o más nuevo: https://www.python.org/downloads/",
                            "Marcá «Add Python to PATH» y volvé a correr esto."]
        return MAL, f"tenés {v}: hace falta 3.12 o más nuevo"
    return BIEN, f"{v} · {struct.calcsize('P') * 8} bits"


def cuantos_paquetes(ruta=REQUISITOS):
    with open(ruta, encoding="utf-8") as f:
        return sum(1 for l in f if re.match(r"[A-Za-z0-9_.-]+==", l))


def _instalar_paquetes(paso):
    """Los de requirements.txt, cada uno en una versión fija y con la huella
    de sus archivos: pip no instala nada que no esté en esa lista ni un
    archivo que no coincida con su huella."""
    total, vistos = cuantos_paquetes(), set()

    def leer(linea):
        m = re.match(r"(?:Collecting|Requirement already satisfied:) ([A-Za-z0-9_.-]+?)(?:==| |$)", linea)
        if m:
            vistos.add(m[1].lower())
            paso.avance = min(0.9, 0.9 * len(vistos) / total)
            paso.texto = f"{m[1]} · {min(len(vistos), total)} de {total}"
        elif linea.startswith("Installing collected"):
            paso.avance, paso.texto = 0.93, "instalando… puede tardar un rato"
    return _correr([sys.executable, "-m", "pip", "install", "--require-hashes", "-r", REQUISITOS,
                    "--disable-pip-version-check", "--progress-bar", "off"], leer)


def paso_paquetes(paso):
    codigo, lineas = _instalar_paquetes(paso)
    if codigo == 0:
        return BIEN, f"{cuantos_paquetes()} paquetes, en su versión exacta"
    SALIDA["Paquetes"] = lineas[-4:]
    return MAL, "no se pudieron instalar"


def paso_vlc(paso):
    """VLC, para ver los clips dentro de YouClips. Tiene que ser de los mismos
    bits que Python. Lo que ya anda no se toca, y el VLC de los otros bits no
    se desinstala."""
    from launcher.reproductor import FALTA_MODULO, FALTA_VLC
    arq = {4: "x86", 8: "x64"}[struct.calcsize("P")]
    probe_vlc = probe_modulo = False
    while True:
        paso.texto = "probando que muestre video"
        codigo, lineas = _correr([sys.executable, "-m", "launcher.reproductor"])
        if codigo == 0:
            return BIEN, f"listo, de {struct.calcsize('P') * 8} bits"
        if codigo == FALTA_VLC and not probe_vlc and shutil.which("winget"):
            probe_vlc, paso.avance = True, 0.3
            paso.texto = "instalando… si Windows pide permiso, aceptá"
            _correr(["winget", "install", "--id", "VideoLAN.VLC", "-e", "--architecture", arq,
                     "--accept-package-agreements", "--accept-source-agreements",
                     "--disable-interactivity"])
            continue
        if codigo == FALTA_MODULO and not probe_modulo:
            probe_modulo = True
            _instalar_paquetes(paso)
            continue
        SALIDA["VLC"] = lineas[-1:] + [f"Instalá VLC {arq} desde https://www.videolan.org "
                                       f"({'Windows 64bit' if arq == 'x64' else 'Windows 32bit'})."]
        return MAL, "el video de la revisión no se va a ver"


def paso_ffmpeg(paso):
    faltan = [n for n in ("ffmpeg", "ffprobe")
              if not shutil.which(n) and not os.path.isfile(os.path.join(RAIZ, n + ".exe"))]
    if not faltan:
        return BIEN, "listo"
    SALIDA["FFmpeg"] = ["Abrí otra consola y corré:   winget install Gyan.FFmpeg",
                        "Después cerrá TODAS las consolas y volvé a correr INSTALAR.bat."]
    return MAL, f"falta {' y '.join(faltan)}: sin esto no hay clips"


def paso_chrome(paso):
    for base in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
        if os.path.isfile(os.path.join(os.environ.get(base, ""), "Google", "Chrome",
                                       "Application", "chrome.exe")):
            return BIEN, "listo"
    SALIDA["Chrome"] = ["Hace falta solo para TikTok: https://www.google.com/chrome/"]
    return FALTA, "no está: hace falta para TikTok"


def paso_acceso(paso, preguntar=None):
    """Cierra la carpeta a las otras cuentas de la PC y crea el acceso directo."""
    paso.texto = "protegiendo la carpeta del programa"
    if _correr([sys.executable, "-m", "launcher.permisos"])[0] != 0:
        SALIDA["Permisos"] = ["Otras cuentas de esta PC podrían cambiar la carpeta de YouClips."]
    paso.avance, paso.texto = 0.4, "esperando tu respuesta"
    opciones = []
    if preguntar("¿Poner YouClips en el escritorio?"):
        opciones.append("--escritorio")
    if preguntar("¿Fijarlo en la barra de tareas?"):
        opciones.append("--barra")
    paso.avance, paso.texto = 0.8, "creando"
    if _correr([sys.executable, "-m", "launcher.acceso_directo", *opciones])[0] != 0:
        SALIDA["Acceso directo"] = ["Abrí YouClips con el archivo YouClips.pyw."]
        return FALTA, "no se pudo crear"
    if "--barra" in opciones:
        SALIDA["Barra de tareas"] = ["Se abrió una carpeta con «YouClips» marcado: clic derecho →",
                                     "Más opciones → Anclar a la barra de tareas."]
    return BIEN, "creado"


PASOS = (("Python", paso_python), ("Paquetes", paso_paquetes), ("VLC", paso_vlc),
         ("FFmpeg", paso_ffmpeg), ("Google Chrome", paso_chrome), ("Acceso directo", paso_acceso))


# ------------------------------------------------------------------ simular

def _de_mentira():
    """Los mismos pasos sin tocar nada: para mostrar cómo se ve."""
    with open(REQUISITOS, encoding="utf-8") as f:
        paquetes = re.findall(r"^([A-Za-z0-9_.-]+)==", f.read(), re.M)

    def espera(texto, segundos, resultado):
        def hacer(paso):
            paso.texto = texto
            for i in range(20):
                time.sleep(segundos / 20)
                paso.avance = i / 20
            return resultado
        return hacer

    def instalar(paso):
        for i, n in enumerate(paquetes, 1):
            paso.avance, paso.texto = 0.9 * i / len(paquetes), f"{n} · {i} de {len(paquetes)}"
            time.sleep(0.32 if n.startswith("pyside6") else 0.09)
        paso.avance, paso.texto = 0.93, "instalando… puede tardar un rato"
        time.sleep(1.2)
        return BIEN, f"{len(paquetes)} paquetes, en su versión exacta"

    def acceso(paso, preguntar=None):
        espera("protegiendo la carpeta del programa", 0.7, None)(paso)
        paso.avance, paso.texto = 0.4, "esperando tu respuesta"
        preguntar("¿Poner YouClips en el escritorio?")
        preguntar("¿Fijarlo en la barra de tareas?")
        return espera("creando", 0.5, (BIEN, "creado"))(paso)
    return (("Python", espera("buscando", 0.7, (BIEN, "3.14.0 · 64 bits"))), ("Paquetes", instalar),
            ("VLC", espera("probando que muestre video", 1.2, (BIEN, "listo, de 64 bits"))),
            ("FFmpeg", espera("buscando", 0.6, (BIEN, "listo"))),
            ("Google Chrome", espera("buscando", 0.5, (BIEN, "listo"))), ("Acceso directo", acceso))


# ------------------------------------------------------------------ correr

def _tecla():
    import msvcrt
    return msvcrt.getwch()


def _tecla_de_mentira():
    """En la simulación se contesta sola, por si nadie toca nada."""
    import msvcrt
    hasta = time.time() + 1.8
    while time.time() < hasta:
        if msvcrt.kbhit():
            return msvcrt.getwch()
        time.sleep(0.05)
    return "s"


def _cierre(pasos):
    faltan = [p for p in pasos if p.estado != BIEN]
    if faltan:
        n = len(faltan)
        s = ["   " + c(f"! Quedó {n} cosa pendiente." if n == 1 else f"! Quedaron {n} cosas pendientes.", AMBAR, True)]
    else:
        s = ["   " + c("√ ¡Listo! YouClips quedó instalado.", VERDE, True)]
    for nombre, textos in SALIDA.items():
        s += ["", "   " + c(nombre, BLANCO, True)] + ["     " + c(t[:ANCHO - 2], CLARO) for t in textos]
    return s + ["", "   " + c("Abrilo con el acceso directo ", CLARO) + c("YouClips", BLANCO, True)
                + c(". Cómo configurarlo: ", CLARO) + c("README.md", AZUL)]


def recorrer(pasos, preguntar):
    """Los pasos, uno por uno. Sin un Python que sirva no se sigue."""
    for p in pasos:
        p.estado = "corre"
        try:
            p.estado, p.texto = (p.funcion(p, preguntar) if p.nombre == "Acceso directo"
                                 else p.funcion(p))
        except Exception as e:
            SALIDA[p.nombre] = [f"{type(e).__name__}: {e}"]
            p.estado, p.texto = MAL, "falló"
        if p.nombre == "Python" and p.estado == MAL:
            break


def main(argumentos=None):
    argumentos = sys.argv[1:] if argumentos is None else argumentos
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    simular = "--simular" in argumentos
    leer = _tecla_de_mentira if simular else _tecla
    pasos = [Paso(n, f) for n, f in (_de_mentira() if simular else PASOS)]
    pantalla = Pantalla(pasos)
    consola = Consola(pantalla)
    os.system("")                                  # prende los colores de la consola
    sys.stdout.write("\x1b[2J\x1b[?25l")
    hilo = threading.Thread(target=consola.animar, daemon=True)
    hilo.start()

    def preguntar(texto):
        pantalla.pregunta = c(texto, BLANCO, True) + c("  [S] sí   [N] no", AZUL)
        while True:
            tecla = leer().lower()
            if tecla in ("s", "n"):
                pantalla.pregunta = ""
                return tecla == "s"
    try:
        time.sleep(1.1)                            # que se vea aparecer el nombre
        recorrer(pasos, preguntar)
        pantalla.cierre = _cierre(pasos) + ["", "   " + c("Tocá una tecla para cerrar.", GRIS)]
        time.sleep(3.5 if simular else 0.6)
        leer()
    finally:
        consola.vivo = False
        hilo.join(1)
        consola.cuadro()
        sys.stdout.write("\x1b[?25h")
    # 1 es de Python, si se cae: el .bat deja la ventana abierta para leerlo.
    return 0 if all(p.estado != MAL for p in pasos) else 2


if __name__ == "__main__":
    sys.exit(main())
