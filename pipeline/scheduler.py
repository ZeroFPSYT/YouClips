# -*- coding: utf-8 -*-
"""Bucle de subida: decide cuando y a donde sube cada clip renderizado."""
import os
import json
import time
import shutil

from shared.paths import CARPETA_SALIDA, CARPETA_SUBIDOS
from pipeline import config, preview, uploaders, modo_prueba
from pipeline.config import GLOBAL_CONFIG
from pipeline.state import (
    get_history_status, update_history, get_upload_status,
    save_upload_status, clean_upload_status, log_video_record,
    motivo_de_revision,
)
from pipeline.utils import parse_frecuencia, esperar_archivo_estable
from shared.protocol import (MARCA_STATUS, MARCA_VIDEO, MARCA_MODE, MARCA_STATS,
                             ruta_metadata, ruta_render_info)

MOD_TIKTOK = "pipeline.uploaders.tiktok"

# Ultimos valores emitidos, para no repetir la misma linea cada segundo.
_ultimo_estado = None
_ultimas_stats = None
_ultimo_heartbeat = 0

# Cada cuanto se reemite el estado aunque no haya cambiado, por si el launcher
# arranco despues que el bot y se perdio los primeros mensajes.
HEARTBEAT = 30


def emitir_estado(nuevo):
    """Emite [STATUS] solo cuando cambia."""
    global _ultimo_estado
    if nuevo != _ultimo_estado:
        print(f"{MARCA_STATUS}{nuevo}")
        _ultimo_estado = nuevo


def emitir_stats(videos_today, queue_count, next_upload_ts, last_upload_ts,
                 forzar=False):
    """Emite [STATS] con los contadores, solo cuando cambian.

    Manda la MARCA DE TIEMPO de la proxima subida, no los minutos restantes.
    Asi el widget hace la resta contra su reloj y puede mostrar una cuenta
    regresiva segundo a segundo con una sola escritura, en vez de que el bot
    reescriba el archivo de estado 60 veces por minuto.
    """
    global _ultimas_stats, _ultimo_heartbeat
    datos = {
        "videos_today": videos_today,
        "queue_count": queue_count,
        "next_upload_ts": round(next_upload_ts, 1),
        "last_upload_ts": round(last_upload_ts, 1),
    }
    ahora = time.time()
    if (datos != _ultimas_stats or forzar
            or ahora - _ultimo_heartbeat > HEARTBEAT):
        print(f"{MARCA_STATS}{json.dumps(datos)}")
        _ultimas_stats = datos
        _ultimo_heartbeat = ahora

def _ya_publicado(video_path):
    """True si alguna plataforma ya lo subio de verdad (quedo otra pendiente)."""
    estado = get_upload_status(video_path)
    return bool(estado.get("yt") or estado.get("tt"))


def _simular(video_path, quiere_yt, quiere_tt):
    """Hace de uploader en modo prueba. Devuelve lo que se habria hecho."""
    plat = {}
    if quiere_yt:
        modo_prueba.simular("YouTube", video_path)
        plat["YouTube"] = "🧪"
    if quiere_tt:
        modo_prueba.simular("TikTok", video_path)
        plat["TikTok"] = "🧪"
    return plat


def _guardar_prueba(video_path, plataformas):
    """Archiva en Prueba/ sin tocar el historial ni las estadisticas."""
    try:
        destino = modo_prueba.archivar(video_path, plataformas)
        print(f"📁 Guardado en Prueba: {os.path.basename(destino)}. "
              f"No cuenta como subida ni entra en las estadísticas.")
    except Exception as e:
        print(f"❌ No se pudo guardar en Prueba: {e}")


# Cuándo se dijo cada aviso repetido. Antes se miraba el reloj
# («remaining % 60 == 0», «% 3600 < 2»), pero cada vuelta del bucle dura algo
# más de un segundo y el segundo justo casi nunca tocaba: la espera quedaba
# muda y no se sabía por qué no salía un clip.
def archivar(video_path, carpeta=None):
    """El clip a Subidos, con su título y su registro de render. Antes el
    _RENDER_INFO.json quedaba suelto en ClipsVerticales, uno por clip."""
    carpeta = carpeta or CARPETA_SUBIDOS
    os.makedirs(carpeta, exist_ok=True)
    shutil.move(video_path, os.path.join(carpeta, os.path.basename(video_path)))
    for hermano in (ruta_metadata(video_path), ruta_render_info(video_path)):
        if os.path.exists(hermano):
            shutil.move(hermano, os.path.join(carpeta, os.path.basename(hermano)))


_AVISADO = {}


def _avisar_cada(clave, segundos, texto, ahora=None):
    """Imprime `texto` si pasaron `segundos` desde la última vez con esa
    clave. Devuelve si lo imprimió."""
    ahora = time.time() if ahora is None else ahora
    if ahora - _AVISADO.get(clave, float("-inf")) < segundos:
        return False
    _AVISADO[clave] = ahora
    print(texto)
    return True


def espera_tras_fallo(fallos, maximo=1800):
    """Segundos a esperar tras `fallos` subidas fallidas seguidas."""
    return min(maximo, 60 * 2 ** max(0, fallos - 1))


def scheduler_loop():
    print("⏳ Subidas: vigilando la carpeta Listos...")
    print(f"{MARCA_STATUS}idle")
    next_upload_time = 0
    pausa_hasta = 0          # espera corta tras postergar o descartar
    fallos_seguidos = 0      # subidas fallidas seguidas (F8)
    
    last_config_reload = 0
    
    while True:
        try:
            time.sleep(1) # Latido rápido para UI
            
            # Recargar config cada 10s para detectar cambios desde el Launcher
            now_mono = time.monotonic()
            if now_mono - last_config_reload > 10:
                config.recargar()
                last_config_reload = now_mono
            
            # Publicar contadores para el widget. Son datos que el bucle ya
            # calcula; antes solo se imprimian como texto y el widget mostraba
            # ceros para siempre.
            _hist = get_history_status()
            _pendientes = 0
            if os.path.exists(CARPETA_SALIDA):
                _exts = tuple(GLOBAL_CONFIG.get("extensiones_validas", ('.mp4',)))
                _todos = [os.path.join(CARPETA_SALIDA, f)
                          for f in os.listdir(CARPETA_SALIDA)
                          if f.lower().endswith(_exts)]
                _pendientes = len([v for v in _todos
                                   if not preview.esta_postergado_hoy(v)])
            emitir_stats(_hist.get("subidos", 0), _pendientes,
                         next_upload_time, _hist.get("ultimo_ts", 0))

            # 1. Verificar si hay videos para subir
            if not os.path.exists(CARPETA_SALIDA): continue
            valid_exts = tuple(GLOBAL_CONFIG.get("extensiones_validas", ('.mp4',)))
            videos = [os.path.join(CARPETA_SALIDA, f) for f in os.listdir(CARPETA_SALIDA) if f.lower().endswith(valid_exts)]
            
            if not videos: continue
            
            # Los postergados HOY no se vuelven a ofrecer hoy. El marcador
            # guarda la fecha, asi que mañana vuelven solos a la cola.
            candidatos = [v for v in videos if not preview.esta_postergado_hoy(v)]
            # F14 (15/11): «si estoy en modo prueba es modo prueba». Un
            # clip que ya salió en una plataforma no se completa ahora: espera
            # a que se apague el modo prueba.
            if modo_prueba.activo():
                a_medias = [v for v in candidatos if _ya_publicado(v)]
                if a_medias:
                    _avisar_cada("a_medias", 3600,
                                 f"🧪 Modo prueba: {len(a_medias)} clip(s) ya publicados en "
                                 f"una plataforma esperan a que lo apagues para "
                                 f"subirse a la otra.")
                    candidatos = [v for v in candidatos if v not in a_medias]
                    if not candidatos:
                        continue
            if not candidatos:
                # Solo quedan postergados: no hay nada más que revisar hoy.
                _avisar_cada("postergados", 3600,
                             f"💤 {len(videos)} video(s) postergados para mañana. "
                             f"Nada más por hoy.")
                continue
            
            # Orden FIFO: El más viejo primero (respeta cronología)
            video_to_upload = min(candidatos, key=os.path.getctime)
            
            # Esperar a que el archivo esté estable (no se está escribiendo)
            if not esperar_archivo_estable(video_to_upload):
                print(f"⚠️ {os.path.basename(video_to_upload)} no se estabiliza "
                      f"(¿render interrumpido?). Se saltea este ciclo.")
                continue

            # Modo prueba: se mira antes del cupo y la frecuencia, porque una
            # prueba no gasta subidas del dia ni hace esperar a la siguiente.
            # Si alguna plataforma ya lo publico de verdad, lo que falta se
            # termina de verdad: si no, quedaria medio subido y sin registro.
            ya_publicado = _ya_publicado(video_to_upload)
            prueba = modo_prueba.activo() and not ya_publicado

            # 2. Verificar Reglas de Tiempo
            hist = get_history_status()
            now = time.time()
            if hist.get("ilegible"):
                # Recién apartado (F3): el contador de hoy se perdió; se
                # espera un ciclo en vez de subir a ciegas.
                continue
            
            # REGLA: Límite diario de videos
            max_diarios = GLOBAL_CONFIG.get("max_videos_diarios", 99)
            if not prueba and hist["subidos"] >= max_diarios:
                # Una vez por hora, para no saturar.
                _avisar_cada("limite", 3600, f"🛑 Límite diario alcanzado ({max_diarios} "
                                             f"videos). Esperando al próximo día...")
                continue
            
            # Pausa corta tras postergar o descartar. Va antes de la regla de
            # frecuencia porque no depende de ultimo_ts: no hubo subida.
            if pausa_hasta and now < pausa_hasta:
                continue
            pausa_hasta = 0
            
            # REGLA: Si es el 1ro del día, SUBIDA INMEDIATA. Si no, esperar frecuencia.
            if hist["subidos"] > 0 and not prueba:
                # Calcular delay si no está seteado
                if next_upload_time == 0:
                    delay = parse_frecuencia(GLOBAL_CONFIG.get("frecuencia_subida", "Random (15-45)"))
                    next_upload_time = hist["ultimo_ts"] + delay
                
                # Cuenta Regresiva Visible
                if now < next_upload_time:
                    minutos = int(next_upload_time - now) // 60 + 1
                    # Una vez por minuto, para no saturar.
                    _avisar_cada("espera", 60, f"⏳ Próxima subida en: {minutos} minutos...")
                    continue # Vuelve al inicio del while, permitiendo que el Render siga trabajando
            
            # Modo LOCAL: no subir, dejar en cola para cuando se cambie de modo
            upload_mode = GLOBAL_CONFIG.get("upload_mode", "TODO")
            if "LOCAL" in upload_mode:
                # El widget tiene una rama 'paused' que muestra "Modo LOCAL"
                # y la cola. Nunca se activaba porque nadie emitia ese estado.
                emitir_estado("paused")
                continue
            
            # Modo NUBE: copiar a carpeta sincronizada, no abrir navegador
            if "NUBE" in upload_mode and prueba:
                print(f"\n🧪 MODO PRUEBA: {os.path.basename(video_to_upload)} "
                      f"no se copia a la nube.")
                _guardar_prueba(video_to_upload, {"Nube": "🧪"})
                next_upload_time = 0
                pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                continue

            if "NUBE" in upload_mode:
                print(f"\n☁️ MODO NUBE: {os.path.basename(video_to_upload)}")
                cloud_path = GLOBAL_CONFIG.get("cloud_path", "")
                if cloud_path and os.path.exists(cloud_path):
                    try:
                        shutil.copy2(video_to_upload, cloud_path)
                        meta_src = os.path.splitext(video_to_upload)[0] + "_METADATA.txt"
                        if os.path.exists(meta_src): shutil.copy2(meta_src, cloud_path)
                        # Este modo no pasa por la revisión. Los avisos de
                        # Gemini viajan con el clip (el registro se borra acá
                        # al anotarlo): sin eso, el YouClips que lo publique
                        # del otro lado no sabe que hay que mirarlo antes.
                        info_src = ruta_render_info(video_to_upload)
                        if os.path.exists(info_src): shutil.copy2(info_src, cloud_path)
                        motivo = motivo_de_revision(video_to_upload)
                        if motivo:
                            print(f"🔴 En este clip {motivo}. Va a la nube sin "
                                  f"revisar: miralo antes de publicarlo desde ahí.")
                        print(f"✅ Copiado a Nube: {cloud_path}")
                        
                        # Registrar en estadísticas
                        log_video_record(video_to_upload, {"Nube": "✅"}, upload_mode)
                        
                        # Mover a Subidos
                        if not os.path.exists(CARPETA_SUBIDOS): os.makedirs(CARPETA_SUBIDOS)
                        dest = os.path.join(CARPETA_SUBIDOS, os.path.basename(video_to_upload))
                        shutil.move(video_to_upload, dest)
                        if os.path.exists(meta_src):
                            shutil.move(meta_src, os.path.join(CARPETA_SUBIDOS, os.path.basename(meta_src)))
                        
                        update_history(nuevo_ts=time.time())
                    except Exception as e: print(f"❌ Error copiando a Nube: {e}")
                else:
                    print("⚠️ Ruta de Nube no configurada. Configurala en el Launcher (Ajustes).")
                next_upload_time = 0
                continue

            # 3. EJECUTAR SUBIDA (Si llegamos aquí, es hora)
            print(f"\n🚀 INICIANDO PROTOCOLO DE SUBIDA PARA: {os.path.basename(video_to_upload)}")
            print(f"{MARCA_VIDEO}{os.path.basename(video_to_upload)}")
            print(f"{MARCA_MODE}{upload_mode}")
            emitir_estado("uploading")
            if prueba:
                print("🧪 MODO PRUEBA: se hace todo igual, pero no se publica nada.")
            
            verificar = GLOBAL_CONFIG.get("verificar_antes_de_subir", True)
            # Con un aviso de por medio se revisa siempre, aunque la
            # revisión esté apagada: es justo el clip que hay que mirar.
            motivo = motivo_de_revision(video_to_upload)
            if motivo and not verificar:
                print(f"🔴 En este clip {motivo}: no se publica sin que lo revises.")
                verificar = True
            
            if verificar:
                estado = get_upload_status(video_to_upload)

                if estado.get("aprobado"):
                    # Ya lo aprobaste antes y alguna plataforma fallo. No tiene
                    # sentido volver a preguntar: se reintenta lo que quedo.
                    print("🔁 Reintentando lo que faltó (ya estaba aprobado).")
                    decision = {
                        "accion": preview.SUBIR,
                        "youtube": estado.get("quiere_yt", False),
                        "tiktok": estado.get("quiere_tt", False),
                    }
                else:
                    # --- MODO PREVIEW: Esperar decisión del Launcher ---
                    preview.pedir_decision(video_to_upload)
                    decision = preview.esperar_decision(video_to_upload)

                    # Sin respuesta a los 30 min: se POSTERGA, no se publica.
                    # Antes auto-aprobaba: si te alejabas de la PC se subia todo
                    # sin revisar. Postergar no publica nada y no pierde nada.
                    if decision is None:
                        print("⏰ Timeout de preview. Se posterga para mañana.")
                        decision = {"accion": preview.POSTERGAR}

                decision = preview.normalizar(decision)
                accion = decision["accion"]

                # Prendido mientras mirabas la verificacion: vale igual. La
                # verificacion puede durar media hora.
                if not prueba and not ya_publicado and modo_prueba.activo():
                    prueba = True
                    print("🧪 Se prendió el modo prueba: este clip no se publica.")
                
                # --- POSTERGAR: queda en la cola, marcado con la fecha ---
                # En modo prueba no queda nada para mañana: va a Prueba, como
                # dice el preview (antes quedaba en la cola de ClipsVerticales).
                if accion == preview.POSTERGAR and prueba:
                    print("🧪 Modo prueba: en vez de postergarlo, va a Prueba.")
                    _guardar_prueba(video_to_upload, {})
                    emitir_estado("idle")
                    pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                    continue
                if accion == preview.POSTERGAR:
                    preview.marcar_postergado(video_to_upload)
                    print(f"📌 Postergado: {os.path.basename(video_to_upload)}. "
                          f"Vuelve a la cola mañana.")
                    pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                    continue
                
                # --- DESCARTAR + BORRAR: a la papelera, sin tocar el original ---
                if accion == preview.DESCARTAR and decision.get("borrar_archivos"):
                    print(f"🚫 Descartado: {os.path.basename(video_to_upload)}")
                    preview.borrar_render(video_to_upload)
                    pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                    continue
                
                if accion == preview.SUBIR:
                    quiere_yt = decision.get("youtube", False)
                    quiere_tt = decision.get("tiktok", False)
                    estado = get_upload_status(video_to_upload)
                    estado["aprobado"] = True
                    estado["quiere_yt"] = quiere_yt
                    estado["quiere_tt"] = quiere_tt

                    if prueba:
                        _guardar_prueba(video_to_upload,
                                        _simular(video_to_upload, quiere_yt, quiere_tt))
                        emitir_estado("idle")
                        next_upload_time = 0
                        pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                        continue

                    # Sin ninguna plataforma tildada no hay nada que subir:
                    # antes se archivaba igual en Publicados, gastaba una
                    # subida del día y la limpieza lo borraba sin haberse
                    # publicado nunca.
                    if not quiere_yt and not quiere_tt:
                        preview.marcar_postergado(video_to_upload)
                        print("📌 No elegiste ninguna plataforma: el clip no se "
                              "sube ni se archiva. Vuelve a la cola mañana.")
                        pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                        continue

                    plat = {}

                    # Lo aprobado y lo que ya salió se anota en el momento, no
                    # al final: TikTok tarda minutos, y si el bot se cortaba
                    # ahí (DETENER, cerrar el launcher) el clip ya estaba en
                    # YouTube y no quedaba escrito en ningún lado. Al volver
                    # se pedía la revisión de nuevo y se subía otra vez.
                    save_upload_status(video_to_upload, estado)

                    if quiere_yt and not estado.get("yt"):
                        code_yt = uploaders.lanzar(config.uploader_yt_modulo(), video_to_upload)
                        estado["yt"] = (code_yt == 0)
                        save_upload_status(video_to_upload, estado)
                        if code_yt == 0:
                            plat["YouTube"] = "✅"
                            print("✅ YouTube completado.")
                        else:
                            plat["YouTube"] = "❌"
                            print("⚠️ YouTube falló.")
                    elif quiere_yt:
                        plat["YouTube"] = "✅"
                        print("⏭️ YouTube ya estaba subido.")

                    if quiere_tt and not estado.get("tt"):
                        code_tt = uploaders.lanzar(MOD_TIKTOK, video_to_upload)
                        estado["tt"] = (code_tt == 0)
                        if code_tt == 0:
                            plat["TikTok"] = "✅"
                            print("✅ TikTok completado.")
                        else:
                            plat["TikTok"] = "❌"
                            print("⚠️ TikTok falló.")
                    elif quiere_tt:
                        plat["TikTok"] = "✅"
                        print("⏭️ TikTok ya estaba subido.")

                    save_upload_status(video_to_upload, estado)

                    # ¿Salio todo lo que pediste?
                    todas_ok = True
                    if quiere_yt and not estado.get("yt"): todas_ok = False
                    if quiere_tt and not estado.get("tt"): todas_ok = False

                    if not todas_ok:
                        # NO archivar. Antes se movia igual y el video quedaba
                        # en Subidos sin haberse subido a ninguna parte.
                        print("⏳ Quedó pendiente. Se reintenta en el próximo "
                              "ciclo, sin volver a pedirte aprobación.")
                        pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                        continue

                    log_video_record(video_to_upload, plat, upload_mode)
                else:
                    print("🚫 Descartado desde Preview. Se archiva sin subir.")
                    if prueba:
                        _guardar_prueba(video_to_upload, {})
                        emitir_estado("idle")
                        pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                        continue

                # Mover a Subidos (subido, o descartado con 'guardar')
                archivar(video_to_upload)
                clean_upload_status(video_to_upload)
                preview.limpiar_postergado(video_to_upload)
                
                # Solo una subida REAL mueve el reloj y consume cupo diario.
                # Antes esto corria tambien al descartar: perdias una de las
                # subidas del dia y esperabas la frecuencia completa por un
                # video que nunca se publico.
                if accion == preview.SUBIR:
                    print("✅ CICLO COMPLETADO. Video Archivado.")
                    update_history(nuevo_ts=time.time())
                    next_upload_time = 0
                else:
                    print("✅ Archivado sin subir.")
                    pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
            
            else:
                # --- MODO AUTOMÁTICO: Subida directa con reintentos ---
                status = get_upload_status(video_to_upload)

                # Sin verificacion previa no hay ventana donde elegir destino,
                # asi que mandan las plataformas por defecto de Ajustes. Con
                # verificacion, esas mismas preferencias son como vienen
                # tildadas las casillas y la decision final es del video.
                quiere_yt = (("TODO" in upload_mode or "YT" in upload_mode)
                             and GLOBAL_CONFIG.get("plataforma_youtube", True))
                quiere_tt = (("TODO" in upload_mode or "TT" in upload_mode)
                             and GLOBAL_CONFIG.get("plataforma_tiktok", True))

                if prueba:
                    _guardar_prueba(video_to_upload,
                                    _simular(video_to_upload, quiere_yt, quiere_tt))
                    emitir_estado("idle")
                    next_upload_time = 0
                    pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                    continue
                
                # Con las dos plataformas apagadas en AJUSTES no hay nada
                # que subir: no se archiva como publicado.
                if not quiere_yt and not quiere_tt:
                    _avisar_cada("sin_plataforma", 3600,
                                 "🛑 No hay ninguna plataforma prendida en AJUSTES: "
                                 "los clips quedan en la cola, sin subirse.")
                    emitir_estado("idle")
                    pausa_hasta = time.time() + preview.PAUSA_SIN_SUBIDA
                    continue

                # A) YouTube
                if quiere_yt:
                    if not status.get("yt"):
                        code_yt = uploaders.lanzar(config.uploader_yt_modulo(), video_to_upload)
                        if code_yt == 0:
                            status["yt"] = True
                            save_upload_status(video_to_upload, status)
                            print("✅ YouTube completado.")
                        else:
                            status["yt"] = False
                            save_upload_status(video_to_upload, status)
                            print("⚠️ YouTube falló. Se reintentará en el próximo ciclo.")
                    else:
                        print("⏭️ YouTube ya fue subido anteriormente.")
                
                # B) TikTok
                if quiere_tt:
                    if not status.get("tt"):
                        code_tt = uploaders.lanzar(MOD_TIKTOK, video_to_upload)
                        if code_tt == 0:
                            status["tt"] = True
                            save_upload_status(video_to_upload, status)
                            print("✅ TikTok completado.")
                        else:
                            status["tt"] = False
                            save_upload_status(video_to_upload, status)
                            print("⚠️ TikTok falló. Se reintentará en el próximo ciclo.")
                    else:
                        print("⏭️ TikTok ya fue subido anteriormente.")
                
                # C) Verificar si TODAS las plataformas requeridas fueron exitosas
                todas_ok = True
                if quiere_yt and not status.get("yt"): todas_ok = False
                if quiere_tt and not status.get("tt"): todas_ok = False
                
                if todas_ok:
                    plat = {}
                    if status.get("yt"): plat["YouTube"] = "✅"
                    if status.get("tt"): plat["TikTok"] = "✅"
                    log_video_record(video_to_upload, plat, upload_mode)
                    
                    archivar(video_to_upload)
                    clean_upload_status(video_to_upload)
                    print("✅ CICLO COMPLETADO. Video Archivado.")
                    update_history(nuevo_ts=time.time())
                    fallos_seguidos = 0
                else:
                    # F8 (15/11): sin pausa se relanzaba el uploader cada pocos
                    # segundos (cuota de YouTube, Chrome en bucle). Espera
                    # creciente: 1, 2, 4… hasta 30 minutos.
                    fallos_seguidos += 1
                    espera = espera_tras_fallo(fallos_seguidos)
                    pausa_hasta = time.time() + espera
                    print(f"⏳ Faltan plataformas por subir. Reintento en "
                          f"{espera // 60} min.")
            
            emitir_estado("idle")
            next_upload_time = 0 # Resetear timer

        except Exception as e:
            print(f"❌ Error Scheduler: {e}")
            time.sleep(5)
