# -*- coding: utf-8 -*-
import os
import sys

# --- BLINDAJE ANTICRASH PARA CONSOLA WINDOWS ---
if sys.stdout is not None and sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        import codecs
        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
# ------------------------------------------------------------

import time
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import WebDriverException

# --- CONFIGURACIÓN DINÁMICA (PORTABLE) ---
# Rutas centralizadas en shared/paths.py (corrige D-02).
from shared.paths import BASE_DIR as PROYECTO_DIR, PERFIL_CHROME, CARPETA_SALIDA
from pipeline.uploaders import chrome_configurado

BASE_CWD = PROYECTO_DIR
CHROME_PROFILE = PERFIL_CHROME
BASE_DIR = CARPETA_SALIDA

# --- CODIGOS DE SALIDA (contrato con el scheduler) ---
# Mismos numeros que los otros dos uploaders. Solo el 0 cuenta como subido.
# Antes subir_a_youtube no devolvia nada y __main__ no llamaba a sys.exit,
# asi que el proceso siempre terminaba en 0: un error a mitad de camino, o
# directamente no encontrar el video, se archivaba como exito y el clip se
# movia a Subidos sin haberse publicado, sin reintento posible.
INTENTOS_CHROME_OCUPADO = 24     # de a 5 s: dos minutos
EXITO = 0
ERROR_GENERAL = 1
ERROR_NAVEGADOR = 2
SIN_VIDEO = 4

print("🚀 Uploader Pro V33 (Fix Upload Wait)")
print(f"📂 Carpeta de Trabajo: {BASE_CWD}")

def obtener_ultimo_video():
    # Si recibimos ruta por argumento, usarla directamente
    if len(sys.argv) > 1 and os.path.exists(sys.argv[1]):
        print(f"🎯 Video recibido por argumento: {os.path.basename(sys.argv[1])}")
        return sys.argv[1]
    if len(sys.argv) > 1:
        # Pidieron un video y ya no está: no se sube «el más nuevo» en su
        # lugar. Era otro clip, con sus propios títulos, y el bot daba por
        # publicado el que había pedido.
        print(f"❌ No encuentro el video pedido: {os.path.basename(sys.argv[1])}")
        return None
    # Sin argumento (uso a mano): el más nuevo de la carpeta.
    if not os.path.exists(BASE_DIR): 
        print(f"❌ Error: No existe la carpeta {BASE_DIR}")
        return None
    archivos = [os.path.join(BASE_DIR, f) for f in os.listdir(BASE_DIR) if f.endswith(('.mp4', '.mkv'))]
    if not archivos: return None
    return max(archivos, key=os.path.getctime)

def leer_metadatos(ruta_video):
    base_name = os.path.splitext(ruta_video)[0]
    txt_path = f"{base_name}_METADATA.txt"
    datos = {"TITULO_YT": "Clip Viral #Shorts"}
    
    if os.path.exists(txt_path):
        try:
            with open(txt_path, "r", encoding="utf-8") as f: 
                content = f.read()
            if "TITULO_YT:" in content:
                linea_titulo = content.split("TITULO_YT:")[1].split('\n')[0].strip()
                datos["TITULO_YT"] = linea_titulo[:95]
                print(f"🎯 Título extraído: {datos['TITULO_YT']}")
        except Exception as e:
            print(f"⚠️ Error leyendo metadatos: {e}")
    return datos

def limpiar_y_escribir(elemento, texto):
    elemento.click()
    time.sleep(0.5)
    elemento.send_keys(Keys.CONTROL, "a")
    time.sleep(0.5)
    elemento.send_keys(Keys.BACK_SPACE)
    time.sleep(0.5)
    elemento.send_keys(texto)

def iniciar_driver_seguro():
    options = Options()
    options.add_argument(f"user-data-dir={CHROME_PROFILE}")
    chrome = chrome_configurado()
    if chrome:
        # Mismo criterio que el uploader de TikTok: el binario de Ajustes.
        options.binary_location = chrome
    options.add_argument("--start-maximized")
    options.add_argument("--log-level=3")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)

    intentos_ocupado = 0
    while True:
        try:
            # El driver lo consigue Selenium (trae su propio gestor desde la
            # 4.6): antes lo bajaba y lo corría un paquete aparte.
            driver = webdriver.Chrome(options=options)
            return driver
        except WebDriverException as e:
            if "user data directory is already in use" in str(e):
                print("⏳ Chrome ya está abierto con este perfil. Ciérralo para continuar...")
                intentos_ocupado += 1
                # F17 (15/11): antes reintentaba para siempre y el scheduler
                # quedaba colgado. Dos minutos y se da por fallida.
                if intentos_ocupado >= INTENTOS_CHROME_OCUPADO:
                    raise
                time.sleep(5)
            else:
                raise e

def esperar_subida_completa(driver, timeout=600):
    """Espera a que YouTube termine de recibir el archivo (max 10 min)."""
    print("⏳ Esperando que YouTube termine de procesar el video...")
    start = time.time()
    
    while time.time() - start < timeout:
        try:
            page_text = driver.find_element(By.TAG_NAME, "body").text.lower()
            
            # Señales de que la subida terminó
            if any(x in page_text for x in [
                "se ha subido el video", "upload complete", "subida completada",
                "procesamiento completado", "processing complete",
                "comprobaciones completadas", "checks complete",
                "se están realizando las comprobaciones", "checking your video",
            ]):
                print("✅ Video recibido por YouTube.")
                return True
            
            # Si muestra calidad (SD/HD), ya terminó de subir
            progress_elements = driver.find_elements(By.CSS_SELECTOR, ".progress-label")
            for el in progress_elements:
                txt = el.text.lower()
                if any(x in txt for x in ["100", "completad", "complete", "hd", "sd"]):
                    print("✅ Video subido correctamente.")
                    return True
            
            # Log de progreso cada 15 segundos
            elapsed = int(time.time() - start)
            if elapsed > 0 and elapsed % 15 == 0:
                print(f"   ⏳ Subiendo... ({elapsed}s)")
                
        except Exception:
            pass
        
        time.sleep(3)
    
    print("⚠️ Timeout esperando subida (10 min). Continuando...")
    return False

def marcar_no_para_ninos(driver):
    """Intenta marcar 'No es para niños' con múltiples métodos."""
    
    # Método 1: Selector por nombre (el original)
    try:
        driver.execute_script(
            "document.querySelectorAll('[name=\"VIDEO_MADE_FOR_KIDS_NOT_MFK\"]').forEach(b => b.click())"
        )
        time.sleep(1)
        radios = driver.find_elements(By.CSS_SELECTOR, '[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]')
        if radios:
            print("👶 Marcado 'No es para niños' (método 1).")
            return True
    except Exception:
        pass
    
    # Método 2: Buscar por texto visible
    try:
        radios = driver.find_elements(By.CSS_SELECTOR, "tp-yt-paper-radio-button")
        for radio in radios:
            txt = radio.text.lower()
            if "no," in txt or "not made" in txt or "no es" in txt:
                radio.click()
                print("👶 Marcado 'No es para niños' (método 2).")
                time.sleep(1)
                return True
    except Exception:
        pass
    
    # Método 3: Segundo radio button del grupo audience
    try:
        radios = driver.find_elements(By.CSS_SELECTOR, 
            "#audience tp-yt-paper-radio-button, #made-for-kids-group tp-yt-paper-radio-button")
        if len(radios) >= 2:
            radios[1].click()
            print("👶 Marcado 'No es para niños' (método 3).")
            time.sleep(1)
            return True
    except Exception:
        pass
    
    print("⚠️ No se pudo marcar 'No es para niños'. Márcalo manualmente.")
    return False

def subir_a_youtube():
    video_path = obtener_ultimo_video()
    if not video_path:
        print("❌ No se encontraron videos.")
        return SIN_VIDEO

    meta = leer_metadatos(video_path)
    video_abs = os.path.abspath(video_path)
    try:
        driver = iniciar_driver_seguro()
    except Exception as e:
        print(f"❌ No se pudo abrir Chrome: {e}")
        return ERROR_NAVEGADOR

    try:
        driver.get("https://studio.youtube.com")
        time.sleep(5)
        driver.execute_script("document.body.style.zoom='75%'")

        # 1. Abrir diálogo de subida
        try:
            WebDriverWait(driver, 15).until(EC.element_to_be_clickable((By.ID, "upload-icon"))).click()
        except Exception:
            driver.get("https://studio.youtube.com/channel/UC/videos/upload?d=ud")
        
        time.sleep(2)
        
        # 2. Seleccionar archivo
        upload_input = WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.XPATH, "//input[@type='file']"))
        )
        upload_input.send_keys(video_abs)
        print(f"📤 Archivo enviado: {os.path.basename(video_abs)}")

        # 3. Esperar formulario
        print("⏳ Cargando formulario de YouTube...")
        WebDriverWait(driver, 60).until(EC.presence_of_element_located((By.ID, "textbox")))
        time.sleep(3)

        # 4. Escribir título
        print("✍️ Escribiendo título...")
        title_boxes = driver.find_elements(By.ID, "textbox")
        if title_boxes:
            limpiar_y_escribir(title_boxes[0], meta["TITULO_YT"])
        
        # 5. Marcar "No es para niños" (con fallbacks)
        marcar_no_para_ninos(driver)
        
        # 6. ESPERAR a que el video se suba completamente
        esperar_subida_completa(driver)
        
        # 7. Pasar a siguiente pestaña
        time.sleep(2)
        print("➡️ Pasando a la siguiente pestaña...")
        try:
            next_btn = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.ID, "next-button"))
            )
            next_btn.click()
        except Exception as e:
            print(f"⚠️ Error al hacer clic en Siguiente: {e}")

        # 8. CONTROL MANUAL
        print("\n" + "!"*50)
        print("🛑 CONTROL MANUAL ACTIVADO")
        print("👉 1. Configura la MONETIZACIÓN.")
        print("👉 2. Completa los pasos de verificación y visibilidad.")
        print("👉 3. Haz clic en PUBLICAR.")
        print("👉 4. CIERRA EL NAVEGADOR cuando termines para que YouClips continúe.")
        print("!"*50 + "\n")

        # Cerrar Chrome no alcanza: hay que haber publicado (F1).
        from pipeline.uploaders import confirmar
        return confirmar.resultado(driver, "youtube", EXITO)
    except Exception as e:
        print(f"❌ Error durante el proceso: {e}")
        return ERROR_GENERAL
    finally:
        try: driver.quit()
        except Exception: pass

if __name__ == "__main__":
    try:
        codigo = subir_a_youtube()
    except KeyboardInterrupt:
        print("⛔ Subida interrumpida.")
        codigo = ERROR_GENERAL
    except Exception as e:
        print(f"❌ Error fatal: {e}")
        codigo = ERROR_GENERAL
    # El scheduler lee este codigo: 0 = subido, cualquier otro = fallo.
    sys.exit(codigo if codigo is not None else ERROR_GENERAL)
