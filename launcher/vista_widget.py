# -*- coding: utf-8 -*-
"""El widget dibujado a una imagen, para APARIENCIA → WIDGET.

Se usa el widget de verdad (widget/flotante.py), sin mostrarlo:
sin hilo de métricas ni temporizadores, con datos de muestra. Así la vista
previa es exactamente lo que se ve al minimizar.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap

# Lo que muestra cada estado de la vista previa.
ESTADOS = {
    "Apagado": {},
    "En espera": {"bot_running": True, "status": "idle", "videos_today": 2,
                  "max_daily": 5, "game": "Warzone"},
    "Render": {"bot_running": True, "status": "rendering", "progreso": 62,
               "etapa": "🔥 Renderizando", "videos_today": 2, "max_daily": 5},
}
METRICAS = {'cpu': 37, 'ram': 58, 'gpu': 64, 'gt': 61, 'ct': 55, 'net': 1}


def imagen(carpeta, app_mode="Dark", estado="En espera", tamano="Grande"):
    """El widget con esa skin, color y estado, como imagen."""
    from widget import flotante as WP
    conf = {"app_mode": app_mode, "widget_size": tamano, "widget_mode": "Completo",
            "widget_skin": carpeta}

    class _Muestra(WP.ClipBotWidget):
        def _cfg(self):
            return dict(conf)

        def _start_mt(self):
            pass

    w = _Muestra(bot_state=dict(ESTADOS.get(estado, {})), saved_pos=(0, 0))
    try:
        for t in (w._ui_timer, w._msg_timer, w._arriba_timer):
            t.stop()
        w._met = dict(METRICAS)
        w._upd()
        return w.grab().toImage()
    finally:
        w._alive = False
        w.deleteLater()


def escenario(img, ancho, alto):
    """La imagen sobre un fondo de escritorio oscuro, centrada y a escala."""
    lienzo = QImage(ancho, alto, QImage.Format_ARGB32)
    p = QPainter(lienzo)
    fondo = QLinearGradient(0, 0, ancho, alto)
    fondo.setColorAt(0, QColor("#2b3a4f"))
    fondo.setColorAt(1, QColor("#0b0f17"))
    p.fillRect(lienzo.rect(), fondo)
    if not img.isNull():
        chica = img.scaled(int(ancho * 0.88), int(alto * 0.88), Qt.KeepAspectRatio,
                           Qt.SmoothTransformation)
        p.drawImage((ancho - chica.width()) // 2, (alto - chica.height()) // 2, chica)
    p.end()
    return QPixmap.fromImage(lienzo)
