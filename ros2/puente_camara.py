"""Puente de cámara para el robot real (perfil «real» de docker compose).

Lee la cámara del carrito por WiFi y la publica en /camera/image/compressed,
el mismo tópico que usa el robot virtual. La placa (ESP32-WROOM-32) no tiene cámara. La cámara puede ser:

  - el celular con IP Webcam:   http://IP:8080/shot.jpg  o  http://IP:8080/video
  - otra cámara IP de la red:   MJPEG por HTTP o rtsp://IP:554/... (RTSP sin probar con una real)

Solo se publican cuadros nuevos (10 por segundo como máximo): si la cámara se
congela, la foto envejece y el controlador frena el carrito al pasar 1 s.
"""

from __future__ import annotations

import os
import time

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import CompressedImage

from comun import protocolo as p
from comun.camara_red import PERIODO, LectorCamara, UrlNoValida, ocultar_clave, validar_url

URL = os.environ.get("URL_CAMARA", "").strip()


def main() -> None:
    rclpy.init()
    nodo = Node("puente_camara")
    pub = nodo.create_publisher(CompressedImage, p.TOPICO_CAMARA, 2)
    log = nodo.get_logger()

    lector = None
    if not URL:
        log.error("Falta URL_CAMARA en .env (ej. http://192.168.1.50:8080/shot.jpg). No publico nada.")
    else:
        try:
            lector = LectorCamara(validar_url(URL))
            log.info(f"Leyendo la cámara en {ocultar_clave(URL)}")
        except UrlNoValida as exc:
            log.error(f"URL_CAMARA no sirve: {exc} No publico nada.")

    visto, error_dicho, tipo_dicho = 0, "", ""
    while rclpy.ok():
        t0 = time.monotonic()
        if lector:
            jpeg, numero = lector.ultimo()
            if jpeg and numero != visto:
                visto = numero
                msg = CompressedImage(format="jpeg", data=jpeg)
                msg.header.stamp = nodo.get_clock().now().to_msg()
                msg.header.frame_id = "camara"
                pub.publish(msg)
            if lector.error != error_dicho:
                if lector.error:
                    log.warning(f"{lector.error} El controlador frena solo.")
                else:
                    log.info("La cámara volvió.")
                error_dicho = lector.error
            if lector.tipo != tipo_dicho and lector.tipo != "conectando":
                log.info(f"Cámara conectada como {lector.tipo}.")
                tipo_dicho = lector.tipo
        time.sleep(max(0.0, PERIODO - (time.monotonic() - t0)))


if __name__ == "__main__":
    main()
