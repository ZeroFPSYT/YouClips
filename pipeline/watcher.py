# -*- coding: utf-8 -*-
"""Detector de clips nuevos: vigila la carpeta y dispara el render."""
import os
import time
import random
import shutil
import subprocess
import threading
import uuid

from watchdog.events import FileSystemEventHandler

from shared.protocol import (
    MARCA_STATUS, MARCA_VIDEO, MARCA_FONT, MARCA_MUSIC, MARCA_GAME,
    ruta_render_info,
)
from shared.paths import (
    programa,
    BASE_DIR, CARPETA_GRABACIONES, CARPETA_SALIDA, CARPETA_PROCESADOS, CARPETA_TEMP,
    CLIPS_DIR, SISTEMA_DIR, BIBLIOTECA_DIR, IDLE_PRIORITY_CLASS, SIN_VENTANA,
)
from pipeline import config
from pipeline.config import GLOBAL_CONFIG
from pipeline.recursos import check_recursos
from pipeline import rutas
from pipeline.utils import leer_contexto_juego, esperar_archivo_estable, nombre_de_archivo
from pipeline.media import render
from pipeline.media.audio import extraer_audio_inteligente
from pipeline.media.transcribe import transcribir_audio
from pipeline.media.subtitles import elegir_fuente, generar_subtitulos_karaoke
from pipeline.seo import brain
from pipeline import vision, claves, deteccion, edicion, generos
from pipeline import memes as memes_mod
from pipeline.media import audio as audio_mod
from pipeline.state import get_history_status, save_render_info, anotar_cancion
from pipeline.multiclips_agente import MulticlipsBot
from pipeline import multiclips
from shared import diagnostico

# Una grabación más corta que esto se descarta sin procesar: suele ser un
# archivo roto o un clip disparado sin querer. Es fija a propósito y no sale
# de config.json (ver config.CLAVES_IGNORADAS).
DURACION_MINIMA = 10


def mirar_el_clip(input_path, juego_fijado, texto="", opciones=None, maximo=None, clips=None,
                  memes=None):
    """Le pide a Gemini que mire el clip. {} si está apagado o no hay key; si
    falló, lo que devolvió (con `error`), para que el preview lo avise."""
    if not GLOBAL_CONFIG.get("vision_enabled", True):
        return {}
    keys = claves.leer("gemini")
    # El modelo elegido en AJUSTES → IA, si hay: de Gemini o de Vertex AI.
    from pipeline.ia import usos
    eleccion = usos.elegido("video")
    if eleccion and eleccion["proveedor"] not in ("gemini", "vertex"):
        eleccion = None
    keys_elegida = claves.leer(eleccion["proveedor"]) if eleccion else []
    if not keys and not keys_elegida:
        return {}
    print("👁️ YouClips está mirando el clip...")
    analisis = vision.analizar(input_path, keys, carpeta_temp=CARPETA_TEMP,
                               transcripcion=texto, opciones=opciones, maximo=maximo,
                               clips=clips, avisar=True, memes=memes,
                               eleccion=eleccion, respaldo=usos.respaldo(),
                               keys_elegida=keys_elegida)
    if not analisis.get("ok"):
        print(f"⚠️ YouClips no pudo mirar el clip: {analisis.get('error')}. "
              f"Sigo sin eso.")
        return analisis
    if analisis.get("bloqueado"):
        diagnostico.anotar(f"Gemini ({analisis.get('modelo')}) se negó: {analisis['bloqueado']}")
        print("🔴 YouClips no pudo mirar el clip por su contenido: "
              "revisalo antes de subirlo.")
    else:
        juego = analisis.get("juego") or "no lo reconoce"
        tipo = {"reaccion": f"reacción a {analisis.get('sobre_que') or 'un video'}",
                "charla": "charla"}.get(analisis.get("tipo"), "")
        diagnostico.anotar(f"Gemini miró el clip con {analisis.get('modelo')}")
        print(f"👁️ Se ve {juego} "
              f"({analisis.get('confianza', 0):.0%})" + (f" · {tipo}" if tipo else "") + ".")
        for s in analisis.get("sensible") or []:
            m, seg = divmod(int(s["segundo"]), 60)
            print(f"🔴 Posible contenido sensible en {m}:{seg:02d}: {s['detalle']}")
    return analisis


def _nombre_libre(base, ts):
    """«Juego_1791069417.mp4», o con el segundo siguiente si ya hay uno: dos
    videos terminados en el mismo segundo se pisaban."""
    while os.path.exists(os.path.join(CARPETA_SALIDA, f"{base}_{ts}.mp4")):
        ts += 1
    return f"{base}_{ts}.mp4"



def _libre_en(carpeta, nombre):
    """La ruta de `nombre` en `carpeta`, con un número si ya hay uno igual."""
    base, ext = os.path.splitext(nombre)
    destino, n = os.path.join(carpeta, nombre), 1
    while os.path.exists(destino):
        destino, n = os.path.join(carpeta, f"{base}_{n}{ext}"), n + 1
    return destino

# Un clip por vez en flujo(): ver EditorV011.flujo (F2).
_UN_CLIP_A_LA_VEZ = threading.RLock()


class EditorV011(FileSystemEventHandler, MulticlipsBot):
    def __init__(self):
        super().__init__()
        # Un mismo archivo puede llegar por dos caminos: un evento de watchdog
        # y el barrido de la carpeta. Sin este registro se renderizaria dos
        # veces. Tambien cubre on_created y on_moved disparando por el mismo
        # archivo.
        self._en_proceso = set()
        # Los que fallaron por un error inesperado: no se reintentan hasta
        # reiniciar el bot. Si no, el barrido de cada 5 minutos los volvía a
        # tomar y a fallar, gastando el cupo de las IAs en cada vuelta.
        self._fallidos = set()
        self._lock = threading.Lock()
        # Lo que dura cada clip, medido al revisarlo: sirve para saber qué
        # juego estaba abierto mientras se grababa (pipeline.deteccion).
        self._duraciones = {}
        MulticlipsBot.__init__(self)

    def on_created(self, event):
        if not event.is_directory: self.pre_procesar(event.src_path)
    def on_moved(self, event):
        if not event.is_directory: self.pre_procesar(event.dest_path)

    def es_candidato(self, path):
        """True si el archivo es un clip que habria que procesar.

        Lo que el propio agente escribe (Clips, Sistema, Biblioteca) nunca: se
        mira la carpeta y no el texto de la ruta, que con un juego llamado
        «Tempest» descartaba sus clips por contener «Temp».
        """
        carpeta = os.path.normcase(os.path.abspath(os.path.dirname(path)))
        for propia in (CLIPS_DIR, SISTEMA_DIR, BIBLIOTECA_DIR):
            propia = os.path.normcase(os.path.abspath(propia))
            if carpeta == propia or carpeta.startswith(propia + os.sep):
                return False
        exts = tuple(GLOBAL_CONFIG.get("extensiones_validas", ('.mp4',)))
        return path.lower().endswith(exts)

    def barrer_carpeta(self, silencioso=False):
        """Procesa los clips que ya estaban en la carpeta.

        watchdog no avisa de lo que existia antes de arrancar. Sin esto, un
        clip grabado con el bot apagado quedaba ignorado para siempre.
        """
        try:
            pendientes = [os.path.join(CARPETA_GRABACIONES, f)
                          for f in os.listdir(CARPETA_GRABACIONES)
                          if os.path.isfile(os.path.join(CARPETA_GRABACIONES, f))]
        except Exception as e:
            print(f"⚠️ No se pudo revisar la carpeta: {e}")
            return 0

        # Multiclips: un grupo que lleva 20 minutos sin clips nuevos se arma.
        self.revisar_multiclips()

        pendientes = [p for p in pendientes if self.es_candidato(p)]
        with self._lock:
            pendientes = [p for p in pendientes
                          if p not in self._en_proceso and p not in self._fallidos]

        if not pendientes:
            if not silencioso:
                print("📂 No hay clips pendientes en la carpeta.")
            return 0

        # Del mas viejo al mas nuevo, para respetar el orden de grabacion.
        pendientes.sort(key=lambda p: os.path.getctime(p))
        print(f"📂 {len(pendientes)} clip(s) esperando desde antes. Procesando...")
        for p in pendientes:
            self.pre_procesar(p)
        return len(pendientes)

    def pre_procesar(self, path):
        if not self.es_candidato(path):
            return

        # Reservar el archivo: si otro camino ya lo tomo, no hacer nada.
        with self._lock:
            if path in self._en_proceso or path in self._fallidos:
                return
            self._en_proceso.add(path)

        try:
            self._pre_procesar(path)
        except Exception as e:
            # Un error inesperado no puede cortar el barrido (los clips que
            # venían después quedaban sin procesar) ni repetirse en cada
            # vuelta. El clip queda en la carpeta, sin tocar.
            import traceback
            with self._lock:
                self._fallidos.add(path)
            print(f"❌ No se pudo procesar {os.path.basename(path)} ({type(e).__name__}: "
                  f"{e}). Queda en la carpeta y no lo reintento hasta que reinicies "
                  f"YouClips. El detalle quedó en youclips.log.")
            diagnostico.anotar(f"Falló {os.path.basename(path)}:\n" + traceback.format_exc())
        finally:
            with self._lock:
                self._en_proceso.discard(path)

    def _pre_procesar(self, path):
        
        # Esperar a que el archivo deje de escribirse (OBS puede tardar)
        if not esperar_archivo_estable(path):
            print(f"⏭️ {os.path.basename(path)} no se estabiliza o ya no está.")
            return
        
        # TRIGGER: Duración mínima
        dur_min = DURACION_MINIMA
        if dur_min > 0:
            try:
                res = subprocess.run(
                    [programa("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", os.path.abspath(path)],
                    capture_output=True, text=True, cwd=BASE_DIR,
                    # SIN_VENTANA ademas de la prioridad baja: el bot corre sin
                    # consola, asi que ffprobe abria una ventana por cada clip.
                    creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA
                )
                duracion = float(res.stdout.strip())
                self._duraciones[path] = duracion
                if duracion < dur_min:
                    print(f"⏭️ DESCARTADO: {os.path.basename(path)} ({duracion:.1f}s < {dur_min}s mínimo)")
                    return
            except Exception:
                pass  # Si no puede leer duración, procesar igual
        
        # CHEQUEO DE RECURSOS (Gamer Mode)
        print(f"\n🎥 VIDEO DETECTADO: {os.path.basename(path)}")
        while not check_recursos():
            print("🛑 SISTEMA OCUPADO (Juego activo). Render en pausa...")
            time.sleep(10)
        
        print("⚡ RECURSOS LIBRES. Iniciando Render...")
        # Multiclips (pipeline/multiclips_agente.py): el clip espera a los otros;
        # el video unido vuelve a entrar acá, a flujo().
        if self.va_a_multiclips(path):
            self.poner_en_espera(path)
        else:
            self.flujo(path)

    def flujo(self, input_path, recopilacion=None):
        """El clip de punta a punta. `recopilacion`: el video unido de
        Multiclips (pipeline/multiclips_agente.py), con el juego que vio OBS y
        sus clips; pasa por acá igual que un clip.

        De a uno (F2, 15/11): lo llaman el observador, el barrido y Select,
        cada uno en su hilo, y dos a la vez compartían la pista de audio
        elegida y los temporales: un clip salía con el audio o los
        subtítulos del otro."""
        with _UN_CLIP_A_LA_VEZ:
            return self._flujo(input_path, recopilacion)

    def _flujo(self, input_path, recopilacion=None):
        config.recargar()
        
        # 1. Preparar Contexto
        ctx = dict(leer_contexto_juego())
        # Qué juego estaba abierto en la PC del juego mientras se grababa.
        # Manda sobre lo fijado: un clip en cola no toma el juego que se fijó
        # después. Si lo fijado es uno de los nombres de ese juego, va ese.
        detectado = None
        try:
            detectado = None if recopilacion else deteccion.juego_del_clip(
                input_path, getattr(self, "_duraciones", {}).get(input_path))
        except Exception as e:
            print(f"⚠️ No se pudo leer qué juego había al grabarlo: {e}")
        # El género del juego (pipeline/generos.py): el guardado en el
        # fijador, o el de la librería, o el de la categoría de antes.
        ctx["genero"] = (generos.de_la_libreria(ctx.get("juego"), GLOBAL_CONFIG)
                         or generos.normalizar(ctx.get("genero") or ctx.get("categoria")))
        if detectado:
            if ctx.get("juego") not in detectado["nombres"]:
                ctx["juego"] = deteccion.preferido(detectado)
                ctx["genero"] = generos.normalizar(detectado["categoria"])
            print(f"🎮 Juego en la otra PC al grabarlo: {detectado['exe']} → {ctx['juego']}")
        if recopilacion and recopilacion.get("juego") and recopilacion["juego"] != ctx.get("juego"):
            ctx["juego"] = recopilacion["juego"]
            ctx["genero"] = (generos.de_la_libreria(ctx["juego"], GLOBAL_CONFIG)
                             or ctx["genero"])
        ts = int(time.time())
        name = _nombre_libre(nombre_de_archivo(ctx['juego']), ts)
        # Marcadores para el widget flotante (D-01)
        print(f"{MARCA_GAME}{ctx['juego']}")
        print(f"{MARCA_VIDEO}{name}")
        print(f"{MARCA_STATUS}rendering")
        out_vid = os.path.join(CARPETA_SALIDA, name)
        # Se renderiza en Temp y pasa a la carpeta de salida recién al final,
        # con su RENDER_INFO: ffmpeg crea el .mp4 al arrancar, y el scheduler
        # tomaba uno a medio hacer como listo (un Multiclips largo pasa mucho
        # sin escribir nada) y abría el preview con el video roto (05/10).
        en_proceso = os.path.join(CARPETA_TEMP, f"render_{name}")
        out_txt = os.path.join(CARPETA_SALIDA, f"{name[:-4]}_METADATA.txt")
        unico = f"{ts}_{uuid.uuid4().hex[:6]}"
        tmp_aud = os.path.join(CARPETA_TEMP, f"temp_{unico}.mp3")
        tmp_sub = os.path.join(CARPETA_TEMP, f"temp_{unico}.ass")

        # 2. Audio & Transcripción
        subs_active = False
        texto_full = ""
        ft = ("", 0)
        audio = extraer_audio_inteligente(input_path, tmp_aud)
        # Por qué no hubo texto, si no lo hubo: se dice en la consola.
        sin_texto = "no se pudo sacar el audio" if not audio else ""
        
        data = None
        quiere_subs = False
        if audio:
            data = transcribir_audio(audio)
            if not isinstance(data, dict):
                data = None
            if not data:
                from pipeline.media import transcribe
                sin_texto = f"falló la transcripción ({transcribe.ULTIMO_FALLO})"
            if data:
                texto_full = str(data.get("text") or "")
                
                # TRIGGER: Subtítulos solo si hay voz detectada
                subs_solo_voz = GLOBAL_CONFIG.get("subs_solo_si_voz", True)
                tiene_voz = len(texto_full.strip()) > 5
                
                # Los subtítulos se arman después de que Gemini mira el clip:
                # la fase 3 corrige palabras y corre los tiempos del recorte.
                subs_enabled = GLOBAL_CONFIG.get("subtitulos_enabled", True)
                quiere_subs = subs_enabled and (tiene_voz or not subs_solo_voz)
                if not tiene_voz and subs_solo_voz:
                    print("⏭️ Sin voz detectada, omitiendo subtítulos.")

        # 2b. Gemini mira el clip: qué juego es, qué pasa, si se filtra algo.
        opciones = detectado["nombres"] if detectado else None
        extra = {}
        if recopilacion:
            extra["clips"] = [c["desde"] for c in recopilacion["clips"]]
        if memes_mod.sugeridos_prendidos(GLOBAL_CONFIG):
            # Memes sugeridos por YouClips: Gemini ve los nombres de la biblioteca.
            nombres = [(m["nombre"], m.get("etiquetas", "")) for m in memes_mod.biblioteca()]
            if nombres:
                extra["memes"] = nombres
        analisis = mirar_el_clip(input_path, ctx['juego'], texto_full, opciones,
                                 edicion.tope(GLOBAL_CONFIG), **extra)
        juego_seo, cambio = vision.decidir_juego(
            ctx['juego'], analisis, GLOBAL_CONFIG.get("alias_juegos"), detectado)
        if cambio:
            print(f"⚠️ Fijaste «{ctx['juego']}», pero se ve «{juego_seo}»: "
                  f"los títulos van con «{juego_seo}». En el preview podés volver al fijado.")
            # Otro juego, otro género: Palworld no es un shooter.
            ctx["genero"] = (generos.de_la_libreria(juego_seo, GLOBAL_CONFIG)
                             or (analisis or {}).get("genero") or ctx["genero"])
        if detectado and len(detectado["nombres"]) > 1:
            eligio = vision.elegir_entre(detectado["nombres"],
                                         (analisis or {}).get("juego", ""))
            if eligio:
                print(f"🎮 Es «{eligio}» (podía ser {', '.join(detectado['nombres'])}).")
                try:
                    deteccion.anotar_ultimo(detectado["exe"], eligio)
                except Exception:
                    pass
            else:
                print(f"🎮 No se distingue entre {', '.join(detectado['nombres'])}: "
                      f"va «{juego_seo}», el de la última vez.")

        # 2c. Fase 3: lo que propuso Gemini, aplicado (pipeline/edicion.py).
        palabras = (data or {}).get("words") or []
        duracion = getattr(self, "_duraciones", {}).get(input_path)
        if not duracion:     # hace falta siempre: la duración máxima
            duracion = deteccion.duracion_de(input_path)
        # En clips de más de un minuto Gemini a veces da 1:10 como «110».
        analisis = vision.corregir_reloj(analisis, duracion, palabras)
        plan = edicion.planear(analisis, palabras, duracion, GLOBAL_CONFIG,
                               uniones=[c["desde"] for c in recopilacion["clips"][1:]]
                               if recopilacion else ())
        for linea in edicion.describir(plan):
            print(linea)
        if plan["ending"]:
            # El tamaño del clip, para que el Ending entre entero.
            tamano_ending = memes_mod.tamano(input_path)
            if tamano_ending:
                plan["ending"]["tamano"] = list(tamano_ending)
                print(f"🎬 Ending: {os.path.basename(plan['ending']['archivo'])} "
                      f"({plan['ending']['duracion']:.0f} s).")
            else:
                print("⚠️ Ending: no pude medir el clip, sale sin Ending.")
                plan["ending"] = None
        elif GLOBAL_CONFIG.get("ending_enabled"):
            print("⚠️ Ending: no encuentro el archivo elegido (AJUSTES → EDITOR). "
                  "Sale sin Ending.")
        tramos = (edicion.tramos_que_quedan(plan["recorte"], duracion)
                  if plan["recorte"] else None)

        # 2d. Memes de tu biblioteca (pipeline/memes.py): tus frases exactas,
        # así que no dependen de Gemini.
        plan["memes"], plan["memes_estilo"], plan["tamano"] = [], None, None
        recortado = None
        diagnostico.anotar(f"Memes: prendidos={memes_mod.prendido(GLOBAL_CONFIG)}, "
                           f"en la carpeta={len(memes_mod.biblioteca())}")
        if memes_mod.prendido(GLOBAL_CONFIG) and memes_mod.biblioteca():
            if not duracion:
                duracion = deteccion.duracion_de(input_path)
            recortado = (duracion or 0) - sum(c["hasta"] - c["desde"] for c in plan["recorte"])
            avisos, no_sueltas = [], []
            elegidos = memes_mod.planear(
                edicion.aplicar_correcciones(palabras, plan["subtitulos"]),
                plan["recorte"], recortado, GLOBAL_CONFIG, avisos=avisos,
                no_sueltas=no_sueltas, sugeridos=(analisis or {}).get("memes_sugeridos"))
            tamano = memes_mod.tamano(input_path) if elegidos else None
            if elegidos and not tamano:
                avisos.append("no pude medir el clip: sale sin memes")
                elegidos = []
            for aviso in avisos:
                print(f"😂 Meme: {aviso}")
            for linea in memes_mod.describir(elegidos):
                print(linea)
            if no_sueltas:
                diagnostico.anotar("Memes: frases cortas dentro de una oración, no van: "
                                   + ", ".join(f"«{f}» en {t:.1f}s" for t, f in no_sueltas))
            if not elegidos and not avisos and no_sueltas:
                print(f"😂 Ningún meme: dijiste «{no_sueltas[0][1]}», pero dentro de "
                      f"una oración. Las frases cortas van solo si las decís sueltas.")
            elif not elegidos and not avisos:
                print("😂 Ningún meme: no encontré tus frases en lo que se dijo.")
                # Lo que se transcribió (ya corregido), para ver por qué.
                corregidas = edicion.aplicar_correcciones(palabras, plan["subtitulos"])
                diagnostico.anotar("Memes: ninguna frase. Transcripción: " + " ".join(
                    f"[{p.get('start', 0):.1f}]{p.get('word', '')}" for p in corregidas))
            plan["memes"] = elegidos
            plan["memes_estilo"] = memes_mod.estilo(GLOBAL_CONFIG) if elegidos else None
            plan["tamano"] = list(tamano) if elegidos else None

        if quiere_subs:
            ft = elegir_fuente()
            print(f"{MARCA_FONT}{ft[0]}")
            censura = GLOBAL_CONFIG.get("censura_enabled", True)
            generar_subtitulos_karaoke(dict(data, words=edicion.palabras_finales(palabras, plan)),
                                       tmp_sub, ft[0], ft[1], censura)
            subs_active = os.path.exists(tmp_sub)

        # 3. SEO Brain (Generar Títulos y Tags)
        keys = GLOBAL_CONFIG.get("api_keys_groq", [])
        min_palabras = GLOBAL_CONFIG.get("min_palabras_ia", 5)
        ab_enabled = GLOBAL_CONFIG.get("ab_titulos_enabled", False)
        
        # TRIGGER: Solo usar IA si hay suficientes palabras transcritas
        usar_ia = len(texto_full.split()) >= min_palabras
        if not usar_ia and min_palabras > 0:
            if sin_texto:
                print(f"⏭️ Títulos genéricos: {sin_texto}.")
            else:
                print(f"⏭️ Títulos genéricos: se entendieron pocas palabras "
                      f"({len(texto_full.split())} de {min_palabras} mínimo).")
        
        meta = brain.generar_metadatos(
            texto_full, juego_seo, ctx['genero'], keys,
            usar_ia=usar_ia, generar_alternativo=ab_enabled,
            vision=" ".join(p for p in (
                multiclips.texto_para_seo(recopilacion["clips"]) if recopilacion else "",
                vision.texto_para_seo(analisis)) if p)
        )
        
        # Un hashtag del género (#battleroyale, #terror), si entra.
        meta["TAGS_TT"] = generos.sumar_hashtag(meta.get("TAGS_TT", ""), ctx["genero"])

        # Dónde va a quedar el original: con un nombre que no exista. Si ya
        # había uno igual en Originales se pisaba, y «Deshacer» de aquel clip
        # lo rehacía después desde una grabación que no era la suya.
        destino_original = _libre_en(CARPETA_PROCESADOS, os.path.basename(input_path))

        with open(out_txt, "w", encoding="utf-8") as f:
            f.write(f"TITULO_YT: {meta['TITULO_YT']}\nTITULO_TT: {meta['TITULO_TT']}\nDESC_TT: {meta['DESC_TT']}\nTAGS_TT: {meta['TAGS_TT']}")
            # Guardar títulos alternativos si A/B está activo
            if meta.get("ALT_TITULO_YT"):
                f.write(f"\nALT_TITULO_YT: {meta['ALT_TITULO_YT']}\nALT_TITULO_TT: {meta.get('ALT_TITULO_TT', '')}")

        # 4. Música de Fondo (Gestión de Historial)
        # La decide el tipo de clip (reacción sin música, charla suave) y, en
        # el juego, Gemini; si no pudo, la reserva según el género.
        track_bg = None
        music_folder = None
        musica_enabled = GLOBAL_CONFIG.get("musica_enabled", True)
        eleccion = plan.get("musica") or edicion.musica_de_reserva(ctx["genero"])
        
        if musica_enabled:
            if eleccion["categoria"]:
                # La carpeta sale de pipeline/rutas: si el usuario eligio una
                # raiz propia se usa esa, y si no, la de fabrica.
                music_folder = rutas.musica(eleccion["categoria"])
            elif not plan.get("musica"):
                print(f"🔇 Sin música: {eleccion['motivo']}.")
            if music_folder and os.path.exists(music_folder):
                # Antes solo aceptaba ".mp3" exacto en minusculas: un archivo
                # llamado CANCION.MP3 quedaba invisible.
                EXT_AUDIO = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus")
                all_songs = [s for s in os.listdir(music_folder)
                             if s.lower().endswith(EXT_AUDIO)]
                if not all_songs:
                    otros = [s for s in os.listdir(music_folder)
                             if not s.startswith(".")]
                    # La ruta entera: con solo «Frenetica» no se sabía si
                    # buscaba en la carpeta que tiene la música (19/12).
                    print(f"🔇 Sin música en {music_folder}: no hay canciones ahí.")
                    if otros:
                        print(f"   Hay {len(otros)} archivo(s) que no son audio: "
                              f"{', '.join(otros[:3])}")
                if all_songs:
                    hist = get_history_status()
                    used = hist.get("used_songs", [])
                    available = [s for s in all_songs if s not in used]
                    if not available: available = all_songs
                    
                    sel = random.choice(available)
                    track_bg = os.path.join(music_folder, sel)
                    vol_aviso = edicion.volumen_de_estilo(eleccion["estilo"], GLOBAL_CONFIG)
                    print(f"🎵 Música seleccionada: {sel} (volumen {vol_aviso})")
                    print(f"{MARCA_MUSIC}{sel}")
                    
                    anotar_cancion(sel)
            elif music_folder:
                print(f"🔇 Sin música: no existe la carpeta {music_folder}.")
            raiz = (GLOBAL_CONFIG.get("carpeta_musica") or "").strip()
            if music_folder and raiz and not os.path.isdir(raiz):
                print(f"   La carpeta de música elegida en AJUSTES ({raiz}) ya no "
                      f"existe: busqué en la de siempre.")
        else:
            print("🔇 Música desactivada.")

        # 5. RENDERIZADO FINAL (FFMPEG)
        print("🔥 Renderizando Video Vertical...")
        print(f"{MARCA_STATUS}rendering")
        vol_v = GLOBAL_CONFIG.get("volumen_video", 1.0)
        vol_m = edicion.volumen_de_estilo(eleccion["estilo"], GLOBAL_CONFIG)
        # La música baja cuando hablás: solo con la pista del micrófono
        # aparte; con la mezclada bajaría también con cada disparo.
        voz = ("0:a:1" if track_bg and GLOBAL_CONFIG.get("musica_baja_al_hablar", True)
               and audio_mod.ULTIMA_PISTA == "0:a:1" else None)
        fundido = None
        if track_bg and GLOBAL_CONFIG.get("musica_fundido", True):
            if not duracion:
                duracion = deteccion.duracion_de(input_path)
            if duracion:
                fundido = memes_mod.duracion_con_memes(
                    duracion - sum(c["hasta"] - c["desde"] for c in plan["recorte"]),
                    plan["memes"])
        # Mientras suena un meme, se resta la pista del micrófono: se escuchan
        # el meme y el juego, sin tu voz. Sin esa pista, se silencia el clip.
        microfono = "0:a:1" if audio_mod.ULTIMA_PISTA == "0:a:1" else None
        # Una grabación sin sonido, o con el sonido cortado, se completa con
        # silencio: si no, fallaba cualquier render y el clip se perdía.
        sonido = render.revisar_sonido(input_path)
        if sonido[0] == "silencio":
            print("🔇 La grabación no tiene sonido: el clip sale sin el audio del juego.")
        elif sonido[0]:
            print("🔊 El sonido de la grabación no cubre toda la imagen: completo "
                  "con silencio lo que falta.")
        sacado = []

        def comando():
            return render.construir_comando(
                input_path, en_proceso, track_bg, tmp_sub, subs_active, vol_v, vol_m,
                tramos=tramos, voz=voz, fundido=fundido, memes=plan["memes"] or None,
                estilo_meme=plan["memes_estilo"], tamano=plan["tamano"],
                microfono=microfono, duracion_clip=recortado, ending=plan["ending"],
                gancho=plan["gancho"], sonido=sonido)

        def sacar_lo_roto():
            """Si lo que falla es un archivo (una canción dañada, un meme que
            ya no está), sale solo ese y el resto del clip queda como estaba.
            Devuelve si sacó algo."""
            nonlocal track_bg, voz, fundido
            rotos = []
            if track_bg and not render.se_puede_usar(track_bg, "a"):
                rotos.append(f"la música ({os.path.basename(track_bg)})")
                track_bg = voz = None
            sanos = [m for m in plan["memes"] if render.se_puede_usar(m["archivo"], "v")]
            if len(sanos) < len(plan["memes"]):
                rotos.append("un meme" if len(plan["memes"]) - len(sanos) == 1 else "memes")
                plan["memes"] = sanos
                if not sanos:
                    plan["memes_estilo"], plan["tamano"] = None, None
            if plan["ending"] and not render.se_puede_usar(plan["ending"]["archivo"], "v"):
                rotos.append("el Ending")
                plan["ending"] = None
            if fundido:
                fundido = (memes_mod.duracion_con_memes(
                    duracion - sum(c["hasta"] - c["desde"] for c in plan["recorte"]),
                    plan["memes"]) if track_bg and duracion else None)
            sacado.extend(rotos)
            if rotos:
                print(f"⚠️ No se puede leer {', '.join(rotos)}: el archivo está dañado o "
                      f"ya no está. Rehago el clip sin eso.")
            return bool(rotos)

        try:
            # Nunca se pierde un clip por una edición: si el render falla,
            # primero sale sin Ending, después sin gancho, sin memes y, si
            # sigue fallando, sin el recorte, sin la música y sin los
            # subtítulos. Antes de eso se busca un archivo roto.
            busque_rotos = False
            while True:
                try:
                    largo = ((recortado or duracion or 0)
                             + (plan["gancho"]["hasta"] - plan["gancho"]["desde"]
                                if plan["gancho"] else 0)
                             + (plan["ending"]["duracion"] if plan["ending"] else 0))
                    render.ejecutar(comando(), duracion=largo)
                    # Un render que termina bien puede salir roto (el audio
                    # más largo que la imagen, 22/11): se controla y, si
                    # está mal, se rehace con menos edición, como un error.
                    g = plan["gancho"]
                    render.verificar_salida(
                        en_proceso, [input_path],
                        render.a_proposito(
                            (duracion or 0) - sum(c["hasta"] - c["desde"]
                                                  for c in plan["recorte"]),
                            g, plan["memes"], plan["ending"]),
                        g["hasta"] - g["desde"] if g else 0.0, float(vol_v) > 0)
                    break
                except Exception as e:
                    if not busque_rotos:
                        busque_rotos = True
                        if sacar_lo_roto():
                            continue
                    if plan["ending"]:
                        print(f"⚠️ No se pudo pegar el Ending ({render.motivo(e)}). Sale sin Ending.")
                        sacado.append("el Ending")
                        plan["ending"] = None
                        continue
                    if plan["gancho"]:
                        print(f"⚠️ No se pudo poner el gancho ({render.motivo(e)}). Sale sin gancho.")
                        sacado.append("el gancho")
                        plan["gancho"] = None
                        continue
                    if plan["memes"]:
                        print(f"⚠️ No se pudieron poner los memes ({render.motivo(e)}). Sale sin memes.")
                        sacado.append("los memes")
                        if fundido and recortado:
                            fundido = recortado
                        plan["memes"], plan["memes_estilo"], plan["tamano"] = [], None, None
                        continue
                    if not tramos and track_bg:
                        print(f"⚠️ No se pudo poner la música ({render.motivo(e)}). Sale sin música.")
                        sacado.append("la música")
                        track_bg = voz = fundido = None
                        continue
                    if not tramos and subs_active:
                        print(f"⚠️ No se pudieron poner los subtítulos ({render.motivo(e)}). "
                              f"Sale sin subtítulos.")
                        sacado.append("los subtítulos")
                        subs_active = False
                        continue
                    if not tramos:
                        raise
                    # Sin recorte: el clip entero, con los subtítulos en sus
                    # tiempos de siempre.
                    print(f"⚠️ No se pudo recortar ({render.motivo(e)}). Sale el clip entero.")
                    sacado.append("el recorte")
                    plan["recorte"], tramos = [], None
                    if subs_active:
                        generar_subtitulos_karaoke(
                            dict(data, words=edicion.palabras_finales(palabras, plan)),
                            tmp_sub, ft[0], ft[1], GLOBAL_CONFIG.get("censura_enabled", True))
                    if fundido and duracion:
                        fundido = duracion
            print("✅ Render Finalizado.")
            if sacado:
                print(f"⚠️ El clip quedó sano, pero salió sin: {', '.join(sacado)}.")
            print(f"{MARCA_STATUS}idle")
            
            # Guardar info del render para estadísticas
            font_used = ft[0] if subs_active else ""
            music_used = os.path.basename(track_bg) if track_bg else ""
            # La categoría de antes sigue anotada (estadísticas y launcher
            # viejo); el género va aparte.
            save_render_info(out_vid, font_used, music_used, juego_seo,
                             generos.categoria_de(ctx['genero']),
                             version_seo=meta.get("VERSION_SEO", "0"),
                             modelo_seo=meta.get("MODELO_SEO", ""),
                             extra={"juego_fijado": ctx['juego'],
                                    "juego_detectado": (
                                        {"exe": detectado["exe"],
                                         "nombres": detectado["nombres"]}
                                        if detectado else None),
                                    "vision": analisis or {},
                                    "texto": texto_full[:4000],
                                    "genero": ctx["genero"],
                                    "multiclips": recopilacion,
                                    # Lo editado y lo necesario para deshacerlo
                                    # desde el preview (pipeline/edicion.py).
                                    "edicion": dict(
                                        plan,
                                        original=destino_original,
                                        palabras=palabras,
                                        fuente=list(ft) if subs_active else None,
                                        subs_activos=subs_active,
                                        musica_archivo=track_bg,
                                        musica_volumen=vol_m,
                                        video_volumen=vol_v,
                                        voz=voz,
                                        microfono=microfono,
                                        fundido=bool(fundido))})
            
            # Recién ahora el clip está listo para el scheduler.
            os.replace(en_proceso, out_vid)

            # Mover original a procesados. Aparte del render: si esto falla
            # (OBS, el antivirus o un reproductor tienen el archivo abierto)
            # el clip ya está en Listos. Antes caía en el error de abajo, el
            # original quedaba en Grabaciones y el barrido lo renderizaba de
            # nuevo: se publicaban los dos.
            if os.path.exists(input_path):
                try:
                    shutil.move(input_path, destino_original)
                except Exception as e:
                    with self._lock:
                        self._fallidos.add(input_path)
                    print(f"⚠️ El clip quedó listo, pero no pude guardar el original "
                          f"({type(e).__name__}: {e}). Sigue en Grabaciones: no lo vuelvo "
                          f"a procesar, pero movelo o borralo antes de reiniciar "
                          f"YouClips, o se arma el mismo clip otra vez.")

        except Exception as e:
            print(f"❌ Error Crítico FFMPEG: {render.motivo(e)}")
            # FFmpeg crea el archivo de salida apenas arranca, asi que un
            # render cortado deja un .mp4 roto (a veces de 0 bytes) en la
            # carpeta de subida. El scheduler lo tomaria como un clip listo.
            # El original no se toca: sigue en su carpeta para reintentarlo.
            if os.path.exists(en_proceso):
                try:
                    os.remove(en_proceso)
                    print("🧹 Render incompleto descartado.")
                except Exception as err:
                    print(f"⚠️ No se pudo borrar el render incompleto: {err}")
            # No se reintenta hasta reiniciar. El original sigue en la
            # carpeta, y sin esto el barrido de cada 5 minutos lo tomaba de
            # nuevo para siempre: cada vuelta gastaba el cupo de las IAs y
            # dejaba otro archivo de títulos suelto en Listos.
            with self._lock:
                self._fallidos.add(input_path)
            print(f"   {os.path.basename(input_path)} queda en la carpeta y no lo "
                  f"reintento hasta que reinicies YouClips.")
            if not os.path.exists(out_vid):
                for suelto in (out_txt, ruta_render_info(out_vid)):
                    try:
                        os.remove(suelto)
                    except OSError:
                        pass

        # Limpieza temporales
        for f in [tmp_aud, tmp_sub]:
            if os.path.exists(f): 
                try: os.remove(f)
                except Exception: pass
