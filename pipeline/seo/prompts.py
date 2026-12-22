# -*- coding: utf-8 -*-
"""Instrucciones que se le mandan a la IA (prompts de seo_brain).

Este archivo existe para que puedas ajustar los prompts sin abrir el codigo del
pipeline. El texto es IDENTICO al que estaba dentro de seo_brain.py: se extrajo
por rango de lineas, no se retipeo. Los f-strings se mantienen como f-strings
dentro de funciones, asi que las interpolaciones ({juego}, {texto[:1000]}, las
llaves dobles del JSON de ejemplo) siguen comportandose exactamente igual.

Si editas el texto, respeta las llaves: {} simples interpolan una variable,
{{}} dobles producen una llave literal en la salida.
"""

# Modelos en orden de preferencia. Si uno esta dado de baja, se prueba el
# siguiente automaticamente. Podes cambiar el orden o agregar otros desde
# config.json con la clave "modelos_groq".
#
# Historial: llama-3.3-70b-versatile quedo fuera de servicio el 16/08/2026.
# Lista actual de modelos: https://console.groq.com/docs/models
MODELOS_GROQ = [
    "openai/gpt-oss-120b",
    "qwen/qwen3.6-27b",
    "openai/gpt-oss-20b",
]

# Que version del prompt escribio cada clip. Queda anotada en el registro de
# cada video y en analitica.json: sin esto, en un mes no habria forma de saber
# si un cambio en el prompt mejoro algo o si fue casualidad. Cambiala cada vez
# que el prompt cambie de verdad.
#   1  el prompt original
#   2  con la memoria del canal: sus mejores y peores titulos, y los ya usados
#   3  las bromas y chicanas del jugador no se toman literal
#   4  el género del juego en vez de la categoría (Shooter/Aventura/Charla)
VERSION_PROMPT = "4"

# El streamer habla en joda: le dice "cachorro" al rival y la IA escribía
# "Perro se mete en el tanque". Va en los dos pedidos de títulos.
REGLA_BROMAS = """- El jugador habla en broma: apodos y chicanas al rival ("cachorro",
      "perrito", "bebé"), exageraciones e insultos de juego NO son literales.
      Nunca escribas como hecho algo que solo se dijo en joda. Si hay una
      descripción de lo que se ve, el título sale de eso; la transcripción
      da el tono, no los hechos."""
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def prompt_metadatos(texto, juego, categoria, memoria="", plataformas="",
                     vision=""):
    """Prompt principal: titulo YT, titulo TT, descripcion y tags.

    `memoria` es lo que el canal ya sabe de si mismo (pipeline.seo.memoria):
    como anduvieron sus titulos y cuales ya se usaron. `plataformas` es lo que
    el usuario aprobo sobre como funcionan hoy Shorts y TikTok
    (pipeline.seo.plataformas). Vacios, el prompt es el de siempre.
    """
    bloque_memoria = f"\n    {memoria}\n" if memoria else ""
    bloque_plataformas = f"\n    {plataformas}\n" if plataformas else ""
    # Lo que Gemini vio en el clip (pipeline.vision): la transcripción dice
    # lo que se habla; esto, lo que pasa en pantalla.
    bloque_vision = (f"\n    LO QUE SE VE EN EL CLIP (lo describió otra IA mirando el video):\n"
                     f"    {vision}\n" if vision else "")
    prompt = f"""
    Actúa como un Growth & Virality SEO Strategist senior, especializado en short-form video,
    con experiencia real en YouTube Shorts y TikTok, enfocado en maximizar CTR, retención
    y descubrimiento algorítmico sin usar spam ni números artificiales.

    CONTEXTO:
    - Juego: {juego}
    - Género: {categoria}

    EL JUEGO ES EXACTAMENTE "{juego}".
    - Si lo nombrás, escribilo así. No nombres otra entrega de la misma saga
      ni ningún otro juego, aunque la transcripción te haga pensar en otro.
    - No escribas hashtags dentro de los títulos: el programa agrega los suyos.
{bloque_plataformas}{bloque_memoria}{bloque_vision}
    ANÁLISIS DE CONTENIDO:
    Analiza la transcripción y detecta el tono predominante del clip.
    Adapta el estilo de los metadatos según corresponda:
    - Humor → tono humorístico o irónico
    - Acción → tono intenso y dinámico
    - Aventura → tono aventurero o épico
    - Información → tono claro, atractivo y explicativo
    - Sorpresa o tensión → tono intrigante

    TRANSCRIPCIÓN:
    \"\"\"{texto[:1000]}\"\"\"

    REGLAS:
    - Títulos cortos, potentes y naturales.
    - Nombrá lo concreto que pasa en el clip (qué, quién, contra qué) en vez
      de un adjetivo genérico como "épico" o "intenso".
    - NO usar números aleatorios.
    - NO usar paréntesis.
    - NO usar spam ni emojis excesivos.
    - Lenguaje humano, no robótico.
    {REGLA_BROMAS}

    FORMATO:
    Devuelve SOLO un JSON válido y estricto:
    {{ "TITULO_YT": "...", "TITULO_TT": "...", "DESC_TT": "...", "TAGS_TT": "#tag1 #tag2 #tag3 #tag4 #tag5" }}
    Los TAGS_TT deben ser hashtags (con #), separados por espacios, máximo 8 tags.
    """
    return prompt


def prompt_titulo_alternativo(texto, juego, categoria, meta_original, vision=""):
    """Prompt de A/B testing: segundo titulo con enfoque distinto."""
    # Sin esto el alternativo salía solo de la transcripción: "Cuando tu
    # perro se vuelve piloto de tanque", con el mismo "cachorro" en joda.
    bloque_vision = (f"\n    Lo que se ve en el clip: {vision}\n" if vision else "")
    prompt = f"""
    Genera títulos ALTERNATIVOS para un clip de {juego} ({categoria}).
    
    Los títulos originales son:
    - YouTube: "{meta_original['TITULO_YT']}"
    - TikTok: "{meta_original['TITULO_TT']}"
    
    Genera títulos con un ENFOQUE DIFERENTE al original (si el original es serio, prueba humor; si es descriptivo, prueba intriga).
    
    Transcripción: \"\"\"{texto[:500]}\"\"\"
{bloque_vision}    
    El juego es exactamente "{juego}": no nombres otra entrega ni otro juego,
    y no escribas hashtags en los títulos.

    REGLAS: Cortos, potentes, sin paréntesis, sin spam, sin emojis excesivos.
    {REGLA_BROMAS}
    Devuelve SOLO un JSON: {{ "TITULO_YT": "...", "TITULO_TT": "..." }}
    """
    return prompt
