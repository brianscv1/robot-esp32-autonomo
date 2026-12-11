"""Objetivos en lenguaje natural: «ve al cono naranja», «busca el baño».

Lo comparten el LLM (que saca el objetivo de la orden), el VLM (que lo busca en
la foto), la política del VLA y el simulador (que sabe qué hay realmente en el
mundo para medir si el carrito acertó).

El objetivo es texto corto y saneado: solo letras, números y espacios, hasta 60
caracteres. Nunca se ejecuta ni se usa como instrucción: solo se compara o se
le pasa a Gemini como «qué buscar».
"""

from __future__ import annotations

import re
import unicodedata

MAX_OBJETIVO = 60

PALABRAS_VACIAS = {
    "el", "la", "los", "las", "lo", "un", "una", "unos", "unas", "de", "del", "al", "a", "hacia", "hasta", "en",
    "que", "esta", "donde", "queda", "hay", "por", "favor", "color", "mi", "tu", "su", "ese", "esa", "este",
    "aquel", "aquella", "y", "con", "porfa", "porfavor", "ahi", "alli", "aqui", "me", "te", "se",
}

SINONIMOS = {
    "sanitario": "bano", "sanitarios": "bano", "wc": "bano", "servicio": "bano", "servicios": "bano",
    "toilet": "bano", "aseo": "bano", "retrete": "bano", "inodoro": "bano",
    "exit": "salida", "despacho": "oficina", "asiento": "silla", "taburete": "silla",
    "conito": "cono", "pilon": "cono", "baliza": "cono", "carton": "carton", "cajon": "caja",
    "anaranjado": "naranja", "anaranjada": "naranja", "amarilla": "amarillo", "roja": "rojo",
}

COLORES = ("naranja", "verde", "amarillo", "azul", "rojo")

# Palabras genéricas: «la puerta del baño» se reconoce por «baño».
GENERICAS = {"puerta", "letrero", "objeto", "cosa"}


def normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto.lower())
    sin_tildes = "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", sin_tildes)).strip()


def _singular(palabra: str) -> str:
    if len(palabra) > 4 and palabra.endswith("es") and palabra[-3] not in "aeiou":
        return palabra[:-2]
    if len(palabra) > 3 and palabra.endswith("s"):
        return palabra[:-1]
    return palabra


def palabras(texto: str) -> list[str]:
    salida = []
    for p in normalizar(texto).split():
        if p in PALABRAS_VACIAS:
            continue
        p = SINONIMOS.get(p, p)
        p = SINONIMOS.get(_singular(p), _singular(p))
        salida.append(p)
    return salida


def sanear(objetivo: object) -> str | None:
    """Texto apto para usar como objetivo, o None si no sirve."""
    if not isinstance(objetivo, str):
        return None
    limpio = re.sub(r"[^\wáéíóúüñÁÉÍÓÚÜÑ ]", " ", objetivo)
    limpio = re.sub(r"\s+", " ", limpio).strip()[:MAX_OBJETIVO].strip()
    if not limpio or not palabras(limpio):
        return None
    return limpio


def coincide(objetivo: str, etiquetas: tuple[str, ...] | list[str]) -> bool:
    """¿El objetivo pedido describe a algo con estas etiquetas?

    Todas las palabras útiles del objetivo deben estar en alguna etiqueta:
    «cono» casa con el cono naranja y con el verde; «cono naranja» solo con el naranja.
    """
    pedidas = set(palabras(objetivo))
    if pedidas - GENERICAS:
        pedidas -= GENERICAS
    if not pedidas:
        return False
    return any(pedidas <= set(palabras(e)) for e in etiquetas)


def color_de(objetivo: str) -> str | None:
    ps = palabras(objetivo)
    return next((c for c in COLORES if c in ps), None)
