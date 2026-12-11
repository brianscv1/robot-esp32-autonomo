"""Microservicio ROS 2 Humble: el lazo de control del robot.

Cada 125 ms (8 Hz):
  1. toma la última foto de /camera/image/compressed  (estado s_t)
  2. se la pide al VLA                                (a_t = π(s_t, misión))
  3. valida la acción contra la lista cerrada
  4. publica /car/speed y /car/command               -> ESP32 (micro-ROS por WiFi) o robot virtual

Cada ~1 s le pide al VLM una descripción de la escena, y cada ~5 s le pasa el
estado al LLM para que comente y, si hubo choques, sugiera bajar la velocidad.
Las órdenes en lenguaje natural pasan por el LLM, que solo puede dejar una
misión de la lista cerrada. Los episodios (cada recorrido) se guardan con el
backend Spring Boot.

Seguridad: sin foto reciente (más de 1 s), con un error del VLA o con una
acción inválida se publica ALTO. El ESP32 además tiene su propio watchdog.
"""

from __future__ import annotations

import base64
import json
import os
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx
import rclpy
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from nav_msgs.msg import OccupancyGrid
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String, UInt8

from comun import objetivos
from comun import protocolo as p
from comun.mapeo import RESOLUCION, Mapeador

ROBOT = os.environ.get("ROBOT_ID", "carrito-1")
URL_VLA = os.environ.get("URL_VLA", "http://vla:8000")
URL_VLM = os.environ.get("URL_VLM", "http://vlm:8000")
URL_LLM = os.environ.get("URL_LLM", "http://llm:8000")
URL_BACKEND = os.environ.get("URL_BACKEND", "http://backend:8080")
# Retraso de la red entre la cámara, este controlador y el ESP32 (s). Desde 0,3 el VLA baja la velocidad.
RETRASO_RED_S = min(max(float(os.environ.get("RETRASO_RED_S", "0") or 0), 0.0), 5.0)
PERIODO_CONTROL = 0.125
# Cada cuánto se le pregunta al VLM (s). Con Gemini gratis, más de ~30 preguntas por minuto se rechazan.
PERIODO_VLM = min(max(float(os.environ.get("PERIODO_VLM", "1.0") or 1.0), 0.5), 10.0)
PERIODO_LLM = 5.0
FOTO_VIEJA_S = 1.0
DETECCION_VIEJA_S = 6.0  # una respuesta del VLM más vieja que esto ya no sirve para apuntar
BUSQUEDAS_EN_CURSO = min(max(int(os.environ.get("BUSQUEDAS_EN_CURSO", "3") or 3), 1), 5)  # Gemini tarda ~1 s: se piden fotos seguidas sin esperar a la anterior
FASES_FINALES = {"llegue", "no_encontrado", "bloqueado"}
MANUAL_S = 0.4          # un botón manual vale por este tiempo; el panel lo repite mientras se mantiene
PWM_VALIDOS = {"lenta", "normal", "rapida"}


def _ahora_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Control:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.jpeg = b""
        self.t_foto = 0.0
        self.estado_robot: dict = {}
        self.t_estado = 0.0
        self.mision = {"activa": False, "velocidad": "normal", "vueltas": None,
                       "instruccion": "Recorre el circuito sin chocar", "objetivo": None}
        # Última respuesta de /buscar: (t_foto monotónico, id, datos). Se queda la de la foto más nueva.
        self.deteccion: tuple[float, int, dict] | None = None
        self.ids_busqueda = 0
        self.estado_mision: dict = {}
        self.vueltas_inicio = 0
        self.choques_inicio = 0
        self.ultima = {"codigo": p.ALTO, "velocidad": 0, "nombre": p.NOMBRES[p.ALTO], "binario": p.binario(p.ALTO),
                       "razon": "Esperando una orden.", "origen": "inicio"}
        self.analisis: dict = {}
        self.ms_vla = None
        self.descripcion = {"descripcion": "", "motor": "", "ms": None}
        self.supervision = {"comentario": "", "motor": "", "velocidad_sugerida": None}
        self.ultima_orden: dict | None = None
        self.historial: deque = deque(maxlen=40)
        self.choques_hist: deque = deque(maxlen=200)  # (tiempo, choques)
        self.manual: tuple[int, int, float] | None = None
        self.episodio: str | None = None
        self.decisiones_episodio = 0
        self.errores = {"vla": "", "vlm": "", "llm": "", "backend": "", "mapa": ""}
        self.publicados = 0

    def foto(self) -> tuple[bytes, float]:
        with self.lock:
            return self.jpeg, time.monotonic() - self.t_foto if self.t_foto else 1e9


ctl = Control()
mapa = Mapeador()
cliente = httpx.Client(timeout=httpx.Timeout(2.0, connect=1.0))


class NodoControl(Node):
    def __init__(self) -> None:
        super().__init__("controlador_vla")
        self.pub_cmd = self.create_publisher(UInt8, p.TOPICO_COMANDO, 10)
        self.pub_vel = self.create_publisher(UInt8, p.TOPICO_VELOCIDAD, 10)
        self.create_subscription(CompressedImage, p.TOPICO_CAMARA, self._foto, 2)
        # Best effort: la placa real publica así (micro-ROS) y un suscriptor «reliable» no recibiría
        # nada de ella; best effort recibe también del robot virtual, que publica «reliable».
        self.create_subscription(String, p.TOPICO_ESTADO, self._estado, qos_profile_sensor_data)
        self.pub_mapa = self.create_publisher(OccupancyGrid, "/map", 1)  # para verlo también en RViz
        self.get_logger().info(f"Controlador listo: VLA en {URL_VLA}")

    def _foto(self, msg: CompressedImage) -> None:
        with ctl.lock:
            ctl.jpeg, ctl.t_foto = bytes(msg.data), time.monotonic()

    def _estado(self, msg: String) -> None:
        try:
            e = json.loads(msg.data)
        except ValueError:
            return
        with ctl.lock:
            ctl.estado_robot, ctl.t_estado = e, time.monotonic()
            m = e.get("mundo") or {}
            if "choques" in m:
                ctl.choques_hist.append((time.monotonic(), m["choques"]))

    def publicar(self, codigo: int, velocidad: int) -> None:
        # Validación final antes de salir a la red: lo que no está en la tabla es ALTO.
        if codigo not in p.CODIGOS_VALIDOS or not 0 <= velocidad <= 255:
            codigo, velocidad = p.ALTO, 0
        self.pub_vel.publish(UInt8(data=int(velocidad)))
        self.pub_cmd.publish(UInt8(data=int(codigo)))
        ctl.publicados += 1

    def publicar_mapa(self) -> None:
        r = mapa.ocupacion_ros()
        if r is None:
            return
        datos, x0, y0 = r
        msg = OccupancyGrid()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "map"
        msg.info.resolution = float(RESOLUCION)
        msg.info.height, msg.info.width = int(datos.shape[0]), int(datos.shape[1])
        msg.info.origin.position.x, msg.info.origin.position.y = float(x0), float(y0)
        msg.info.origin.orientation.w = 1.0
        msg.data = datos.reshape(-1).tolist()
        self.pub_mapa.publish(msg)


def _accion(codigo: int, velocidad: int, razon: str, origen: str) -> dict:
    return {"codigo": codigo, "velocidad": velocidad, "nombre": p.NOMBRES[codigo], "binario": p.binario(codigo),
            "razon": razon, "origen": origen}


def _mundo() -> dict:
    with ctl.lock:
        return dict(ctl.estado_robot.get("mundo") or {})


def _decidir() -> dict:
    """Una vuelta del lazo de control: devuelve la acción a publicar."""
    if ctl.manual and time.monotonic() < ctl.manual[2]:
        c, v, _ = ctl.manual
        return _accion(c, v, "Control manual desde el panel.", "manual")
    if not ctl.mision["activa"]:
        return _accion(p.ALTO, 0, "Misión detenida: espero una orden.", "mision")
    jpeg, edad = ctl.foto()
    if not jpeg or edad > FOTO_VIEJA_S:
        return _accion(p.ALTO, 0, f"No llega la cámara (última foto hace {edad:.1f} s): me detengo.", "seguridad")
    try:
        r = cliente.post(f"{URL_VLA}/actuar", json={
            "robot": ROBOT, "imagen_b64": base64.b64encode(jpeg).decode(),
            "mision": {"activa": True, "velocidad": ctl.mision["velocidad"], "instruccion": ctl.mision["instruccion"],
                       "objetivo": ctl.mision.get("objetivo"), "retraso_s": RETRASO_RED_S},
            "deteccion": _deteccion_para_vla(),
        })
        r.raise_for_status()
        datos = r.json()
        a = datos["accion"]
        codigo, vel = int(a["codigo"]), int(a["velocidad"])
        ctl.errores["vla"] = ""
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        ctl.errores["vla"] = f"{type(exc).__name__}: {exc}"[:200]
        return _accion(p.ALTO, 0, "El VLA no respondió: me detengo por seguridad.", "seguridad")
    if codigo not in p.CODIGOS_VALIDOS or not 0 <= vel <= 255:
        return _accion(p.ALTO, 0, "El VLA devolvió una acción inválida: me detengo.", "seguridad")
    ctl.analisis, ctl.ms_vla = datos.get("analisis", {}), datos.get("ms")
    ctl.decisiones_episodio += 1
    em = datos.get("estado_mision") if isinstance(datos.get("estado_mision"), dict) else {}
    ctl.estado_mision = em
    if ctl.mision.get("objetivo") and em.get("fase") in FASES_FINALES:
        motivo = str(em.get("mensaje") or "Terminó la búsqueda.")[:200]
        detener(motivo)
        return _accion(p.ALTO, 0, motivo, "mision")
    return _accion(codigo, vel, str(a.get("razon", ""))[:200], "vla")


def _deteccion_para_vla() -> dict | None:
    """Lo último que dijo el VLM del objetivo, con su edad; None si no se está buscando nada."""
    if not ctl.mision.get("objetivo"):
        return None
    with ctl.lock:
        ultima = ctl.deteccion
    if ultima is None:
        return None
    t_foto, ident, d = ultima
    edad = max(0.0, time.monotonic() - t_foto)
    if edad > DETECCION_VIEJA_S or not d.get("disponible", True):
        return {"disponible": False, "visto": False, "edad_s": round(min(edad, 3600.0), 2), "id": ident}
    salida = {"disponible": True, "visto": bool(d.get("visto")), "edad_s": round(edad, 2), "id": ident}
    if salida["visto"]:
        try:
            salida["x"] = max(-1.0, min(1.0, float(d.get("x", 0.0))))
            salida["ancho"] = max(0.0, min(1.0, float(d.get("ancho", 0.0))))
            salida["abajo"] = max(0.0, min(1.0, float(d.get("abajo", 0.0))))
            if d.get("distancia_m") is not None:
                salida["distancia_m"] = max(0.0, min(20.0, float(d["distancia_m"])))
        except (TypeError, ValueError):
            return {"disponible": True, "visto": False, "edad_s": round(edad, 2), "id": ident}
    return salida


def bucle_control(nodo: NodoControl) -> None:
    siguiente = time.monotonic()
    while True:
        a = _decidir()
        nodo.publicar(a["codigo"], a["velocidad"])
        a["hora"] = _ahora_iso()
        ctl.ultima = a
        if a["origen"] != "mision" or not ctl.historial or ctl.historial[-1]["origen"] != "mision":
            ctl.historial.append(a)
        _revisar_meta()
        siguiente += PERIODO_CONTROL
        time.sleep(max(0.0, siguiente - time.monotonic()))
        if time.monotonic() - siguiente > 1:
            siguiente = time.monotonic()


def _revisar_meta() -> None:
    meta = ctl.mision.get("vueltas")
    if ctl.mision["activa"] and meta:
        hechas = _mundo().get("vueltas", 0) - ctl.vueltas_inicio
        if hechas >= meta:
            detener(f"Misión cumplida: {hechas} vuelta(s).")


PERIODO_ODOMETRIA = 0.02
PERIODO_FOTO_MAPA = 0.1
PERIODO_MAPA_ROS = 1.0


def bucle_mapeo(nodo: NodoControl) -> None:
    """Odometría a 50 Hz con el comando publicado; cada foto nueva se suma al mapa."""
    t_previo = t_foto = t_ros = time.monotonic()
    while True:
        time.sleep(PERIODO_ODOMETRIA)
        ahora = time.monotonic()
        a = ctl.ultima
        mapa.paso_odometria(min(ahora - t_previo, 0.1), int(a["codigo"]), int(a["velocidad"]), ahora)
        t_previo = ahora
        if not mapa.activo:
            continue
        carro = _mundo().get("carro")
        if carro:
            mapa.registrar_real(carro["x"], carro["y"], carro["th"])
        if ahora - t_foto >= PERIODO_FOTO_MAPA:
            t_foto = ahora
            with ctl.lock:
                jpeg, cuando = ctl.jpeg, ctl.t_foto
            if jpeg:
                try:
                    mapa.integrar_foto(jpeg, cuando)
                except Exception as exc:  # una foto rota no tumba el mapeo
                    ctl.errores["mapa"] = f"{type(exc).__name__}: {exc}"[:200]
        if ahora - t_ros >= PERIODO_MAPA_ROS:
            t_ros = ahora
            nodo.publicar_mapa()
        motivo = mapa.revisar_fin(ahora)
        if motivo:
            mapa.terminar(motivo, ahora)
            detener(motivo)
        elif not ctl.mision["activa"]:
            mapa.terminar("Exploración detenida: el mapa queda con lo que alcanzó a ver.", ahora)


def _buscar(jpeg: bytes, t_foto: float, objetivo: str, ident: int) -> None:
    """Pregunta al VLM si el objetivo está en esta foto y guarda la respuesta si es la más nueva."""
    try:
        r = cliente.post(f"{URL_VLM}/buscar", json={"robot": ROBOT, "objetivo": objetivo,
                                                   "imagen_b64": base64.b64encode(jpeg).decode()}, timeout=10.0)
        r.raise_for_status()
        d = r.json()
        if not isinstance(d, dict):
            raise ValueError("respuesta no es un objeto")
        ctl.errores["vlm"] = ""
    except (httpx.HTTPError, ValueError) as exc:
        ctl.errores["vlm"] = type(exc).__name__
        return
    if ctl.mision.get("objetivo") != objetivo:
        return  # llegó tarde: el objetivo cambió mientras Gemini pensaba
    with ctl.lock:
        if ctl.deteccion is None or t_foto > ctl.deteccion[0]:
            ctl.deteccion = (t_foto, ident, d)
    ctl.descripcion = {"descripcion": str(d.get("descripcion", ""))[:300], "motor": d.get("motor", ""), "ms": d.get("ms")}


def bucle_vlm() -> None:
    pool = ThreadPoolExecutor(max_workers=BUSQUEDAS_EN_CURSO, thread_name_prefix="buscar")
    en_curso: list = []
    while True:
        time.sleep(PERIODO_VLM)
        jpeg, edad = ctl.foto()
        if not jpeg or edad > FOTO_VIEJA_S:
            continue
        objetivo = ctl.mision.get("objetivo") if ctl.mision["activa"] else None
        if objetivo:
            en_curso = [f for f in en_curso if not f.done()]
            if len(en_curso) < BUSQUEDAS_EN_CURSO:
                ctl.ids_busqueda += 1
                en_curso.append(pool.submit(_buscar, jpeg, time.monotonic() - edad, objetivo, ctl.ids_busqueda))
            continue
        try:
            r = cliente.post(f"{URL_VLM}/describir", json={"robot": ROBOT, "imagen_b64": base64.b64encode(jpeg).decode()},
                             timeout=10.0)
            r.raise_for_status()
            d = r.json()
            ctl.descripcion = {"descripcion": d.get("descripcion", ""), "motor": d.get("motor", ""), "ms": d.get("ms")}
            ctl.errores["vlm"] = ""
        except (httpx.HTTPError, ValueError) as exc:
            ctl.errores["vlm"] = type(exc).__name__


def _choques_recientes(ventana: float = 10.0) -> int:
    with ctl.lock:
        h = list(ctl.choques_hist)
    if not h:
        return 0
    ahora = time.monotonic()
    antes = next((c for t, c in h if ahora - t <= ventana), h[-1][1])
    return max(0, h[-1][1] - antes)


def bucle_llm() -> None:
    while True:
        time.sleep(PERIODO_LLM)
        m = _mundo()
        cuerpo = {
            "vueltas": int(m.get("vueltas", 0)) - ctl.vueltas_inicio if ctl.mision["activa"] else int(m.get("vueltas", 0)),
            "choques": int(m.get("choques", 0)), "choques_recientes": _choques_recientes(),
            "velocidad": ctl.mision["velocidad"], "activa": ctl.mision["activa"],
            "ultima_accion": ctl.ultima["nombre"], "ultima_razon": ctl.ultima["razon"][:300],
            "descripcion": ctl.descripcion["descripcion"][:400],
        }
        try:
            r = cliente.post(f"{URL_LLM}/supervisar", json=cuerpo, timeout=10.0)
            r.raise_for_status()
            s = r.json()
            ctl.supervision = {"comentario": s.get("comentario", ""), "motor": s.get("motor", ""),
                               "velocidad_sugerida": s.get("velocidad_sugerida")}
            sug = s.get("velocidad_sugerida")
            if ctl.mision["activa"] and sug in PWM_VALIDOS and sug != ctl.mision["velocidad"]:
                ctl.mision["velocidad"] = sug
            ctl.errores["llm"] = ""
        except (httpx.HTTPError, ValueError) as exc:
            ctl.errores["llm"] = type(exc).__name__


# ------------------------------------------------------------ episodios (Spring Boot)
def _abrir_episodio() -> None:
    m = _mundo()
    try:
        r = cliente.post(f"{URL_BACKEND}/api/episodios", json={
            "robot": ROBOT, "instruccion": ctl.mision["instruccion"], "velocidad": ctl.mision["velocidad"],
            "vueltasMeta": ctl.mision.get("vueltas"), "fuenteCamara": (ctl.estado_robot.get("camara") or {}).get("fuente"),
        })
        r.raise_for_status()
        ctl.episodio = r.json().get("id")
        ctl.errores["backend"] = ""
    except (httpx.HTTPError, ValueError) as exc:
        ctl.episodio, ctl.errores["backend"] = None, type(exc).__name__
    ctl.vueltas_inicio, ctl.choques_inicio = int(m.get("vueltas", 0)), int(m.get("choques", 0))
    ctl.decisiones_episodio = 0


def _cerrar_episodio(motivo: str) -> None:
    if not ctl.episodio:
        return
    m = _mundo()
    tiempos = m.get("tiempos_vuelta") or []
    hechas = int(m.get("vueltas", 0)) - ctl.vueltas_inicio
    try:
        cliente.put(f"{URL_BACKEND}/api/episodios/{ctl.episodio}", json={
            "vueltas": max(0, hechas), "choques": max(0, int(m.get("choques", 0)) - ctl.choques_inicio),
            "tiemposVuelta": tiempos[len(tiempos) - hechas:] if hechas > 0 else [],
            "decisiones": ctl.decisiones_episodio, "motivoFin": motivo[:200],
        }).raise_for_status()
    except httpx.HTTPError as exc:
        ctl.errores["backend"] = type(exc).__name__
    ctl.episodio = None


def iniciar(velocidad: str | None, vueltas: int | None, instruccion: str | None,
            objetivo: str | None = None) -> None:
    """objetivo: texto = buscar eso; "" = volver al circuito; None = no cambiarlo."""
    if objetivo is not None:
        nuevo = objetivos.sanear(objetivo) if objetivo else None
        if nuevo != ctl.mision.get("objetivo"):
            ctl.mision["objetivo"] = nuevo
            with ctl.lock:
                ctl.deteccion = None
            ctl.estado_mision = {}
            if ctl.mision["activa"]:  # cambiar de objetivo en marcha empieza la búsqueda de cero
                try:
                    cliente.post(f"{URL_VLA}/reiniciar", params={"robot": ROBOT})
                except httpx.HTTPError:
                    pass
        if nuevo:
            vueltas = None
            ctl.mision["vueltas"] = None
    if velocidad in PWM_VALIDOS:
        ctl.mision["velocidad"] = velocidad
    if instruccion:
        ctl.mision["instruccion"] = instruccion[:200]
    # Con la misión en marcha, cambiar la velocidad no borra la meta de vueltas.
    if vueltas is not None or not ctl.mision["activa"]:
        ctl.mision["vueltas"] = vueltas
    if not ctl.mision["activa"]:
        try:
            cliente.post(f"{URL_VLA}/reiniciar", params={"robot": ROBOT})
        except httpx.HTTPError:
            pass
        with ctl.lock:
            ctl.deteccion = None
        ctl.estado_mision = {}
        _abrir_episodio()
        ctl.mision["activa"] = True


def detener(motivo: str = "Detenido desde el panel.") -> None:
    if ctl.mision["activa"]:
        ctl.mision["activa"] = False
        _cerrar_episodio(motivo)
    # Una búsqueda termina al detenerse: volver a arrancar sin objetivo es recorrer el circuito.
    ctl.mision["objetivo"] = None
    ctl.manual = None
    ctl.ultima = _accion(p.ALTO, 0, motivo, "mision") | {"hora": _ahora_iso()}


# ------------------------------------------------------------------ HTTP :8100
app = FastAPI(title="ROS 2 - controlador del robot", version="1.0")


class Mision(BaseModel):
    activa: bool
    velocidad: str | None = Field(None, pattern="^(lenta|normal|rapida)$")
    vueltas: int | None = Field(None, ge=1, le=10)
    instruccion: str | None = Field(None, max_length=200)
    objetivo: str | None = Field(None, max_length=80)  # "" vuelve al circuito


class Orden(BaseModel):
    texto: str = Field(..., min_length=1, max_length=300)


class Manual(BaseModel):
    codigo: int = Field(..., ge=0, le=6)
    velocidad: int = Field(170, ge=0, le=255)


@app.get("/salud")
def salud() -> dict:
    return {"ok": True, "servicio": "ros2-controlador", "robot": ROBOT}


@app.get("/estado")
def estado() -> dict:
    _, edad = ctl.foto()
    with ctl.lock:
        hay_estado = bool(ctl.t_estado)
        edad_estado = time.monotonic() - ctl.t_estado if ctl.t_estado else None
    return {
        "robot": ROBOT, "mision": ctl.mision, "accion": ctl.ultima, "analisis": ctl.analisis, "ms_vla": ctl.ms_vla,
        "vlm": ctl.descripcion, "llm": ctl.supervision, "ultima_orden": ctl.ultima_orden,
        "historial": list(ctl.historial)[-25:][::-1], "episodio": ctl.episodio, "errores": ctl.errores,
        "ros": {"topicos": {"comando": p.TOPICO_COMANDO, "velocidad": p.TOPICO_VELOCIDAD, "camara": p.TOPICO_CAMARA,
                            "estado": p.TOPICO_ESTADO},
                "edad_foto_s": round(edad, 2) if edad < 1e8 else None,
                "robot_conectado": hay_estado and edad_estado is not None and edad_estado < 2,
                "mensajes_publicados": ctl.publicados, "domain_id": os.environ.get("ROS_DOMAIN_ID", "0")},
        "busqueda": {"objetivo": ctl.mision.get("objetivo"), "estado": ctl.estado_mision},
        "progreso_mision": {"vueltas": int(_mundo().get("vueltas", 0)) - ctl.vueltas_inicio if ctl.mision["activa"] else None},
    }


@app.get("/camara.jpg")
def camara_jpg() -> Response:
    """Última foto que llegó por /camera/image/compressed (sirve también con el robot real)."""
    jpeg, _ = ctl.foto()
    if not jpeg:
        raise HTTPException(503, "Todavía no llega ninguna foto por ROS 2.")
    return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/mision")
def mision(m: Mision) -> dict:
    if m.activa:
        if m.objetivo and not objetivos.sanear(m.objetivo):
            raise HTTPException(422, "El objetivo no se entiende: usa palabras, por ejemplo «cono naranja».")
        iniciar(m.velocidad, m.vueltas, m.instruccion, m.objetivo)
    else:
        detener()
    return {"ok": True, "mision": ctl.mision}


_PALABRAS_PREGUNTA = ("ves", "veo", "mira", "hay", "tienes", "describe", "que es", "qué es", "cuál", "cual", "cuánto",
                      "cuanto", "dónde", "donde", "color", "frente")


def _es_pregunta(texto: str) -> bool:
    t = texto.lower().strip()
    return t.endswith("?") or t.startswith("¿") or any(p in t for p in _PALABRAS_PREGUNTA)


@app.post("/orden")
def orden(o: Orden) -> dict:
    try:
        r = cliente.post(f"{URL_LLM}/interpretar", json={"texto": o.texto}, timeout=12.0)
        r.raise_for_status()
        res = r.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "El LLM no respondió.") from None
    if not res.get("entendida") and _es_pregunta(o.texto):
        # No es una orden de movimiento sino una pregunta: la responde la visión con la foto actual.
        jpeg, edad = ctl.foto()
        if not jpeg or edad > FOTO_VIEJA_S:
            res = {**res, "respuesta": "No tengo imagen de la cámara en este momento: revisa que el celular esté transmitiendo."}
        else:
            try:
                r = cliente.post(f"{URL_VLM}/preguntar", json={"robot": ROBOT, "pregunta": o.texto,
                                                              "imagen_b64": base64.b64encode(jpeg).decode()},
                                 timeout=15.0)
                r.raise_for_status()
                v = r.json()
                res = {**res, "respuesta": v.get("respuesta", ""), "motor": "vlm " + str(v.get("motor", ""))}
            except (httpx.HTTPError, ValueError):
                res = {**res, "respuesta": "No pude mirar la cámara ahora: inténtalo de nuevo."}
    ctl.ultima_orden = {"texto": o.texto, **res}
    m = res.get("mision") or {}
    if res.get("entendida"):
        if m.get("activa") is False:
            detener("Detenido por orden: " + o.texto[:100])
        elif m.get("activa") is True:
            vueltas = m.get("vueltas") if isinstance(m.get("vueltas"), int) and 1 <= m["vueltas"] <= 10 else None
            obj = m.get("objetivo")
            iniciar(m.get("velocidad"), vueltas, o.texto, obj if isinstance(obj, str) else None)
    return {"ok": True, **res, "mision_vigente": ctl.mision}


@app.post("/manual")
def manual(m: Manual) -> dict:
    if ctl.mision["activa"]:
        detener("Paso a control manual.")
    ctl.manual = (m.codigo, m.velocidad if m.codigo else 0, time.monotonic() + MANUAL_S)
    return {"ok": True}


@app.post("/mapa/explorar")
def mapa_explorar() -> dict:
    """Borra el mapa y pone al carrito a recorrer el circuito mientras lo arma."""
    detener("Empieza la exploración para el mapa.")
    carro = _mundo().get("carro")
    # En el simulador se arranca desde la pose real para poder comparar los dos mapas.
    # Con el carrito real no hay pose conocida: el mapa empieza en (0, 0) mirando a +x.
    pose = (float(carro["x"]), float(carro["y"]), float(carro["th"])) if carro else None
    iniciar(ctl.mision.get("velocidad") or "normal", None, "Explora el circuito y arma el mapa", "")
    mapa.comenzar(pose, time.monotonic())  # después de iniciar: el hilo de mapeo no debe verlo sin misión
    return {"ok": True, "estado": mapa.estado}


@app.get("/mapa")
def mapa_ver() -> dict:
    return mapa.resumen(time.monotonic())


@app.post("/detener")
def detener_http() -> dict:
    detener()
    return {"ok": True}


def main() -> None:
    rclpy.init()
    nodo = NodoControl()
    threading.Thread(target=rclpy.spin, args=(nodo,), daemon=True, name="ros").start()
    threading.Thread(target=bucle_control, args=(nodo,), daemon=True, name="control").start()
    threading.Thread(target=bucle_vlm, daemon=True, name="vlm").start()
    threading.Thread(target=bucle_llm, daemon=True, name="llm").start()
    threading.Thread(target=bucle_mapeo, args=(nodo,), daemon=True, name="mapeo").start()
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PUERTO", "8100")), log_level="warning")


if __name__ == "__main__":
    main()
