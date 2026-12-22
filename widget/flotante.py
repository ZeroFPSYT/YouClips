# -*- coding: utf-8 -*-
# widget/flotante.py — el widget flotante de YouClips
# Lo abre el launcher con `python -m widget.flotante` al minimizar.
# PySide6+QPainter: transparencia nativa, antialiasing GPU, sin supersampling
import sys, os, json, math, threading, time, subprocess, base64
try:
    import psutil
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False
from PySide6.QtWidgets import QWidget, QApplication, QGraphicsScene, QGraphicsPixmapItem, QGraphicsBlurEffect
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QByteArray
from PySide6.QtGui import (
    QPainter, QColor, QRadialGradient, QPen, QFont, QFontMetrics, QPixmap,
    QImage, QBrush
)
# La raíz del proyecto (widget/ cuelga de ella), también en sys.path para
# importar launcher/ y shared/ aunque lo lancen como archivo suelto.
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
from shared.paths import CONFIG_FILE, SISTEMA_DIR  # noqa: E402
# =============================================================================
# ICONOS (base64 — mismo set que el original)
# =============================================================================
_ICON_CPU = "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"

_ICON_RAM = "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"

_ICON_GPU = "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"

_ICON_VIDEO = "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"

_ICONOS_B64 = {'cpu': _ICON_CPU, 'ram': _ICON_RAM, 'gpu': _ICON_GPU, 'video': _ICON_VIDEO}


def _load_icon_pixmap(b64_str):
    data = base64.b64decode(b64_str)
    pixmap = QPixmap()
    pixmap.loadFromData(QByteArray(data))
    return pixmap

# =============================================================================
# MÉTRICAS DEL SISTEMA (idénticas al original)
# =============================================================================
def get_cpu():
    if HAS_PSUTIL:
        try: return psutil.cpu_percent(interval=0)
        except Exception: pass
    return -1

def get_cpu_temp():
    """Intenta obtener temperatura CPU. Retorna -1 si no disponible."""
    if HAS_PSUTIL:
        try:
            temps = psutil.sensors_temperatures()
            for name in ('coretemp', 'k10temp', 'cpu_thermal', 'acpitz'):
                if name in temps and temps[name]:
                    return int(temps[name][0].current)
        except Exception:
            pass
    # Fallback Windows: wmic (requiere permisos, no siempre disponible)
    if sys.platform == 'win32':
        try:
            r = subprocess.run(
                ["wmic", "/namespace:\\\\root\\wmi", "PATH",
                 "MSAcpi_ThermalZoneTemperature", "get", "CurrentTemperature"],
                capture_output=True, text=True, timeout=3,
                creationflags=0x08000000)
            if r.returncode == 0:
                for line in r.stdout.strip().split('\n'):
                    line = line.strip()
                    if line.isdigit():
                        return int((int(line) / 10.0) - 273.15)
        except Exception:
            pass
    return -1

def get_ram():
    if HAS_PSUTIL:
        try: return psutil.virtual_memory().percent
        except Exception: pass
    return -1

def get_gpu():
    try:
        r = subprocess.run(
            ["nvidia-smi","--query-gpu=utilization.gpu,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3,
            creationflags=0x08000000 if sys.platform=='win32' else 0)
        if r.returncode == 0:
            p = r.stdout.strip().split(', ')
            return int(p[0].strip()), int(p[1].strip())
    except Exception: pass
    return -1, -1

def get_net():
    if HAS_PSUTIL:
        try:
            c1 = psutil.net_io_counters().bytes_sent
            time.sleep(0.5)
            c2 = psutil.net_io_counters().bytes_sent
            return round((c2-c1)*2/(1024*1024), 1)
        except Exception: pass
    return -1

# =============================================================================
# COLORES (idénticos al original)
# =============================================================================
def _pct_col(v, c):
    if v < 0:  return c['dim'], c['glow_base']
    if v > 80: return c['bad'], c['bad']
    if v > 60: return c['gwarn'], c['gwarn']
    return c['good'], c['good']

def _qc(t, a=255):
    """Tupla RGB/RGBA a QColor."""
    if len(t) == 4:
        return QColor(t[0], t[1], t[2], t[3])
    return QColor(t[0], t[1], t[2], a)

def _colors(mode):
    """mode: 'dark', 'white', 'translucent' """
    if mode == 'dark':
        return dict(
            surface=(32,36,48), fill_center=(52,58,72), fill_edge=(28,32,42),
            shadow_d=(0,0,0,140), shadow_l=(65,75,95,70),
            rim_glow=(80,140,200,60),
            border_outer=(60,90,140,80), border_inner=(0,160,210,120),
            arc_bg=(50,58,72,100), arc_track=(40,48,60,60),
            text=(225,232,242), text_secondary=(150,165,185),
            dim=(90,105,125), accent=(0,190,235),
            good=(63,185,80), gwarn=(210,153,34), bad=(248,81,73),
            spec_center=(100,130,170,50), spec_spot=(160,200,240,80),
            glow_base=(0,100,160,30),
            dot=(0,180,240,200), dot_glow=(0,120,200,60),
            orbit=(50,60,80,55),
        )
    elif mode == 'translucent':
        return dict(
            surface=(220,228,238,80), fill_center=(255,255,255,120), fill_edge=(220,228,238,60),
            shadow_d=(80,90,110,60), shadow_l=(255,255,255,100),
            rim_glow=(200,220,255,80),
            border_outer=(160,180,210,60), border_inner=(80,130,200,80),
            arc_bg=(180,195,215,60), arc_track=(200,212,225,40),
            # Oscuro: la burbuja es blanca a medias y con texto blanco no se
            # leía (el translúcido no se podía elegir hasta el 10/10).
            text=(18,28,45), text_secondary=(45,60,85),
            dim=(90,105,125), accent=(30,90,190),
            good=(26,127,55), gwarn=(180,130,0), bad=(207,34,46),
            spec_center=(255,255,255,100), spec_spot=(255,255,255,140),
            glow_base=(100,150,220,20),
            dot=(100,170,240,150), dot_glow=(80,140,220,40),
            orbit=(170,185,210,40),
        )
    else:  # white
        return dict(
            surface=(210,218,230), fill_center=(255,255,255), fill_edge=(235,240,248),
            shadow_d=(120,130,155,120), shadow_l=(255,255,255,240),
            rim_glow=(245,250,255,200),
            border_outer=(165,180,210,80), border_inner=(50,90,165,90),
            arc_bg=(185,198,215,90), arc_track=(200,212,225,50),
            text=(25,35,50), text_secondary=(65,80,105),
            dim=(130,148,168), accent=(40,75,155),
            good=(26,127,55), gwarn=(180,130,0), bad=(207,34,46),
            spec_center=(255,255,255,220), spec_spot=(255,255,255,250),
            glow_base=(100,140,200,20),
            dot=(40,75,155,170), dot_glow=(60,100,180,50),
            orbit=(180,195,215,50), 
        )

# =============================================================================
# TAMAÑOS (idénticos al original)
# =============================================================================
SIZES = {
    "Pequeño":  dict(W=170,H=180,cr=36,sr=17,gap=3,aw=3,awm=4,fi=8,fv=9,fl=6,ico=14),
    "Mediano":  dict(W=220,H=240,cr=48,sr=22,gap=4,aw=3,awm=4,fi=9,fv=10,fl=7,ico=17),
    "Grande":   dict(W=280,H=300,cr=62,sr=28,gap=5,aw=4,awm=5,fi=11,fv=12,fl=8,ico=21),
}

# =============================================================================
# SKINS CON ARTE (Temas/Widget, launcher/skin_widget.py)
# =============================================================================
# El arte trae los aros vacíos: el relleno de cada esfera sale del color
# elegido en APARIENCIA, y la central se pone roja mientras el bot trabaja.
# Una vuelta de métricas tarda hasta ~9 s (nvidia-smi y wmic tienen 3 s de
# tope cada uno). Sin medir por más que esto, el hilo se cortó o se colgó.
METRICAS_VENCIDAS = 15

RELLENO_ARTE = {
    "white": ((244, 248, 255), (201, 216, 238)),
    "dark": ((22, 38, 61), (7, 13, 23)),
    "translucent": ((170, 200, 255, 70), (20, 40, 80, 90)),
}
RELLENO_TRABAJANDO = {
    "white": ((255, 225, 225), (242, 163, 163)),
    "dark": ((90, 13, 18), (26, 3, 6)),
    "translucent": ((110, 15, 20, 170), (30, 3, 6, 190)),
}
# (texto principal, texto de las etiquetas)
TEXTO_ARTE = {
    "white": ((15, 27, 45), (59, 75, 99)),
    "dark": ((230, 240, 255), (143, 166, 196)),
    "translucent": ((255, 255, 255), (207, 224, 255)),
}
# Sobre el arte los arcos van siempre en colores vivos: con los apagados del
# Clásico claro no se distinguían del metal.
TONOS_ARTE = {"good": (34, 197, 94), "gwarn": (250, 204, 21), "bad": (239, 68, 68),
              "accent": (56, 189, 248), "work": (239, 68, 68), "dim": (120, 135, 155)}
COLORES_APP = {"Dark": "dark", "Translucido": "translucent"}   # lo demás, claro


def _modo_de_color(app_mode):
    return COLORES_APP.get(app_mode, "white")


def _tono(v):
    """Cómo se pinta un porcentaje: bien, cuidado o mal (como en el Clásico)."""
    if v < 0:  return 'dim'
    if v > 80: return 'bad'
    if v > 60: return 'gwarn'
    return 'good'


# =============================================================================
# WIDGET
# =============================================================================
class ClipBotWidget(QWidget):
    def __init__(self, parent=None, bot_state=None, on_restore_callback=None, saved_pos=None):
        super().__init__(parent)
        self.bot_state = bot_state or {}
        self.on_restore = on_restore_callback
        self._alive = True
        # El hilo de métricas: cuál es el vigente y cuándo midió por última vez.
        self._mt_hilo = None
        self._mt_gen = 0
        self._met_ts = 0.0

        # Ventana frameless, transparente, always on top
        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool |
            Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._clave_cfg = None
        self._arte_cache = {}
        cfg = self._cfg()
        self._configurar(cfg)
        self.setWindowOpacity(cfg.get("widget_opacity", 0.92))

        # Posición
        if saved_pos:
            self.move(saved_pos[0], saved_pos[1])
        else:
            screen = QApplication.primaryScreen().geometry()
            self.move(screen.width() - self.W - 16, 16)

        # Estado
        self._met = {'cpu': 0, 'ram': 0, 'gpu': -1, 'gt': -1, 'ct': -1, 'net': -1}
        self._lock = threading.Lock()
        self._msgs, self._mi = [], 0
        self._spct = [-1, -1, -1]
        self._cpct = 0
        self._sico = ['cpu', 'gpu', 'ram']
        self._slbl = ['CPU', 'GPU', 'RAM']
        self._sval = ['—', '—', '—']
        self._scol = [None, None, None]
        # El tono de cada dato ('good', 'gwarn', 'bad', 'accent', 'work'):
        # el Clásico lo pinta con su paleta y la skin con arte, en vivo.
        self._stono = ['dim', 'dim', 'dim']
        self._ctono = 'accent'
        self._clbl1, self._clbl2 = '', ''
        self._multi, self._multi_t = None, 0.0

        # Drag
        self._drag_pos = None

        # Timers
        self._ui_timer = QTimer(self)
        self._ui_timer.timeout.connect(self._upd)
        self._ui_timer.start(1000)

        self._msg_timer = QTimer(self)
        self._msg_timer.timeout.connect(self._rot_msg)
        self._msg_timer.start(3500)

        # Windows a veces le saca la marca de "siempre visible" cuando el
        # Explorador o el navegador se activan, y el widget quedaba detrás.
        # Se la vuelve a poner cada 2 segundos, sin foco ni movimiento.
        self._arriba_timer = QTimer(self)
        self._arriba_timer.timeout.connect(self._reafirmar_arriba)
        self._arriba_timer.start(2000)

        self._start_mt()

    # =========================================================================
    # CONFIGURACIÓN: skin, color, contenido y tamaño (cambian en vivo)
    # =========================================================================
    def _configurar(self, cfg):
        """Arma lo que depende de APARIENCIA. True si algo cambió."""
        self._cfg_actual = cfg
        clave = (cfg.get("app_mode", "Dark"), cfg.get("widget_size", "Mediano"),
                 cfg.get("widget_mode", "Completo"), cfg.get("widget_skin", "Clasico"))
        if clave == self._clave_cfg:
            return False
        self._clave_cfg = clave
        app_mode, tamano, modo, carpeta = clave
        self.theme_mode = _modo_de_color(app_mode)
        self.dark = (self.theme_mode == "dark")
        self.c = _colors(self.theme_mode)
        self.wmode = modo
        self.sz = SIZES.get(tamano, SIZES["Mediano"])
        try:
            from launcher import skin_widget
            self.skin = skin_widget.cargar(carpeta)
        except Exception as e:
            self.skin = {"tipo": "clasico", "problemas": [str(e)]}
        if not (self.skin.get("tipo") == "arte" and self._geometria_arte(tamano)):
            self.skin = {"tipo": "clasico", "problemas": self.skin.get("problemas", [])}
            self._geometria_clasica()
        for problema in self.skin.get("problemas") or []:
            print(f"Skin del widget: {problema}")
        self.setFixedSize(self.W, self.H)
        self._iconos_cache = {}
        self._fuentes()
        self.update()
        return True

    def _geometria_clasica(self):
        self.W, self.H = self.sz["W"], self.sz["H"]
        # Centro arriba para dar margen a la burbuja inferior
        cx, cy = self.W // 2, self.H // 2 - 8
        cr, sr, gap = self.sz["cr"], self.sz["sr"], self.sz["gap"]
        self.cpos = (cx, cy)
        self.cr, self.sr = cr, sr
        self.radios = [sr, sr, sr]
        dist = cr + sr + gap
        # 0: arriba a la derecha · 1: abajo a la izquierda · 2: abajo a la derecha
        self.spos = [
            (cx + int(dist * 0.88), cy - int(dist * 0.48)),
            (cx - int(dist * 0.72), cy + int(dist * 0.68)),
            (cx + int(dist * 0.62), cy + int(dist * 0.78)),
        ]
        self._arte = None
        self._build_shadow_cache()

    def _geometria_arte(self, tamano):
        """La skin con arte: el tamaño sale del ancho que pide la skin y las
        esferas, de skin.json. False si las imágenes no se pueden leer."""
        imagenes = {}
        for cual in ("normal", "trabajando"):
            ruta = self.skin[cual]
            if ruta not in self._arte_cache:
                self._arte_cache[ruta] = QImage(ruta)
            imagenes[cual] = self._arte_cache[ruta]
            if imagenes[cual].isNull():
                self.skin.setdefault("problemas", []).append(
                    f"no se pudo leer {os.path.basename(ruta)}: se usa el Clásico")
                return False
        base = imagenes["normal"]
        ancho = self.skin["anchos"].get(tamano) or self.skin["anchos"]["Mediano"]
        k = ancho / base.width()
        self.W, self.H = int(round(ancho)), int(round(base.height() * k))
        # Escalada una sola vez, a la densidad de la pantalla: con Windows al
        # 125 o 150 % se ve nítida y no se reescala en cada cuadro.
        try:
            dpr = QApplication.primaryScreen().devicePixelRatio()
        except Exception:
            dpr = 1.0
        self._arte = {}
        for cual, img in imagenes.items():
            pm = QPixmap.fromImage(img.scaled(int(self.W * dpr), int(self.H * dpr),
                                              Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            pm.setDevicePixelRatio(dpr)
            self._arte[cual] = pm
        esf = self.skin["esferas"]
        x, y, r = esf["centro"]
        self.cpos, self.cr = (x * k, y * k), r * k
        self.spos, self.radios = [], []
        for nombre in ("arriba_der", "abajo_izq", "abajo_der"):
            x, y, r = esf[nombre]
            self.spos.append((x * k, y * k))
            self.radios.append(r * k)
        self.sr = min(self.radios)
        self._k = k
        self._shadow_cache = None
        return True

    def _fuentes(self):
        """Una vez por tamaño, no en cada cuadro."""
        cr = self.cr
        self._f_central = QFont("Segoe UI", max(7, int(cr * 0.25)), QFont.Bold)
        self._f_detalle = QFont("Consolas", max(6, int(cr * 0.2)))
        self._f_etiqueta = QFont("Segoe UI", self.sz["fl"], QFont.Bold)
        self._f_valor = QFont("Consolas", self.sz["fv"], QFont.Bold)

    def _reafirmar_arriba(self):
        if not self.isVisible():
            return
        try:
            from shared import frente
            frente.mantener_arriba(int(self.winId()))
        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        try:
            import ctypes
            hwnd = int(self.winId())
            dwm = ctypes.windll.dwmapi
            # Desactivar non-client rendering
            v1 = ctypes.c_int(1)
            dwm.DwmSetWindowAttribute(hwnd, 2, ctypes.byref(v1), 4)
            # Borde color = invisible
            v2 = ctypes.c_uint(0xFFFFFFFE)
            dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(v2), 4)
            # Sin esquinas redondeadas
            v3 = ctypes.c_int(1)
            dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(v3), 4)
            # Sin backdrop
            v4 = ctypes.c_int(1)
            dwm.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(v4), 4)
            # Extender frame con margenes 0
            class MARGINS(ctypes.Structure):
                _fields_ = [
                    ("l", ctypes.c_int),
                    ("r", ctypes.c_int),
                    ("t", ctypes.c_int),
                    ("b", ctypes.c_int),
                ]
            m = MARGINS(0, 0, 0, 0)
            dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(m))
        except Exception as e:
            print(f"DWM error: {e}")

    def _cfg(self):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}

    # =========================================================================
    # CACHE DE SOMBRAS CON BLUR REAL
    # =========================================================================
    def _build_shadow_cache(self):
        """Pre-renderiza sombras y glows, aplica blur real, cachea como QPixmap. """
        img = QImage(self.W, self.H, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor(0, 0, 0, 0))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)

        c = self.c
        cx, cy = self.cpos
        cr, sr = self.cr, self.sr

        # Sombras de burbuja central
        self._draw_bubble_shadows(p, cx, cy, cr, c, is_main=True)
        # Sombras de satélites
        for sx, sy in self.spos:
            self._draw_bubble_shadows(p, sx, sy, sr, c, is_main=False)
        p.end()

        # Aplicar blur real con QGraphicsBlurEffect
        pm = QPixmap.fromImage(img)
        blur_radius = max(10, cr * 0.3)
        scene = QGraphicsScene()
        item = QGraphicsPixmapItem(pm)
        effect = QGraphicsBlurEffect()
        effect.setBlurRadius(blur_radius)
        effect.setBlurHints(QGraphicsBlurEffect.QualityHint)
        item.setGraphicsEffect(effect)
        scene.addItem(item)

        margin = int(blur_radius * 1.5)
        result = QImage(self.W + margin * 2, self.H + margin * 2,
                        QImage.Format_ARGB32_Premultiplied)
        result.fill(Qt.transparent)
        rp = QPainter(result)
        scene.render(rp, QRectF(0, 0, result.width(), result.height()),
                     QRectF(-margin, -margin, result.width(), result.height()))
        rp.end()

        # Máscara radial: fuerza alfa a cero en los bordes del widget
        # Esto elimina cualquier rastro rectangular visible
        mask = QImage(result.width(), result.height(), QImage.Format_ARGB32_Premultiplied)
        mask.fill(Qt.transparent)
        mp = QPainter(mask)
        ecx, ecy = result.width() / 2, result.height() / 2
        mask_r = max(ecx, ecy)
        grad = QRadialGradient(ecx, ecy, mask_r)
        grad.setColorAt(0.0, QColor(255, 255, 255, 255))
        grad.setColorAt(0.8, QColor(255, 255, 255, 255))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        mp.setBrush(QBrush(grad))
        mp.setPen(Qt.NoPen)
        mp.drawRect(0, 0, result.width(), result.height())
        mp.end()
        # Aplicar máscara con DestinationIn (preserva solo donde máscara es opaca)
        rp2 = QPainter(result)
        rp2.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        rp2.drawImage(0, 0, mask)
        rp2.end()

        self._shadow_cache = QPixmap.fromImage(result)
        self._shadow_margin = margin

    def _draw_bubble_shadows(self, p, cx, cy, r, c, is_main=False):
        """Dibuja SOLO las sombras y rim glow de una burbuja (para el cache). """
        spread = r * 0.9 if is_main else r * 0.65

        # Sombra oscura
        shadow_off = r * 0.15
        sd = c['shadow_d']
        for layer in range(10, 0, -1):
            t = layer / 10.0
            lr = r + spread * t
            alpha = int(sd[3] * t * t * 0.7)
            grad = QRadialGradient(cx + shadow_off, cy + shadow_off, lr)
            grad.setColorAt(0.0, QColor(sd[0], sd[1], sd[2], alpha))
            grad.setColorAt(0.5, QColor(sd[0], sd[1], sd[2], int(alpha * 0.4)))
            grad.setColorAt(1.0, QColor(sd[0], sd[1], sd[2], 0))
            p.setBrush(QBrush(grad))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(cx + shadow_off - lr, cy + shadow_off - lr, lr * 2, lr * 2))

        # Sombra clara
        sl = c['shadow_l']
        for layer in range(8, 0, -1):
            t = layer / 8.0
            lr = r + spread * t * 0.8
            alpha = int(sl[3] * t * t * 0.6)
            grad = QRadialGradient(cx - shadow_off, cy - shadow_off, lr)
            grad.setColorAt(0.0, QColor(sl[0], sl[1], sl[2], alpha))
            grad.setColorAt(0.5, QColor(sl[0], sl[1], sl[2], int(alpha * 0.3)))
            grad.setColorAt(1.0, QColor(sl[0], sl[1], sl[2], 0))
            p.setBrush(QBrush(grad))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(cx - shadow_off - lr, cy - shadow_off - lr, lr * 2, lr * 2))

        # Rim glow
        rg = c['rim_glow']
        rim_w = r * 0.15 if is_main else r * 0.12
        for i in range(3):
            rr = r + rim_w + i * 3
            ratio = max(0.01, (rr - rim_w) / rr)
            rim_grad = QRadialGradient(cx, cy, rr)
            a = min(255, rg[3] + 30 - i * 20)
            rim_grad.setColorAt(0.0, QColor(rg[0], rg[1], rg[2], 0))
            rim_grad.setColorAt(ratio, QColor(rg[0], rg[1], rg[2], 0))
            rim_grad.setColorAt(min(1.0, ratio + 0.08), QColor(rg[0], rg[1], rg[2], a))
            rim_grad.setColorAt(1.0, QColor(rg[0], rg[1], rg[2], 0))
            p.setBrush(QBrush(rim_grad))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(cx - rr, cy - rr, rr * 2, rr * 2))

    # =========================================================================
    # PAINT EVENT — sombras cacheadas + elementos sólidos
    # =========================================================================
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        if self._arte:
            self._pintar_arte(p)
            p.end()
            return

        c = self.c
        cx, cy = self.cpos
        cr, sr = self.cr, self.sr

        # --- Sombras con blur real (cacheadas) ---
        if self._shadow_cache:
            m = self._shadow_margin
            p.drawPixmap(-m, -m, self._shadow_cache)

        # --- Órbita punteada ---
        orbit_r = cr + sr + self.sz["gap"] + sr // 2
        self._draw_dashed_circle(p, cx, cy, orbit_r, c['orbit'])

        # --- Burbuja central (solo sólidos) ---
        self._draw_bubble_solid(p, cx, cy, cr, c, is_main=True)
        # Arco bg
        self._draw_arc(p, cx, cy, cr + 5, 100, c['arc_bg'], self.sz["awm"] + 1)
        # Arco progreso
        if self._cpct > 0:
            pc, _ = _pct_col(self._cpct, c)
            self._draw_arc(p, cx, cy, cr + 5, self._cpct, pc + (220,), self.sz["awm"] + 1)
        # Icono central (marca de agua sutil)
        self._draw_icon(p, 'video', cx, cy + cr // 4, self.sz["ico"] + 4, 25)
        # Textos centrales
        p.setFont(self._f_central)
        p.setPen(_qc(c['text']))
        p.drawText(QRectF(cx - cr * 0.8, cy - cr * 0.4, cr * 1.6, cr * 0.35), Qt.AlignCenter, self._clbl1)
        # Achicado si no entra: «Renderizando» se cortaba en el tamaño chico.
        p.setFont(self._ajustada(self._f_detalle, self._clbl2, cr * 1.6))
        p.setPen(_qc(c['text_secondary']))
        p.drawText(QRectF(cx - cr * 0.8, cy + cr * 0.05, cr * 1.6, cr * 0.35), Qt.AlignCenter, self._clbl2)

        # --- Burbujas pequeñas ---
        for i, (sx, sy) in enumerate(self.spos):
            pi = self._spct[i]
            self._draw_bubble_solid(p, sx, sy, sr, c, is_main=False)
            # Arco bg + progreso
            self._draw_arc(p, sx, sy, sr + 4, 100, c['arc_bg'], self.sz["aw"] + 1)
            if pi > 0:
                ci, _ = _pct_col(pi, c)
                self._draw_arc(p, sx, sy, sr + 4, pi, ci + (220,), self.sz["aw"] + 1)
            # Punto luminoso en borde con glow
            angle = math.radians(45)
            dx_d = (sr + 4) * math.cos(angle)
            dy_d = (sr + 4) * math.sin(angle)
            # Glow del punto
            dg = c['dot_glow']
            dot_glow_r = max(4, sr // 4)
            glow_grad = QRadialGradient(sx + dx_d, sy - dy_d, dot_glow_r)
            glow_grad.setColorAt(0.0, _qc(dg))
            glow_grad.setColorAt(1.0, QColor(dg[0], dg[1], dg[2], 0))
            p.setBrush(QBrush(glow_grad))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(sx + dx_d - dot_glow_r, sy - dy_d - dot_glow_r,
                                 dot_glow_r * 2, dot_glow_r * 2))
            # Punto
            p.setBrush(QBrush(_qc(c['dot'])))
            dot_r = max(2, sr // 8)
            p.drawEllipse(QRectF(sx + dx_d - dot_r, sy - dy_d - dot_r, dot_r * 2, dot_r * 2))
            # Icono
            ico_name = self._sico[i] if i < len(self._sico) else 'video'
            ico_small = max(10, self.sz["ico"] - 6)
            self._draw_icon(p, ico_name, sx, sy - sr // 3 - 2, ico_small, 140)
            # Textos
            p.setFont(self._ajustada(self._f_etiqueta, self._slbl[i], sr * 2))
            p.setPen(_qc(c['text']))
            p.drawText(QRectF(sx - sr, sy - sr * 0.18, sr * 2, int(sr * 0.65)), Qt.AlignCenter, self._slbl[i])
            p.setFont(self._f_valor)
            col = self._scol[i] if self._scol[i] else c['accent']
            p.setPen(_qc(col))
            p.drawText(QRectF(sx - sr, sy + sr * 0.35, sr * 2, int(sr * 0.75)), Qt.AlignCenter, self._sval[i])

        p.end()

    # --- Skin con arte ---
    def _pintar_arte(self, p):
        """Relleno de las esferas, el arte encima y, sobre el arte, los arcos
        y los textos. El arte trae los aros vacíos (launcher/skin_widget.py)."""
        k = self._k
        modo = self.theme_mode
        trabajando = self._bot_on() and self._bot_act()
        texto, etiqueta = (_qc(t) for t in TEXTO_ARTE[modo])
        esferas = [(self.cpos, self.cr, True)] + [
            (pos, r, False) for pos, r in zip(self.spos, self.radios)]

        # 1. El relleno, debajo del arte: el color elegido en APARIENCIA.
        p.setPen(Qt.NoPen)
        for (x, y), r, central in esferas:
            a, b = (RELLENO_TRABAJANDO if trabajando and central else RELLENO_ARTE)[modo]
            grad = QRadialGradient(QPointF(x - r * 0.3, y - r * 0.35), r * 1.3)
            grad.setColorAt(0.0, _qc(a))
            grad.setColorAt(1.0, _qc(b))
            p.setBrush(QBrush(grad))
            p.drawEllipse(QPointF(x, y), r + 1.5, r + 1.5)

        # 2. El arte: rojo mientras el bot trabaja.
        p.drawPixmap(0, 0, self._arte["trabajando" if trabajando else "normal"])

        # 3. Los arcos de avance, por dentro del aro, pegados al borde.
        datos = [(self._cpct, self._ctono)] + list(zip(self._spct, self._stono))
        for ((x, y), r, central), (pct, tono) in zip(esferas, datos):
            if pct is None or pct <= 0:
                continue
            separacion = (9 if central else 7) * k
            pen = QPen(_qc(TONOS_ARTE.get(tono, TONOS_ARTE['accent'])),
                       max(2.0, separacion * 2.2))
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            rr = r - separacion
            p.drawArc(QRectF(x - rr, y - rr, rr * 2, rr * 2), 90 * 16,
                      -int(min(100, pct) / 100 * 360 * 16))

        # 4. Los textos, achicados si no entran en la esfera.
        (x, y), r, _ = esferas[0]
        self._texto_en(p, x, y - r * 0.22, self._clbl1, r * 0.42, False, texto, r * 1.5)
        self._texto_en(p, x, y + r * 0.29, self._clbl2, r * 0.23, True, texto, r * 1.5)
        for i, ((x, y), r, _) in enumerate(esferas[1:]):
            color = _qc(TONOS_ARTE.get(self._stono[i], TONOS_ARTE['accent']))
            self._texto_en(p, x, y - r * 0.2, self._slbl[i], r * 0.27, True, etiqueta, r * 1.55)
            self._texto_en(p, x, y + r * 0.25, self._sval[i], r * 0.37, True, color, r * 1.55)

    @staticmethod
    def _ajustada(fuente, texto, ancho_max):
        """La fuente, achicada hasta que el texto entre en ese ancho."""
        if not texto or QFontMetrics(fuente).horizontalAdvance(texto) <= ancho_max:
            return fuente
        f = QFont(fuente)
        tam = f.pointSizeF()
        while tam > 5 and QFontMetrics(f).horizontalAdvance(texto) > ancho_max:
            tam -= 0.5
            f.setPointSizeF(tam)
        return f

    def _texto_en(self, p, cx, cy, texto, alto, negrita, color, ancho_max):
        if not texto:
            return
        f = QFont("Segoe UI")
        f.setBold(negrita)
        px = max(6, int(alto))
        f.setPixelSize(px)
        while px > 6 and QFontMetrics(f).horizontalAdvance(texto) > ancho_max:
            px -= 1
            f.setPixelSize(px)
        p.setFont(f)
        p.setPen(color)
        p.drawText(QRectF(cx - ancho_max / 2, cy - px, ancho_max, px * 2), Qt.AlignCenter, texto)

    # --- Primitivas de dibujo ---
    def _draw_bubble_solid(self, p, cx, cy, r, c, is_main=False):
        """Dibuja cuerpo sólido de la burbuja (sin sombras, esas están en cache). """
        # Cuerpo — gradiente convexo dramático
        fc, fe, sf = c['fill_center'], c['fill_edge'], c['surface']
        body_grad = QRadialGradient(cx - r * 0.25, cy - r * 0.25, r * 1.4)
        body_grad.setColorAt(0.0, _qc(fc))
        body_grad.setColorAt(0.3, _qc(fc))
        body_grad.setColorAt(0.6, _qc(fe))
        body_grad.setColorAt(0.85, _qc(sf))
        edge = (max(0, sf[0]-15), max(0, sf[1]-15), max(0, sf[2]-10))
        if len(sf) == 4: edge = edge + (sf[3],)
        body_grad.setColorAt(1.0, _qc(edge))
        p.setBrush(QBrush(body_grad))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))

        # Borde exterior fino
        pen = QPen(_qc(c['border_outer']), 1.5 if is_main else 1.0)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))

        # Segundo anillo interior
        inner_pen = QPen(_qc(c['border_inner']), 0.8 if is_main else 0.6)
        p.setPen(inner_pen)
        gap = 4 if is_main else 3
        ir = r - gap
        p.drawEllipse(QRectF(cx - ir, cy - ir, ir * 2, ir * 2))

        # Reflejo especular grande
        if is_main:
            scx, scy, sr2 = cx - r * 0.28, cy - r * 0.32, r * 0.7
        else:
            scx, scy, sr2 = cx - r * 0.22, cy - r * 0.28, r * 0.55
        spec_grad = QRadialGradient(scx, scy, sr2)
        spec_grad.setColorAt(0.0, _qc(c['spec_spot']))
        spec_grad.setColorAt(0.25, _qc(c['spec_center']))
        spec_grad.setColorAt(0.7, QColor(255, 255, 255, 0))
        spec_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(QBrush(spec_grad))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(scx - sr2, scy - sr2, sr2 * 2, sr2 * 2))

    def _draw_arc(self, p, cx, cy, r, pct, col, width):
        if pct <= 0:
            return
        pen = QPen(_qc(col), width)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        rect = QRectF(cx - r, cy - r, r*2, r*2)
        start_angle = 90 * 16  # Qt usa 1/16 de grado, 90° = arriba
        span_angle = -int((pct / 100) * 360 * 16)
        p.drawArc(rect, start_angle, span_angle)

    def _draw_dashed_circle(self, p, cx, cy, r, col):
        pen = QPen(_qc(col), 1.5)
        pen.setDashPattern([4, 6])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(cx - r, cy - r, r*2, r*2))

    def _tint_pixmap(self, pixmap, color):
        """Tiñe un pixmap manteniendo su forma (alfa). Para iconos en tema Light."""
        tinted = QPixmap(pixmap.size())
        tinted.fill(QColor(0, 0, 0, 0))
        tp = QPainter(tinted)
        tp.drawPixmap(0, 0, pixmap)
        tp.setCompositionMode(QPainter.CompositionMode_SourceIn)
        tp.fillRect(tinted.rect(), _qc(color))
        tp.end()
        return tinted

    def _draw_icon(self, p, name, cx, cy, size, alpha):
        if name not in _ICONOS_B64:
            return
        ico = self._iconos_cache.get((name, size))
        if ico is None:
            ico = _load_icon_pixmap(_ICONOS_B64[name]).scaled(
                size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            if not self.dark:
                ico = self._tint_pixmap(ico, self.c['text'])
            self._iconos_cache[(name, size)] = ico
        p.setOpacity(alpha / 255.0)
        p.drawPixmap(int(cx - size/2), int(cy - size/2), ico)
        p.setOpacity(1.0)

    # =========================================================================
    # HILO DE MÉTRICAS
    # =========================================================================
    def _start_mt(self):
        """Arranca el hilo de métricas, salvo que ya haya uno vivo y al día.

        Esconder el widget (el launcher vuelve al frente) corta el hilo. Antes
        no se volvía a arrancar al mostrarlo: los números quedaban congelados
        en lo último que midió, aunque la PC ya estuviera tranquila. Si el
        hilo vigente se colgó (nvidia-smi que no contesta), se arranca otro y
        el colgado, cuando vuelva, se va solo: ya no es el vigente.
        """
        vivo = self._mt_hilo is not None and self._mt_hilo.is_alive()
        if vivo and time.time() - self._met_ts < METRICAS_VENCIDAS:
            return
        self._mt_gen += 1
        gen = self._mt_gen

        def loop():
            while self._alive and self._mt_gen == gen:
                cpu = get_cpu()
                ram = get_ram()
                gpu, gt = get_gpu()
                net = get_net()
                ct = get_cpu_temp()
                with self._lock:
                    if self._mt_gen != gen:
                        break
                    self._met = {'cpu': cpu, 'ram': ram, 'gpu': gpu, 'gt': gt, 'ct': ct, 'net': net}
                    self._met_ts = time.time()
                time.sleep(2)

        self._met_ts = time.time()      # le da tiempo de medir antes de darlo por colgado
        self._mt_hilo = threading.Thread(target=loop, daemon=True)
        self._mt_hilo.start()

    def _gm(self):
        with self._lock:
            return self._met.copy()

    # =========================================================================
    # LÓGICA (idéntica al original)
    # =========================================================================
    def _segundos_para_subida(self):
        """Segundos hasta la proxima subida. -1 si no hay una programada.

        Se calcula acá contra el reloj local: el bot manda `next_upload_ts` una
        sola vez y el widget hace la resta. Asi la cuenta avanza sola.
        """
        ts = self.bot_state.get('next_upload_ts', 0)
        if not ts:
            return -1
        # ceil y no int: int() trunca, asi que a falta de 60.9s devolvia 60 y
        # la cuenta regresiva arrancaba un segundo antes de tiempo. Ademas, con
        # medio segundo restante conviene mostrar "1s" y no "0s".
        return math.ceil(ts - time.time())

    def _texto_proxima_subida(self):
        """Como en CONTROL: la próxima subida en mm:ss. None si no hay."""
        s = self._segundos_para_subida()
        if s < 0:
            # Compatibilidad: si el bot todavia manda minutos, usarlos.
            n = self.bot_state.get('next_upload_min', 0)
            return f"⏳ Subida en {n} min" if n > 0 else None
        if s <= 0:
            return "⏳ Subiendo ahora"
        return f"⏳ Subida en {s // 60:02d}:{s % 60:02d}"

    def _en_cuenta_regresiva(self):
        """True durante el último minuto antes de subir."""
        s = self._segundos_para_subida()
        return 0 < s <= 60

    def _texto_ultima_subida(self):
        """Hace cuanto fue la ultima subida, calculado desde la marca de tiempo."""
        ts = self.bot_state.get('last_upload_ts', 0)
        if not ts:
            return self.bot_state.get('last_upload_ago', '')
        seg = int(time.time() - ts)
        if seg < 0:
            return ''
        if seg < 60:
            return f"hace {seg}s"
        if seg < 3600:
            return f"hace {seg // 60}m"
        if seg < 86400:
            return f"hace {seg // 3600}h"
        return f"hace {seg // 86400}d"

    def _bot_on(self):
        return self.bot_state.get('bot_running', False)

    def _bot_act(self):
        return self.bot_state.get('status', 'idle') in ('rendering', 'uploading')

    def _gamer(self):
        if self.wmode == "Gamer": return True
        # «ClipBot» es como se llamaba antes el modo YouClips (10/10).
        if self.wmode in ("YouClips", "ClipBot"): return False
        return not self._bot_act()

    def _progreso(self):
        """El avance que muestra CONTROL (0-100), o -1 si no se sabe."""
        try:
            return int(self.bot_state.get('progreso', -1))
        except (TypeError, ValueError):
            return -1

    def _multiclips(self):
        """(esperan, de cuántos) con Multiclips prendido, o None. Se lee de
        la espera del bot cada 3 segundos."""
        ahora = time.time()
        if ahora - self._multi_t < 3:
            return self._multi
        self._multi_t = ahora
        try:
            from pipeline import multiclips, edicion
            cfg = getattr(self, "_cfg_actual", None) or {}
            if not multiclips.prendido(cfg):
                self._multi = None
            else:
                esperan = sum(1 for c in multiclips.leer() if not c.get('apartado'))
                self._multi = (esperan, multiclips.maximo_clips(edicion.tope(cfg)))
        except Exception:
            self._multi = None
        return self._multi

    def _cpct_calc(self):
        if not self._bot_on():
            m = self._gm()
            v = [x for x in [m['cpu'], m['ram'], m['gpu']] if x >= 0]
            return sum(v) / len(v) if v else 0
        bs = self.bot_state
        if self._bot_act():
            # El avance real; sin él (mirando el clip, subiendo), el aro lleno.
            pr = self._progreso()
            return pr if pr >= 0 else 100
        t, mx = bs.get('videos_today', 0), bs.get('max_daily', 5)
        return (t / mx * 100) if mx > 0 else 0

    def _texto_cola(self):
        q = self.bot_state.get('queue_count', 0)
        return f"📦 {q} en cola" if q else "📦 Nada en cola"

    def _msgs_build(self):
        """Los mensajes de la esfera central, con las mismas palabras que
        CONTROL: En espera, Renderizando, Subiendo, Modo LOCAL."""
        bs = self.bot_state
        if not self._bot_on():
            return ["💤 YouClips apagado", "🖱️ Doble clic"]
        st = bs.get('status', 'idle')
        hoy = f"📊 Hoy {bs.get('videos_today', 0)}/{bs.get('max_daily', 5)}"
        ms = []
        if st == 'rendering':
            # La etapa que se ve en la consola («Mirando el clip», «Uniendo
            # los clips», «Renderizando»), con su ícono.
            ms.append(bs.get('etapa') or "🔥 Renderizando")
            if bs.get('current_video'): ms.append(f"🎬 {bs['current_video'][:18]}")
            if bs.get('game'): ms.append(f"🎮 {bs['game'][:16]}")
            if bs.get('font_used'): ms.append(f"🔤 {bs['font_used']}")
            if bs.get('music_used'): ms.append(f"🎵 {bs['music_used'][:16]}")
        elif st == 'uploading':
            plataforma = bs.get('current_platform', '')
            ms.append(f"📤 Subiendo a {plataforma}" if plataforma else "📤 Subiendo")
            if bs.get('current_video'): ms.append(f"🎬 {bs['current_video'][:18]}")
            ms.append(hoy)
        elif st == 'paused':
            ms += ["💾 Modo LOCAL", self._texto_cola(), hoy]
        else:
            ms += ["👁️ En espera", hoy]
            g = bs.get('game', '')
            if g: ms.append(f"🎮 {g[:16]}")
            prox = self._texto_proxima_subida()
            if prox: ms.append(prox)
            if bs.get('queue_count', 0) > 0: ms.append(self._texto_cola())
            multi = self._multiclips()
            if multi and multi[0] > 0: ms.append(f"🎞️ Multiclips {multi[0]} de {multi[1]}")
            la = self._texto_ultima_subida()
            if la: ms.append(f"🕐 Última {la}")
        if (getattr(self, "_cfg_actual", None) or {}).get('modo_prueba'):
            ms.append("🧪 Modo prueba")
        return ms

    # =========================================================================
    # UPDATE LOOP
    # =========================================================================
    def _rot_msg(self):
        self._mi += 1
        self._mostrar_mensaje()

    def _mostrar_mensaje(self):
        """El mensaje de turno, recalculado: la cuenta regresiva y el avance
        cambian cada segundo aunque el mensaje no rote. En el último minuto
        la cuenta regresiva queda fija, para verla bajar de a uno."""
        self._msgs = self._msgs_build()
        if self._bot_on() and self._en_cuenta_regresiva():
            msg = self._texto_proxima_subida()
        else:
            msg = self._msgs[self._mi % len(self._msgs)]
        partes = msg.split(' ', 1)
        self._clbl1 = partes[0]
        self._clbl2 = partes[1] if len(partes) == 2 else ""
        self.update()

    def _dato(self, i, etiqueta, valor, pct, tono):
        """Una esfera chica: lo que dice, cuánto se llena y de qué color."""
        c = self.c
        self._slbl[i], self._sval[i] = etiqueta, valor
        self._spct[i] = pct if pct is not None and pct >= 0 else -1
        self._stono[i] = tono
        self._scol[i] = {'work': c['bad'], 'accent': c['accent']}.get(tono, c.get(tono))

    def _upd(self):
        # Visible y sin medir hace rato: el hilo se cortó o se colgó.
        if self._alive and self.isVisible() and time.time() - self._met_ts > METRICAS_VENCIDAS:
            self._start_mt()
        self._cpct = self._cpct_calc()
        if not self._bot_on():
            self._ctono = _tono(self._cpct)
        else:
            self._ctono = 'work' if self._bot_act() else 'accent'
        self._mostrar_mensaje()

        if not self._bot_on() or self._gamer():
            self._sico = ['cpu', 'gpu', 'ram']
            m = self._gm()
            self._dato(0, f"CPU {m['ct']}°" if m['ct'] >= 0 else "CPU",
                       f"{int(m['cpu'])}%" if m['cpu'] >= 0 else "—", m['cpu'], _tono(m['cpu']))
            self._dato(1, f"GPU {m['gt']}°" if m['gt'] >= 0 else "GPU",
                       f"{m['gpu']}%" if m['gpu'] >= 0 else "—", m['gpu'], _tono(m['gpu']))
            self._dato(2, "RAM", f"{int(m['ram'])}%" if m['ram'] >= 0 else "—",
                       m['ram'], _tono(m['ram']))
        else:
            self._sico = ['video', 'video', 'video']
            bs = self.bot_state
            t, mx = bs.get('videos_today', 0), bs.get('max_daily', 5)
            self._dato(0, "Hoy", f"{t}/{mx}", min(100, (t / mx * 100) if mx > 0 else 0), 'good')
            multi = self._multiclips()
            if multi and multi[0] > 0:
                n, de = multi
                self._dato(1, "Multi", f"{n} de {de}", min(100, n / max(1, de) * 100), 'accent')
            else:
                q = bs.get('queue_count', 0)
                self._dato(1, "Cola", str(q), min(100, q * 20), 'accent' if q else 'dim')
            st = bs.get('status', 'idle')
            if st == 'rendering':
                pr = self._progreso()
                self._dato(2, "Render", f"{pr}%" if pr >= 0 else "⚙", pr, 'work')
            elif st == 'uploading':
                self._dato(2, "Subiendo", "↑", -1, 'work')
            elif st == 'paused':
                self._dato(2, "Local", "❚❚", -1, 'accent')
            else:
                self._dato(2, "En espera", "✔", -1, 'good')

        self.update()  # Trigger repaint

    # =========================================================================
    # EVENTOS (drag & doble click)
    # =========================================================================
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_pos and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        try:
            pos_file = os.path.join(SISTEMA_DIR, "widget_pos.json")
            with open(pos_file, 'w') as f:
                json.dump({"x": self.x(), "y": self.y()}, f)
        except Exception:
            pass

    def mouseDoubleClickEvent(self, event):
        # El launcher es otro proceso: sin este permiso, Windows no lo deja
        # ponerse adelante y aparecía detrás de lo que estuviera abierto. El
        # que puede darlo es este, al que le acaban de hacer doble clic.
        try:
            from shared import frente
            frente.ceder_el_frente()
        except Exception:
            pass
        # Escribir evento restore para que el Launcher lo lea
        try:
            evt_file = os.path.join(SISTEMA_DIR, "widget_event.json")
            tmp = evt_file + ".tmp"
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({"event": "restore"}, f)
            os.replace(tmp, evt_file)
        except Exception:
            pass
        # También llamar callback si existe (modo embebido)
        if self.on_restore:
            self.on_restore()

    # =========================================================================
    # CICLO DE VIDA (misma interfaz que el original)
    # =========================================================================
    def show(self):
        self._alive = True
        super().show()
        self._start_mt()
        if not self._ui_timer.isActive():
            self._ui_timer.start(1000)
        if not self._msg_timer.isActive():
            self._msg_timer.start(3500)

    def hide(self):
        self._alive = False
        super().hide()

    def kill(self):
        self._alive = False
        self._ui_timer.stop()
        self._msg_timer.stop()
        self.close()

# =============================================================================
# STANDALONE (para testear sin Launcher)
# =============================================================================
if __name__ == '__main__':
    from shared.certificados import usar_certificados_de_windows
    usar_certificados_de_windows()
    import signal
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    app = QApplication(sys.argv)

    # Leer config inicial
    cfg = {}
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            cfg = json.load(f)
    except Exception:
        pass

    # Leer bot_state inicial
    bot_state = {}
    state_file = os.path.join(SISTEMA_DIR, "widget_state.json")
    try:
        with open(state_file, 'r', encoding='utf-8') as f:
            bot_state = json.load(f)
    except Exception:
        pass

    saved_pos = None
    try:
        pos_file = os.path.join(SISTEMA_DIR, "widget_pos.json")
        with open(pos_file, 'r') as f:
            pos_data = json.load(f)
            saved_pos = (pos_data["x"], pos_data["y"])
    except Exception:
        pass
    w = ClipBotWidget(bot_state=bot_state, saved_pos=saved_pos)
    w.show()

    # --- IPC: Polling de comandos (widget_cmd.json) ---
    cmd_file = os.path.join(SISTEMA_DIR, "widget_cmd.json")

    def poll_commands():
        try:
            if not os.path.exists(cmd_file):
                return
            tmp = cmd_file + ".reading"
            os.replace(cmd_file, tmp)
            with open(tmp, 'r', encoding='utf-8') as f:
                data = json.load(f)
            os.remove(tmp)
            cmd = data.get("cmd", "")
            if cmd == "show":
                w.show()
            elif cmd == "hide":
                w.hide()
            elif cmd == "kill":
                w.kill()
                app.quit()
        except Exception:
            pass

    cmd_timer = QTimer()
    cmd_timer.timeout.connect(poll_commands)
    cmd_timer.start(250)

    # --- IPC: Polling de estado del bot (widget_state.json) ---
    def poll_state():
        try:
            if not os.path.exists(state_file):
                return
            with open(state_file, 'r', encoding='utf-8') as f:
                new_state = json.load(f)
            w.bot_state.update(new_state)
        except Exception:
            pass

    state_timer = QTimer()
    state_timer.timeout.connect(poll_state)
    state_timer.start(500)

    # --- IPC: Polling de config (skin, color, contenido, tamaño, opacidad) ---
    # Lo de APARIENCIA vale en vivo: antes solo se miraba el color (y el
    # translúcido caía en claro), y la skin, el tamaño y el contenido
    # recién cambiaban al reabrir el widget.
    _ultima_opacidad = [cfg.get("widget_opacity", 0.92)]

    def poll_config():
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                c = json.load(f)
        except Exception:
            return
        if w._configurar(c):
            w._upd()
        op = c.get("widget_opacity", 0.92)
        if op != _ultima_opacidad[0]:
            _ultima_opacidad[0] = op
            w.setWindowOpacity(op)

    config_timer = QTimer()
    config_timer.timeout.connect(poll_config)
    config_timer.start(1000)

    sys.exit(app.exec())