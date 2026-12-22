<div align="center">

<img src="imagenes/logo.png" width="140" alt="Logo de YouClips">

# YouClips

**De tu grabación de OBS a YouTube Shorts y TikTok, sin abrir un editor.**

![Versión](https://img.shields.io/badge/versi%C3%B3n-1.0-1e9bff)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![Licencia](https://img.shields.io/badge/licencia-GPL%20v3-2ea043)

[Cómo funciona](#cómo-funciona) · [Qué hace](#qué-hace) · [Instalación](#instalación) · [Configuración](#configuración) · [Uso](#uso) · [Privacidad](#privacidad) · [Ayuda](#problemas-comunes)

</div>

## Cómo funciona

<div align="center">
<img src="imagenes/demo.webp" width="820" alt="Cómo funciona: grabás con OBS, YouClips edita los clips, sale un video vertical y se publica en YouTube Shorts y TikTok">
</div>

1. **Grabás.** Apretás «Guardar repetición» en OBS y cada jugada cae en la carpeta Grabaciones.
2. **YouClips edita.** Une los clips, escucha tu voz, mira las jugadas, recorta, elige el gancho,
   pone subtítulos, música y memes, y escribe el título.
3. **El resultado.** Un solo video vertical: primero el gancho, después cada clip en orden y tu Ending.
4. **Se publica.** Lo mirás, decidís vos, y sube a YouTube Shorts y TikTok.

<sub>La animación muestra la idea del proceso, con jugadas de un video hecho con YouClips. El tiempo real
depende de tu PC y de cuánto duren los clips.</sub>

## Qué hace

Guardás la repetición en OBS y YouClips se encarga del resto:

| YouClips… | |
|---|---|
| ✂️ **Recorta** | saca esperas, menús y caminatas, sin cortar a alguien hablando |
| 🪝 **Engancha** | muestra el mejor momento en los primeros segundos |
| 📝 **Subtitula** | palabra por palabra, desde tu micrófono |
| 🎵 **Musicaliza** | música de tu biblioteca, que baja cuando hablás |
| 😂 **Suma memes** | de tu biblioteca, cuando decís la frase o la jugada lo pide |
| 🎞️ **Une clips** | con Multiclips, varias jugadas del mismo juego en un video |
| ✍️ **Titula** | escribe el título, la descripción y los hashtags con IA |
| 👁️ **Te pregunta** | ves cada clip antes de subirlo, y podés deshacer cada edición |

Desde CONTROL ves en qué anda, y en AJUSTES prendés y apagás cada cosa por separado:

<div align="center">
<img src="imagenes/control.png" width="760" alt="Pantalla de control de YouClips">
<br><br>
<img src="imagenes/editor.png" width="760" alt="Ajustes del editor automático">
</div>

## Instalación

**Necesitás:** Windows 10 u 11, [Python 3.12 o más nuevo](https://www.python.org/downloads/)
(al instalarlo, tildá **«Add Python to PATH»**) y
[Google Chrome](https://www.google.com/chrome/) para TikTok.
[OBS Studio 28 o más nuevo](https://obsproject.com) es lo recomendado para grabar.

1. Botón verde **Code → Download ZIP** y descomprimilo en una carpeta para él
   solo, por ejemplo `C:\YouClips`. O con git:

   ```
   git clone https://github.com/ZeroFPSYT/YouClips.git
   ```

2. Doble clic en **`INSTALAR.bat`**. Instala los paquetes de Python y VLC, y te
   muestra el comando para instalar FFmpeg. Lo podés correr las veces que
   quieras: lo que ya está, lo saltea.
3. Abrí el acceso directo **YouClips**.

Tus clips, tu música y tus ajustes quedan en `Documentos\YouClips`, aparte del
programa.

## Configuración

<details>
<summary><b>1. OBS</b></summary>
<br>

1. En OBS: **Ajustes → Salida → Grabación**, ruta de grabación:
   `Documentos\YouClips\Grabaciones`.
2. Prendé el **búfer de repetición** y asignale una tecla en
   **Ajustes → Atajos → Guardar repetición**. Cada vez que la apretás, OBS
   guarda los últimos segundos y YouClips los toma solo.
3. Recomendado: en **Ajustes → Audio**, grabá el micrófono en una pista
   aparte. Así los subtítulos salen solo de tu voz.
4. Opcional: en YouClips, **AJUSTES → JUEGO** explica cómo conectar OBS
   para que YouClips sepa qué juego estás jugando.

</details>

<details>
<summary><b>2. Claves de IA (gratis)</b></summary>
<br>

YouClips usa IA para escuchar, mirar el clip y escribir títulos. Las claves
se pegan en **AJUSTES → IA** y se guardan solo en tu PC
(`Documentos\YouClips\Ajustes\.env`).

| Servicio | Para qué | Dónde sacarla | ¿Hace falta? |
|---|---|---|---|
| **Groq** | transcribir la voz y escribir títulos | [console.groq.com](https://console.groq.com/keys) | **Sí** |
| **Gemini** | mirar el clip: recorte, gancho, música, memes | [aistudio.google.com](https://aistudio.google.com/apikey) | Recomendada |
| **Ollama** | buscar las novedades de cada plataforma | [ollama.com](https://ollama.com/settings/keys) | Opcional |

También acepta claves pagas (Claude, ChatGPT, Grok, OpenRouter, DeepSeek,
Qwen, Mistral, Vertex AI): pegala y YouClips la reconoce sola.

</details>

<details>
<summary><b>3. YouTube</b></summary>
<br>

YouTube no deja que un programa suba videos sin un permiso propio, así que
cada usuario necesita su **proyecto en Google Cloud** (es gratis):

1. Entrá a [console.cloud.google.com](https://console.cloud.google.com) y
   creá un proyecto.
2. **APIs y servicios → Biblioteca**: buscá **YouTube Data API v3** y
   habilitala.
3. **Pantalla de consentimiento de OAuth**: tipo *Externo*. Después, en
   **Público**, apretá **Publicar app** para que quede **En producción**. Si
   queda en *Prueba*, Google corta el permiso cada 7 días.
4. **Credenciales → Crear credenciales → ID de cliente de OAuth**, tipo
   **App de escritorio**. Copiá el *Client ID* y el *Client secret*.
5. En YouClips: **AJUSTES → PUBLICAR → «Configurar credenciales de
   YouTube…»**, pegalos y autorizá con tu cuenta. Google
   va a avisar que no verificó la app: es la tuya, así que entrá en
   **Configuración avanzada** y seguí.

</details>

<details>
<summary><b>4. TikTok</b></summary>
<br>

TikTok sube con Google Chrome. En **AJUSTES → PUBLICAR → «Iniciar sesión en TikTok»** se
abre un Chrome aparte: entrá con tu cuenta una vez y queda guardado. Si
TikTok cambia su página, la subida puede fallar hasta que se actualice
YouClips.

> [!WARNING]
> YouClips no usa una conexión oficial de TikTok: abre Chrome, carga
> el video y escribe la descripción por vos. El botón de publicar lo tocás
> vos. TikTok puede limitar o suspender cuentas si considera que eso va contra
> sus reglas. Usalo bajo tu responsabilidad.

</details>

## Uso

1. Abrí YouClips y apretá **INICIAR** en CONTROL.
2. Jugá. Cuando pase algo bueno, apretá la tecla de guardar repetición.
3. YouClips arma el clip y te lo muestra. Elegí **Subir**, **Postergar** o
   **Descartar**. Si no contestás en 30 minutos, se posterga.
4. Los clips aprobados se suben según la **Frecuencia** que elijas.

Para probar sin publicar nada, prendé el **MODO PRUEBA**: hace todo igual,
pero guarda los clips en `Clips\Prueba` en vez de subirlos.

## Privacidad

YouClips no tiene servidor propio: habla directo con los servicios que
elegiste, con tus claves.

- **El audio de cada grabación** (tu voz) va a **Groq**, para los subtítulos.
- **El video entero**, con tu cámara, tu voz y todo lo que se vea en pantalla,
  va a **Google** (Gemini o Vertex AI). Se apaga en **AJUSTES → IA** («Mirar el clip con Gemini»).
- **Lo que dijiste y lo que se vio**, en texto, va a la IA que escribe los
  títulos.

Con la clave **gratis de Gemini**, Google puede usar lo que mandás para
mejorar sus productos, y puede verlo una persona. Pide **no mandar
información personal o confidencial**, ser **mayor de 18 años** y, para
ofrecer programas a usuarios de Europa, el plan pago. Con facturación
activada no lo usa para mejorar sus productos. Las condiciones completas:
[ai.google.dev/gemini-api/terms](https://ai.google.dev/gemini-api/terms).

Revisá cada clip antes de subirlo: la IA avisa si ve algo privado, pero se
le puede escapar.

## Problemas comunes

- **«No hay render» / ffmpeg no encontrado:** instalá FFmpeg como dice
  `INSTALAR.bat` y cerrá todas las consolas abiertas antes de volver a abrir
  YouClips.
- **No se ve el video en la ventana de revisión:** volvé a correr
  `INSTALAR.bat`; instala VLC de los mismos bits que tu Python.
- **YouTube deja de subir a los 7 días:** tu proyecto de Google quedó en
  *Prueba*. Pasalo a **En producción** (paso 3 de YouTube) y autorizá de nuevo
  desde YouClips.
- **Errores de certificado con un antivirus (Kaspersky, ESET…):** corré
  `INSTALAR.bat` de nuevo; YouClips usa los certificados de Windows.
- **Algo falla y no sabés qué:** el detalle técnico está en
  `Documentos\YouClips\Registros\youclips.log` (nunca guarda tus claves).

## Seguridad

Las claves se guardan cifradas con tu usuario de Windows. No dejes copias del
`.env` ni las muestres en capturas. ¿Encontraste una falla? Mirá
[`SECURITY.md`](SECURITY.md) antes de contarla en público.

## Licencia

[GPL v3](LICENSE): lo podés usar, estudiar, cambiar y compartir, siempre que lo
que compartas también sea GPL v3 y con su código. Los programas de terceros
tienen [sus propias licencias](LICENCIAS.txt).

<div align="center">
<br>

Creado por **Zero**, con la ayuda de [Claude](https://claude.com/claude-code) · [Canal de YouTube](https://www.youtube.com/@Zero_FPSYT)

</div>
