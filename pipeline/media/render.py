# -*- coding: utf-8 -*-
"""Construccion y ejecucion del comando FFmpeg.

Extraido del paso 5 de EditorV011.flujo. `construir_comando` es una funcion
pura: mismos argumentos, mismo comando. Hay un test diferencial en
una prueba que compara su salida contra la logica original.
"""
import json
import os
import re
import subprocess

from shared.paths import programa, BASE_DIR, IDLE_PRIORITY_CLASS, SIN_VENTANA


def construir_comando(input_path, out_vid, track_bg, tmp_sub, subs_active, vol_v, vol_m,
                      tramos=None, voz=None, fundido=None, memes=None,
                      estilo_meme="recuadro", tamano=None, microfono=None,
                      duracion_clip=None, ending=None, gancho=None, sonido=None):
    """Arma la lista de argumentos de FFmpeg. Copia literal de la logica original.

    Lo que se suma con la fase 3 (pipeline/edicion.py), y solo si se pide:
      · `tramos`: lo que queda del recorte; se usan solo esos pedazos del
        original, unidos, y los subtítulos van encima de eso.
      · `voz`: la pista del micrófono ("0:a:1"); la música baja mientras se
        habla y vuelve a subir (sidechain).
      · `fundido`: lo que dura el clip final; la música entra y sale suave.
      · `memes` (pipeline/memes.py): cada meme va encima del clip, que sigue
        andando. `estilo_meme`: «completa» o «recuadro»; `tamano`: (ancho,
        alto) del clip; `microfono`: la pista de la voz ("0:a:1"), que se
        resta mientras suena un meme (sin ella, el clip se silencia);
        `duracion_clip`: lo que dura el clip, para estirarlo si un meme
        termina después.
      · `ending` (pipeline/edicion.py): {archivo, duracion, imagen, tamano},
        pegado al final del clip, sin sonido.
      · `gancho` (pipeline/edicion.py): {desde, hasta} del original, que se
        muestra antes del clip, sin subtítulos ni música, con un flash al
        pasar al clip.
      · `sonido`: (arreglo, largo, suena), lo que dijo `revisar_sonido` del
        original. Si no tiene sonido, o el sonido no cubre toda la imagen,
        se completa con silencio.
    Sin nada de eso, el comando es exactamente el de siempre.
    """
    cmd = _comando(input_path, out_vid, track_bg, tmp_sub, subs_active, vol_v, vol_m,
                   tramos, voz, fundido, memes, estilo_meme, tamano, microfono,
                   duracion_clip, ending, gancho)
    if sonido and sonido[0]:
        cmd = _completar_sonido(cmd, input_path, sonido, gancho)
    return cmd


def _comando(input_path, out_vid, track_bg, tmp_sub, subs_active, vol_v, vol_m, tramos,
             voz, fundido, memes, estilo_meme, tamano, microfono, duracion_clip, ending,
             gancho):
    # Las pistas van tal cual adentro del filtro: solo «0:a:1» y parecidas.
    voz, microfono = (p if p and re.fullmatch(r"0:a:\d{1,2}", str(p)) else None
                      for p in (voz, microfono))
    # Números de verdad: salen de config.json y del registro del clip y van
    # adentro del filtro. Un texto ahí era un filtro más de ffmpeg.
    vol_v, vol_m = float(vol_v), float(vol_m)
    if tamano:
        tamano = (int(tamano[0]), int(tamano[1]))
    if ending and ending.get("tamano"):
        ending = dict(ending, tamano=(int(ending["tamano"][0]), int(ending["tamano"][1])))
    if memes and not tamano:
        memes = None
    if ending and not ending.get("tamano"):
        ending = None
    if tramos or memes or ending or gancho or (track_bg and (voz or fundido)):
        return _comando_editado(input_path, out_vid, track_bg, tmp_sub, subs_active,
                                vol_v, vol_m, tramos, voz if track_bg else None,
                                fundido if track_bg else None, memes, estilo_meme, tamano,
                                microfono if memes else None, duracion_clip, ending,
                                gancho)
    cmd = [programa("ffmpeg"), "-y", "-v", "error", "-i", input_path]
    filter_complex = []

    # Mezcla Audio
    if track_bg:
        cmd.extend(["-i", track_bg])
        filter_complex.append(f"[0:a:0]volume={vol_v}[v];[1:a]volume={vol_m}[m];[v][m]amix=inputs=2:duration=first[aout]")
        map_a = "[aout]"
    else:
        map_a = "0:a:0"

    # Video & Subs
    map_v = "0:v"
    if subs_active:
        filter_complex.append(f"[0:v]subtitles='{_ruta_para_filtro(tmp_sub)}'[vout]")
        map_v = "[vout]"

    if filter_complex:
        cmd.extend(["-filter_complex", ";".join(filter_complex), "-map", map_v, "-map", map_a])
        cmd.extend(["-c:v", "libx264", "-preset", "fast", "-c:a", "aac", os.path.abspath(out_vid)])
    else:
        cmd.extend(["-c:v", "copy", "-c:a", "copy", os.path.abspath(out_vid)])

    return cmd


def filtro_de_sonido(entrada, arreglo, largo):
    """La pista `entrada`, completa: dura `largo`, igual que la imagen. Con
    «silencio» no hay pista y se inventa una muda; con «completar» se
    rellenan los huecos, lo que falta al principio y lo que falta al final
    (o se corta lo que sobra)."""
    if arreglo == "silencio":
        return f"anullsrc=r=48000:cl=stereo,atrim=duration={largo:.3f}"
    return (f"{entrada}aresample=async=1:first_pts=0,apad=whole_dur={largo:.3f},"
            f"atrim=end={largo:.3f}")


def _completar_sonido(cmd, input_path, sonido, gancho=None):
    """El mismo comando, con el sonido del original completo. Una grabación
    sin sonido hacía fallar cualquier edición, y una con el sonido cortado no
    pasaba el control: en los dos casos el clip se perdía (21/12)."""
    cmd = list(cmd)
    arreglo, largo, suena = sonido
    nuevos, listas = [], {}

    def etiqueta(pista, dura):
        if pista not in listas:
            listas[pista] = f"[son{len(listas)}]"
            como = arreglo
            if gancho and not pista.startswith("0:") and not (
                    suena[0] < gancho["hasta"] - 0.1 and gancho["desde"] < suena[1] - 0.1):
                como = "silencio"      # ahí no hay nada: ffmpeg fallaba
            nuevos.append(filtro_de_sonido(f"[{pista}]", como, dura) + listas[pista])
        return listas[pista]
    entradas = [cmd[i + 1] for i, x in enumerate(cmd) if x == "-i"]
    duran = {0: largo}
    if gancho:                      # el original otra vez, desde su segundo
        duran[len(entradas) - 1] = gancho["hasta"] - gancho["desde"]
    if "-filter_complex" in cmd:
        k = cmd.index("-filter_complex") + 1
        filtros = re.sub(
            r"\[(\d+):a:(\d+)\]",
            lambda m: (etiqueta(f"{m[1]}:a:{m[2]}", duran[int(m[1])])
                       if int(m[1]) in duran and entradas[int(m[1])] == input_path
                       else m[0]), cmd[k])
    else:
        # Sin ninguna edición: la imagen se copia tal cual.
        filtros = ""
        cmd[-1:-1] = ["-filter_complex", "", "-map", "0:v:0", "-map", "0:a:0"]
        cmd[cmd.index("-c:a") + 1] = "aac"
        k = cmd.index("-filter_complex") + 1
    for i, x in enumerate(cmd):
        if x == "-map" and cmd[i + 1] == "0:a:0":
            cmd[i + 1] = etiqueta("0:a:0", largo)
    cmd[k] = ";".join(nuevos + ([filtros] if filtros else []))
    return cmd


def _seleccion(tramos):
    """Para select (va entre comillas): está en alguno de los tramos.

    Sin el borde de la derecha: con between, el cuadro del final de un tramo
    y el primero del siguiente caían en el mismo instante."""
    return "+".join(f"gte(t,{a:.3f})*lt(t,{b:.3f})" for a, b in tramos)


def _corrimiento(tramos):
    """Para setpts/asetpts: cada cuadro se adelanta lo que se cortó antes
    que él, así lo que queda sigue pegado, sin huecos.

    Sin STARTPTS: es el tiempo del primer cuadro que QUEDA, o sea que ya
    descuenta lo cortado al principio. Restándolo además del primer salto,
    un clip al que se le sacaba el comienzo salía con tiempos negativos:
    ffmpeg tiraba esos segundos (distinta cantidad de video que de audio),
    el audio quedaba corrido y el video arrancaba a mitad de un grupo de
    cuadros, con la imagen rota y a los saltos."""
    saltos, fin = [f"{tramos[0][0]:.3f}"], tramos[0][1]
    for a, b in tramos[1:]:
        if a > fin:
            saltos.append(f"gte(T,{a:.3f})*{a - fin:.3f}")
        fin = b
    return f"PTS-({'+'.join(saltos)})/TB"

def _audio_en_tramos(entrada, tramos, salida):
    """Los filtros que dejan de `entrada` solo los tramos, pegados, en
    [`salida`]. Cada tramo se corta con atrim (exacto a la muestra) y se
    unen con concat."""
    if len(tramos) == 1:
        a, b = tramos[0]
        return [f"{entrada}atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[{salida}]"]
    partes = "".join(f"[{salida}p{i}]" for i in range(len(tramos)))
    filtros = [f"{entrada}asplit={len(tramos)}{partes}"]
    for i, (a, b) in enumerate(tramos):
        filtros.append(f"[{salida}p{i}]atrim=start={a:.3f}:end={b:.3f},"
                       f"asetpts=PTS-STARTPTS[{salida}t{i}]")
    pegar = "".join(f"[{salida}t{i}]" for i in range(len(tramos)))
    filtros.append(f"{pegar}concat=n={len(tramos)}:v=0:a=1[{salida}]")
    return filtros


def _ruta_para_filtro(ruta):
    """La ruta, para ir entre comillas simples dentro de un filtro.

    Un apóstrofo cerraba las comillas (un usuario de Windows «O'Brien» y no
    había render): se cierra, se escribe escapado y se vuelve a abrir, con
    la barra que pide el segundo nivel, el de las opciones del filtro.
    """
    return ruta.replace("\\", "/").replace(":", "\\:").replace("'", "\\'\\''")


# Cuánto baja la música cuando se habla: umbral bajo (la voz se detecta
# aunque sea suave) y una relación fuerte. En la prueba, unos 13 dB.
DUCKING = "sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400"
FUNDIDO = 1.0      # segundos de entrada y de salida de la música


# Mientras suena un meme, la música queda a este volumen (de lo que tenía).
MUSICA_EN_MEME = 0.3
# El recuadro: hasta este ancho y alto del clip, con borde blanco.
RECUADRO = (0.86, 0.6)
BORDE = 6
# Para unir pedazos de distinto origen, todo el audio en el mismo formato.
_AUDIO_COMUN = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"


def _comando_editado(input_path, out_vid, track_bg, tmp_sub, subs_active,
                     vol_v, vol_m, tramos, voz, fundido, memes=None,
                     estilo_meme="recuadro", tamano=None, microfono=None,
                     duracion_clip=None, ending=None, gancho=None):
    """El render con recorte, memes, música que baja al hablar y fundidos.

    Con recorte, cada tramo de video y audio (y de la voz, si se usa) se
    recorta y se unen; después van los subtítulos. Los memes van encima del
    clip ya subtitulado. La música va al final, de corrido sobre todo, y baja
    mientras suena un meme.
    """
    # La pista de la voz sirve para dos cosas: que la música baje al hablar
    # y restarla mientras suena un meme.
    pista_voz = voz or microfono
    cmd = [programa("ffmpeg"), "-y", "-v", "error", "-i", input_path]
    if track_bg:
        cmd.extend(["-i", track_bg])
    primera_de_memes = 2 if track_bg else 1
    for m in memes or []:
        cmd.extend(["-i", m["archivo"]])
    if ending:
        indice_ending = primera_de_memes + len(memes or [])
        if ending.get("imagen"):
            cmd.extend(["-loop", "1", "-framerate", str(CUADROS_QUIETO),
                        "-t", f"{ending['duracion']:.3f}"])
        cmd.extend(["-i", ending["archivo"]])
    if gancho:
        # El gancho se lee aparte, desde su segundo: sacado de la misma
        # entrada, ffmpeg guardaba en memoria todo el clip hasta llegar a él
        # (va primero pero está casi al final). Con un Multiclips de 3:45 se
        # comía la RAM y el render no terminaba nunca (05/10).
        indice_gancho = sum(1 for x in cmd if x == "-i")
        cmd.extend(["-ss", f"{gancho['desde']:.3f}",
                    "-t", f"{gancho['hasta'] - gancho['desde']:.3f}", "-i", input_path])
    filtros = []
    if tramos:
        # Una sola pasada: se queda con lo que está en los tramos y corre los
        # tiempos para tapar lo cortado. Con un trim por tramo y concat,
        # ffmpeg guardaba sin comprimir el video de los tramos siguientes
        # mientras armaba el primero: decenas de GB y el render «congelado»
        # al 70 % (11/11; en la prueba, 11 GB contra 270 MB).
        quedan = _seleccion(tramos)
        corrido = _corrimiento(tramos)
        filtros.append(f"[0:v]select='{quedan}',setpts='{corrido}'[vc]")
        # El audio, tramo por tramo (atrim) y unido: exacto a la muestra.
        # aselect corta de a bloques y se corre cerca de 1 ms por corte. No
        # era la causa del clip con 13 s de sonido de más (22/11): medido
        # con FFmpeg 9 (21/12), eso lo hacía _corrimiento, que restaba dos
        # veces lo cortado al principio. El audio pesa poco: no come memoria.
        filtros.extend(_audio_en_tramos("[0:a:0]", tramos, "ac"))
        if pista_voz:
            filtros.extend(_audio_en_tramos(f"[{pista_voz}]", tramos, "sc"))
        video, audio, lado = "[vc]", "[ac]", "[sc]"
    else:
        video, audio, lado = "[0:v]", "[0:a:0]", f"[{pista_voz}]" if pista_voz else ""

    map_v = video if tramos else "0:v"
    if subs_active:
        filtros.append(f"{video}subtitles='{_ruta_para_filtro(tmp_sub)}'[vout]")
        map_v = "[vout]"

    map_a = audio if tramos else "0:a:0"
    estirar = 0.0
    if memes:
        from pipeline.memes import duracion_con_memes
        fuente_v = map_v if map_v.startswith("[") else "[0:v]"
        estirar = (duracion_con_memes(duracion_clip, memes) - duracion_clip
                   if duracion_clip else 0.0)
        filtros.extend(_superponer_memes(memes, estilo_meme, tamano, primera_de_memes,
                                         fuente_v, audio, lado if microfono else "",
                                         lado if voz else "", estirar, duracion_clip))
        video, audio, lado = "[vfin]", "[afin]", "[lfin]" if voz else ""
        map_v, map_a = "[vfin]", "[afin]"
    if track_bg:
        musica = f"[1:a]volume={vol_m}"
        if fundido:
            musica += f",afade=t=in:d={FUNDIDO}"
            if fundido > 2 * FUNDIDO:
                musica += f",afade=t=out:st={fundido - FUNDIDO:.3f}:d={FUNDIDO}"
        if memes:
            musica += f",volume=volume='if({_ventanas(memes)},{MUSICA_EN_MEME},1)':eval=frame"
        if voz:
            filtros.append(f"{musica}[m0]")
            filtros.append(f"[m0]{lado}{DUCKING}[m]")
        else:
            filtros.append(f"{musica}[m]")
        filtros.append(f"{audio}volume={vol_v}[voz];[voz][m]amix=inputs=2:duration=first[aout]")
        map_a = "[aout]"

    if gancho:
        filtros.extend(_poner_gancho(gancho, vol_v, indice_gancho,
                                     map_v if map_v.startswith("[") else "[0:v]",
                                     map_a if map_a.startswith("[") else "[0:a:0]"))
        map_v, map_a = "[vcongancho]", "[acongancho]"
    if ending:
        filtros.extend(_pegar_ending(ending, indice_ending,
                                     map_v if map_v.startswith("[") else "[0:v]",
                                     map_a if map_a.startswith("[") else "[0:a:0]"))
        map_v, map_a = "[vconend]", "[aconend]"

    cmd.extend(["-filter_complex", ";".join(filtros), "-map", map_v, "-map", map_a])
    # passthrough: sin esto, al unir los tramos ffmpeg pierde la cadencia del
    # original y sale a 25 cuadros por segundo (un clip de 60 perdía fluidez).
    if tramos or (memes and estirar > 0) or ending or gancho:
        cmd.extend(["-fps_mode", "passthrough"])
    cmd.extend(["-c:v", "libx264", "-preset", "fast", "-c:a", "aac",
                os.path.abspath(out_vid)])
    return cmd


# El flash entre el gancho y el clip: blanco que sube y baja.
FLASH = 0.12


def _poner_gancho(gancho, vol_v, j, video, audio):
    """El gancho antes del clip: el pedazo del original (la entrada `j`, que
    ya empieza en su segundo), sin subtítulos ni música, y un flash al pasar
    al clip. Sale [vcongancho] y [acongancho]."""
    d = gancho["hasta"] - gancho["desde"]
    corte = f"duration={d:.3f}"
    return [
        f"[{j}:v]trim={corte},setpts=PTS-STARTPTS,setsar=1,format=yuv420p,"
        f"fade=t=out:st={max(0.0, d - FLASH):.3f}:d={FLASH}:color=white,format=yuv420p[vg0]",
        f"[{j}:a:0]atrim={corte},asetpts=PTS-STARTPTS,volume={vol_v},{_AUDIO_COMUN}[ag0]",
        f"{video}setsar=1,format=yuv420p,fade=t=in:st=0:d={FLASH}:color=white,"
        f"format=yuv420p[vg1]",
        f"{audio}{_AUDIO_COMUN}[ag1]",
        "[vg0][ag0][vg1][ag1]concat=n=2:v=1:a=1[vcongancho][acongancho]",
    ]


def _pegar_ending(ending, j, video, audio):
    """El Ending al final: escalado para entrar entero en el tamaño del clip,
    centrado sobre negro, y en silencio. Sale [vconend] y [aconend]."""
    ancho, alto = ending["tamano"]
    d = ending["duracion"]
    return [
        f"{video}setsar=1,format=yuv420p[vend0]",
        f"[{j}:v]trim=duration={d:.3f},setpts=PTS-STARTPTS,fps={CUADROS_QUIETO},"
        f"scale={ancho}:{alto}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"pad={ancho}:{alto}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,format=yuv420p[vend1]",
        f"{audio}{_AUDIO_COMUN}[aend0]",
        f"anullsrc=r=48000:cl=stereo,atrim=duration={d:.3f},{_AUDIO_COMUN}[aend1]",
        "[vend0][aend0][vend1][aend1]concat=n=2:v=1:a=1[vconend][aconend]",
    ]


def _ventanas(memes):
    from pipeline.memes import cuando_suena
    return "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in cuando_suena(memes))


def _sumar(a, b, salida):
    """Dos audios estéreo sumados tal cual (amix promedia; esto no)."""
    return f"{a}{b}amerge=inputs=2,pan=stereo|c0=c0+c2|c1=c1+c3{salida}"


# Cuadros por segundo del final estirado (el último cuadro, quieto).
CUADROS_QUIETO = 30


def _superponer_memes(memes, estilo, tamano, primera, video, audio, microfono, voz,
                      estirar, duracion_clip=None):
    """Los filtros que ponen cada meme encima del clip, que sigue andando.

    Salen [vfin] y [afin] (y [lfin], la voz para que la música baje al
    hablar, si se usa). Mientras suena un meme, del audio del clip se resta
    `microfono` (o se silencia, si no hay esa pista); el audio del meme se
    suma encima. Si el último meme termina después que el clip, el clip
    espera con su último cuadro `estirar` segundos.
    """
    ancho, alto = tamano
    ventanas = _ventanas(memes)
    filtros = []
    recuadro = estilo == "recuadro"

    # --- video
    if estirar > 0:
        # El último cuadro, repetido, pegado al final. (tpad no estira un
        # video que no tiene los cuadros por segundo fijos, y fijarlos le
        # cambiaría la fluidez al clip.)
        cuadros = max(1, int(round(estirar * CUADROS_QUIETO)))
        desde = max(0.0, (duracion_clip or 0.0) - 0.3)
        filtros.append(f"{video}split=2[vx0][vx1]")
        filtros.append(
            f"[vx1]trim=start={desde:.3f},setpts=PTS-STARTPTS,reverse,trim=end_frame=1,"
            f"loop=loop={cuadros - 1}:size=1:start=0,setpts=N/{CUADROS_QUIETO}/TB,"
            f"setsar=1,format=yuv420p[vcola]")
        filtros.append("[vx0]setsar=1,format=yuv420p[vx2];[vx2][vcola]concat=n=2:v=1:a=0[vlargo]")
        video = "[vlargo]"
    base = video
    if recuadro:
        filtros.append(f"{video}eq=brightness=-0.25:enable='{ventanas}'[vb0]")
        base = "[vb0]"
    for k, m in enumerate(memes):
        j, d, en = primera + k, m["duracion"], m["en"]
        if recuadro:
            caja_w, caja_h = int(ancho * RECUADRO[0]), int(alto * RECUADRO[1])
            filtros.append(
                f"[{j}:v]trim=duration={d:.3f},setpts=PTS-STARTPTS,scale={caja_w}:{caja_h}"
                f":force_original_aspect_ratio=decrease:force_divisible_by=2,"
                f"pad=iw+{2 * BORDE}:ih+{2 * BORDE}:{BORDE}:{BORDE}:white,"
                f"setpts=PTS+{en:.3f}/TB[mv{k}]")
        else:
            # Pantalla completa: el meme entero y, de fondo, el mismo meme
            # agrandado, borroso y oscuro (para los horizontales).
            filtros.append(
                f"[{j}:v]trim=duration={d:.3f},setpts=PTS-STARTPTS,split[mf{k}][mb{k}]")
            filtros.append(
                f"[mb{k}]scale={ancho}:{alto}:force_original_aspect_ratio=increase,"
                f"crop={ancho}:{alto},boxblur=20:2,eq=brightness=-0.15[mbg{k}]")
            filtros.append(
                f"[mf{k}]scale={ancho}:{alto}:force_original_aspect_ratio=decrease"
                f":force_divisible_by=2[mfg{k}]")
            filtros.append(f"[mbg{k}][mfg{k}]overlay=(W-w)/2:(H-h)/2,"
                           f"setpts=PTS+{en:.3f}/TB[mv{k}]")
        filtros.append(f"{base}[mv{k}]overlay=(W-w)/2:(H-h)/2:eof_action=pass[vb{k + 1}]")
        base = f"[vb{k + 1}]"
    filtros.append(f"{base}setsar=1,format=yuv420p[vfin]")

    # --- audio
    filtros.append(f"{audio}{_AUDIO_COMUN}[ac0]")
    if microfono:
        if voz:
            filtros.append(f"{microfono}asplit=2[mic0][vozm]")
            microfono = "[mic0]"
        filtros.append(f"{microfono}{_AUDIO_COMUN},"
                       f"volume=volume='if({ventanas},-1,0)':eval=frame[inv]")
        filtros.append(_sumar("[ac0]", "[inv]", "[ac1]"))
    else:
        filtros.append(f"[ac0]volume=volume='if({ventanas},0,1)':eval=frame[ac1]")
    actual = "[ac1]"
    if estirar > 0:
        filtros.append(f"{actual}apad=pad_dur={estirar:.3f}[ac2]")
        actual = "[ac2]"
    for k, m in enumerate(memes):
        j, d, ms = primera + k, m["duracion"], int(round(m["en"] * 1000))
        if not m.get("audio"):
            continue
        filtros.append(f"[{j}:a]atrim=duration={d:.3f},asetpts=PTS-STARTPTS,{_AUDIO_COMUN},"
                       f"adelay=delays={ms}|{ms},apad[ma{k}]")
        filtros.append(_sumar(actual, f"[ma{k}]", f"[am{k}]"))
        actual = f"[am{k}]"
    filtros.append(f"{actual}anull[afin]")
    if voz:
        lado = "[vozm]" if microfono else voz
        filtros.append(f"{lado}apad=pad_dur={max(estirar, 0):.3f}[lfin]" if estirar > 0
                       else f"{lado}anull[lfin]")
    return filtros


def barra(etiqueta, pct, ancho=10):
    llenos = max(0, min(ancho, int(round(pct * ancho / 100))))
    return f"{etiqueta} {'▓' * llenos}{'░' * (ancho - llenos)} {pct} %"


# Hasta cuánto pueden diferir el audio y la imagen de un render (segundos).
DESFASE_MAXIMO = 1.0
# Desde cuánto una imagen quieta, o el silencio total, llama la atención.
QUIETO_MINIMO = 3.0
MUDO_MINIMO = 5.0


def _ffprobe(ruta, *args):
    return subprocess.run([programa("ffprobe"), "-v", "error", *args, os.path.abspath(ruta)],
                          capture_output=True, text=True, timeout=120,
                          creationflags=SIN_VENTANA).stdout or ""


def _pistas(ruta):
    """[{tipo, desde, hasta, hueco, paquetes, codec, muestras}] de cada pista
    de imagen y sonido, leyendo sus paquetes (sin decodificar). Un .mkv no
    anota lo que dura cada pista: hay que mirarlo así."""
    datos = json.loads(_ffprobe(ruta, "-show_entries",
                                "stream=index,codec_type,codec_name,sample_rate"
                                ":stream_disposition=attached_pic", "-of", "json") or "{}")
    pistas = {}
    for s in datos.get("streams") or []:
        if (s.get("codec_type") in ("video", "audio")
                and not (s.get("disposition") or {}).get("attached_pic")):
            pistas[int(s["index"])] = {
                "tipo": s["codec_type"], "codec": s.get("codec_name"), "desde": None,
                "hasta": None, "hueco": 0.0, "paquetes": 0,
                "muestras": int(s.get("sample_rate") or 0)}
    for linea in _ffprobe(ruta, "-show_entries", "packet=stream_index,pts_time,duration_time",
                          "-of", "csv=p=0").splitlines():
        partes = linea.split(",")
        try:
            p, t = pistas[int(partes[0])], float(partes[1])
        except (KeyError, ValueError, IndexError):
            continue
        try:
            fin = t + float(partes[2])
        except (ValueError, IndexError):
            fin = t
        p["paquetes"] += 1
        if p["hasta"] is not None:
            p["hueco"] = max(p["hueco"], t - p["hasta"])
        p["desde"] = t if p["desde"] is None else min(p["desde"], t)
        p["hasta"] = fin if p["hasta"] is None else max(p["hasta"], fin)
    return [p for _, p in sorted(pistas.items()) if p["paquetes"]]


def revisar_sonido(ruta):
    """(arreglo, largo, suena) para `sonido` de construir_comando: «silencio» si el
    original no tiene sonido, «completar» si no cubre toda la imagen (empieza
    tarde, termina antes o después, o tiene huecos), "" si está bien o no se
    pudo mirar. `largo`: lo que dura la imagen. `suena`: (desde, hasta) donde
    hay sonido en todas las pistas."""
    try:
        pistas = _pistas(ruta)
        imagen = next(p for p in pistas if p["tipo"] == "video")
        base = min(p["desde"] for p in pistas)
    except Exception:
        return "", 0.0, (0.0, 0.0)
    largo = round(imagen["hasta"] - base, 3)
    audios = [p for p in pistas if p["tipo"] == "audio"]
    if not audios:
        return "silencio", largo, (0.0, 0.0)
    suena = (max(p["desde"] for p in audios) - base, min(p["hasta"] for p in audios) - base)
    for p in audios:
        if (p["desde"] - imagen["desde"] > 0.15 or p["hueco"] > 0.1
                or abs(p["hasta"] - imagen["hasta"]) > 0.3):
            return "completar", largo, suena
    return "", largo, suena


def duraciones(ruta):
    """(imagen, audio) en segundos, o None donde no se pudo medir.

    El audio se mide también por la cantidad de muestras: en el clip roto
    del 22/11 el contenedor decía 71 s y adentro había 121 s de sonido."""
    imagen = audio = None
    try:
        for p in _pistas(ruta):
            dura = p["hasta"] - p["desde"]
            if p["tipo"] == "video" and imagen is None:
                imagen = dura
            elif p["tipo"] == "audio" and audio is None:
                audio = dura
                if p["codec"] == "aac" and p["muestras"]:
                    audio = max(audio, p["paquetes"] * 1024 / p["muestras"])
    except Exception:
        return None, None
    return imagen or None, audio or None


def _quietos_y_mudos(ruta, sonido=None):
    """([imagen quieta], [silencio]), cada uno [(desde, hasta)], mirando el
    video entero en chico."""
    imagen, audio = duraciones(ruta)
    cmd = [programa("ffmpeg"), "-hide_banner", "-nostats", "-v", "info",
           "-i", os.path.abspath(ruta)]
    # fps: un cuadro que se queda puesto (sin cuadros nuevos) también es
    # imagen congelada.
    filtros = [f"[0:v:0]scale=180:-2:flags=fast_bilinear,fps=30,"
               f"freezedetect=n=0.001:d={QUIETO_MINIMO}[v]"]
    mapas = ["-map", "[v]"]
    if audio:
        entrada = "[0:a:0]"
        if sonido and sonido[0]:
            filtros.append(filtro_de_sonido(entrada, *sonido[:2]) + "[s]")
            entrada = "[s]"
        filtros.append(f"{entrada}silencedetect=n=-70dB:d={MUDO_MINIMO}[a]")
        mapas += ["-map", "[a]"]
    r = subprocess.run(cmd + ["-filter_complex", ";".join(filtros)] + mapas + ["-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
    if r.returncode:
        raise RuntimeError("no se pudo mirar el video")
    fin = max(imagen or 0.0, audio or 0.0)

    def tramos(clave):
        salida, desde = [], None
        for que, t in re.findall(clave + r"_(start|end): *(-?[\d.]+)", r.stderr):
            if que == "start":
                desde = max(0.0, float(t))
            elif desde is not None:
                salida.append((desde, float(t)))
                desde = None
        return salida + ([(desde, fin)] if desde is not None and fin > desde else [])
    return tramos("freeze"), tramos("silence") if audio else [(0.0, fin)]


def _fuera_de(tramos, permitidos, minimo):
    """Los pedazos de `tramos` que no caen en `permitidos` y duran `minimo`."""
    for a, b in permitidos or ():
        nuevos = []
        for x, y in tramos:
            nuevos += [(x, min(y, a)), (max(x, b), y)]
        tramos = [(x, y) for x, y in nuevos if y > x]
    return [(x, y) for x, y in tramos if y - x >= minimo]


def a_proposito(clip, gancho=None, memes=None, ending=None):
    """Los pedazos del video final donde una imagen quieta o el silencio son
    a propósito: los memes, y desde que termina el clip (de `clip` segundos),
    el final estirado y el Ending."""
    antes = gancho["hasta"] - gancho["desde"] if gancho else 0.0
    ventanas = [(antes + m["en"], antes + m["en"] + m["duracion"]) for m in memes or []]
    if clip and (ending or any(m["en"] + m["duracion"] > clip for m in memes or [])):
        ventanas.append((antes + clip - 0.5, float("inf")))
    return ventanas


def verificar_salida(ruta, originales=None, permitidos=(), repetido=0.0, con_volumen=True):
    """Lanza RuntimeError si el render salió mal.

    Siempre: si el audio y la imagen no duran lo mismo (la imagen se congela
    al final y el sonido queda corrido). Con `originales` (las grabaciones de
    las que sale), también si la imagen se queda congelada o el clip mudo más
    que en ellas: una grabación puede tener una pantalla quieta de verdad.
      · `permitidos`: [(desde, hasta)] del clip donde es a propósito (el
        Ending, un meme, el final estirado).
      · `repetido`: los segundos del original que salen dos veces (el gancho).
      · `con_volumen`: False si el volumen del clip está en 0.
    Si no se puede medir, no frena nada.
    """
    imagen, audio = duraciones(ruta)
    if imagen and audio and abs(imagen - audio) > DESFASE_MAXIMO:
        raise RuntimeError(f"el audio ({audio:.1f} s) y la imagen ({imagen:.1f} s) "
                           f"no coinciden")
    if not originales or not imagen:
        return
    try:
        quietos, mudos = _quietos_y_mudos(ruta)
        quietos = _fuera_de(quietos, permitidos, QUIETO_MINIMO)
        mudos = _fuera_de(mudos, permitidos, MUDO_MINIMO) if con_volumen else []
        if not quietos and not mudos:
            return
        del_original = [_quietos_y_mudos(o, revisar_sonido(o)) for o in originales]
    except Exception:
        return
    for k, tramos, que in ((0, quietos, "la imagen queda congelada"),
                           (1, mudos, "el clip queda mudo")):
        tenia = sum(b - a for o in del_original for a, b in o[k])
        hay = sum(b - a for a, b in tramos)
        if hay > tenia + min(tenia, repetido) + 1.0:
            a, b = max(tramos, key=lambda x: x[1] - x[0])
            raise RuntimeError(f"{que} {b - a:.0f} s, desde el segundo {a:.0f}")


def motivo(error):
    """El error, para la consola: el de FFmpeg trae el comando entero."""
    if isinstance(error, subprocess.CalledProcessError):
        return f"FFmpeg terminó con el error {error.returncode}"
    return str(error)


def se_puede_usar(ruta, pista):
    """True si ffmpeg puede leer el comienzo de esa pista («a» o «v»). Para
    saber cuál es el archivo roto cuando falla un render."""
    try:
        return subprocess.run(
            [programa("ffmpeg"), "-v", "error", "-xerror", "-t", "1", "-i",
             os.path.abspath(ruta), "-map", f"0:{pista}:0", "-f", "null", "-"],
            capture_output=True, timeout=60,
            creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA).returncode == 0
    except Exception:
        return False


def ejecutar(cmd, duracion=None, etiqueta="🔥 Renderizando"):
    """Corre FFmpeg con prioridad baja y sin ventana. Lanza CalledProcessError si falla.

    Con `duracion` (lo que va a durar la salida, en segundos), avisa el
    avance con MARCA_PROGRESO: el launcher lo muestra en una sola línea que se
    actualiza. Un render largo (un Multiclips) ya no parece trabado.
    """
    if not duracion or duracion <= 0:
        subprocess.run(cmd, check=True, cwd=BASE_DIR,
                       creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
        return
    from shared.protocol import MARCA_PROGRESO
    cmd = list(cmd[:-1]) + ["-progress", "pipe:1", "-nostats", cmd[-1]]
    proceso = subprocess.Popen(cmd, cwd=BASE_DIR, stdout=subprocess.PIPE, text=True,
                               creationflags=IDLE_PRIORITY_CLASS | SIN_VENTANA)
    ultimo = -1
    for linea in proceso.stdout:
        clave, _, valor = linea.strip().partition("=")
        if clave == "out_time_us" and valor.isdigit():
            pct = min(99, int(int(valor) / 1e6 / duracion * 100))
        elif clave == "progress" and valor == "end":
            pct = 100
        else:
            continue
        if pct > ultimo:
            ultimo = pct
            print(f"{MARCA_PROGRESO}{barra(etiqueta, pct)}", flush=True)
    if proceso.wait() != 0:
        raise subprocess.CalledProcessError(proceso.returncode, cmd)
