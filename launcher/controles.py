# -*- coding: utf-8 -*-
"""Controles reutilizables: botones segmentados, sliders float y ToggleSwitch."""
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QPushButton, QButtonGroup, QSlider, QCheckBox,
)
from PySide6.QtCore import Qt, QPropertyAnimation, Property, QRectF, QEasingCurve
from PySide6.QtGui import QPainter, QColor

def create_segmented_button(parent, values, callback=None):
    """Crea un grupo de botones exclusivos que simulan CTkSegmentedButton."""
    container = QWidget(parent)
    layout = QHBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    group = QButtonGroup(container)
    group.setExclusive(True)
    buttons = {}
    for i, val in enumerate(values):
        btn = QPushButton(val)
        btn.setCheckable(True)
        btn.setProperty("segmented", True)
        btn.setProperty("position", "first" if i == 0 else ("last" if i == len(values)-1 else "middle"))
        group.addButton(btn, i)
        layout.addWidget(btn)
        buttons[val] = btn
    if callback:
        group.buttonClicked.connect(lambda btn: callback(btn.text()))
    container._group = group
    container._buttons = buttons
    container._layout = layout
    return container

def get_segmented_value(container):
    btn = container._group.checkedButton()
    return btn.text() if btn else ""

def set_segmented_value(container, value):
    if value in container._buttons:
        container._buttons[value].setChecked(True)

def create_float_slider(parent, min_val, max_val, value=0.0, callback=None, step=0.01):
    factor = int(1.0 / step)
    slider = QSlider(Qt.Horizontal, parent)
    slider.setMinimum(int(min_val * factor))
    slider.setMaximum(int(max_val * factor))
    slider.setValue(int(value * factor))
    slider._factor = factor
    if callback:
        slider.valueChanged.connect(lambda v: callback(v / factor))
    return slider

def get_float_value(slider):
    return slider.value() / slider._factor

def set_float_value(slider, val):
    slider.setValue(int(val * slider._factor))

class ToggleSwitch(QCheckBox):
    """Toggle switch tipo iOS/pill que reemplaza QCheckBox para on/off.

    Los cuatro colores se pueden pasar por `colores`. Sin ese argumento queda
    EXACTAMENTE como estaba: el launcher viejo lo construye sin tocarlo y no se
    entera de nada. El launcher nuevo le pasa los de la skin, porque si no una
    skin puede cambiar la interfaz entera y los interruptores de AJUSTES se
    quedan celestes igual.
    """

    COLORES = {
        "encendido": "#2f81f7",
        "apagado": "#30363d",
        "perilla": "#ffffff",
        "texto": "#e2e8f0",
    }

    def __init__(self, parent=None, text="", colores=None):
        super().__init__(text, parent)
        self.colores = dict(self.COLORES)
        if colores:
            # Solo las claves conocidas: una skin no puede meter una quinta.
            self.colores.update({k: v for k, v in colores.items()
                                 if k in self.COLORES})
        self._handle_pos = 3.0
        self.setFixedHeight(24)
        self.stateChanged.connect(self._on_state_changed)
        self._animation = QPropertyAnimation(self, b"handle_pos", self)
        self._animation.setDuration(150)
        self._animation.setEasingCurve(QEasingCurve.InOutCubic)

    def _get_handle_pos(self):
        return self._handle_pos

    def _set_handle_pos(self, pos):
        self._handle_pos = pos
        self.update()

    handle_pos = Property(float, _get_handle_pos, _set_handle_pos)

    def _on_state_changed(self, state):
        self._animation.stop()
        if state:
            self._animation.setStartValue(self._handle_pos)
            self._animation.setEndValue(self._track_width() - self._handle_size() - 3)
        else:
            self._animation.setStartValue(self._handle_pos)
            self._animation.setEndValue(3.0)
        self._animation.start()

    def _track_width(self):
        return 44

    def _handle_size(self):
        return 18

    def sizeHint(self):
        from PySide6.QtCore import QSize
        text_width = self.fontMetrics().horizontalAdvance(self.text()) if self.text() else 0
        total_width = self._track_width() + (8 + text_width if text_width > 0 else 0)
        return QSize(total_width, 24)

    def minimumSizeHint(self):
        from PySide6.QtCore import QSize
        text_width = self.fontMetrics().horizontalAdvance(self.text()) if self.text() else 0
        total_width = self._track_width() + (8 + text_width if text_width > 0 else 0)
        return QSize(total_width, 24)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        tw = self._track_width()
        hs = self._handle_size()
        track_rect = QRectF(0, (self.height() - 22) / 2, tw, 22)
        if self.isChecked():
            track_color = QColor(self.colores["encendido"])
        else:
            track_color = QColor(self.colores["apagado"])
        p.setBrush(track_color)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(track_rect, 11, 11)
        handle_y = (self.height() - hs) / 2
        handle_rect = QRectF(self._handle_pos, handle_y, hs, hs)
        p.setBrush(QColor(self.colores["perilla"]))
        p.setPen(Qt.NoPen)
        p.drawEllipse(handle_rect)
        if self.text():
            p.setPen(QColor(self.colores["texto"]))
            text_x = tw + 8
            p.drawText(int(text_x), 0, self.width() - int(text_x), self.height(),
                       Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()
