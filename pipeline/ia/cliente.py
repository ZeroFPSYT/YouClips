# -*- coding: utf-8 -*-
"""Cómo se le habla a cada IA traída con clave propia.

Tres idiomas: el de OpenAI (chat/completions, que entienden casi todas), el
de Claude (messages) y el de Gemini (generateContent). Los dos reciben lo mismo de YouClips —un texto y, si
hace falta, fotos— y devuelven texto: quien llama no sabe con cuál habla.

Nunca se escribe la clave en ningún registro. Los errores salen como ErrorIA
con el código HTTP, para decidir si se prueba con otra cosa.
"""
import re
import time

from pipeline.ia.proveedores import PROVEEDORES

VERSION_ANTHROPIC = "2023-06-01"
# Los modelos que razonan en voz alta pueden pegar el razonamiento a la
# respuesta; si ahí hay una llave, el JSON no se lee.
_PENSAMIENTO = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

# Lo que en la lista de OpenAI no es para escribir texto.
_NO_ES_CHAT = re.compile(
    r"embed|tts|whisper|dall-e|davinci|babbage|moderation|realtime|audio|"
    r"transcribe|image|search|computer|sora|codex", re.IGNORECASE)


class ErrorIA(RuntimeError):
    def __init__(self, codigo, texto=""):
        super().__init__(f"{codigo}: {str(texto)[:300]}")
        self.codigo = codigo
        self.texto = str(texto)


def _requests():
    import requests
    return requests


def _encabezados(proveedor, clave):
    p = PROVEEDORES[proveedor]
    if p["formato"] == "anthropic":
        return {"x-api-key": clave, "anthropic-version": VERSION_ANTHROPIC,
                "content-type": "application/json"}
    if p["formato"] == "gemini":
        return {"x-goog-api-key": clave}
    return {"Authorization": f"Bearer {clave}"}


# ------------------------------------------------------------------ modelos

def listar_modelos(proveedor, clave, timeout=20, _get=None):
    """[(id, nombre para mostrar)] de los modelos de esa cuenta, el más nuevo
    primero. Lanza ErrorIA si la cuenta no contesta."""
    p = PROVEEDORES[proveedor]
    get = _get or _requests().get
    if p.get("modelos"):
        # La cuenta no da la lista: la que está anotada.
        return list(p["modelos"])
    if p["formato"] == "gemini":
        r = get(p["base"] + "/models", headers=_encabezados(proveedor, clave),
                params={"pageSize": 200}, timeout=timeout)
    else:
        r = get(p["base"] + "/models", headers=_encabezados(proveedor, clave), timeout=timeout)
    if r.status_code != 200:
        raise ErrorIA(r.status_code, r.text)
    if p["formato"] == "gemini":
        # Solo los que miran: los Gemini que generan texto, del más nuevo.
        salida = []
        for m in r.json().get("models") or []:
            mid = (m.get("name") or "").replace("models/", "")
            if (mid.startswith("gemini-") and not _NO_ES_CHAT.search(mid)
                    and "generateContent" in (m.get("supportedGenerationMethods") or [])):
                salida.append((mid, m.get("displayName") or mid))
        return sorted(salida, key=lambda x: x[0], reverse=True)
    datos = r.json().get("data") or []
    salida = []
    for m in datos:
        mid = m.get("id") or ""
        if not mid:
            continue
        if p["formato"] == "openai" and proveedor == "openai" and _NO_ES_CHAT.search(mid):
            continue
        salida.append((mid, m.get("display_name") or mid, m.get("created") or 0))
    if p["formato"] == "openai":
        salida.sort(key=lambda x: x[2], reverse=True)
    return [(mid, nombre) for mid, nombre, _ in salida]


def recomendado(proveedor, modelos):
    """El que se elige solo al abrir la ventana: el primero que coincida con
    lo preferido de esa IA, o el más nuevo."""
    if not modelos:
        return ""
    for pista in PROVEEDORES[proveedor]["preferido"]:
        for mid, _ in modelos:
            if pista in mid:
                return mid
    return modelos[0][0]


# ------------------------------------------------------------------ pedir

def _cuerpo(proveedor, modelo, prompt, esfuerzo, imagenes, max_tokens):
    p = PROVEEDORES[proveedor]
    if p["formato"] == "gemini":
        partes = [{"inlineData": {"mimeType": "image/jpeg", "data": b64}}
                  for b64 in imagenes or []] + [{"text": prompt}]
        config = {"maxOutputTokens": max_tokens}
        if esfuerzo:
            config["thinkingConfig"] = {"thinkingLevel": esfuerzo}
        # Vertex exige el rol (11/11: «Please use a valid role»); Gemini lo
        # da por sobreentendido, así que va para los dos.
        return {"contents": [{"role": "user", "parts": partes}], "generationConfig": config}
    if p["formato"] == "anthropic":
        contenido = [{"type": "text", "text": prompt}]
        for b64 in imagenes or []:
            contenido.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/jpeg", "data": b64}})
        cuerpo = {"model": modelo, "max_tokens": max_tokens,
                  "messages": [{"role": "user", "content": contenido}]}
        if esfuerzo:
            cuerpo["output_config"] = {"effort": esfuerzo}
        return cuerpo
    if imagenes:
        contenido = [{"type": "text", "text": prompt}] + [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
            for b64 in imagenes]
    else:
        contenido = prompt
    cuerpo = {"model": modelo, "messages": [{"role": "user", "content": contenido}]}
    # OpenAI no acepta max_tokens en los modelos que razonan; las demás, al revés.
    cuerpo["max_completion_tokens" if proveedor == "openai" else "max_tokens"] = max_tokens
    if esfuerzo:
        cuerpo["reasoning_effort"] = esfuerzo
    return cuerpo


def _texto(proveedor, datos):
    if PROVEEDORES[proveedor]["formato"] == "gemini":
        cands = datos.get("candidates") or [{}]
        partes = (cands[0].get("content") or {}).get("parts") or []
        return "".join(x.get("text", "") for x in partes if not x.get("thought"))
    if PROVEEDORES[proveedor]["formato"] == "anthropic":
        return "".join(b.get("text", "") for b in datos.get("content") or []
                       if b.get("type") == "text")
    return ((datos.get("choices") or [{}])[0].get("message") or {}).get("content") or ""


def _url(proveedor, modelo=""):
    p = PROVEEDORES[proveedor]
    if p["formato"] == "gemini":
        return f"{p['base']}/models/{modelo}:generateContent"
    return p["base"] + ("/messages" if p["formato"] == "anthropic" else "/chat/completions")


def pedir(proveedor, clave, modelo, prompt, esfuerzo=None, imagenes=None,
          max_tokens=4096, timeout=180, _post=None):
    """Le manda el texto (y las fotos, en JPEG base64) y devuelve lo que
    contestó. Si el modelo no acepta ese nivel de esfuerzo, prueba sin."""
    post = _post or _requests().post
    for intento_esfuerzo in ([esfuerzo, None] if esfuerzo else [None]):
        r = post(_url(proveedor, modelo), headers=_encabezados(proveedor, clave),
                 json=_cuerpo(proveedor, modelo, prompt, intento_esfuerzo, imagenes, max_tokens),
                 timeout=timeout)
        if r.status_code == 200:
            return _PENSAMIENTO.sub("", _texto(proveedor, r.json())).strip()
        if r.status_code == 400 and intento_esfuerzo and _es_por_esfuerzo(r.text):
            continue
        raise ErrorIA(r.status_code, r.text)
    raise ErrorIA(400, "el modelo no aceptó el pedido")


def _es_por_esfuerzo(texto):
    t = (texto or "").lower()
    return any(p in t for p in ("effort", "reasoning", "output_config", "thinking"))


# ------------------------------------------------------------------ probar

def probar_clave(proveedor, clave, timeout=15, _get=None):
    """El código HTTP de una prueba que no gasta nada (la lista de modelos)."""
    p = PROVEEDORES[proveedor]
    if p.get("probar_post"):
        r = _requests().post(p["base"] + p["probar_post"],
                             headers=_encabezados(proveedor, clave), timeout=timeout,
                             json={"contents": [{"role": "user", "parts": [{"text": "ok"}]}]})
        return r.status_code
    get = _get or _requests().get
    url = p.get("probar_en") or p["base"] + "/models"
    r = get(url, headers=_encabezados(proveedor, clave), timeout=timeout)
    return r.status_code


def esfuerzos_que_acepta(proveedor, clave, modelo, _post=None, timeout=30):
    """Los niveles de esfuerzo que ese modelo acepta, probando uno por uno
    con un pedido mínimo. Un nivel que da otro error (sin cupo, sin red) se
    deja: no se sabe que no lo acepte. Devuelve (aceptados, segundos)."""
    post = _post or _requests().post
    aceptados = []
    inicio = time.time()
    for valor in PROVEEDORES[proveedor]["esfuerzos"]:
        try:
            r = post(_url(proveedor, modelo), headers=_encabezados(proveedor, clave),
                     json=_cuerpo(proveedor, modelo, "Contestá solo: ok", valor, None, 16),
                     timeout=timeout)
        except Exception:
            aceptados.append(valor)
            continue
        if r.status_code == 400 and _es_por_esfuerzo(r.text):
            continue
        aceptados.append(valor)
    return aceptados, time.time() - inicio
