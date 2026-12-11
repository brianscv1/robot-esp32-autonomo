"""Graba el firmware del carrito en una ESP32 DevKit (chip USB CP2102) desde Windows.

Uso, desde la carpeta del proyecto:
    .venv\\Scripts\\python.exe firmware_real\\grabar.py          (busca el puerto solo)
    .venv\\Scripts\\python.exe firmware_real\\grabar.py COM5     (puerto a mano)
    .venv\\Scripts\\python.exe firmware_real\\grabar.py --monitor (solo abre el monitor serie)

Los .bin salen de: cd firmware_real/esp32cam_microros && pio run -e esp32dev
y se copian a firmware_real/binarios/.
"""
import subprocess
import sys
import time
from pathlib import Path

from serial.tools import list_ports  # viene con esptool (pyserial)

BIN = Path(__file__).resolve().parent / "binarios"
PARTES = [  # dirección en la memoria flash de la ESP32 -> archivo
    ("0x1000", "bootloader.bin"),
    ("0x8000", "partitions.bin"),
    ("0xe000", "boot_app0.bin"),
    ("0x10000", "firmware.bin"),
]


def buscar_puerto() -> str:
    for p in list_ports.comports():
        if p.vid == 0x10C4:  # Silicon Labs CP210x
            return p.device
    puertos = ", ".join(p.device for p in list_ports.comports()) or "ninguno"
    sys.exit(f"No encuentro la placa (CP210x). Puertos vistos: {puertos}. "
             "¿Está conectada con un cable de datos y con el driver instalado?")


def grabar(puerto: str) -> None:
    faltan = [a for _, a in PARTES if not (BIN / a).exists()]
    if faltan:
        sys.exit(f"Faltan archivos en {BIN}: {', '.join(faltan)}")
    orden = [sys.executable, "-m", "esptool", "--chip", "esp32", "--port", puerto,
             "--baud", "460800", "write-flash", "-z"]
    for direccion, archivo in PARTES:
        orden += [direccion, str(BIN / archivo)]
    print("Grabando en", puerto, "(si se queda en 'Connecting...', mantén BOOT presionado)")
    subprocess.run(orden, check=True)


def monitor(puerto: str, segundos: float = 0) -> None:
    import serial
    print(f"Monitor serie {puerto} a 115200 (Ctrl+C para salir)")
    with serial.Serial(puerto, 115200, timeout=0.2) as s:
        s.dtr = False
        s.rts = True   # reinicia la placa para ver el arranque desde el principio
        time.sleep(0.1)
        s.rts = False
        fin = time.time() + segundos if segundos else None
        try:
            while fin is None or time.time() < fin:
                linea = s.readline()
                if linea:
                    print(linea.decode("utf-8", "replace").rstrip(), flush=True)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    puerto = args[0] if args else buscar_puerto()
    if "--monitor" not in sys.argv:
        grabar(puerto)
    segundos = 20 if "--prueba" in sys.argv else 0
    monitor(puerto, segundos)
