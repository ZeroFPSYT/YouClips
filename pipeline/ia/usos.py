# -*- coding: utf-8 -*-
"""Qué IA hace cada cosa: lo que se eligió en AJUSTES → IA.

En config.json:
    "ia_usos": {"titulos": {"proveedor": "anthropic",
                            "modelo": "claude-sonnet-5-5", "esfuerzo": "high"}}
    "ia_respaldo": true      # si la elegida falla, la de siempre

Sin nada elegido para un uso, lo hace la de siempre (Groq, Gemini, Ollama),
igual que antes. Las claves siguen en el .env (pipeline/claves.py).
"""
from pipeline.ia import cliente
from pipeline.ia.proveedores import PROVEEDORES, USOS


def _config(config=None):
    if config is not None:
        return config
    from pipeline.config import GLOBAL_CONFIG
    return GLOBAL_CONFIG


def elegido(uso, config=None):
    """{"proveedor", "modelo", "esfuerzo"} o None si va la de siempre."""
    eleccion = (_config(config).get("ia_usos") or {}).get(uso)
    if not isinstance(eleccion, dict):
        return None
    if eleccion.get("proveedor") not in PROVEEDORES or not eleccion.get("modelo"):
        return None
    return eleccion


def respaldo(config=None):
    return bool(_config(config).get("ia_respaldo", True))


def todos(config=None):
    return {uso: e for uso in USOS if (e := elegido(uso, config))}


def nombre(eleccion):
    return PROVEEDORES[eleccion["proveedor"]]["nombre"]


def pedir(eleccion, prompt, imagenes=None, max_tokens=4096, ruta_env=None, _pedir=None):
    """Le pide a la IA elegida, rotando sus claves. Lanza si ninguna anduvo."""
    from pipeline import claves
    keys = claves.leer(eleccion["proveedor"], ruta_env)
    if not keys:
        raise claves.SinKeys(f"no hay clave de {nombre(eleccion)}")
    llamar = _pedir or cliente.pedir
    return claves.rotar(keys, lambda k: llamar(
        eleccion["proveedor"], k, eleccion["modelo"], prompt,
        esfuerzo=eleccion.get("esfuerzo"), imagenes=imagenes, max_tokens=max_tokens))


def motivo(error):
    """Por qué no contestó, en criollo y sin nombrar a la IA."""
    codigo = getattr(error, "codigo", None)
    if codigo in (401, 403):
        return "la clave no funciona"
    if codigo == 402:
        return "la cuenta no tiene saldo"
    if codigo == 429:
        return "sin cupo o sin saldo por ahora"
    if codigo == 404:
        return "ese modelo ya no existe"
    if codigo and codigo >= 500:
        return "el servicio está caído"
    if "SinKeys" in type(error).__name__:
        return "falta la clave"
    return "no contestó"
