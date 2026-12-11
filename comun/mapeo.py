"""Mapeo con la cámara: el carrito arma el mapa del circuito mientras explora.

Son dos piezas, como en un robot real sin GPS:

1. Odometría (dónde creo que estoy). Se integra el comando que sale hacia los
   motores con un modelo de los motores: zona muerta, retardo y velocidad máxima
   de cada rueda. No usa la posición del simulador. Con el tiempo se desvía: si
   el carro choca o patina, la odometría no se entera.
2. Rejilla de ocupación (qué hay alrededor). Cada foto se pasa a metros sobre el
   piso (comun.vision.rayos_piso). Lo que la cámara ve como piso se marca libre;
   donde el piso termina (pared o caja), ocupado. Cada celda acumula evidencia
   (log-odds), así una foto mala no borra lo que se vio muchas veces.

La posición real del simulador solo se guarda aparte para comparar en el panel
cuánto se equivoca el mapa. Nunca entra en el cálculo.
"""

from __future__ import annotations

import base64
import math
import threading
import time
from collections import deque

import numpy as np

from comun import protocolo as p
from comun import vision

RESOLUCION = 0.05            # metros por celda
LADO = 400                   # celdas por lado: 20 m x 20 m alrededor de la salida
L_LIBRE, L_OCUPADO, L_MAX = -0.4, 0.9, 4.0
UMBRAL = 0.6                 # |log-odds| desde el que una celda se da por conocida

# Modelo de los motores. En el simulador coincide con robot_virtual/mundo.py; en el
# carrito real la velocidad máxima se mide y se pone en MAPEO_VEL_MAX_M_S.
SEPARACION_RUEDAS = 0.18
TAU_MOTOR = 0.12
ZONA_MUERTA = 0.12
VEL_MAX = vision._numero("MAPEO_VEL_MAX_M_S", 0.45, 0.05, 3.0)
ADELANTO_CAMARA = 0.08       # la cámara va 8 cm delante del centro del carro
RADIO_CARRO = 0.12
GIRO_MAX = 1.2               # rad/s: girando más rápido, la foto y la pose no casan; no se mapea

# Fin de la exploración: volver cerca de la salida después de recorrer el circuito.
RECORRIDO_MINIMO_M = 4.0
CIERRE_M = 0.5
TIEMPO_MAXIMO_S = 300.0


def _velocidad_objetivo(tension: float) -> float:
    if abs(tension) < ZONA_MUERTA:
        return 0.0
    return math.copysign((abs(tension) - ZONA_MUERTA) / (1 - ZONA_MUERTA), tension) * VEL_MAX


class Odometria:
    def __init__(self, x: float = 0.0, y: float = 0.0, th: float = 0.0) -> None:
        self.x, self.y, self.th = x, y, th
        self.v_izq = self.v_der = 0.0
        self.recorrido = 0.0
        self.historia: deque = deque(maxlen=300)  # (tiempo, x, y, th) para casar cada foto con su pose

    @property
    def giro(self) -> float:
        return (self.v_der - self.v_izq) / SEPARACION_RUEDAS

    def avanzar(self, dt: float, codigo: int, pwm: int, ahora: float) -> None:
        fi, fd = p.MEZCLA_MOTORES.get(codigo, (0.0, 0.0))
        alfa = 1 - math.exp(-dt / TAU_MOTOR)
        self.v_izq += (_velocidad_objetivo(fi * pwm / 255) - self.v_izq) * alfa
        self.v_der += (_velocidad_objetivo(fd * pwm / 255) - self.v_der) * alfa
        v = (self.v_izq + self.v_der) / 2
        self.x += v * math.cos(self.th) * dt
        self.y += v * math.sin(self.th) * dt
        self.th = (self.th + self.giro * dt + math.pi) % (2 * math.pi) - math.pi
        self.recorrido += abs(v) * dt
        self.historia.append((ahora, self.x, self.y, self.th))

    def pose_en(self, t: float) -> tuple[float, float, float]:
        for tiempo, x, y, th in reversed(self.historia):
            if tiempo <= t:
                return x, y, th
        return self.x, self.y, self.th


class Rejilla:
    def __init__(self, cx: float, cy: float) -> None:
        self.l = np.zeros((LADO, LADO), dtype=np.float32)  # [fila = y, columna = x]
        self.x0 = cx - LADO * RESOLUCION / 2
        self.y0 = cy - LADO * RESOLUCION / 2

    def _indices(self, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
        ix = np.floor((xs - self.x0) / RESOLUCION).astype(int)
        iy = np.floor((ys - self.y0) / RESOLUCION).astype(int)
        ok = (ix >= 0) & (ix < LADO) & (iy >= 0) & (iy < LADO)
        return np.unique(iy[ok] * LADO + ix[ok])

    def integrar(self, pose: tuple[float, float, float], angulos: np.ndarray, distancias: np.ndarray,
                 toca: np.ndarray) -> None:
        x, y, th = pose
        ox, oy = x + ADELANTO_CAMARA * math.cos(th), y + ADELANTO_CAMARA * math.sin(th)
        a = th + angulos
        pasos = np.arange(0.0, vision.ALCANCE_M, RESOLUCION / 2)[None, :]
        visible = pasos < (distancias[:, None] - RESOLUCION * 0.6)
        px = ox + pasos * np.cos(a)[:, None]
        py = oy + pasos * np.sin(a)[:, None]
        libres = self._indices(px[visible], py[visible])
        ocupadas = self._indices(ox + distancias[toca] * np.cos(a[toca]), oy + distancias[toca] * np.sin(a[toca]))
        libres = np.setdiff1d(libres, ocupadas, assume_unique=True)
        plano = self.l.reshape(-1)
        plano[libres] += L_LIBRE
        plano[ocupadas] += L_OCUPADO
        # Donde está el carro hay piso: lo acaba de pisar.
        ang = np.linspace(0, 2 * math.pi, 16, endpoint=False)
        for r in (0.0, RADIO_CARRO / 2, RADIO_CARRO):
            plano[self._indices(x + r * np.cos(ang), y + r * np.sin(ang))] += L_LIBRE / 2
        np.clip(self.l, -L_MAX, L_MAX, out=self.l)

    def clases(self) -> np.ndarray:
        """0 = sin ver, 1 = piso libre, 2 = pared u obstáculo."""
        c = np.zeros(self.l.shape, dtype=np.uint8)
        c[self.l < -UMBRAL] = 1
        c[self.l > UMBRAL] = 2
        return c

    def recorte(self) -> tuple[np.ndarray, int, int] | None:
        """La parte conocida del mapa, con un borde de 2 celdas: (clases, columna inicial, fila inicial)."""
        c = self.clases()
        filas, cols = np.nonzero(c)
        if len(filas) == 0:
            return None
        f0, f1 = max(0, filas.min() - 2), min(LADO, filas.max() + 3)
        c0, c1 = max(0, cols.min() - 2), min(LADO, cols.max() + 3)
        return c[f0:f1, c0:c1], c0, f0


class Mapeador:
    """Estado del mapeo, compartido entre el lazo de control, ROS 2 y el HTTP."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.odo = Odometria()
        self.rejilla: Rejilla | None = None
        self.memoria = vision.MemoriaPiso()
        self.activo = False
        self.estado = "Sin mapa todavía: pulsa «Explorar y mapear»."
        self.inicio = (0.0, 0.0, 0.0)
        self.t_inicio = 0.0
        self.t_fin = 0.0
        self.t_foto = 0.0
        self.fotos = 0
        self.estimada: list[tuple[float, float]] = []
        self.real: list[tuple[float, float]] = []
        self.pose_real: tuple[float, float, float] | None = None
        self.salida_conocida = False

    # --- control ---
    def comenzar(self, pose_inicial: tuple[float, float, float] | None, ahora: float) -> None:
        with self.lock:
            self.salida_conocida = pose_inicial is not None
            self.inicio = pose_inicial or (0.0, 0.0, 0.0)
            self.odo = Odometria(*self.inicio)
            self.rejilla = Rejilla(self.inicio[0], self.inicio[1])
            self.memoria = vision.MemoriaPiso()
            self.activo, self.t_inicio, self.t_fin, self.fotos = True, ahora, 0.0, 0
            self.estimada, self.real, self.pose_real = [self.inicio[:2]], [], None
            self.estado = "Explorando: el carrito recorre el circuito y pinta lo que ve."

    def terminar(self, motivo: str, ahora: float) -> None:
        with self.lock:
            if self.activo:
                self.activo, self.t_fin, self.estado = False, ahora, motivo

    def paso_odometria(self, dt: float, codigo: int, pwm: int, ahora: float) -> None:
        with self.lock:
            self.odo.avanzar(dt, codigo, pwm, ahora)
            if self.activo:
                ultimo = self.estimada[-1]
                if math.hypot(self.odo.x - ultimo[0], self.odo.y - ultimo[1]) > 0.05:
                    self.estimada.append((self.odo.x, self.odo.y))

    def registrar_real(self, x: float, y: float, th: float) -> None:
        """Solo para comparar en el panel (simulador). No se usa para mapear."""
        with self.lock:
            if not self.activo:
                return
            self.pose_real = (x, y, th)
            if not self.real or math.hypot(x - self.real[-1][0], y - self.real[-1][1]) > 0.05:
                self.real.append((x, y))

    def integrar_foto(self, jpeg: bytes, t_foto: float) -> bool:
        with self.lock:
            if not self.activo or not self.rejilla or t_foto <= self.t_foto or abs(self.odo.giro) > GIRO_MAX:
                return False
            self.t_foto = t_foto
            pose = self.odo.pose_en(t_foto)
            memoria, rejilla = self.memoria, self.rejilla
        img = vision.cargar_jpeg(jpeg)
        angulos, distancias, toca = vision.rayos_piso(img, memoria)
        with self.lock:
            if self.rejilla is rejilla:
                rejilla.integrar(pose, angulos, distancias, toca)
                self.fotos += 1
        return True

    def revisar_fin(self, ahora: float) -> str | None:
        with self.lock:
            if not self.activo:
                return None
            transcurrido = ahora - self.t_inicio
            lejos = math.hypot(self.odo.x - self.inicio[0], self.odo.y - self.inicio[1])
            if self.odo.recorrido >= RECORRIDO_MINIMO_M and lejos < CIERRE_M and transcurrido > 15:
                return f"Mapa terminado: el carrito volvió a la salida tras {self.odo.recorrido:.1f} m."
            if transcurrido > TIEMPO_MAXIMO_S:
                return f"Mapa terminado por tiempo ({TIEMPO_MAXIMO_S:.0f} s) sin volver a la salida."
        return None

    # --- salidas ---
    def ocupacion_ros(self) -> tuple[np.ndarray, float, float] | None:
        """Recorte en formato nav_msgs/OccupancyGrid: -1 sin ver, 0 libre, 100 ocupado."""
        with self.lock:
            r = self.rejilla.recorte() if self.rejilla else None
            if r is None:
                return None
            c, c0, f0 = r
            x0, y0 = self.rejilla.x0 + c0 * RESOLUCION, self.rejilla.y0 + f0 * RESOLUCION
        datos = np.array([-1, 0, 100], dtype=np.int8)[c]
        return datos, x0, y0

    def resumen(self, ahora: float) -> dict:
        with self.lock:
            r = self.rejilla.recorte() if self.rejilla else None
            fin = self.t_fin or ahora
            datos = {
                "activo": self.activo,
                "estado": self.estado,
                "resolucion": RESOLUCION,
                "salida_conocida": self.salida_conocida,
                "inicio": [round(v, 3) for v in self.inicio],
                "pose": [round(self.odo.x, 3), round(self.odo.y, 3), round(self.odo.th, 3)],
                "recorrido_m": round(self.odo.recorrido, 2) if self.rejilla else 0.0,
                "tiempo_s": round(fin - self.t_inicio, 1) if self.rejilla else 0.0,
                "fotos": self.fotos,
                "estimada": [[round(x, 3), round(y, 3)] for x, y in self.estimada[-1500:]],
                "real": [[round(x, 3), round(y, 3)] for x, y in self.real[-1500:]],
                "error_posicion_m": None,
                "mapa": None,
            }
            if self.pose_real:
                datos["error_posicion_m"] = round(math.hypot(self.odo.x - self.pose_real[0],
                                                             self.odo.y - self.pose_real[1]), 3)
            if r is not None:
                c, c0, f0 = r
                datos["mapa"] = {
                    "x0": round(self.rejilla.x0 + c0 * RESOLUCION, 3),
                    "y0": round(self.rejilla.y0 + f0 * RESOLUCION, 3),
                    "ancho": int(c.shape[1]), "alto": int(c.shape[0]),
                    "celdas": base64.b64encode(c.tobytes()).decode(),  # fila 0 = y más bajo
                    "libres": int((c == 1).sum()), "ocupadas": int((c == 2).sum()),
                }
        return datos


def ahora() -> float:
    return time.monotonic()
