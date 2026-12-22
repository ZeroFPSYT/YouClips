# -*- coding: utf-8 -*-
"""Los permisos que le pedimos a YouTube.

Viven aca y no en el uploader por dos razones. La de diseno: la ventana que
autoriza la cuenta no tiene por que importar un uploader para saber que
permisos pedir. Y la practica: el uploader se importa con efectos —toca
`sys.stdout`, que bajo pythonw.exe vale None— asi que importarlo desde la
interfaz la rompia.

Un token vale SOLO para los permisos con los que nacio. Si esta lista y la
que usa la ventana de autorizar se separan, el token nace corto y las
consultas fallan sin decir por que. Por eso hay uno solo, aca.
"""

# Subir el video.
SUBIR = "https://www.googleapis.com/auth/youtube.upload"
# Leer el canal: la lista de subidas, de donde salen los IDs de los clips
# viejos, y las vistas, likes y comentarios de cada uno.
LEER = "https://www.googleapis.com/auth/youtube.readonly"
# Las metricas: retencion, impresiones, CTR y la serie diaria de vistas.
ANALITICA = "https://www.googleapis.com/auth/yt-analytics.readonly"

PERMISOS = [SUBIR, LEER, ANALITICA]
