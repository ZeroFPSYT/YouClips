# -*- coding: utf-8 -*-
"""Multiclips en el bot: la espera, el Select y la unión.

Separado del recorrido de un clip (pipeline/watcher.flujo), que no cambia:
EditorV011 lo hereda. Con el interruptor de AJUSTES → EDITOR prendido:

  · poner_en_espera(): el clip no pasa por ninguna IA; va a Multiclips/ con
    el juego que vio OBS y espera a los otros.
  · revisar_multiclips(): cuando hay grupo (pipeline/multiclips.siguiente),
    le pide al launcher la ventana Select y espera la respuesta en un hilo
    aparte, sin frenar al bot. Los que entran se unen enteros, en orden, y
    el video unido entra a flujo() como un clip más.

Sin el launcher nuevo (que avisa con YOUCLIPS_SELECT=1), no hay quien
conteste: entran todos, sin preguntar.

La lógica pura (cuándo hay grupo, quién entra, el comando) está en
pipeline/multiclips.py.
"""
import os
import time
import shutil
import threading

from pipeline import multiclips
from shared.protocol import MARCA_SELECT

# El launcher nuevo, que tiene la ventana Select, lo pone al arrancar el bot.
VARIABLE_SELECT = "YOUCLIPS_SELECT"
# Cada cuánto se mira si el usuario ya contestó.
CADA = 1.0


def _w():
    """El módulo del bot, buscado al usarlo: así las pruebas lo cambian."""
    from pipeline import watcher
    return watcher


def _mover(origen, carpeta):
    """Mueve sin pisar: si ya hay uno con ese nombre, le suma un número."""
    os.makedirs(carpeta, exist_ok=True)
    base, ext = os.path.splitext(os.path.basename(origen))
    destino, n = os.path.join(carpeta, base + ext), 1
    while os.path.exists(destino):
        destino, n = os.path.join(carpeta, f"{base}_{n}{ext}"), n + 1
    shutil.move(origen, destino)
    return destino


# Lo que lleva esto en el nombre es una unión ya armada, no una grabación.
MARCA_UNION = "_multi_"


def es_union(path):
    return MARCA_UNION in os.path.basename(path or "")


def uniones_huerfanas(carpeta=None):
    """Uniones que quedaron en Multiclips porque el render se cortó (
    14/11): la unión estaba hecha, pero nadie la iba a procesar."""
    carpeta = carpeta or multiclips.CARPETA
    try:
        nombres = os.listdir(carpeta)
    except OSError:
        return []
    en_espera = {c.get("original") for c in multiclips.leer(carpeta)}
    return [os.path.join(carpeta, n) for n in sorted(nombres)
            if es_union(n) and n.lower().endswith(".mkv")
            and os.path.join(carpeta, n) not in en_espera]


def hay_select():
    return os.environ.get(VARIABLE_SELECT) == "1"


class MulticlipsBot:
    def __init__(self):
        # Los originales que vuelven a salir como clip normal, y que no se
        # revise la espera dos veces a la vez.
        self._sin_multiclips = set()
        self._armando = threading.Lock()
        # El pedido de Select sin contestar (su id), y lo que esperaba cuando
        # se canceló: no se vuelve a pedir hasta que llegue otro clip o pasen
        # ESPERA_MAXIMA.
        self._pedido = None
        # Guardado en disco: cerrar el launcher no lo vuelve a preguntar.
        self._cancelado = multiclips.leer_cancelado()
        # Un pedido que quedó de antes no tiene quién lo espere.
        multiclips.retirar_pedido()
        try:
            viejas = multiclips.olvidar_los_de_antes()
        except Exception:
            viejas = 0
        if viejas:
            print(f"🎞️ Multiclips: saqué de la espera {viejas} clip(s) de la versión anterior "
                  f"(siguen en Originales, no se tocaron).")
        # Las uniones que se quedaron a medio camino salen como clip normal.
        for union in uniones_huerfanas():
            try:
                _mover(union, _w().CARPETA_GRABACIONES)
                print(f"🎞️ Multiclips: {os.path.basename(union)} había quedado sin "
                      f"terminar: sale como clip normal.")
            except Exception as e:
                print(f"⚠️ Multiclips: no se pudo recuperar {os.path.basename(union)} ({e}).")

    def va_a_multiclips(self, path):
        w = _w()
        w.config.recargar()
        # Una unión nunca vuelve a la espera: se uniría con otros y repetiría
        # los mismos clips (14/11: frases repetidas en el Multiclips).
        return (multiclips.prendido(w.GLOBAL_CONFIG)
                and path not in self._sin_multiclips and not es_union(path))

    # ------------------------------------------------------------ la espera

    def poner_en_espera(self, input_path):
        """El clip espera a los otros, sin pasar por ninguna IA."""
        w = _w()
        juego = (w.leer_contexto_juego() or {}).get("juego") or ""
        try:
            detectado = w.deteccion.juego_del_clip(input_path, self._duraciones.get(input_path))
            if detectado:
                juego = w.deteccion.preferido(detectado)
        except Exception as e:
            print(f"⚠️ No se pudo leer qué juego había al grabarlo: {e}")
        duracion = self._duraciones.get(input_path) or w.deteccion.duracion_de(input_path)
        original = _mover(input_path, multiclips.CARPETA)
        multiclips.agregar({"original": original, "juego": juego,
                            "duracion": round(float(duracion or 0), 3),
                            "llegada": time.time()})
        nuevos = [c for c in multiclips.leer() if not c.get("apartado")]
        cuantos = multiclips.maximo_clips(w.edicion.tope(w.GLOBAL_CONFIG))
        # Con un grupo ya completo (Select abierto o uniéndose), decía
        # «6 de 4»: el que llega de más va al próximo grupo.
        cuenta = (f"{len(nuevos)} de {cuantos}." if len(nuevos) <= cuantos else
                  f"Ya hay un grupo de {cuantos}: este va al próximo.")
        print(f"🎞️ Multiclips: {os.path.basename(input_path)} ({juego or 'juego sin detectar'}) "
              f"en espera. {cuenta}")
        self.revisar_multiclips()

    def revisar_multiclips(self, ahora=None):
        """Abre Select cuando hay grupo; con Multiclips apagado, todo sale solo."""
        if not self._armando.acquire(blocking=False):
            return
        try:
            self._revisar(ahora)
        except Exception as e:
            import traceback
            print(f"⚠️ Multiclips: no se pudo revisar la espera ({e}).")
            _w().diagnostico.anotar("Multiclips:\n" + traceback.format_exc())
        finally:
            self._armando.release()

    def _revisar(self, ahora):
        w = _w()
        ahora = ahora or time.time()
        clips = [c for c in multiclips.leer() if os.path.exists(c.get("original", ""))]
        if not clips:
            return
        if not multiclips.prendido(w.GLOBAL_CONFIG):
            self._pedido = None
            multiclips.retirar_pedido()
            for c in clips:
                self._sale_normal(c, "Multiclips apagado")
            return
        for c in multiclips.solos(clips, ahora):
            self._sale_normal(c, f"apartado y sin otro clip de {c.get('juego') or 'su juego'}")
            clips.remove(c)
        if self._pedido:
            return
        cuantos = multiclips.maximo_clips(w.edicion.tope(w.GLOBAL_CONFIG))
        grupo, razon = multiclips.siguiente(clips, cuantos, ahora)
        if not grupo:
            return
        if len(grupo) == 1:
            self._sale_normal(grupo[0], f"un solo clip ({razon})")
            return
        cancelados, cuando = self._cancelado
        if (self._esperando(clips) == cancelados
                and ahora - cuando < multiclips.ESPERA_MAXIMA):
            return
        if not hay_select():
            self._armar_multiclip(grupo, razon)
            return
        self._pedido = multiclips.pedir(grupo, razon, cuantos)
        print(f"🎞️ Multiclips: {len(grupo)} clips listos ({razon}). Elegí cuáles entran.")
        print(f"{MARCA_SELECT}{os.path.join(multiclips.CARPETA, multiclips.ARCHIVO_PEDIDO)}")
        threading.Thread(target=self._esperar_respuesta, args=(self._pedido, grupo, razon),
                         daemon=True).start()

    # --------------------------------------------------------------- Select

    @staticmethod
    def _esperando(clips):
        return frozenset(c["original"] for c in clips if not c.get("apartado"))

    def _esperar_respuesta(self, id_pedido, grupo, razon):
        while self._pedido == id_pedido:
            respuesta = multiclips.leer_respuesta(id_pedido)
            if respuesta:
                multiclips.retirar_pedido()
                # El pedido sigue «abierto» mientras se arma: así el barrido
                # no pide otro Select ni une otro grupo al mismo tiempo.
                try:
                    self.aplicar_respuesta(respuesta, grupo, razon)
                except Exception as e:
                    import traceback
                    print(f"⚠️ Multiclips: no se pudo seguir con lo elegido ({e}).")
                    _w().diagnostico.anotar("Multiclips:\n" + traceback.format_exc())
                finally:
                    if self._pedido == id_pedido:
                        self._pedido = None
                self.revisar_multiclips()
                return
            time.sleep(CADA)

    def aplicar_respuesta(self, respuesta, grupo, razon):
        """Lo que eligió el usuario en Select."""
        en_grupo = {c["original"]: c for c in grupo}
        if respuesta["accion"] == "cancelar":
            self._cancelado = (self._esperando(multiclips.leer()), time.time())
            try:
                multiclips.guardar_cancelado(*self._cancelado)
            except Exception:
                pass
            print("🎞️ Multiclips: cancelado. Los clips siguen en espera.")
            return
        descartar = [o for o in respuesta.get("descartar") or [] if o in en_grupo]
        for o in descartar:
            if os.path.exists(o):
                destino = _mover(o, multiclips.carpeta_descartados())
                print(f"🗑️ Multiclips: {os.path.basename(o)} → "
                      f"{os.path.relpath(destino, multiclips.CARPETA)}")
        multiclips.quitar(descartar)
        apartar = [o for o in respuesta.get("apartar") or [] if o in en_grupo]
        if apartar:
            multiclips.apartar(apartar)
            print(f"🎞️ Multiclips: {len(apartar)} apartado(s) para después.")
        # En el orden que dejó el usuario en Select (los puede arrastrar).
        entran = [en_grupo[o] for o in respuesta.get("entran") or [] if o in en_grupo]
        if len(entran) == 1:
            self._sale_normal(entran[0], "elegiste uno solo")
        elif entran:
            self._armar_multiclip(entran, razon)

    # ---------------------------------------------------------------- armado

    def _sale_normal(self, clip, motivo):
        """El clip vuelve a la carpeta y sale entero, como cualquier clip."""
        w = _w()
        multiclips.quitar([clip["original"]])
        original = clip["original"]
        if not os.path.exists(original):
            print(f"⚠️ Multiclips: no encuentro {os.path.basename(original)}.")
            return
        print(f"🎞️ Multiclips: {motivo}: {os.path.basename(original)} sale como clip normal.")
        destino = _mover(original, w.CARPETA_GRABACIONES)
        self._sin_multiclips.add(destino)
        # Directo, sin pasar por la reserva de pre_procesar: si es el clip que
        # acaba de llegar, todavía figura «en proceso» y se saltearía.
        with self._lock:
            propio = destino not in self._en_proceso
            self._en_proceso.add(destino)
        try:
            self._pre_procesar(destino)
        finally:
            if propio:
                with self._lock:
                    self._en_proceso.discard(destino)

    def _armar_multiclip(self, clips, razon):
        w = _w()
        juego = multiclips.juego_del_grupo(clips)
        print(f"\n🎞️ Multiclips: uno {len(clips)} clips ({razon})...")
        unido = os.path.join(multiclips.CARPETA,
                             f"{w.nombre_de_archivo(juego or 'multiclips')}_multi_{int(time.time())}.mkv")
        primero = clips[0]["original"]
        # Un clip sin sonido no cuenta para las pistas: va con silencio.
        para_unir = [dict(c, sonido=w.render.revisar_sonido(c["original"])) for c in clips]
        con_sonido = [c for c in para_unir if c["sonido"][0] != "silencio"]
        cmd, largo = multiclips.unir(
            para_unir, unido, w.memes_mod.tamano(primero) or (1080, 1920),
            fps=multiclips.cuadros_de(primero),
            pistas=min((multiclips.pistas_de(c["original"]) for c in con_sonido), default=1))
        try:
            # De a una cosa por vez: unir mientras se renderiza otro clip
            # ponía dos FFmpeg a pelear por la PC (22/11). Espera al render.
            with w._UN_CLIP_A_LA_VEZ:
                w.render.ejecutar(cmd, duracion=largo, etiqueta="🎞️ Uniendo los clips")
            w.render.verificar_salida(unido, [c["original"] for c in clips])
        except Exception as e:
            # Nunca se pierde un clip: si no se puede unir, cada uno sale solo.
            print(f"❌ Multiclips: no se pudo unir ({w.render.motivo(e)}).")
            w.diagnostico.anotar(f"Multiclips: falló la unión: {e}")
            try:
                os.remove(unido)
            except OSError:
                pass
            for c in clips:
                self._sale_normal(c, "no se pudo unir")
            return
        multiclips.quitar([c["original"] for c in clips])
        for c in clips:
            try:
                _mover(c["original"], w.CARPETA_PROCESADOS)
            except OSError as e:
                print(f"⚠️ Multiclips: {os.path.basename(c['original'])} quedó en Multiclips ({e}).")
        print(f"🎞️ Multiclips: unidos en {w.edicion._hms(largo)}. Ahora, como un clip más.")
        desde, partes = 0.0, []
        for c in clips:
            partes.append({"original": os.path.basename(c["original"]), "juego": c.get("juego"),
                           "duracion": c.get("duracion"), "desde": round(desde, 3)})
            desde += float(c.get("duracion") or 0)
        recopilacion = {"juego": juego, "razon": razon, "clips": partes}
        self._duraciones[unido] = largo
        self.flujo(unido, recopilacion=recopilacion)
