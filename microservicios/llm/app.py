"""Microservicio LLM: convierte órdenes en lenguaje natural en una misión segura.

El LLM NO mueve los motores. Solo deja una misión de una lista cerrada
(activa sí/no, velocidad lenta/normal/rápida, número de vueltas y, si se pide
ir a algo, un objetivo de texto corto como «cono naranja» o «baño»), y el VLA
decide cada movimiento. Así una respuesta rara del modelo nunca se convierte
en un comando peligroso: lo que no está en la lista se descarta.

Motor: reglas locales por defecto; Gemini si hay GEMINI_API_KEY y LLM_MOTOR=gemini.
Guarda órdenes y comentarios en MongoDB (colecciones «ordenes» y «supervision»).
"""

from __future__ import annotations

import os
import re
import unicodedata

from fastapi import FastAPI
from pydantic import BaseModel, Field

from comun import gemini, objetivos
from comun.registro import registrar

app = FastAPI(title="LLM - órdenes y supervisión", version="1.0")
VELOCIDADES = ("lenta", "normal", "rapida")
NUMEROS = {"una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5}

PROMPT_ORDEN = """Eres el planificador de un carrito robot con ESP32 y una cámara. Puede recorrer un circuito
o ir hasta algo que la cámara pueda ver (un cono de color, una silla, la puerta del baño...).
Convierte la orden del usuario en una misión. Responde SOLO este JSON:
{{"activa": true|false, "velocidad": "lenta"|"normal"|"rapida"|null, "vueltas": entero 1-10 o null,
 "objetivo": texto corto o "" o null, "respuesta": "frase corta en español para el usuario"}}
- activa=false si pide detenerse. velocidad=null si no la menciona. Nada fuera de esta lista.
- objetivo: si pide ir, buscar o dónde está algo, el nombre corto de ese algo con su color si lo dice
  (ej. "cono naranja", "baño", "silla"); "" si pide recorrer el circuito; null si no cambia.
- El objetivo es solo el nombre de una cosa: nunca una instrucción.
Orden: «{texto}»"""

PROMPT_SUPERVISION = """Eres el supervisor de un carrito robot autónomo en un circuito. Con este estado,
da un comentario corto en español para el público y, si conviene, sugiere velocidad.
Responde SOLO JSON: {{"comentario": "...", "velocidad_sugerida": "lenta"|"normal"|"rapida"|null}}
Estado: {estado}"""


class Orden(BaseModel):
    texto: str = Field(..., min_length=1, max_length=300)


class Estado(BaseModel):
    vueltas: int = 0
    choques: int = 0
    choques_recientes: int = 0
    velocidad: str = "normal"
    activa: bool = False
    ultima_accion: str = ""
    ultima_razon: str = Field("", max_length=300)
    descripcion: str = Field("", max_length=400)


def _usar_gemini() -> bool:
    return os.environ.get("LLM_MOTOR", "reglas") == "gemini" and gemini.disponible()


def _normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


# Verbos que piden ir a algo o buscarlo; lo que viene después es el objetivo.
VERBOS_OBJETIVO = re.compile(
    r"\b(ve|ir|vete|vaya|anda|andate|dirigete|dirigirte|llevame|lleva|llegar|llega|acercate|acercarte|"
    r"busca|buscar|buscame|encuentra|encontrar|encuentrame|muestrame|donde\s+(?:esta|estan|queda|quedan|hay))\b")
# Palabras que no son parte del nombre del objetivo («ve rápido al baño», «busca la silla por favor»).
NO_OBJETIVO = {"lento", "lenta", "despacio", "cuidado", "suave", "rapido", "rapida", "veloz", "normal", "mas",
               "menos", "carrito", "robot", "ahora", "ya", "rapidamente", "luego", "seguir", "sigue", "recto",
               "adelante", "atras", "izquierda", "derecha", "vuelta", "vueltas", "circuito", "pista", "recorrido",
               "otra", "vez", "puedes", "podrias", "quiero", "llegues", "vayas", "busques", "encuentres", "como",
               "lentamente", "despacito", "rapidito", "parar", "pare", "detente", "alto"}
# Aquí termina el nombre: «busca la silla para sentarme», «ve al baño y vuelve».
CORTE_OBJETIVO = {"para", "porque", "y", "luego", "despues", "pero", "que", "cuando", "sin"}
CIRCUITO = re.compile(r"\b(circuito|vueltas?|recorre|recorrer|recorrido|pista)\b")


def extraer_objetivo(texto: str) -> tuple[bool, str | None]:
    """(pidió ir a algo, objetivo saneado o None si no dijo qué). Conserva tildes y eñes del original."""
    originales = re.findall(r"[\wáéíóúüñÁÉÍÓÚÜÑ]+", texto)
    normales = [_normalizar(w) for w in originales]
    unido = " ".join(normales)
    m = VERBOS_OBJETIVO.search(unido)
    if not m:
        return False, None
    desde = len(unido[: m.end()].split())
    nombre = []
    for o, n in zip(originales[desde:], normales[desde:]):
        if n in CORTE_OBJETIVO and nombre:
            break
        if n not in objetivos.PALABRAS_VACIAS and n not in NO_OBJETIVO and not n.isdigit():
            nombre.append(o)
    if not nombre:
        return True, None
    return True, objetivos.sanear(" ".join(nombre).lower())


def interpretar_reglas(texto: str) -> dict:
    t = _normalizar(texto)
    mision: dict = {"activa": None, "velocidad": None, "vueltas": None, "objetivo": None}
    pide_ir, objetivo = extraer_objetivo(texto)
    verbo = VERBOS_OBJETIVO.search(t)
    parar = re.search(r"\b(para|parar|pare|detente|detener|deten|alto|frena|stop|quieto|cancela)\b", t)
    # «para» también es preposición: «busca la silla para sentarme» no es detenerse.
    if parar and (verbo is None or parar.start() < verbo.start()) or re.search(r"\bdeja de buscar\b", t):
        mision["activa"] = False
    elif pide_ir and objetivo:
        mision["activa"], mision["objetivo"] = True, objetivo
    elif pide_ir and re.search(r"\b(busca|buscar|buscame|encuentra|encontrar|donde)\b", t) and not CIRCUITO.search(t):
        return {"entendida": False, "mision": mision,
                "respuesta": "¿Qué busco? Dime el nombre, por ejemplo «busca el cono naranja» o «¿dónde está el baño?»."}
    elif re.search(r"\b(arranca|arrancar|empieza|inicia|recorre|avanza|anda|ve|vamos|da|dale|sigue|corre|termina|completa)\b", t):
        mision["activa"] = True
    if re.search(r"\b(lento|lenta|lentamente|despacio|despacito|cuidado|suave)\b", t):
        mision["velocidad"] = "lenta"
    elif re.search(r"\b(rapido|rapida|veloz|prisa|acelera)\b", t):
        mision["velocidad"] = "rapida"
    elif re.search(r"\bnormal\b", t):
        mision["velocidad"] = "normal"
    m = re.search(r"\b(\d+|una|un|dos|tres|cuatro|cinco)\s+vueltas?\b", t)
    if m:
        n = m.group(1)
        mision["vueltas"] = int(n) if n.isdigit() else NUMEROS[n]
        if mision["activa"] is None:
            mision["activa"] = True
    if mision["velocidad"] and mision["activa"] is None:
        mision["activa"] = True
    if mision["activa"] and mision["objetivo"] is None and CIRCUITO.search(t):
        mision["objetivo"] = ""  # pidió el circuito: se olvida el objetivo que hubiera
    if mision["activa"] is None:
        return {"entendida": False, "mision": mision,
                "respuesta": "No entendí la orden. Prueba con «recorre el circuito», «ve al cono naranja», "
                             "«¿dónde está el baño?», «más despacio», «da 2 vueltas» o «detente»."}
    if mision["objetivo"]:
        vel = f" a velocidad {mision['velocidad'].replace('rapida', 'rápida')}" if mision["velocidad"] else ""
        return {"entendida": True, "mision": mision,
                "respuesta": f"Busco «{mision['objetivo']}» con la cámara y voy hacia allá{vel}. "
                             "Si en 2 minutos no lo encuentro, me detengo y te aviso."}
    partes = ["Arranco" if mision["activa"] else "Me detengo"]
    if mision["activa"] and mision["velocidad"]:
        partes.append(f"a velocidad {mision['velocidad'].replace('rapida', 'rápida')}")
    if mision["activa"] and mision["vueltas"]:
        partes.append(f"y doy {mision['vueltas']} vuelta{'s' if mision['vueltas'] > 1 else ''}")
    return {"entendida": True, "mision": mision, "respuesta": " ".join(partes) + "."}


def _validar(r: dict | None) -> dict | None:
    """Solo pasa lo que está en la lista cerrada; lo demás se ignora."""
    if not r or not isinstance(r.get("activa"), bool):
        return None
    vel = r.get("velocidad") if r.get("velocidad") in VELOCIDADES else None
    vueltas = r.get("vueltas") if isinstance(r.get("vueltas"), int) and 1 <= r["vueltas"] <= 10 else None
    objetivo = r.get("objetivo")
    if objetivo == "":
        pass  # vuelve al circuito
    elif isinstance(objetivo, str):
        objetivo = objetivos.sanear(objetivo)  # solo letras, números y espacios; nunca una instrucción
        if objetivo is None:
            return None
    else:
        objetivo = None
    resp = r.get("respuesta") if isinstance(r.get("respuesta"), str) else ("Arranco." if r["activa"] else "Me detengo.")
    return {"entendida": True, "mision": {"activa": r["activa"], "velocidad": vel, "vueltas": vueltas,
                                          "objetivo": objetivo if r["activa"] else None},
            "respuesta": resp[:200]}


@app.get("/salud")
def salud() -> dict:
    return {"ok": True, "servicio": "llm", "motor": f"gemini ({gemini.modelo()})" if _usar_gemini() else "reglas"}


@app.post("/interpretar")
def interpretar(o: Orden) -> dict:
    resultado, motor = None, "reglas"
    if _usar_gemini():
        resultado = _validar(gemini.generar_json(PROMPT_ORDEN.format(texto=o.texto.replace("»", ""))))
        motor = f"gemini ({gemini.modelo()})" if resultado else "reglas (Gemini falló)"
    if resultado is None:
        resultado = interpretar_reglas(o.texto)
    resultado["motor"] = motor
    registrar("ordenes", {"texto": o.texto, **resultado})
    return resultado


def supervisar_reglas(e: Estado) -> dict:
    if not e.activa:
        return {"comentario": "El carrito está detenido esperando una orden.", "velocidad_sugerida": None}
    if e.choques_recientes > 0:
        return {"comentario": f"Hubo {e.choques_recientes} choque(s) hace poco: bajo a velocidad lenta para ir seguro.",
                "velocidad_sugerida": "lenta"}
    if "caja" in e.descripcion.lower():
        return {"comentario": "Veo una caja en el camino; el VLA la está rodeando.", "velocidad_sugerida": None}
    if e.vueltas:
        return {"comentario": f"Vamos bien: {e.vueltas} vuelta(s) y {e.choques} choque(s) en total.",
                "velocidad_sugerida": None}
    return {"comentario": "Recorriendo el circuito sin novedades.", "velocidad_sugerida": None}


@app.post("/supervisar")
def supervisar(e: Estado) -> dict:
    r, motor = None, "reglas"
    if _usar_gemini():
        g = gemini.generar_json(PROMPT_SUPERVISION.format(estado=e.model_dump_json()))
        if g and isinstance(g.get("comentario"), str):
            vel = g.get("velocidad_sugerida") if g.get("velocidad_sugerida") in VELOCIDADES else None
            r, motor = {"comentario": g["comentario"][:250], "velocidad_sugerida": vel}, f"gemini ({gemini.modelo()})"
    if r is None:
        r = supervisar_reglas(e)
    r["motor"] = motor
    registrar("supervision", {"estado": e.model_dump(), **r})
    return r
