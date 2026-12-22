import sys
# --- BLINDAJE ANTICRASH PARA CONSOLA WINDOWS ---
if sys.stdout is not None and sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError: pass

import os
import time
import random
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import WebDriverException

# --- CONFIGURACIÓN ---
# Antes usaba os.getcwd(), que rompia si el bot se lanzaba desde otra carpeta.
from shared.paths import BASE_DIR as PROYECTO_DIR, PERFIL_CHROME, CARPETA_SALIDA
from pipeline.uploaders import chrome_configurado

BASE_CWD = PROYECTO_DIR
CHROME_PROFILE = PERFIL_CHROME
BASE_DIR = CARPETA_SALIDA

print("🎵 Uploader TikTok V0.11 (Humanizado + Blindado)")

# --- CODIGOS DE SALIDA (contrato con el scheduler) ---
# El scheduler solo considera subido el video si recibe un 0. Antes esta
# funcion se tragaba cualquier error y terminaba normal, o sea codigo 0: los
# fallos se archivaban como exitos.
INTENTOS_CHROME_OCUPADO = 24     # de a 5 s: dos minutos
EXITO = 0
SIN_VIDEO = 4
ERROR_NAVEGADOR = 2
NO_ENCONTRO_SUBIDA = 3
ERROR_GENERAL = 1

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
    if not os.path.exists(BASE_DIR): return None
    archivos = [os.path.join(BASE_DIR, f) for f in os.listdir(BASE_DIR) if f.endswith(('.mp4', '.mkv'))]
    if not archivos: return None
    return max(archivos, key=os.path.getctime)

def leer_metadatos(ruta_video):
    base_name = os.path.splitext(ruta_video)[0]
    txt_path = f"{base_name}_METADATA.txt"
    datos = {"TITULO_TT": "Clip Viral", "DESC_TT": "", "TAGS_TT": "#Gaming #Shorts"}
    
    if os.path.exists(txt_path):
        try:
            with open(txt_path, "r", encoding="utf-8") as f: 
                content = f.read()
            
            # --- LÓGICA DE EXTRACCIÓN MEJORADA ---
            # Buscamos las etiquetas ignorando posibles prefijos como 
            if "TITULO_TT:" in content:
                datos["TITULO_TT"] = content.split("TITULO_TT:")[1].split('\n')[0].strip()
            
            if "DESC_TT:" in content:
                # Extraemos hasta que empiece la siguiente etiqueta o el final de línea
                datos["DESC_TT"] = content.split("DESC_TT:")[1].split("TAGS_TT:")[0].strip()
            
            if "TAGS_TT:" in content:
                datos["TAGS_TT"] = content.split("TAGS_TT:")[1].split('\n')[0].strip()
                
            print(f"🎯 Metadatos IA cargados: {datos['TITULO_TT'][:30]}...")
        except Exception as e:
            print(f"⚠️ Error procesando METADATA.txt: {e}")
    
    # Construcción del Caption Final (Título + Descripción + Hashtags)
    full_caption = f"{datos['TITULO_TT']} | {datos['DESC_TT']} {datos['TAGS_TT']}"
    return full_caption[:2000] # Límite de TikTok

def eliminar_non_bmp(texto):
    return ''.join(c for c in texto if ord(c) <= 0xFFFF)

# --- FUNCIONES DE HUMANIZACIÓN ---
def human_wait(min_sec=1.5, max_sec=4.0):
    time.sleep(random.uniform(min_sec, max_sec))

def human_type(element, text):
    for char in text:
        element.send_keys(char)
        time.sleep(random.uniform(0.05, 0.2))

def cerrar_tour(driver):
    """Cierra el tutorial guiado de TikTok si esta abierto.

    TikTok muestra un tour de bienvenida (libreria react-joyride) con una capa
    oscura de z-index 1001 sobre toda la pagina. Esa capa intercepta el clic
    sobre el editor de descripcion y la escritura automatica nunca arranca.
    Aparece sobre todo con perfiles de Chrome nuevos.

    Devuelve True si encontro y cerro algo.
    """
    cerro = False

    # 1. Intento limpio: los botones propios del tour.
    selectores = [
        "//button[@data-action='skip']",
        "//button[@data-action='close']",
        "//button[@data-action='primary']",
        "//*[contains(@class,'react-joyride__tooltip')]//button",
        "//button[@aria-label='Close']",
        "//button[@aria-label='Cerrar']",
    ]
    for sel in selectores:
        try:
            botones = driver.find_elements(By.XPATH, sel)
            for b in botones:
                if b.is_displayed():
                    driver.execute_script("arguments[0].click();", b)
                    cerro = True
                    time.sleep(0.6)
        except Exception:
            continue

    # 2. Por si quedo la capa: sacarla del DOM directamente.
    try:
        quitados = driver.execute_script("""
            var n = 0;
            var sel = ['.react-joyride__overlay', '.react-joyride__spotlight',
                       '[data-test-id="overlay"]'];
            sel.forEach(function(s) {
                document.querySelectorAll(s).forEach(function(el) {
                    el.remove(); n++;
                });
            });
            return n;
        """)
        if quitados:
            cerro = True
    except Exception:
        pass

    if cerro:
        print("🎯 Tutorial de TikTok cerrado.")
    return cerro


def enfocar_editor(driver, editor):
    """Pone el cursor en el editor, sorteando cualquier capa que lo tape."""
    try:
        editor.click()
        return True
    except Exception as e:
        print(f"   El clic directo falló ({type(e).__name__}). Reintentando...")

    # El tour pudo aparecer justo ahora: cerrarlo y reintentar.
    cerrar_tour(driver)
    try:
        editor.click()
        return True
    except Exception:
        pass

    # Ultimo recurso: enfocar por JavaScript. send_keys no exige que el
    # elemento este libre de capas encima, solo que tenga el foco.
    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", editor)
        driver.execute_script("arguments[0].focus();", editor)
        print("   Editor enfocado por JavaScript.")
        return True
    except Exception as e:
        print(f"   No se pudo enfocar el editor: {e}")
        return False


def copiar_al_portapapeles(texto):
    """Deja el caption en el portapapeles para pegarlo con Ctrl+V."""
    try:
        import tkinter
        r = tkinter.Tk()
        r.withdraw()
        r.clipboard_clear()
        r.clipboard_append(texto)
        r.update()
        r.destroy()
        return True
    except Exception:
        return False


def escribir_caption(driver, editor, texto):
    """Escribe el caption y COMPRUEBA que haya quedado. Devuelve True si si.

    Antes se daba por escrito sin verificar: si TikTok descartaba las teclas,
    el navegador quedaba abierto igual y vos te enterabas al mirar el campo.
    """
    if not enfocar_editor(driver, editor):
        return False

    human_wait(0.8, 1.5)
    try:
        editor.send_keys(Keys.CONTROL, "a")
        editor.send_keys(Keys.BACK_SPACE)
        human_wait(0.4, 0.8)
    except Exception:
        pass

    # Intento 1: tecleo humanizado, letra por letra.
    try:
        human_type(editor, texto)
    except Exception as e:
        print(f"   Tecleo interrumpido: {e}")

    if verificar_texto(editor, texto):
        return True

    # Intento 2: mandar todo de una. A veces funciona cuando el tecleo
    # caracter por caracter se pierde.
    print("   El campo quedó vacío. Reintentando de una sola vez...")
    try:
        enfocar_editor(driver, editor)
        editor.send_keys(Keys.CONTROL, "a")
        editor.send_keys(Keys.BACK_SPACE)
        human_wait(0.3, 0.6)
        editor.send_keys(texto)
    except Exception as e:
        print(f"   Segundo intento falló: {e}")

    return verificar_texto(editor, texto)


def verificar_texto(editor, esperado):
    """True si en el editor quedo algo parecido a lo que queriamos escribir."""
    try:
        actual = (editor.text or "").strip()
    except Exception:
        return False
    if not actual:
        return False
    # No se compara exacto: TikTok reformatea los hashtags al convertirlos en
    # etiquetas. Alcanza con que el arranque del titulo este.
    # F11 (15/11): antes alcanzaba con que hubiera texto largo, y TikTok
    # precarga uno: se daba por escrita la descripción sin estarlo.
    referencia = " ".join(esperado.split())[:10]
    return bool(referencia) and referencia in " ".join(actual.split())


def iniciar_driver_humanizado_seguro():
    options = Options()
    options.add_argument(f"user-data-dir={CHROME_PROFILE}")
    chrome = chrome_configurado()
    if chrome:
        # El mismo binario con el que Ajustes hizo el login, no el que
        # Selenium encuentre: si no, la sesion se guarda en un Chrome y se
        # busca en otro.
        options.binary_location = chrome
    options.add_argument("--start-maximized")
    options.add_argument("--log-level=3")
    
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)

    print("🔌 Conectando con TikTok...")
    intentos_ocupado = 0
    while True:
        try:
            # El driver lo consigue Selenium (trae su propio gestor desde la
            # 4.6): antes lo bajaba y lo corría un paquete aparte.
            driver = webdriver.Chrome(options=options)
            driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
                "source": """Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"""
            })
            return driver
        except WebDriverException as e:
            if "user data directory is already in use" in str(e):
                print("⏳ Chrome ocupado. Esperando 5s...")
                intentos_ocupado += 1
                # F17 (15/11): antes reintentaba para siempre y el scheduler
                # quedaba colgado. Dos minutos y se da por fallida.
                if intentos_ocupado >= INTENTOS_CHROME_OCUPADO:
                    raise
                time.sleep(5)
            else:
                raise e

def buscar_campo_subida(driver, timeout=30):
    """Encuentra el input de archivo, mire donde mire TikTok.

    Antes se hacia switch_to.frame(0) a ciegas: si TikTok agregaba otro iframe
    antes del de subida, el campo quedaba fuera de alcance y la espera expiraba
    con un mensaje vacio.

    Ahora prueba primero la pagina principal y despues cada iframe, uno por uno.
    Devuelve el elemento, o None. Deja el driver posicionado en el marco donde
    lo encontro.
    """
    fin = time.time() + timeout
    while time.time() < fin:
        # 1. Pagina principal
        driver.switch_to.default_content()
        campos = driver.find_elements(By.XPATH, "//input[@type='file']")
        if campos:
            return campos[0]

        # 2. Cada iframe por separado
        marcos = driver.find_elements(By.TAG_NAME, "iframe")
        for i in range(len(marcos)):
            try:
                driver.switch_to.default_content()
                driver.switch_to.frame(i)
                campos = driver.find_elements(By.XPATH, "//input[@type='file']")
                if campos:
                    print(f"   Campo de subida encontrado en el iframe {i}.")
                    return campos[0]
            except Exception:
                continue

        driver.switch_to.default_content()
        time.sleep(1)

    return None


def parece_sin_sesion(driver):
    """True si TikTok mando a iniciar sesion en vez de a la pagina de subida."""
    try:
        url = (driver.current_url or "").lower()
        if "/login" in url or "/signup" in url:
            return True
        cuerpo = driver.find_element(By.TAG_NAME, "body").text.lower()
        señales = ["log in", "iniciar sesión", "inicia sesión", "sign up"]
        return any(s in cuerpo for s in señales) and "upload" not in url
    except Exception:
        return False


def subir_a_tiktok():
    video_path = obtener_ultimo_video()
    if not video_path:
        print("❌ No hay video para subir.")
        return SIN_VIDEO

    caption_text = leer_metadatos(video_path)
    print(f"🚀 Video detectado: {os.path.basename(video_path)}")

    driver = None
    try:
        driver = iniciar_driver_humanizado_seguro()
        driver.get("https://www.tiktok.com/upload?lang=es")
        human_wait(4, 7)

        # 1. CARGA DEL VIDEO
        print("📤 Enviando archivo...")
        file_input = buscar_campo_subida(driver, timeout=30)

        if file_input is None:
            if parece_sin_sesion(driver):
                print("❌ TikTok pide iniciar sesión.")
                print("   Andá a Ajustes → Iniciar sesión en TikTok, entrá, y")
                print("   CERRÁ esa ventana de Chrome antes de volver a subir.")
            else:
                print("❌ No encontré el campo de subida en la página.")
                print(f"   URL actual: {driver.current_url}")
                print("   TikTok pudo haber cambiado la página, o no terminó de cargar.")
            return NO_ENCONTRO_SUBIDA

        file_input.send_keys(os.path.abspath(video_path))

        driver.switch_to.default_content()
        human_wait(3, 6)

        # El tour de bienvenida tapa la pagina entera: hay que sacarlo antes
        # de tocar nada.
        cerrar_tour(driver)

        # 2. ESCRITURA HUMANIZADA
        print("✍️ Escribiendo descripción...")
        escrito = False
        try:
            # presence_of y no element_to_be_clickable: si hay una capa encima,
            # el editor nunca cuenta como "clickable" y la espera expira sin
            # haber intentado nada.
            editor = WebDriverWait(driver, 40).until(
                EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true']")))

            texto_limpio = eliminar_non_bmp(caption_text)
            escrito = escribir_caption(driver, editor, texto_limpio)

            if escrito:
                print("✅ Descripción terminada.")
            else:
                print("⚠️ La descripción no quedó escrita.")
        except Exception as e:
            print(f"⚠️ Fallo escritura automática: {e}")

        if not escrito:
            if copiar_al_portapapeles(caption_text):
                print("📋 Caption copiado al portapapeles: hacé clic en el campo "
                      "y pegá con Ctrl+V.")
            else:
                print("📋 Copiá el caption del mensaje de abajo.")

        # 3. PAUSA DE CONTROL MANUAL
        print("\n" + "="*60)
        print("🛑 CONTROL MANUAL ACTIVADO")
        if escrito:
            print("👉 Descripción YA ESCRITA. Revisá y publicá.")
        else:
            print(f"👉 PEGÁ EL CAPTION (Ctrl+V): {caption_text[:60]}...")
        print("👉 Publicá y después CERRÁ EL NAVEGADOR para continuar.")
        print("="*60 + "\n")

        # Cerrar Chrome no alcanza: hay que haber publicado (F1).
        from pipeline.uploaders import confirmar
        return confirmar.resultado(driver, "tiktok", EXITO)

    except WebDriverException as e:
        # Los timeouts de Selenium suelen venir con el mensaje vacio: sin esto,
        # el log mostraba "Error Tiktok: Message:" y nada mas.
        detalle = str(e).strip().split("\n")[0]
        if not detalle or detalle == "Message:":
            detalle = f"{type(e).__name__} sin descripción (probable timeout)"
        print(f"❌ Error de navegador: {detalle}")
        return ERROR_NAVEGADOR

    except Exception as e:
        print(f"❌ Error Tiktok: {type(e).__name__}: {e}")
        return ERROR_GENERAL

    finally:
        if driver is not None:
            try: driver.quit()
            except Exception: pass

if __name__ == "__main__":
    try:
        codigo = subir_a_tiktok()
    except KeyboardInterrupt:
        print("⛔ Subida interrumpida.")
        codigo = ERROR_GENERAL
    except Exception as e:
        print(f"❌ Error fatal: {e}")
        codigo = ERROR_GENERAL
    # El scheduler lee este codigo: 0 = subido, cualquier otro = falló.
    sys.exit(codigo if codigo is not None else ERROR_GENERAL)
