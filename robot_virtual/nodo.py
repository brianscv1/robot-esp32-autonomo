"""Robot virtual como nodo de ROS 2: reemplaza al «Real Robot» con los mismos tópicos.

  Escucha   /car/command (UInt8) y /car/speed (UInt8)  -> firmware emulado -> motores -> física
  Publica   /camera/image/compressed (JPEG, 10 Hz)     -> cámara virtual o una cámara WiFi (celular o casco)
            /robot/estado (String JSON, 5 Hz)          -> pines, watchdog, posición, vueltas, choques

Además sirve HTTP en :8090 (el gateway lo publica en /api/simulador/) para que
el panel dibuje el mapa, muestre la cámara y cambie la configuración.
"""

from __future__ import annotations

import io
import json
import os
import threading
import time

import numpy as np
import rclpy
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response, StreamingResponse
from PIL import Image
from pydantic import BaseModel, Field
from rclpy.node import Node
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String, UInt8

from comun import protocolo as p
from comun.camara_red import LectorCamara, UrlNoValida, ocultar_clave, validar_url
from firmware import FirmwareVirtual
from mundo import ESCENARIOS, Mundo

DT = 0.01
PERIODO_CAMARA = 0.1
PERIODO_ESTADO = 0.2
# Escenario al arrancar: circuito (el de siempre), aleatorio (un circuito nuevo por semilla)
# o salon (puertas con letrero BAÑO/SALIDA/OFICINA, conos, sillas y cajas). Se cambia desde el panel.
ESCENARIO = os.environ.get("ESCENARIO", "circuito") if os.environ.get("ESCENARIO") in ESCENARIOS else "circuito"
SEMILLA = int(os.environ.get("SEMILLA", "7")) if os.environ.get("SEMILLA", "7").isdigit() else 7
# Ancho de la foto virtual. 160 px cuesta ~30 ms por foto; 320 px, ~100 ms (lee mejor los letreros con
# Gemini, pero frena la física). Entre 160 y 320.
CAMARA_ANCHO = min(320, max(160, int(os.environ.get("CAMARA_VIRTUAL_ANCHO", "160")))) \
    if os.environ.get("CAMARA_VIRTUAL_ANCHO", "160").isdigit() else 160
CAMARA_ALTO = CAMARA_ANCHO * 3 // 4


class Simulador:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.mundo = Mundo(semilla=SEMILLA, escenario=ESCENARIO)
        self.fw = FirmwareVirtual()
        self.velocidad = 0
        self.fuente = "virtual"
        self.url_celular = ""      # celular o cámara de casco: foto, MJPEG o RTSP (ver comun/camara_red.py)
        self.lector: LectorCamara | None = None
        self.visto = 0
        self.error_camara = ""
        self.ultimo_jpeg = b""
        self.cuadros = 0
        self.t_cuadro = 0.0

    # --- física a 100 Hz en tiempo real ---
    def bucle_fisica(self) -> None:
        siguiente = time.monotonic()
        while True:
            self.fw.tick()
            with self.lock:
                self.mundo.paso(DT, *self.fw.salida_motores())
            siguiente += DT
            espera = siguiente - time.monotonic()
            if espera > 0:
                time.sleep(espera)
            else:
                siguiente = time.monotonic()

    # --- cámara: virtual o WiFi ---
    def cambiar_lector(self) -> None:
        quiere = self.url_celular if self.fuente == "celular" else ""
        if self.lector and self.lector.url == quiere:
            return
        if self.lector:
            self.lector.cerrar()
            self.lector = None
        if quiere:
            self.lector, self.visto = LectorCamara(quiere), 0

    def capturar(self) -> bytes | None:
        if self.fuente == "virtual":
            with self.lock:
                rgb = self.mundo.camara(CAMARA_ANCHO, CAMARA_ALTO)
            return _a_jpeg(rgb)
        lector = self.lector
        if lector is None:
            return None
        jpeg, numero = lector.ultimo()
        if lector.error:
            self.error_camara = lector.error
        elif not jpeg:
            self.error_camara = "Esperando la imagen de la cámara: más de 1 s sin cuadros nuevos."
        else:
            self.error_camara = ""
        if not jpeg or numero == self.visto:
            return None  # solo se publican cuadros nuevos: una cámara congelada hace frenar al controlador
        self.visto = numero
        return jpeg

    def estado(self) -> dict:
        with self.lock:
            mundo = self.mundo.estado()
        return {
            "mundo": mundo,
            "firmware": self.fw.estado(),
            "camara": {"fuente": self.fuente, "url_celular": ocultar_clave(self.url_celular),
                       "tipo": self.lector.tipo if self.lector else None, "error": self.error_camara,
                       "cuadros": self.cuadros, "edad_ms": round((time.monotonic() - self.t_cuadro) * 1000)
                       if self.t_cuadro else None},
        }


def _a_jpeg(rgb: np.ndarray) -> bytes:
    salida = io.BytesIO()
    Image.fromarray(rgb).save(salida, "JPEG", quality=85)
    return salida.getvalue()


def _validar_url_celular(url: str) -> str:
    """Solo cámaras de la red local (http, https o rtsp a una IP privada)."""
    try:
        return validar_url(url)
    except UrlNoValida as exc:
        raise HTTPException(422, str(exc)) from None


class NodoRobot(Node):
    def __init__(self, sim: Simulador) -> None:
        super().__init__("robot_virtual")
        self.sim = sim
        self.create_subscription(UInt8, p.TOPICO_VELOCIDAD, self._velocidad, 10)
        self.create_subscription(UInt8, p.TOPICO_COMANDO, self._comando, 10)
        self.pub_camara = self.create_publisher(CompressedImage, p.TOPICO_CAMARA, 2)
        self.pub_estado = self.create_publisher(String, p.TOPICO_ESTADO, 5)
        self.create_timer(PERIODO_ESTADO, self._publicar_estado)
        self.get_logger().info("Robot virtual listo: escucho /car/command y /car/speed")

    def _velocidad(self, msg: UInt8) -> None:
        self.sim.velocidad = int(msg.data)

    def _comando(self, msg: UInt8) -> None:
        # Se le pasan los bytes crudos al firmware: él mismo descarta un código inválido.
        self.sim.fw.recibir(bytes((int(msg.data), self.sim.velocidad)))

    def publicar_camara(self, jpeg: bytes) -> None:
        msg = CompressedImage()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "camara"
        msg.format = "jpeg"
        msg.data = jpeg
        self.pub_camara.publish(msg)

    def _publicar_estado(self) -> None:
        e = self.sim.estado()
        e["mundo"].pop("rastro", None)
        self.pub_estado.publish(String(data=json.dumps(e)))


def bucle_camara(sim: Simulador, nodo: NodoRobot) -> None:
    while True:
        t0 = time.monotonic()
        jpeg = sim.capturar()
        if jpeg:
            sim.ultimo_jpeg, sim.t_cuadro = jpeg, time.monotonic()
            sim.cuadros += 1
            nodo.publicar_camara(jpeg)
        time.sleep(max(0.0, PERIODO_CAMARA - (time.monotonic() - t0)))


# ------------------------------------------------------------------ HTTP
sim = Simulador()
app = FastAPI(title="Robot virtual (ESP32 + L298N + 2 motores)", version="1.0")


class Config(BaseModel):
    fuente_camara: str | None = Field(None, pattern="^(virtual|celular)$")
    url_celular: str | None = Field(None, max_length=200)
    obstaculos: bool | None = None
    reiniciar: bool = False
    caja_aleatoria: bool = False
    escenario: str | None = Field(None, pattern="^(circuito|aleatorio|salon)$")
    semilla: int | None = Field(None, ge=0, le=99999)


@app.get("/salud")
def salud() -> dict:
    return {"ok": True, "servicio": "robot_virtual", "fuente_camara": sim.fuente}


@app.get("/estado")
def estado() -> dict:
    return sim.estado()


@app.get("/geometria")
def geometria() -> dict:
    with sim.lock:
        return sim.mundo.geometria()


@app.get("/camara.jpg")
def camara_jpg() -> Response:
    if not sim.ultimo_jpeg:
        raise HTTPException(503, "Todavía no hay foto.")
    return Response(sim.ultimo_jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/camara.mjpg")
def camara_mjpg() -> StreamingResponse:
    def flujo():
        visto = 0
        while True:
            if sim.cuadros != visto and sim.ultimo_jpeg:
                visto, jpeg = sim.cuadros, sim.ultimo_jpeg
                yield b"--cuadro\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n"
            time.sleep(0.03)
    return StreamingResponse(flujo(), media_type="multipart/x-mixed-replace; boundary=cuadro")


@app.post("/config")
def config(c: Config) -> dict:
    if c.url_celular is not None:
        nueva = c.url_celular.strip()
        if nueva != ocultar_clave(sim.url_celular):  # el panel recibe la dirección con la clave oculta
            sim.url_celular = _validar_url_celular(nueva) if nueva else ""
    if c.fuente_camara == "celular" and not sim.url_celular:
        raise HTTPException(422, "Primero escribe la dirección de la cámara (celular o casco).")
    if c.fuente_camara:
        sim.fuente, sim.error_camara = c.fuente_camara, ""
    if sim.fuente == "celular" and not sim.url_celular:
        sim.fuente = "virtual"
    sim.cambiar_lector()
    if c.escenario is not None or c.semilla is not None:
        escenario = c.escenario or sim.mundo.escenario
        semilla = c.semilla if c.semilla is not None else sim.mundo.semilla
        try:
            nuevo = Mundo(semilla=semilla, escenario=escenario)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(422, f"No pude armar ese escenario: {exc}") from None
        with sim.lock:
            sim.mundo = nuevo
    with sim.lock:
        if c.obstaculos is not None:
            sim.mundo.alternar_obstaculos(c.obstaculos)
        if c.caja_aleatoria:
            sim.mundo.obstaculo_aleatorio()
        if c.reiniciar:
            sim.mundo.reiniciar()
    return {"ok": True, "fuente_camara": sim.fuente, "url_celular": ocultar_clave(sim.url_celular),
            "escenario": sim.mundo.escenario, "semilla": sim.mundo.semilla}


def main() -> None:
    rclpy.init()
    nodo = NodoRobot(sim)
    threading.Thread(target=sim.bucle_fisica, daemon=True, name="fisica").start()
    threading.Thread(target=bucle_camara, args=(sim, nodo), daemon=True, name="camara").start()
    threading.Thread(target=rclpy.spin, args=(nodo,), daemon=True, name="ros").start()
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PUERTO", "8090")), log_level="warning")


if __name__ == "__main__":
    main()
