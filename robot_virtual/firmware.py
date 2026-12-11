"""Lógica del firmware del ESP32, emulada en Python.

Hace lo mismo que firmware_real/esp32cam_microros/src/main.cpp:
  1. Recibe /car/command (código) con el último /car/speed (PWM).
  2. Lo valida; si no es válido lo descarta.
  3. Escribe el PWM en IN1..IN4 del L298N según la tabla de mezcla.
  4. Si pasan WATCHDOG_MS sin comandos, pone todo en ALTO.
"""

from __future__ import annotations

import threading
import time

from comun import protocolo as p


class FirmwareVirtual:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.codigo = p.ALTO
        self.velocidad = 0
        self.ultimo_paquete = 0.0
        self.paquetes_recibidos = 0
        self.paquetes_descartados = 0
        self.watchdog_disparos = 0
        self.watchdog_activo = True  # arranca detenido, como la placa
        # PWM 0..255 en cada entrada del L298N.
        self.pines = {p.PIN_IN1: 0, p.PIN_IN2: 0, p.PIN_IN3: 0, p.PIN_IN4: 0}

    # --- equivalente a al_recibir_comando() del firmware real ---
    def recibir(self, paquete: bytes, ahora: float | None = None) -> bool:
        ahora = time.monotonic() if ahora is None else ahora
        datos = p.desempaquetar(paquete)
        with self._lock:
            if datos is None:
                self.paquetes_descartados += 1
                return False
            self.codigo, self.velocidad = datos
            self.ultimo_paquete = ahora
            self.paquetes_recibidos += 1
            self.watchdog_activo = False
            self._aplicar()
            return True

    # --- equivalente a loop() del firmware real ---
    def tick(self, ahora: float | None = None) -> None:
        ahora = time.monotonic() if ahora is None else ahora
        with self._lock:
            vencido = (ahora - self.ultimo_paquete) * 1000 > p.WATCHDOG_MS
            if vencido and not self.watchdog_activo:
                self.watchdog_activo = True
                self.watchdog_disparos += 1
                self.codigo, self.velocidad = p.ALTO, 0
                self._aplicar()

    def _aplicar(self) -> None:
        izq, der = p.MEZCLA_MOTORES[self.codigo]
        self._motor(p.PIN_IN1, p.PIN_IN2, izq)
        self._motor(p.PIN_IN3, p.PIN_IN4, der)

    def _motor(self, pin_adelante: int, pin_atras: int, fraccion: float) -> None:
        duty = round(abs(fraccion) * self.velocidad)
        self.pines[pin_adelante] = duty if fraccion > 0 else 0
        self.pines[pin_atras] = duty if fraccion < 0 else 0

    def salida_motores(self) -> tuple[float, float]:
        """Tensión relativa (-1..1) que el L298N entrega a cada motor."""
        with self._lock:
            izq = (self.pines[p.PIN_IN1] - self.pines[p.PIN_IN2]) / 255
            der = (self.pines[p.PIN_IN3] - self.pines[p.PIN_IN4]) / 255
            return izq, der

    def estado(self) -> dict:
        with self._lock:
            return {
                "codigo": self.codigo,
                "nombre": p.NOMBRES[self.codigo],
                "binario": p.binario(self.codigo),
                "velocidad": self.velocidad,
                "pines": {f"GPIO{n}": v for n, v in self.pines.items()},
                "watchdog_activo": self.watchdog_activo,
                "watchdog_disparos": self.watchdog_disparos,
                "paquetes_recibidos": self.paquetes_recibidos,
                "paquetes_descartados": self.paquetes_descartados,
                "ms_desde_ultimo_paquete": round((time.monotonic() - self.ultimo_paquete) * 1000)
                if self.ultimo_paquete
                else None,
            }
