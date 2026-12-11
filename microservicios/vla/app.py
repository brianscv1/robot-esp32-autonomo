"""Microservicio VLA (Vision-Language-Action): a_t = π(s_t, instrucción).

Recibe la foto de la cámara y la misión vigente, y devuelve UNA acción de la
lista cerrada del protocolo (código de motor + PWM) con su razón en español.
Guarda cada decisión en MongoDB (colección «decisiones»).

La política es reactiva y escrita a mano (comun/politica.py), con la misma
interfaz que un VLA aprendido como RT-1 u Octo: se puede reemplazar por un
modelo entrenado sin tocar ROS 2 ni el ESP32.
"""

from __future__ import annotations

import base64
import binascii
import time

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from comun import objetivos
from comun import protocolo as p
from comun.politica import PWM, Memoria, Mision, decidir
from comun.registro import registrar
from comun.vision import MemoriaPiso, analizar, cargar_jpeg

app = FastAPI(title="VLA - política π(a_t | s_t)", version="1.0")
MAX_IMAGEN = 2_000_000
_sesiones: dict[str, tuple[Memoria, MemoriaPiso]] = {}


class MisionEntrada(BaseModel):
    activa: bool = False
    velocidad: str = Field("normal", pattern="^(lenta|normal|rapida)$")
    instruccion: str = Field("Recorre el circuito sin chocar", max_length=200)
    objetivo: str | None = Field(None, max_length=80)  # «cono naranja», «baño»: ir hasta eso
    retraso_s: float = Field(0.0, ge=0, le=5)  # retraso de la red: desde 0,3 s va más despacio


class Deteccion(BaseModel):
    """Lo último que dijo el VLM sobre el objetivo (/buscar), con su antigüedad."""
    disponible: bool = False
    visto: bool = False
    x: float = Field(0.0, ge=-1, le=1)
    ancho: float = Field(0.0, ge=0, le=1)
    abajo: float = Field(0.0, ge=0, le=1)
    distancia_m: float | None = Field(None, ge=0, le=20)
    edad_s: float = Field(0.0, ge=0, le=3600)
    id: int | None = None


class Entrada(BaseModel):
    robot: str = Field("carrito-1", pattern=r"^[\w-]{1,40}$")
    imagen_b64: str
    mision: MisionEntrada = MisionEntrada()
    deteccion: Deteccion | None = None


def _sesion(robot: str) -> tuple[Memoria, MemoriaPiso]:
    if robot not in _sesiones:
        _sesiones[robot] = (Memoria(), MemoriaPiso())
    return _sesiones[robot]


def _imagen(b64: str):
    if len(b64) > MAX_IMAGEN * 4 // 3:
        raise HTTPException(413, "La imagen es demasiado grande.")
    try:
        return cargar_jpeg(base64.b64decode(b64, validate=True))
    except (binascii.Error, OSError, ValueError):
        raise HTTPException(422, "La imagen no es un JPEG válido.") from None


@app.get("/salud")
def salud() -> dict:
    return {"ok": True, "servicio": "vla", "acciones": p.NOMBRES, "pwm": PWM}


@app.post("/actuar")
def actuar(e: Entrada) -> dict:
    t0 = time.perf_counter()
    img = _imagen(e.imagen_b64)
    memoria, piso = _sesion(e.robot)
    analisis = analizar(img, piso)
    datos_mision = e.mision.model_dump()
    datos_mision["objetivo"] = objetivos.sanear(datos_mision["objetivo"]) if datos_mision["objetivo"] else None
    deteccion = e.deteccion.model_dump(exclude_none=True) if e.deteccion else None
    accion = decidir(analisis, Mision(**datos_mision), memoria, deteccion)
    # Defensa en profundidad: nada fuera de la lista cerrada sale de aquí.
    if accion["codigo"] not in p.CODIGOS_VALIDOS or not 0 <= accion["velocidad"] <= 255:
        accion = {"codigo": p.ALTO, "velocidad": 0, "razon": "Acción inválida: me detengo.",
                  "nombre": p.NOMBRES[p.ALTO], "binario": p.binario(p.ALTO)}
    ms = round((time.perf_counter() - t0) * 1000, 1)
    resumen = {k: analisis[k] for k in ("zonas", "libre_frente", "direccion_sugerida", "despeje_frente_m",
                                        "obstaculo", "sentido", "perfil_libre")}
    registrar("decisiones", {"robot": e.robot, "mision": e.mision.model_dump(), "accion": accion,
                             "analisis": {k: resumen[k] for k in ("zonas", "libre_frente", "sentido")}, "ms": ms})
    return {"accion": accion, "analisis": resumen, "estado_mision": accion.get("estado_mision", {}), "ms": ms}


@app.post("/reiniciar")
def reiniciar(robot: str = "carrito-1") -> dict:
    _sesiones.pop(robot, None)
    return {"ok": True}
