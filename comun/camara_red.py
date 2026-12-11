"""Cámara por WiFi: celular, cámara de casco o de acción, o la ESP32-CAM.

Acepta tres tipos de dirección (siempre de la red local):

  Foto suelta  (HTTP que devuelve un JPEG)   http://IP:8080/shot.jpg   (IP Webcam en el celular)
                                             http://IP/capture         (ESP32-CAM con este firmware)
  Video MJPEG  (HTTP multipart)              http://IP:8080/video      (IP Webcam)
  Video RTSP   (cámaras de casco y de acción) rtsp://IP:554/...        (la ruta la da el fabricante)

Un hilo lee sin parar y se queda solo con el último cuadro, reducido a 320 px de
ancho. Así el VLA siempre ve lo más reciente y no se acumula retraso. Cada cuadro
nuevo lleva un número: quien publica en ROS 2 solo manda los cuadros nuevos, para
que una cámara congelada se note (la foto envejece y el controlador frena).
"""

from __future__ import annotations

import io
import ipaddress
import os
import socket
import threading
import time
from urllib.parse import urlparse

import httpx
from PIL import Image, UnidentifiedImageError

ANCHO_MAX = 320
PERIODO = 0.1                 # 10 cuadros por segundo hacia ROS 2
MAX_BYTES = 3_000_000         # una foto o un cuadro más grande que esto no es una cámara normal
ESQUEMAS = ("http", "https", "rtsp")
# RTSP por TCP: por UDP los paquetes de video no cruzan bien la red de Docker. 5 s de espera máxima.
OPCIONES_RTSP = "rtsp_transport;tcp|stimeout;5000000"


ESPERA_MIN = 0.2              # reconexión tras un corte suelto
ESPERA_MAX = 5.0              # reconexión con la cámara apagada o fuera de la red


def siguiente_espera(espera: float, trajo_cuadros: bool) -> float:
    """Segundos antes de volver a conectar: mínimos si la última conexión sirvió, el doble si no."""
    return ESPERA_MIN if trajo_cuadros else min(max(espera, ESPERA_MIN) * 2, ESPERA_MAX)


class UrlNoValida(ValueError):
    pass


def validar_url(url: str) -> str:
    """Solo cámaras de la red local: evita que se use para pedir páginas de internet."""
    u = urlparse(url)
    if u.scheme not in ESQUEMAS or not u.hostname:
        raise UrlNoValida("La dirección debe empezar por http://, https:// o rtsp:// y tener la IP de la cámara.")
    try:
        ip = ipaddress.ip_address(socket.gethostbyname(u.hostname))
    except (OSError, ValueError):
        raise UrlNoValida("No encuentro ese equipo en la red.") from None
    if not ip.is_private or ip.is_loopback or ip.is_link_local:
        raise UrlNoValida("La cámara debe estar en la red local (por ejemplo 192.168.x.x).")
    return url


def ocultar_clave(url: str) -> str:
    """Para mostrar o registrar la dirección sin la clave (rtsp://usuario:clave@IP/...)."""
    u = urlparse(url)
    if u.password is None:
        return url
    anfitrion = u.hostname or ""
    if u.port:
        anfitrion += f":{u.port}"
    return u._replace(netloc=f"{u.username}:***@{anfitrion}").geturl()


def _reducir(datos: bytes) -> bytes:
    img = Image.open(io.BytesIO(datos))
    img.draft("RGB", (ANCHO_MAX, 1))  # decodifica el JPEG ya reducido: mucho más rápido
    img = img.convert("RGB")
    if img.width > ANCHO_MAX:
        img = img.resize((ANCHO_MAX, max(1, round(img.height * ANCHO_MAX / img.width))), Image.BILINEAR)
    salida = io.BytesIO()
    img.save(salida, "JPEG", quality=80)
    return salida.getvalue()


def _mensaje(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"La cámara respondió {exc.response.status_code}: revisa la ruta de la dirección."
    if isinstance(exc, httpx.HTTPError):
        return "La cámara no responde: revisa la IP, que esté en la misma red WiFi y que la app esté transmitiendo."
    if isinstance(exc, (UnidentifiedImageError, ValueError)):
        return "La dirección no devuelve una imagen: ¿es la página de la app en vez de la foto o el video?"
    if isinstance(exc, ConnectionError):
        return "No abre el video RTSP: revisa la ruta, el usuario y la clave de la cámara."
    return f"No llega la imagen de la cámara: {type(exc).__name__}"


class LectorCamara:
    def __init__(self, url: str) -> None:
        self.url = url
        self.tipo = "conectando"      # foto | mjpeg | rtsp
        self.error = ""
        self.cuadros = 0
        self._jpeg = b""
        self._t = 0.0
        self._t_ultimo_crudo = 0.0
        self._lock = threading.Lock()
        self._parar = threading.Event()
        threading.Thread(target=self._correr, daemon=True, name="lector-camara").start()

    # --- lo que usa quien publica ---
    def ultimo(self, edad_max: float = 1.0) -> tuple[bytes | None, int]:
        """Último cuadro si tiene menos de `edad_max` segundos, y su número."""
        with self._lock:
            if self._jpeg and time.monotonic() - self._t <= edad_max:
                return self._jpeg, self.cuadros
            return None, self.cuadros

    def edad_s(self) -> float | None:
        with self._lock:
            return round(time.monotonic() - self._t, 2) if self._t else None

    def cerrar(self) -> None:
        self._parar.set()

    # --- lectura ---
    def _guardar(self, jpeg: bytes) -> None:
        with self._lock:
            self._jpeg, self._t = jpeg, time.monotonic()
            self.cuadros += 1
        self.error = ""

    def _toca(self) -> bool:
        """Solo se procesa un cuadro cada PERIODO: el resto se descarta sin decodificar."""
        ahora = time.monotonic()
        if ahora - self._t_ultimo_crudo < PERIODO * 0.9:
            return False
        self._t_ultimo_crudo = ahora
        return True

    def _correr(self) -> None:
        # Espera antes de reconectar: corta si la conexión anterior alcanzó a traer cuadros (fue un corte
        # suelto del WiFi), y creciente hasta 5 s solo mientras la cámara siga sin entregar nada. Antes la
        # espera solo volvía a 0,5 s si el video terminaba sin error, cosa que con el celular nunca pasa: tras
        # unos pocos cortes cada uno dejaba el carrito parado 5 s.
        espera = ESPERA_MIN
        while not self._parar.is_set():
            antes = self.cuadros
            try:
                if self.url.startswith("rtsp://"):
                    self._leer_rtsp()
                else:
                    self._leer_http()
            except Exception as exc:  # noqa: BLE001 - cualquier fallo de red o de imagen: reintentar
                self.error = _mensaje(exc)
            espera = siguiente_espera(espera, self.cuadros != antes)
            self._parar.wait(espera)

    def _leer_http(self) -> None:
        tiempos = httpx.Timeout(3.0)
        with httpx.Client(timeout=tiempos, follow_redirects=False) as cliente:
            while not self._parar.is_set():
                t0 = time.monotonic()
                with cliente.stream("GET", self.url) as r:
                    r.raise_for_status()
                    if r.headers.get("content-type", "").lower().startswith("multipart/"):
                        self.tipo = "mjpeg"
                        self._leer_mjpeg(r)
                        return  # el video se cortó: _correr vuelve a conectar
                    datos = bytearray()
                    for trozo in r.iter_bytes():
                        datos += trozo
                        if len(datos) > MAX_BYTES:
                            raise ValueError("respuesta demasiado grande")
                self.tipo = "foto"
                self._guardar(_reducir(bytes(datos)))
                self._parar.wait(max(0.0, PERIODO - (time.monotonic() - t0)))

    def _leer_mjpeg(self, r: httpx.Response) -> None:
        # Un MJPEG es una fila de JPEG: cada uno empieza en FFD8 y termina en FFD9.
        buf = bytearray()
        for trozo in r.iter_bytes():
            if self._parar.is_set():
                return
            buf += trozo
            while True:
                ini = buf.find(b"\xff\xd8")
                if ini < 0:
                    del buf[:-1]
                    break
                fin = buf.find(b"\xff\xd9", ini + 2)
                if fin < 0:
                    if ini:
                        del buf[:ini]
                    break
                cuadro = bytes(buf[ini:fin + 2])
                del buf[:fin + 2]
                if self._toca():
                    self._guardar(_reducir(cuadro))
            if len(buf) > MAX_BYTES:
                raise ValueError("no parece video MJPEG")

    def _leer_rtsp(self) -> None:
        os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", OPCIONES_RTSP)
        import cv2  # solo hace falta para RTSP

        cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
        try:
            if not cap.isOpened():
                raise ConnectionError("RTSP")
            self.tipo = "rtsp"
            while not self._parar.is_set():
                if not cap.grab():  # se leen todos los cuadros para no quedar atrasados
                    raise ConnectionError("RTSP")
                if not self._toca():
                    continue
                ok, cuadro = cap.retrieve()
                if not ok:
                    raise ConnectionError("RTSP")
                alto, ancho = cuadro.shape[:2]
                if ancho > ANCHO_MAX:
                    cuadro = cv2.resize(cuadro, (ANCHO_MAX, max(1, round(alto * ANCHO_MAX / ancho))),
                                        interpolation=cv2.INTER_AREA)
                ok, jpeg = cv2.imencode(".jpg", cuadro, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    self._guardar(jpeg.tobytes())
        finally:
            cap.release()
