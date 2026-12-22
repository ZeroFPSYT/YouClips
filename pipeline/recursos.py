# -*- coding: utf-8 -*-
"""Control de carga del sistema (modo gamer)."""

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False
    # Al tener UTF-8 configurado arriba, este print ya es seguro
    print("⚠️ ADVERTENCIA: 'psutil' no está instalado. El control de CPU será menos preciso.")

def check_recursos():
    """Devuelve True si el sistema está libre para renderizar."""
    if not PSUTIL_AVAILABLE: return True
    try:
        # Si la CPU está al 85% o más, asumimos que estás jugando
        if psutil.cpu_percent(interval=0.5) > 85.0:
            return False
        # Chequeo de RAM opcional (>90% ocupada)
        if psutil.virtual_memory().percent > 90.0:
            return False
    except Exception: pass
    return True
