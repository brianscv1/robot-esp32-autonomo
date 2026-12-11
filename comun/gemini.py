"""Cliente mínimo de Gemini (opcional), igual al de la Actividad 2.

Solo se usa si hay GEMINI_API_KEY en el entorno (archivo .env, nunca en el
código ni en el firmware). Si falta la clave, hay error o tarda demasiado,
devuelve None y el servicio usa sus reglas locales.
"""

from __future__ import annotations

import base64
import json
import logging
import os

import httpx

log = logging.getLogger("gemini")
URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"


def disponible() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def modelo() -> str:
    return os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")


def generar_json(prompt: str, imagen_jpeg: bytes | None = None, timeout: float = 8.0) -> dict | None:
    clave = os.environ.get("GEMINI_API_KEY")
    if not clave:
        return None
    partes: list[dict] = [{"text": prompt}]
    if imagen_jpeg:
        partes.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(imagen_jpeg).decode()}})
    cuerpo = {
        "contents": [{"parts": partes}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }
    try:
        r = httpx.post(URL.format(modelo=modelo()), json=cuerpo, timeout=timeout,
                       headers={"x-goog-api-key": clave, "Content-Type": "application/json"})
        r.raise_for_status()
        texto = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
        datos = json.loads(texto)
        return datos if isinstance(datos, dict) else None
    except Exception as e:  # noqa: BLE001 - cualquier falla cae a las reglas locales
        log.warning("Gemini no respondió bien (%s): uso las reglas locales.", type(e).__name__)
        return None
