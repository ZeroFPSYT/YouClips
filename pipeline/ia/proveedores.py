# -*- coding: utf-8 -*-
"""Las IAs que se pueden traer con clave propia, y lo que sabe hacer cada una.

Hablan tres «idiomas»: el de OpenAI (que usan casi todas: OpenAI, xAI,
DeepSeek, Mistral, Qwen, OpenRouter), el de Claude y el de Gemini. Lo que
cambia entre las del mismo idioma es la dirección, cómo empieza la clave y
qué niveles de esfuerzo aceptan.

Los niveles son los nombres de cada API (low, high…); en pantalla van en
castellano (NIVELES). Cuáles acepta cada MODELO no está escrito acá: se prueba
al elegirlo (pipeline/ia/cliente.py), porque cambia de un modelo a otro.

«video»: "directo" si mira el video entero. Solo Gemini: mandarle fotos
sueltas a las demás sale caro y no oyen el audio (29/10). Gemini no es
una IA «propia»: es la de siempre, y acá se elige con qué modelo mira.
"""

# Para qué se puede usar una IA elegida. Subtítulos no está: queda siempre
# con la de siempre (11/10).
USOS = ("titulos", "video", "busqueda")
NOMBRE_USO = {
    "titulos": "Títulos y descripción",
    "video": "Mirar el clip",
    "busqueda": "Búsqueda semanal",
}
# Los que ya están conectados. Los otros se muestran apagados, «en camino».
USOS_LISTOS = USOS

NIVELES = {
    "none": "Nada", "minimal": "Mínimo", "low": "Bajo", "medium": "Medio",
    "high": "Alto", "xhigh": "Muy alto", "max": "Máx",
}

PROVEEDORES = {
    "anthropic": {
        "nombre": "Claude", "empresa": "Anthropic", "formato": "anthropic",
        "base": "https://api.anthropic.com/v1",
        "env": "ANTHROPIC_API_KEY", "prefijo": "sk-ant-",
        "url": "https://console.anthropic.com/settings/keys",
        "video": None, "busqueda": True,
        "esfuerzos": ("low", "medium", "high", "max"), "esfuerzo": "high",
        "preferido": ("sonnet",),
    },
    "openai": {
        "nombre": "ChatGPT", "empresa": "OpenAI", "formato": "openai",
        "base": "https://api.openai.com/v1",
        "env": "OPENAI_API_KEY", "prefijo": ("sk-proj-", "sk-svcacct-"),
        "url": "https://platform.openai.com/api-keys",
        "video": None, "busqueda": True,
        "esfuerzos": ("minimal", "low", "medium", "high", "xhigh"), "esfuerzo": "medium",
        "preferido": (),
    },
    "xai": {
        "nombre": "Grok", "empresa": "xAI", "formato": "openai",
        "base": "https://api.x.ai/v1",
        "env": "XAI_API_KEY", "prefijo": "xai-",
        "url": "https://console.x.ai",
        "video": None, "busqueda": True,
        "esfuerzos": ("low", "high"), "esfuerzo": "high",
        "preferido": ("grok",),
    },
    "openrouter": {
        "nombre": "OpenRouter", "empresa": "cientos de modelos con una clave",
        "formato": "openai",
        "base": "https://openrouter.ai/api/v1",
        "env": "OPENROUTER_API_KEY", "prefijo": "sk-or-",
        "url": "https://openrouter.ai/keys",
        "video": None, "busqueda": True,
        "esfuerzos": ("low", "medium", "high"), "esfuerzo": "medium",
        "preferido": ("claude-sonnet", "gpt-"),
        # Su lista de modelos es pública: la clave se prueba acá.
        "probar_en": "https://openrouter.ai/api/v1/key",
    },
    "deepseek": {
        "nombre": "DeepSeek", "empresa": "DeepSeek", "formato": "openai",
        "base": "https://api.deepseek.com",
        "env": "DEEPSEEK_API_KEY", "prefijo": None,     # «sk-», como otras: se prueba
        "url": "https://platform.deepseek.com/api_keys",
        "video": None, "busqueda": True,
        "esfuerzos": (), "esfuerzo": None,
        "preferido": ("deepseek-chat",),
    },
    "qwen": {
        "nombre": "Qwen", "empresa": "Alibaba", "formato": "openai",
        "base": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "env": "QWEN_API_KEY", "prefijo": None,         # «sk-», como otras: se prueba
        "url": "https://modelstudio.console.alibabacloud.com",
        "video": None, "busqueda": True,
        "esfuerzos": (), "esfuerzo": None,
        "preferido": ("qwen-max", "qwen-plus"),
    },
    "gemini": {
        "nombre": "Gemini", "empresa": "Google", "formato": "gemini",
        "base": "https://generativelanguage.googleapis.com/v1beta",
        "env": "GEMINI_API_KEY", "prefijo": None,       # ya está en pipeline/claves.py
        "url": "https://aistudio.google.com/apikey",
        "video": "directo", "busqueda": False, "solo": ("video",),
        "esfuerzos": ("low", "high"), "esfuerzo": "high",
        "preferido": ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash",
                      "gemini-3-flash", "gemini-2.5-flash"),
    },
    # Vertex AI en modo express: Gemini por Google Cloud, con una clave de
    # API (paga). Mira videos como Gemini. Su clave empieza igual que la de
    # Gemini: al pegarla se prueba contra los dos (claves.GOOGLE_COMPARTIDO).
    # El modo express no lista modelos: la ventana muestra esta lista (la
    # averiguó el usuario el 11/11, con precios en USD por millón de tokens de
    # entrada / salida) y deja escribir otro. Solo los que miran video y
    # escriben texto: los de imágenes, transcribir y Omni no sirven acá.
    "vertex": {
        "nombre": "Vertex AI", "empresa": "Google Cloud", "formato": "gemini",
        "base": "https://aiplatform.googleapis.com/v1/publishers/google",
        "env": "VERTEX_API_KEY", "prefijo": None,
        "url": "https://console.cloud.google.com/vertex-ai",
        "video": "directo", "busqueda": True,
        "modelos": (
            ("gemini-3.8-flash", "3.8 Flash · el principal · 0,75 / 3,75 (x2 desde 2027)"),
            ("gemini-3.7-flash", "3.7 Flash · respaldo"),
            ("gemini-3.5-flash-lite", "3.5 Flash-Lite · el barato · 0,30 / 2,50"),
            ("gemini-3.1-flash-lite", "3.1 Flash-Lite · el anterior · 0,25 / 1,50"),
            ("gemini-3.1-pro-preview", "3.1 Pro · el mejor, el más caro · 2,00 / 12,00"),
            ("gemini-3-flash-preview", "3 Flash · viejo"),
        ),
        "esfuerzos": ("low", "high"), "esfuerzo": "high",
        "preferido": ("gemini-3.8-flash",),
        # Contar tokens no se cobra: sirve para probar la clave.
        "probar_post": "/models/gemini-3.8-flash:countTokens",
    },
    "mistral": {
        "nombre": "Mistral", "empresa": "Mistral AI", "formato": "openai",
        "base": "https://api.mistral.ai/v1",
        "env": "MISTRAL_API_KEY", "prefijo": None,      # sin forma fija: se prueba
        "url": "https://console.mistral.ai/api-keys",
        "video": None, "busqueda": True,
        "esfuerzos": (), "esfuerzo": None,
        "preferido": ("mistral-large", "mistral-medium"),
    },
}
ORDEN = ("anthropic", "openai", "xai", "openrouter", "deepseek", "qwen", "mistral",
         "vertex")

# Claves que empiezan con «sk-» a secas: pueden ser de cualquiera de estas.
SK_SUELTAS = ("openai", "deepseek", "qwen")
# Claves sin ninguna forma conocida.
SIN_FORMA = ("mistral",)


def puede(proveedor, uso):
    """¿Esa IA sabe hacer eso?"""
    p = PROVEEDORES[proveedor]
    if p.get("solo") is not None and uso not in p["solo"]:
        return False
    if uso == "titulos":
        return True
    if uso == "video":
        return p["video"] == "directo"
    if uso == "busqueda":
        return bool(p["busqueda"])
    return False


def nivel(valor):
    return NIVELES.get(valor, valor)
