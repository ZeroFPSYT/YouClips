# -*- coding: utf-8 -*-
"""Generacion de subtitulos karaoke .ass, censura y seleccion de fuente."""
import random

from pipeline.config import GLOBAL_CONFIG

def secs_to_ass_time(seconds):
    mm, ss = divmod(seconds, 60)
    hh, mm = divmod(mm, 60)
    cc = round((ss - int(ss)) * 100)
    return f"{int(hh)}:{int(mm):02d}:{int(ss):02d}.{cc:02d}"

_last_font_used = None

def elegir_fuente():
    """Selecciona fuente según modo: Fija o Rotar (con anti-repetición)."""
    global _last_font_used
    modo = GLOBAL_CONFIG.get("fuente_modo", "Rotar")
    fuentes = GLOBAL_CONFIG.get("fuentes", [("Impacted 2.0", 70)])
    
    if not fuentes:
        return ("Arial", 70)
    
    if modo == "Fija":
        nombre_fija = GLOBAL_CONFIG.get("fuente_fija", "")
        for f in fuentes:
            if f[0] == nombre_fija:
                return f
        return fuentes[0]
    
    # Modo Rotar: anti-repetición
    if len(fuentes) <= 1:
        return fuentes[0]
    
    disponibles = [f for f in fuentes if f[0] != _last_font_used]
    if not disponibles:
        disponibles = fuentes
    
    elegida = random.choice(disponibles)
    _last_font_used = elegida[0]
    print(f"🔤 Fuente seleccionada: {elegida[0]} ({elegida[1]}px)")
    return elegida

def texto_ass(palabra):
    """Una palabra para un renglón del .ass: las llaves y la barra invertida
    son órdenes de formato ahí, y un salto de línea empieza otro renglón."""
    limpio = str(palabra).replace("\\", "").replace("{", "(").replace("}", ")")
    return " ".join(limpio.split())


def fuente_ass(nombre):
    """El nombre de la fuente para la línea de estilo: la coma separa campos."""
    return " ".join(str(nombre).replace(",", " ").split())


# Lo más que queda una palabra en pantalla (04/10).
MAX_PALABRA = 1.0


def generar_subtitulos_karaoke(groq_json, output_path, font_name, font_size, censura=True):
    print("📝 Generando subtítulos...")
    karaoke_mode = GLOBAL_CONFIG.get("karaoke_mode", "Oración")
    font_name, font_size = fuente_ass(font_name), int(font_size)
    
    # Header con dos estilos: Default (blanco→amarillo) y Palabra (siempre amarillo)
    header = f"""[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,{font_name},{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,0,2,50,50,350,1\nStyle: Palabra,{font_name},{font_size},&H0000FFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,0,2,50,50,350,1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"""
    
    dialogues = []
    if not groq_json.get("words"):
        with open(output_path, "w", encoding="utf-8") as f: f.write(header); return

    words = groq_json["words"]
    palabras_prohibidas = GLOBAL_CONFIG.get("palabras_prohibidas", {}) if censura else {}
    offset = GLOBAL_CONFIG.get("subtitle_offset", 0.20)
    max_duration = GLOBAL_CONFIG.get("subtitle_max_duration", 4.0)

    if karaoke_mode == "Palabra":
        # --- MODO PALABRA: una palabra a la vez, siempre amarilla ---
        print("   Modo: Palabra por palabra")
        for idx, w in enumerate(words):
            raw_word = w["word"].strip()
            clean_word = raw_word.lower().strip(".,!?")
            final_word = texto_ass(palabras_prohibidas.get(clean_word, raw_word))
            
            raw_start = w["start"] + offset
            
            # Termina cuando empieza la siguiente palabra, pero nunca queda
            # más de MAX_PALABRA: Whisper a veces estira una palabra sobre un
            # silencio («en» de 72 a 78 s) y quedaba colgada en pantalla.
            if idx + 1 < len(words):
                raw_end = words[idx + 1]["start"] + offset - 0.05
            else:
                raw_end = w["end"] + offset + 0.3
            
            raw_end = min(raw_end, raw_start + max_duration, raw_start + MAX_PALABRA)
            
            start = secs_to_ass_time(max(0, raw_start))
            end = secs_to_ass_time(max(0, raw_end))
            dialogues.append(f"Dialogue: 0,{start},{end},Palabra,,0,0,0,,{final_word}")
    else:
        # --- MODO ORACIÓN: frase de 3-4 palabras con karaoke progresivo ---
        print("   Modo: Oración con karaoke")
        WORDS_PER_LINE = 3 if font_size >= 90 else 4
        
        for i in range(0, len(words), WORDS_PER_LINE):
            chunk = words[i:i+WORDS_PER_LINE]
            if not chunk: continue
            
            raw_start = chunk[0]["start"] + offset
            raw_end = chunk[-1]["end"] + offset
            raw_end = min(raw_end, raw_start + max_duration,
                          raw_start + MAX_PALABRA * len(chunk))
            
            # No solapar con el siguiente subtítulo
            if i + WORDS_PER_LINE < len(words):
                next_start = words[i + WORDS_PER_LINE]["start"] + offset
                raw_end = min(raw_end, next_start - 0.05)
            
            start = secs_to_ass_time(max(0, raw_start))
            end = secs_to_ass_time(max(0, raw_end))
            
            line = ""
            for idx, w in enumerate(chunk):
                raw_word = w["word"].strip()
                clean_word = raw_word.lower().strip(".,!?")
                final_word = texto_ass(palabras_prohibidas.get(clean_word, raw_word))
                
                word_duration = w['end'] - w['start']
                # Repartir gap con siguiente palabra (50/50) para flujo suave
                if idx < len(chunk) - 1:
                    gap = chunk[idx + 1]['start'] - w['end']
                    if 0 < gap < 0.5:
                        word_duration += gap * 0.5
                k = max(1, int(word_duration * 100))
                line += f"{{\\kf{k}}}{final_word} "
            dialogues.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{line.strip()}")

    with open(output_path, "w", encoding="utf-8") as f: f.write(header + "\n".join(dialogues))
