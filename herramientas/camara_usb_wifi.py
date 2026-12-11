"""Convierte una cámara USB (cámara de casco en modo «PC Camera» o una webcam) en una
cámara por WiFi, como si fuera el celular con IP Webcam.

Corre en Windows, en el computador donde está conectada la cámara. Necesita ffmpeg
(winget install ffmpeg) y solo la biblioteca estándar de Python.

    python herramientas\\camara_usb_wifi.py --listar
    python herramientas\\camara_usb_wifi.py --camara "Nombre de la cámara"

Queda sirviendo en el puerto 8085 de la red local:
    http://IP-DEL-COMPUTADOR:8085/video      video MJPEG (el que usa el carrito)
    http://IP-DEL-COMPUTADOR:8085/shot.jpg   una foto

En el panel del carrito, en «Cámara del carrito», se escribe esa dirección y se pulsa
«Celular o casco por WiFi». Ctrl+C para apagarlo: la cámara se libera.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SOI, EOI = b"\xff\xd8", b"\xff\xd9"


def listar_camaras() -> list[str]:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                       capture_output=True, text=True, errors="replace")
    return re.findall(r'"([^"]+)" \(video\)', r.stderr)


class Cuadros:
    """Lee ffmpeg y guarda solo el último JPEG."""

    def __init__(self, camara: str, ancho: int, fps: int) -> None:
        self.camara, self.ancho, self.fps = camara, ancho, fps
        self.jpeg, self.numero, self.error = b"", 0, ""
        self.cambio = threading.Condition()
        threading.Thread(target=self._bucle, daemon=True).start()

    def _bucle(self) -> None:
        while True:
            orden = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "dshow", "-rtbufsize", "64M",
                     "-i", f"video={self.camara}", "-vf", f"scale={self.ancho}:-2,fps={self.fps}",
                     "-f", "mjpeg", "-q:v", "5", "pipe:1"]
            proc = subprocess.Popen(orden, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            buf = b""
            while True:
                trozo = proc.stdout.read(65536)
                if not trozo:
                    break
                buf += trozo
                while True:
                    i = buf.find(SOI)
                    j = buf.find(EOI, i + 2) if i >= 0 else -1
                    if j < 0:
                        buf = buf[i:] if i >= 0 else b""
                        break
                    with self.cambio:
                        self.jpeg, self.numero, self.error = buf[i:j + 2], self.numero + 1, ""
                        self.cambio.notify_all()
                    buf = buf[j + 2:]
            err = proc.stderr.read().decode(errors="replace").strip().splitlines()
            self.error = (err[-1] if err else "ffmpeg se cerró")[:200]
            print(f"La cámara se cortó: {self.error}. Reintento en 2 s.", flush=True)
            time.sleep(2)

    def esperar(self, visto: int, tiempo: float = 2.0) -> tuple[bytes, int]:
        with self.cambio:
            self.cambio.wait_for(lambda: self.numero != visto, timeout=tiempo)
            return self.jpeg, self.numero


def servidor(cuadros: Cuadros) -> type[BaseHTTPRequestHandler]:
    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:  # sin una línea por petición
            pass

        def do_GET(self) -> None:
            if self.path.startswith("/shot.jpg"):
                jpeg, _ = cuadros.esperar(-1)
                if not jpeg:
                    self.send_error(503, "Todavía no hay imagen")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpeg)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(jpeg)
            elif self.path.startswith("/video"):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=cuadro")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                visto = 0
                try:
                    while True:
                        jpeg, numero = cuadros.esperar(visto)
                        if numero == visto or not jpeg:
                            continue
                        visto = numero
                        self.wfile.write(b"--cuadro\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
            else:
                cuerpo = (f"<h1>Cámara USB por WiFi</h1><p>{cuadros.camara}</p>"
                          f"<p><a href='/video'>/video</a> · <a href='/shot.jpg'>/shot.jpg</a></p>"
                          f"<p>{cuadros.error}</p><img src='/video' width='640'>").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(cuerpo)

    return Manejador


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--listar", action="store_true", help="muestra las cámaras que ve Windows y sale")
    a.add_argument("--camara", help="nombre exacto de la cámara (ver --listar)")
    a.add_argument("--puerto", type=int, default=8085)
    a.add_argument("--ancho", type=int, default=640)
    a.add_argument("--fps", type=int, default=15)
    o = a.parse_args()
    camaras = listar_camaras()
    if o.listar or not o.camara:
        print("Cámaras que ve Windows:" if camaras else "Windows no ve ninguna cámara de video.")
        for c in camaras:
            print(f'  --camara "{c}"')
        sys.exit(0 if o.listar else 1)
    if o.camara not in camaras:
        sys.exit(f"No encuentro «{o.camara}». Cámaras disponibles: {camaras}")
    cuadros = Cuadros(o.camara, o.ancho, o.fps)
    print(f"Sirviendo «{o.camara}» en http://0.0.0.0:{o.puerto}/video  (Ctrl+C para apagar)", flush=True)
    ThreadingHTTPServer(("0.0.0.0", o.puerto), servidor(cuadros)).serve_forever()


if __name__ == "__main__":
    main()
