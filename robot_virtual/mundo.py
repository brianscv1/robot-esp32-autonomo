"""Mundo simulado: pistas y salones, obstáculos, física del carrito y cámara virtual.

Unidades: metros, segundos y radianes. Hay tres escenarios:

  circuito    la pista fija de siempre. Se recorre en sentido antihorario: el
              borde AZUL (interior) queda a la izquierda y el ROJO (exterior) a
              la derecha, como una señal de tránsito que la visión puede usar.
  aleatorio   un circuito nuevo por cada semilla: ancho entre 0,7 y 1,25 m,
              curvas suaves o cerradas (horquillas) y cajas naranjas al azar.
  salon       un salón con paredes, a veces un tabique que forma un pasillo
              sin salida, puertas con letreros (BAÑO, SALIDA, OFICINA), conos
              de colores, sillas y cajas de cartón. Sirve para las misiones
              «ve al cono naranja» o «busca el baño».

La cámara es un raycaster 2.5D: lanza un rayo por columna, dibuja la pared más
cercana y encima los objetos (de lejos a cerca, con transparencias para las
patas de las sillas y la forma del cono).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import numpy as np

from comun.objetivos import coincide

# ------------------------------------------------------------------ pista

PUNTOS_CONTROL = [
    (0.0, 0.0), (2.6, -0.2), (4.8, 0.2), (6.3, 1.5), (6.3, 3.3), (5.0, 4.4),
    (3.6, 4.0), (2.4, 4.6), (0.8, 5.1), (-0.9, 4.5), (-1.8, 2.8), (-1.4, 1.0),
]
ANCHO_PISTA = 1.0
ALTO_BORDE = 0.20
ALTO_CAJA = 0.16
LADO_CAJA = 0.22
PASO = 0.08
ALTO_PARED = 1.2
ALTO_PUERTA = 1.0
HUECO_MINIMO = 0.40   # paso libre mínimo junto a una caja del circuito (el carrito mide 0,24 m)

ESCENARIOS = ("circuito", "aleatorio", "salon")

# Materiales de los muros
MAT_INTERIOR, MAT_EXTERIOR, MAT_PARED, MAT_PUERTA = 0, 1, 2, 3
TIPO_INTERIOR, TIPO_EXTERIOR, TIPO_CAJA = 0, 1, 2  # nombres de antes, por compatibilidad
ALTO_MATERIAL = np.array([ALTO_BORDE, ALTO_BORDE, ALTO_PARED, ALTO_PARED])


def _catmull_rom(puntos: np.ndarray, muestras: int = 30) -> np.ndarray:
    n = len(puntos)
    salida = []
    for i in range(n):
        p0, p1, p2, p3 = (puntos[(i + k) % n] for k in (-1, 0, 1, 2))
        for t in np.linspace(0, 1, muestras, endpoint=False):
            t2, t3 = t * t, t * t * t
            salida.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                                 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    return np.array(salida)


def _remuestrear(curva: np.ndarray, paso: float) -> np.ndarray:
    cerrada = np.vstack([curva, curva[:1]])
    tramos = np.linalg.norm(np.diff(cerrada, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(tramos)])
    nuevos = np.arange(0, s[-1], paso)
    return np.column_stack([np.interp(nuevos, s, cerrada[:, 0]), np.interp(nuevos, s, cerrada[:, 1])])


def _area_con_signo(poligono: np.ndarray) -> float:
    x, y = poligono[:, 0], poligono[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


@dataclass
class Pista:
    centro: np.ndarray
    interior: np.ndarray
    exterior: np.ndarray
    tangentes: np.ndarray
    normales: np.ndarray
    largo: float
    ancho: float = ANCHO_PISTA

    @classmethod
    def construir(cls, puntos=PUNTOS_CONTROL, ancho: float = ANCHO_PISTA) -> "Pista":
        centro = _remuestrear(_catmull_rom(np.array(puntos, dtype=float)), PASO)
        if _area_con_signo(centro) < 0:
            centro = centro[::-1].copy()
        tang = np.roll(centro, -1, axis=0) - np.roll(centro, 1, axis=0)
        tang /= np.linalg.norm(tang, axis=1, keepdims=True)
        normal_izq = np.column_stack([-tang[:, 1], tang[:, 0]])
        medio = ancho / 2
        return cls(
            centro=centro,
            interior=centro + normal_izq * medio,
            exterior=centro - normal_izq * medio,
            tangentes=tang,
            normales=normal_izq,
            largo=len(centro) * PASO,
            ancho=ancho,
        )

    def valida(self) -> bool:
        """Sin tramos que se toquen ni bordes que se doblen sobre sí mismos."""
        n = len(self.centro)
        for borde in (self.interior, self.exterior):
            d = np.roll(borde, -1, axis=0) - borde
            if np.any(np.einsum("ij,ij->i", d, self.tangentes) <= 0.02 * PASO):
                return False  # el borde retrocede: curva más cerrada que medio ancho
        separacion = int(math.ceil(2.0 * self.ancho / PASO)) + 2
        dif = self.centro[:, None, :] - self.centro[None, :, :]
        dist = np.sqrt(np.einsum("ijk,ijk->ij", dif, dif))
        i, j = np.indices((n, n))
        lejos = np.minimum(np.abs(i - j), n - np.abs(i - j)) > separacion
        return bool(dist[lejos].min() > self.ancho + 0.45)


def circuito_aleatorio(rng: random.Random) -> tuple[list[tuple[float, float]], float]:
    """Puntos de control y ancho de un circuito cerrado válido."""
    for _ in range(400):
        n = rng.randint(7, 12)
        r0 = rng.uniform(2.3, 3.8)
        angulos = sorted(2 * math.pi * k / n + rng.uniform(-0.3, 0.3) * 2 * math.pi / n for k in range(n))
        radios = [r0 * rng.uniform(0.65, 1.3) for _ in range(n)]
        if rng.random() < 0.45:  # horquilla: un punto hundido hacia adentro
            j = rng.randrange(n)
            radios[j] *= rng.uniform(0.35, 0.55)
        puntos = [(r * math.cos(a), r * math.sin(a)) for r, a in zip(radios, angulos)]
        ancho = rng.uniform(0.7, 1.25)
        if Pista.construir(puntos, ancho).valida():
            return puntos, ancho
    return list(PUNTOS_CONTROL), ANCHO_PISTA


def _segmentos_de_polilinea(puntos: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    a = puntos
    b = np.roll(puntos, -1, axis=0)
    largo = np.linalg.norm(b - a, axis=1)
    acumulado = np.concatenate([[0], np.cumsum(largo)[:-1]])
    return a, b, acumulado


@dataclass
class Obstaculo:
    s: float          # posición a lo largo de la pista (m)
    lateral: float    # desplazamiento desde el centro (+ = izquierda)
    esquinas: np.ndarray = field(default=None)


OBSTACULOS_INICIALES = [(3.0, 0.22), (7.5, -0.22), (12.0, 0.22), (17.0, -0.2), (21.0, 0.22)]


# ------------------------------------------------------------------ objetos

COLORES_CONO = {
    "naranja": (255, 120, 10), "verde": (40, 165, 70), "amarillo": (240, 205, 30), "azul": (40, 90, 220),
}


def _cuadrado(cx: float, cy: float, lado: float, angulo: float) -> np.ndarray:
    h = lado / 2
    c, s = math.cos(angulo), math.sin(angulo)
    return np.array([(cx + c * dx - s * dy, cy + s * dx + c * dy) for dx, dy in ((h, h), (h, -h), (-h, -h), (-h, h))])


@dataclass
class Objeto:
    tipo: str                    # caja | carton | cono | silla
    nombre: str                  # «cono naranja»
    etiquetas: tuple[str, ...]
    cx: float
    cy: float
    lado: float
    alto: float
    color: tuple[int, int, int]
    angulo: float = 0.0
    esquinas: np.ndarray = field(default=None)   # huella (4, 2): lo que se dibuja
    choque: list = field(default=None)           # polígonos con los que se choca

    def __post_init__(self) -> None:
        if self.esquinas is None:
            self.esquinas = _cuadrado(self.cx, self.cy, self.lado, self.angulo)
        if self.choque is None:
            if self.tipo == "silla":  # solo las patas: el carrito cabe por debajo del asiento
                pata = 0.045
                d = self.lado / 2 - pata / 2 - 0.01
                c, s = math.cos(self.angulo), math.sin(self.angulo)
                self.choque = [_cuadrado(self.cx + c * dx - s * dy, self.cy + s * dx + c * dy, pata, self.angulo)
                               for dx, dy in ((d, d), (d, -d), (-d, -d), (-d, d))]
            else:
                self.choque = [self.esquinas]

    @property
    def radio(self) -> float:
        return self.lado / 2


def _objeto_caja(esquinas: np.ndarray) -> Objeto:
    c = esquinas.mean(axis=0)
    return Objeto("caja", "caja naranja", ("caja naranja",), float(c[0]), float(c[1]), LADO_CAJA, ALTO_CAJA,
                  (255, 140, 20), esquinas=esquinas)


def _cono(color: str, x: float, y: float) -> Objeto:
    return Objeto("cono", f"cono {color}", (f"cono {color}",), x, y, 0.2, 0.30, COLORES_CONO[color])


def _silla(x: float, y: float, angulo: float) -> Objeto:
    return Objeto("silla", "silla", ("silla", "silla de madera"), x, y, 0.42, 0.85, (115, 72, 40), angulo)


def _carton(x: float, y: float, angulo: float) -> Objeto:
    return Objeto("carton", "caja de cartón", ("caja de carton", "caja carton"), x, y, 0.32, 0.30,
                  (168, 126, 78), angulo)


@dataclass
class Letrero:
    texto: str
    etiquetas: tuple[str, ...]
    a: np.ndarray            # extremos de la puerta
    b: np.ndarray
    normal: np.ndarray       # hacia dentro del salón
    textura: np.ndarray      # alto x ancho x 3
    u0: float = 0.12         # el letrero ocupa [u0, u1] m a lo largo de la puerta
    u1: float = 0.68
    v0: float = 0.26         # y [v0, v1] m de altura: a la altura de la cámara del carrito
    v1: float = 0.50

    @property
    def centro(self) -> np.ndarray:
        return (self.a + self.b) / 2


LETREROS = {
    "BAÑO": (("puerta bano", "letrero bano", "bano"), (30, 90, 170), (255, 255, 255)),
    "SALIDA": (("puerta salida", "letrero salida", "salida"), (20, 140, 60), (255, 255, 255)),
    "OFICINA": (("puerta oficina", "letrero oficina", "oficina"), (240, 240, 235), (20, 20, 20)),
}


def _textura_letrero(texto: str, fondo: tuple, tinta: tuple, ancho: int = 160, alto: int = 64) -> np.ndarray:
    """Letrero como imagen. Se dibuja el texto con la mejor fuente disponible y se escala para llenar el cartel
    (así funciona igual con un Pillow viejo, cuya fuente por defecto es diminuta y sin tamaño)."""
    from PIL import Image, ImageDraw, ImageFont

    fuente = None
    for nombre in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            fuente = ImageFont.truetype(nombre, 40)
            break
        except OSError:
            continue
    if fuente is None:
        try:
            fuente = ImageFont.load_default(size=40)
        except TypeError:  # Pillow viejo: fuente de mapa de bits sin tamaño
            fuente = ImageFont.load_default()
    # La fuente por defecto no trae «Ñ»: se escribe «N» y se le dibuja la virgulilla encima.
    escrito = texto.replace("Ñ", "N")
    pinta = ImageDraw.Draw(Image.new("L", (1, 1)))
    medida = pinta.textbbox((0, 0), escrito, font=fuente)
    w, h = max(1, medida[2] - medida[0]), max(1, medida[3] - medida[1])
    margen_arriba = h // 3 + 4
    letras = Image.new("L", (w + 4, h + 4 + margen_arriba), 0)
    dibujo = ImageDraw.Draw(letras)
    dibujo.text((2 - medida[0], 2 + margen_arriba - medida[1]), escrito, fill=255, font=fuente)
    for i, letra in enumerate(texto):
        if letra != "Ñ":
            continue
        x0 = pinta.textbbox((0, 0), escrito[:i], font=fuente)[2] if i else medida[0]
        x1 = pinta.textbbox((0, 0), escrito[: i + 1], font=fuente)[2]
        x0, x1 = x0 - medida[0] + 2 + (x1 - x0) * 0.15, x1 - medida[0] + 2 - (x1 - x0) * 0.15
        y = margen_arriba * 0.45
        a = margen_arriba * 0.25
        puntos = [(x0 + (x1 - x0) * k / 12, y + a * math.sin(math.pi * 2 * k / 12 + math.pi)) for k in range(13)]
        dibujo.line(puntos, fill=255, width=max(2, h // 8))
    escala = min((ancho - 18) / letras.width, (alto - 14) / letras.height)
    letras = letras.resize((max(1, int(letras.width * escala)), max(1, int(letras.height * escala))),
                           Image.BILINEAR)
    img = Image.new("RGB", (ancho, alto), fondo)
    img.paste(Image.new("RGB", letras.size, tinta), ((ancho - letras.width) // 2, (alto - letras.height) // 2), letras)
    ImageDraw.Draw(img).rectangle([1, 1, ancho - 2, alto - 2], outline=tinta, width=3)
    return np.asarray(img, dtype=np.float32)


# ------------------------------------------------------------------ carrito

RADIO_CARRO = 0.12
SEPARACION_RUEDAS = 0.18
VEL_MAX_RUEDA = 0.45      # m/s con PWM al 100 %
TAU_MOTOR = 0.12          # constante de tiempo del motor (s)
ZONA_MUERTA = 0.12        # por debajo de este PWM el motor no vence el rozamiento


@dataclass
class Carro:
    x: float = 0.0
    y: float = 0.0
    th: float = 0.0
    v_izq: float = 0.0
    v_der: float = 0.0


# ------------------------------------------------------------------ cámara

ANCHO_IMG, ALTO_IMG = 160, 120
FOV = math.radians(70)
ALTURA_CAMARA = 0.09
ADELANTO_CAMARA = 0.08

COLOR_PISO = np.array([78, 80, 86], dtype=np.float32)
COLOR_PISO_SALON = np.array([112, 106, 100], dtype=np.float32)
COLOR_CIELO_ARRIBA = np.array([150, 170, 195], dtype=np.float32)
COLOR_CIELO_ABAJO = np.array([215, 220, 225], dtype=np.float32)
COLOR_TECHO = np.array([205, 205, 210], dtype=np.float32)
COLOR_AZUL = np.array([40, 90, 220], dtype=np.float32)
COLOR_ROJO = np.array([215, 40, 40], dtype=np.float32)
COLOR_BLANCO = np.array([235, 235, 235], dtype=np.float32)
COLOR_CAJA = np.array([255, 140, 20], dtype=np.float32)
COLOR_CAJA_BORDE = np.array([170, 85, 10], dtype=np.float32)
COLOR_PARED = np.array([226, 220, 204], dtype=np.float32)
COLOR_ZOCALO = np.array([72, 66, 60], dtype=np.float32)
COLOR_PUERTA = np.array([150, 98, 58], dtype=np.float32)
COLOR_MARCO = np.array([95, 62, 36], dtype=np.float32)


class Mundo:
    def __init__(self, semilla: int = 7, escenario: str = "circuito") -> None:
        if escenario not in ESCENARIOS:
            raise ValueError(f"Escenario desconocido: {escenario}")
        self.escenario = escenario
        self.semilla = semilla
        self.rng = random.Random(semilla)
        self._ruidos: dict[tuple[int, int], np.ndarray] = {}
        self.obstaculos: list[Obstaculo] = []
        self.objetos: list[Objeto] = []
        self.letreros: list[Letrero] = []
        self.paredes: list[tuple[np.ndarray, np.ndarray, int, int]] = []  # (a, b, material, letrero)
        self.obstaculos_activos = True
        self.pista: Pista | None = None
        self.inicio_salon = (0.0, 0.0, 0.0)
        self.dimensiones = (0.0, 0.0)
        self._cartones: list[Objeto] = []
        if escenario == "circuito":
            self.pista = Pista.construir()
            self._iniciales = list(OBSTACULOS_INICIALES)
        elif escenario == "aleatorio":
            puntos, ancho = circuito_aleatorio(self.rng)
            self.pista = Pista.construir(puntos, ancho)
            self._iniciales = self._cajas_aleatorias()
        else:
            self._construir_salon()
        self.reiniciar()

    # ---------------------------------------------------------- escenarios
    def _cajas_aleatorias(self) -> list[tuple[float, float]]:
        pista = self.pista
        medio = pista.ancho / 2
        pegada = medio - LADO_CAJA / 2 - 0.02
        cajas: list[tuple[float, float]] = []
        for _ in range(self.rng.randint(2, 7)):
            for _intento in range(30):
                s = self.rng.uniform(1.2, pista.largo - 0.8)
                if all(abs(s - s2) > 1.5 for s2, _ in cajas):
                    break
            else:
                continue
            opciones = [pegada, -pegada, self.rng.uniform(-pegada, pegada), 0.0]
            # Solo posiciones que dejan un paso de al menos HUECO_MINIMO de un lado.
            opciones = [l for l in opciones if medio + abs(l) - LADO_CAJA / 2 >= HUECO_MINIMO]
            if opciones:
                cajas.append((s, self.rng.choice(opciones)))
        return sorted(cajas)

    def _construir_salon(self) -> None:
        rng = self.rng
        ancho, alto = rng.uniform(6.0, 9.5), rng.uniform(5.0, 7.5)
        esquinas = [np.array(p, dtype=float) for p in ((0, 0), (ancho, 0), (ancho, alto), (0, alto))]
        tabique = None
        if rng.random() < 0.6:  # tabique con un pasillo sin salida detrás
            x = rng.uniform(ancho * 0.55, ancho * 0.75)
            hueco = rng.uniform(1.0, 1.5)
            tabique = (np.array([x, 0.0]), np.array([x, alto - hueco]))

        # Puertas en las paredes del perímetro, lejos de las esquinas y del tabique.
        lados = list(range(4))
        rng.shuffle(lados)
        puertas: dict[int, list[tuple[float, str]]] = {i: [] for i in range(4)}
        for k, texto in enumerate(LETREROS):
            for intento in range(60):
                lado = lados[k % 4] if intento < 10 else rng.randrange(4)
                a, b = esquinas[lado], esquinas[(lado + 1) % 4]
                largo = float(np.linalg.norm(b - a))
                d = rng.uniform(0.7, largo - 1.5)
                punto = a + (b - a) / largo * (d + 0.4)
                if tabique is not None and abs(punto[0] - tabique[0][0]) < 1.0:
                    continue
                if all(abs(d - d2) > 1.4 for d2, _ in puertas[lado]):
                    puertas[lado].append((d, texto))
                    break

        self.paredes, self.letreros = [], []
        for lado in range(4):
            a, b = esquinas[lado], esquinas[(lado + 1) % 4]
            largo = float(np.linalg.norm(b - a))
            dir_ = (b - a) / largo
            normal = np.array([-dir_[1], dir_[0]])  # el salón queda a la izquierda (se recorre antihorario)
            cursor = 0.0
            for d, texto in sorted(puertas[lado]):
                self.paredes.append((a + dir_ * cursor, a + dir_ * d, MAT_PARED, -1))
                pa, pb = a + dir_ * d, a + dir_ * (d + 0.8)
                etiquetas, fondo, tinta = LETREROS[texto]
                self.letreros.append(Letrero(texto, etiquetas, pa, pb, normal, _textura_letrero(texto, fondo, tinta)))
                self.paredes.append((pa, pb, MAT_PUERTA, len(self.letreros) - 1))
                cursor = d + 0.8
            self.paredes.append((a + dir_ * cursor, b, MAT_PARED, -1))
        if tabique is not None:
            a, b = tabique
            grosor = np.array([0.05, 0.0])
            self.paredes += [(a - grosor, b - grosor, MAT_PARED, -1), (b - grosor, b + grosor, MAT_PARED, -1),
                             (b + grosor, a + grosor, MAT_PARED, -1)]
        self.tabique = tabique

        # Objetos con espacio entre ellos para que el carrito pueda pasar.
        def libre(x: float, y: float, radio: float) -> bool:
            if not (radio + 0.45 < x < ancho - radio - 0.45 and radio + 0.45 < y < alto - radio - 0.45):
                return False
            if tabique is not None and abs(x - tabique[0][0]) < radio + 0.5 and y < tabique[1][1] + radio + 0.4:
                return False
            for l in self.letreros:  # delante de cada puerta queda un paso libre
                if np.linalg.norm(np.array([x, y]) - (l.centro + l.normal * 0.6)) < radio + 0.8:
                    return False
            return all(math.hypot(x - o.cx, y - o.cy) > radio + o.radio + 0.55 for o in self.objetos)

        def colocar(fabrica, radio: float) -> Objeto | None:
            for _ in range(300):
                x, y = rng.uniform(0, ancho), rng.uniform(0, alto)
                if libre(x, y, radio):
                    return fabrica(x, y)
            return None

        self.objetos = []
        otros = ["amarillo", "azul"]
        rng.shuffle(otros)
        for color in ["naranja", "verde"] + otros[: rng.randint(0, 2)]:
            o = colocar(lambda x, y, c=color: _cono(c, x, y), 0.1)
            if o:
                self.objetos.append(o)
        for _ in range(rng.randint(1, 3)):
            o = colocar(lambda x, y: _silla(x, y, rng.uniform(0, 2 * math.pi)), 0.3)
            if o:
                self.objetos.append(o)
        self._cartones = []
        for _ in range(rng.randint(1, 3)):
            o = colocar(lambda x, y: _carton(x, y, rng.uniform(0, 2 * math.pi)), 0.23)
            if o:
                self.objetos.append(o)
                self._cartones.append(o)
        self._objetos_iniciales = list(self.objetos)
        # Punto de partida libre. Si el salón quedó muy lleno se acepta menos holgura;
        # nunca se deja el carro en la esquina (0, 0), metido en la pared.
        colocado = False
        for holgura in (0.45, 0.35, 0.28):
            for _ in range(1500):
                x, y = rng.uniform(0.6, ancho - 0.6), rng.uniform(0.6, alto - 0.6)
                if libre(x, y, holgura):
                    self.inicio_salon = (x, y, rng.uniform(-math.pi, math.pi))
                    colocado = True
                    break
            if colocado:
                break
        if not colocado:
            raise RuntimeError("No hay espacio libre para poner el carro en este salón.")
        self.dimensiones = (ancho, alto)

    # ---------------------------------------------------------- estado
    def reiniciar(self, al_reves: bool = False) -> None:
        if self.pista is not None:
            c, t = self.pista.centro[0], self.pista.tangentes[0]
            th = math.atan2(t[1], t[0]) + (math.pi if al_reves else 0.0)
            self.carro = Carro(x=float(c[0]), y=float(c[1]), th=(th + math.pi) % (2 * math.pi) - math.pi)
        else:
            x, y, th = self.inicio_salon
            self.carro = Carro(x=x, y=y, th=th + (math.pi if al_reves else 0.0))
        self.tiempo = 0.0
        self.choques = 0
        self.chocando = False
        self.indice_previo = 0
        self.progreso = 0       # muestras de pista avanzadas (con signo)
        self.vueltas = 0
        self.inicio_vuelta = 0.0
        self.tiempos_vuelta: list[float] = []
        self.rastro: list[tuple[float, float]] = []
        if self.pista is not None:
            self.colocar_obstaculos([Obstaculo(s, l) for s, l in self._iniciales] if self.obstaculos_activos else [])
        else:
            self._cartones = [o for o in self._objetos_iniciales if o.tipo == "carton"]
            fijos = [o for o in self._objetos_iniciales if o.tipo != "carton"]
            self.objetos = fijos + (self._cartones if self.obstaculos_activos else [])
            self._armar_segmentos()

    def colocar_carro(self, x: float, y: float, th: float) -> None:
        self.carro = Carro(x=x, y=y, th=th)
        if self.pista is not None:
            self.indice_previo = self._indice_cercano(x, y)

    def colocar_obstaculos(self, obstaculos: list[Obstaculo]) -> None:
        if self.pista is None:
            return
        n = len(self.pista.centro)
        for ob in obstaculos:
            i = int(ob.s / PASO) % n
            c, t, nrm = self.pista.centro[i], self.pista.tangentes[i], self.pista.normales[i]
            centro = c + nrm * ob.lateral
            h = LADO_CAJA / 2
            ob.esquinas = np.array([centro + t * dx + nrm * dy for dx, dy in ((h, h), (h, -h), (-h, -h), (-h, h))])
        self.obstaculos = obstaculos
        self.objetos = [_objeto_caja(ob.esquinas) for ob in obstaculos]
        self._armar_segmentos()

    def alternar_obstaculos(self, activos: bool) -> None:
        self.obstaculos_activos = activos
        if self.pista is not None:
            self.colocar_obstaculos([Obstaculo(s, l) for s, l in self._iniciales] if activos else [])
        else:
            fijos = [o for o in self.objetos if o.tipo != "carton"]
            self.objetos = fijos + (self._cartones if activos else [])
            self._armar_segmentos()

    def obstaculo_aleatorio(self) -> None:
        """Pone una caja nueva delante del carro, sin tapar el paso."""
        if self.pista is None:
            c = self.carro
            ancho, alto = self.dimensiones
            for _ in range(50):
                d = self.rng.uniform(1.0, 2.5)
                x, y = c.x + d * math.cos(c.th), c.y + d * math.sin(c.th)
                if 0.7 < x < ancho - 0.7 and 0.7 < y < alto - 0.7 and \
                        all(math.hypot(x - o.cx, y - o.cy) > o.radio + 0.8 for o in self.objetos):
                    caja = _carton(x, y, self.rng.uniform(0, math.pi))
                    self.objetos.append(caja)
                    self._cartones.append(caja)
                    self._armar_segmentos()
                    return
            return
        s_carro = self._indice_cercano(self.carro.x, self.carro.y) * PASO
        s = (s_carro + self.rng.uniform(1.5, 3.0)) % self.pista.largo
        lado = self.pista.ancho / 2 - LADO_CAJA / 2 - 0.06
        self.colocar_obstaculos(self.obstaculos + [Obstaculo(s, self.rng.choice([-lado, lado]))])

    def _armar_segmentos(self) -> None:
        if self.pista is not None:
            partes_a, partes_b, mats, acum = [], [], [], []
            for poli, mat in ((self.pista.interior, MAT_INTERIOR), (self.pista.exterior, MAT_EXTERIOR)):
                a, b, u = _segmentos_de_polilinea(poli)
                partes_a.append(a)
                partes_b.append(b)
                mats.append(np.full(len(a), mat))
                acum.append(u)
            self.muro_a, self.muro_b = np.vstack(partes_a), np.vstack(partes_b)
            self.muro_mat = np.concatenate(mats)
            self.muro_u = np.concatenate(acum)
            self.muro_letrero = np.full(len(self.muro_a), -1)
        else:
            self.muro_a = np.array([p[0] for p in self.paredes])
            self.muro_b = np.array([p[1] for p in self.paredes])
            self.muro_mat = np.array([p[2] for p in self.paredes])
            self.muro_letrero = np.array([p[3] for p in self.paredes])
            self.muro_u = np.zeros(len(self.paredes))
        self.muro_tipo = self.muro_mat  # nombre de antes
        d = self.muro_b - self.muro_a
        angulo = np.arctan2(d[:, 1], d[:, 0])
        self.muro_luz = 0.82 + 0.18 * np.abs(np.cos(angulo - 0.6))  # cada orientación con su tono
        choque_a = [self.muro_a]
        choque_b = [self.muro_b]
        for o in self.objetos:
            for poli in o.choque:
                choque_a.append(poli)
                choque_b.append(np.roll(poli, -1, axis=0))
        self.choque_a, self.choque_b = np.vstack(choque_a), np.vstack(choque_b)
        if self.objetos:  # nombres de antes (las cajas del circuito)
            self.caja_a = np.vstack([o.esquinas for o in self.objetos])
            self.caja_b = np.vstack([np.roll(o.esquinas, -1, axis=0) for o in self.objetos])
        else:
            self.caja_a = self.caja_b = np.zeros((0, 2))

    # ---------------------------------------------------------- física
    def paso(self, dt: float, tension_izq: float, tension_der: float) -> None:
        c = self.carro
        objetivo_izq = self._velocidad_objetivo(tension_izq)
        objetivo_der = self._velocidad_objetivo(tension_der)
        alfa = 1 - math.exp(-dt / TAU_MOTOR)
        c.v_izq += (objetivo_izq - c.v_izq) * alfa
        c.v_der += (objetivo_der - c.v_der) * alfa

        v = (c.v_izq + c.v_der) / 2
        w = (c.v_der - c.v_izq) / SEPARACION_RUEDAS
        nx = c.x + v * math.cos(c.th) * dt
        ny = c.y + v * math.sin(c.th) * dt
        nth = (c.th + w * dt + math.pi) % (2 * math.pi) - math.pi

        if self._distancia_minima(nx, ny) < RADIO_CARRO:
            if not self.chocando:
                self.choques += 1
            self.chocando = True
            c.v_izq = c.v_der = 0.0
            c.th = nth  # puede girar sobre sí mismo para salir, pero no atravesar
        else:
            self.chocando = False
            c.x, c.y, c.th = nx, ny, nth

        self.tiempo += dt
        if self.pista is not None:
            self._actualizar_progreso()
        if not self.rastro or math.hypot(self.rastro[-1][0] - c.x, self.rastro[-1][1] - c.y) > 0.05:
            self.rastro.append((round(c.x, 3), round(c.y, 3)))
            self.rastro = self.rastro[-600:]

    @staticmethod
    def _velocidad_objetivo(tension: float) -> float:
        if abs(tension) < ZONA_MUERTA:
            return 0.0
        return math.copysign((abs(tension) - ZONA_MUERTA) / (1 - ZONA_MUERTA), tension) * VEL_MAX_RUEDA

    def _distancia_minima(self, x: float, y: float) -> float:
        a, b = self.choque_a, self.choque_b
        p = np.array([x, y])
        ab = b - a
        t = np.clip(np.einsum("ij,ij->i", p - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-12), 0, 1)
        cercano = a + ab * t[:, None]
        return float(np.min(np.linalg.norm(cercano - p, axis=1)))

    def distancia_libre(self, x: float, y: float) -> float:
        return self._distancia_minima(x, y)

    def _indice_cercano(self, x: float, y: float) -> int:
        d = np.sum((self.pista.centro - np.array([x, y])) ** 2, axis=1)
        return int(np.argmin(d))

    def _actualizar_progreso(self) -> None:
        n = len(self.pista.centro)
        i = self._indice_cercano(self.carro.x, self.carro.y)
        delta = (i - self.indice_previo + n // 2) % n - n // 2
        self.indice_previo = i
        self.progreso += delta
        vueltas = max(0, self.progreso // n)
        if vueltas > self.vueltas:
            self.tiempos_vuelta.append(round(self.tiempo - self.inicio_vuelta, 2))
            self.inicio_vuelta = self.tiempo
            self.vueltas = vueltas

    # ---------------------------------------------------------- cámara
    @staticmethod
    def _impactos(origen: np.ndarray, direcciones: np.ndarray, a: np.ndarray, b: np.ndarray):
        """Distancia y posición (0..1) del impacto de cada rayo contra cada segmento (inf si no lo toca)."""
        e = b - a
        ao = a - origen
        denom = direcciones[:, 0:1] * e[None, :, 1] - direcciones[:, 1:2] * e[None, :, 0]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (ao[None, :, 0] * e[None, :, 1] - ao[None, :, 1] * e[None, :, 0]) / denom
            u = (ao[None, :, 0] * direcciones[:, 1:2] - ao[None, :, 1] * direcciones[:, 0:1]) / denom
        valido = (np.abs(denom) > 1e-12) & (t > 1e-4) & (u >= 0) & (u <= 1)
        return np.where(valido, t, np.inf), u

    def _lanzar_rayos(self, origen: np.ndarray, direcciones: np.ndarray, a: np.ndarray, b: np.ndarray):
        if len(a) == 0:
            inf = np.full(len(direcciones), np.inf)
            return inf, np.zeros(len(direcciones), dtype=int), np.zeros(len(direcciones))
        t, u = self._impactos(origen, direcciones, a, b)
        idx = np.argmin(t, axis=1)
        filas = np.arange(len(direcciones))
        return t[filas, idx], idx, u[filas, idx]

    def origen_camara(self) -> np.ndarray:
        c = self.carro
        return np.array([c.x + ADELANTO_CAMARA * math.cos(c.th), c.y + ADELANTO_CAMARA * math.sin(c.th)])

    def _ruido(self, alto: int, ancho: int) -> np.ndarray:
        if (alto, ancho) not in self._ruidos:
            self._ruidos[(alto, ancho)] = np.random.default_rng(self.semilla).normal(
                0, 4.0, (alto, ancho, 1)).astype(np.float32)
        return self._ruidos[(alto, ancho)]

    def camara(self, ancho: int = ANCHO_IMG, alto: int = ALTO_IMG) -> np.ndarray:
        """Imagen RGB (uint8, alto x ancho x 3) que ve la cámara del carro."""
        c = self.carro
        origen = self.origen_camara()
        foco = (ancho / 2) / math.tan(FOV / 2)
        columnas = np.arange(ancho) + 0.5
        desvio = np.arctan((ancho / 2 - columnas) / foco)  # + = izquierda
        angulos = c.th + desvio
        dirs = np.column_stack([np.cos(angulos), np.sin(angulos)])
        horizonte = alto / 2
        filas = np.arange(alto)[:, None] + 0.5

        # Fondo: cielo (o techo) y piso con niebla.
        img = np.empty((alto, ancho, 3), dtype=np.float32)
        if self.pista is not None:
            mezcla = np.clip(filas / horizonte, 0, 1)[:, :, None]
            arriba_fondo = COLOR_CIELO_ARRIBA * (1 - mezcla) + COLOR_CIELO_ABAJO * mezcla
            color_piso = COLOR_PISO
        else:
            arriba_fondo = np.broadcast_to(COLOR_TECHO, (alto, 1, 3))
            color_piso = COLOR_PISO_SALON
        dist_piso = (foco * ALTURA_CAMARA) / np.maximum(filas - horizonte, 0.5)
        niebla = np.clip(dist_piso / 8, 0, 0.6)[:, :, None]
        piso = color_piso * (1 - niebla) + COLOR_CIELO_ABAJO * niebla
        img[:] = np.where(filas[:, :, None] < horizonte, arriba_fondo, piso)

        # 1. Muros: la pared más cercana en cada columna.
        d_muro, i_muro, u_muro = self._lanzar_rayos(origen, dirs, self.muro_a, self.muro_b)
        perp = d_muro * np.cos(desvio)
        visible = np.isfinite(perp)
        perp = np.where(visible, np.maximum(perp, 1e-3), 1.0)
        mat = self.muro_mat[i_muro]
        alto_m = ALTO_MATERIAL[mat]
        sup = horizonte - foco * (alto_m - ALTURA_CAMARA) / perp
        inf = horizonte + foco * ALTURA_CAMARA / perp
        mascara = visible[None, :] & (filas >= sup[None, :]) & (filas < inf[None, :])
        largo = np.linalg.norm(self.muro_b[i_muro] - self.muro_a[i_muro], axis=1)
        um = u_muro * largo  # metros desde el inicio del segmento
        franja = (np.floor((self.muro_u[i_muro] + um) / 0.15) % 2).astype(bool)
        base = np.select([(mat == MAT_INTERIOR)[:, None], (mat == MAT_EXTERIOR)[:, None], (mat == MAT_PUERTA)[:, None]],
                         [COLOR_AZUL, COLOR_ROJO, COLOR_PUERTA], COLOR_PARED)
        base = np.where(((mat <= MAT_EXTERIOR) & franja)[:, None], COLOR_BLANCO, base)
        marco = (mat == MAT_PUERTA) & ((um < 0.05) | (um > largo - 0.05))
        base = np.where(marco[:, None], COLOR_MARCO, base)
        color = np.broadcast_to(base[None, :, :], img.shape).copy()
        if self.pista is None:
            v = ALTURA_CAMARA + (horizonte - filas) * perp[None, :] / foco  # altura de cada píxel (m)
            color[(v < 0.07) & (mat >= MAT_PARED)[None, :]] = COLOR_ZOCALO
            color[(v > ALTO_PUERTA) & (mat == MAT_PUERTA)[None, :]] = COLOR_PARED  # sobre la puerta sigue la pared
            letrero_col = self.muro_letrero[i_muro]
            for k, l in enumerate(self.letreros):
                cols = np.nonzero(visible & (letrero_col == k))[0]
                if len(cols) == 0:
                    continue
                vs = v[:, cols]
                # Mirando la puerta desde dentro, el segmento avanza hacia la izquierda: el texto empieza en u1.
                fu = (l.u1 - um[cols]) / (l.u1 - l.u0)
                fv = (l.v1 - vs) / (l.v1 - l.v0)
                dentro = (fu >= 0) & (fu < 1) & (fv >= 0) & (fv < 1)
                if not dentro.any():
                    continue
                th, tw, _ = l.textura.shape
                ti = np.clip((fv * th).astype(int), 0, th - 1)
                tj = np.clip((np.broadcast_to(fu, vs.shape) * tw).astype(int), 0, tw - 1)
                sub = color[:, cols]
                sub[dentro] = l.textura[ti[dentro], tj[dentro]]
                color[:, cols] = sub
        sombra = (1 / (1 + 0.18 * perp))[None, :, None]
        color = color * (0.55 + 0.45 * sombra) * self.muro_luz[i_muro][None, :, None]
        img[mascara] = color[mascara]

        # 2. Objetos, de lejos a cerca; de cada uno, primero la cara de atrás y luego la de adelante.
        orden = sorted(self.objetos, key=lambda o: -math.hypot(o.cx - origen[0], o.cy - origen[1]))
        todas = np.arange(ancho)
        for o in orden:
            if o.tipo == "cono":  # redondo: se ve igual desde cualquier lado
                rel = np.array([o.cx, o.cy]) - origen
                proy = dirs @ rel
                lateral = (dirs[:, 0] * rel[1] - dirs[:, 1] * rel[0]) / o.radio
                dist = np.where((np.abs(lateral) <= 1) & (proy > 0.05) & (proy < d_muro), proy, np.inf)
                self._pintar_objeto(img, o, dist, np.zeros(ancho, dtype=int), (lateral + 1) / 2, desvio, foco,
                                    horizonte, filas)
                continue
            a = o.esquinas
            t, u = self._impactos(origen, dirs, a, np.roll(a, -1, axis=0))
            hay = np.isfinite(t).any(axis=1)
            if not hay.any():
                continue
            t_fin = np.where(np.isfinite(t), t, -np.inf)
            for cara in (np.argmax(t_fin, axis=1), np.argmin(t, axis=1)):
                dist = t[todas, cara]
                dist = np.where(hay & (dist < d_muro), dist, np.inf)
                self._pintar_objeto(img, o, dist, cara, u[todas, cara], desvio, foco, horizonte, filas)

        img += self._ruido(alto, ancho)
        return np.clip(img, 0, 255).astype(np.uint8)

    @staticmethod
    def _pintar_objeto(img, o: Objeto, dist, cara, u, desvio, foco, horizonte, filas) -> None:
        perp = dist * np.cos(desvio)
        visible = np.isfinite(perp)
        if not visible.any():
            return
        perp = np.where(visible, np.maximum(perp, 1e-3), 1.0)
        sup = horizonte - foco * (o.alto - ALTURA_CAMARA) / perp
        inf = horizonte + foco * ALTURA_CAMARA / perp
        mascara = visible[None, :] & (filas >= sup[None, :]) & (filas < inf[None, :])
        v = ALTURA_CAMARA + (horizonte - filas) * perp[None, :] / foco   # altura de cada píxel (m)
        vrel = v / o.alto
        uu = np.broadcast_to(u[None, :], mascara.shape)
        base = np.array(o.color, dtype=np.float32)
        color = np.broadcast_to(base, img.shape).copy()
        if o.tipo == "caja":
            color[(uu < 0.08) | (uu > 0.92)] = COLOR_CAJA_BORDE
            color *= np.where(cara % 2 == 0, 1.0, 0.85)[None, :, None]
        elif o.tipo == "carton":
            color[(uu < 0.04) | (uu > 0.96)] = base * 0.7
            color[vrel > 0.9] = base * 1.12
            color *= np.where(cara % 2 == 0, 1.0, 0.88)[None, :, None]
        elif o.tipo == "cono":
            mascara &= (np.abs(uu - 0.5) * 2 <= 0.18 + 0.82 * (1 - vrel)) | (v < 0.025)
            color[(vrel > 0.45) & (vrel < 0.62)] = COLOR_BLANCO
            color[v < 0.025] = (35, 35, 35)
            color *= (0.85 + 0.15 * np.cos((uu - 0.5) * 2.2))[:, :, None]
        elif o.tipo == "silla":
            patas = ((uu < 0.11) | (uu > 0.89)) & (v < 0.46)
            asiento = (v >= 0.40) & (v < 0.46)
            respaldo = (cara == 0)[None, :] & (v >= 0.46) & (((uu < 0.11) | (uu > 0.89)) | (v > 0.68))
            mascara &= patas | asiento | respaldo
            color[asiento] = base * 1.15
        sombra = (1 / (1 + 0.18 * perp))[None, :, None]
        color = color * (0.6 + 0.4 * sombra)
        img[mascara] = color[mascara]

    # ---------------------------------------------------------- reconocimiento (verdad del simulador)
    def reconocibles(self) -> list[dict]:
        """Todo lo que se puede pedir por nombre, con su posición real."""
        salida = [{"nombre": o.nombre, "etiquetas": o.etiquetas, "x": o.cx, "y": o.cy, "radio": o.radio,
                   "alto": o.alto, "tipo": o.tipo} for o in self.objetos]
        for l in self.letreros:
            c = l.centro
            salida.append({"nombre": f"puerta {l.texto}", "etiquetas": l.etiquetas, "x": float(c[0]),
                           "y": float(c[1]), "radio": 0.4, "alto": ALTO_PARED, "tipo": "puerta",
                           "normal": l.normal.tolist()})
        return salida

    def existe(self, objetivo: str) -> bool:
        return any(coincide(objetivo, r["etiquetas"]) for r in self.reconocibles())

    def verdad_objetivo(self, objetivo: str, ancho: int = ANCHO_IMG, alto: int = ALTO_IMG) -> dict:
        """Lo que vería un detector perfecto: si el objetivo está a la vista y dónde.

        Devuelve el candidato visible más cercano como lo daría un VLM: centro
        horizontal x (-1 izquierda .. +1 derecha), ancho relativo y la fila de
        abajo (0 arriba .. 1 abajo), más la distancia real, que sirve para medir.
        """
        candidatos = [r for r in self.reconocibles() if coincide(objetivo, r["etiquetas"])]
        resultado = {"visto": False, "existe": bool(candidatos)}
        if not candidatos:
            return resultado
        origen = self.origen_camara()
        th = self.carro.th
        foco = (ancho / 2) / math.tan(FOV / 2)
        mejor = None
        for r in candidatos:
            dx, dy = r["x"] - origen[0], r["y"] - origen[1]
            dist = math.hypot(dx, dy)
            rumbo = (math.atan2(dy, dx) - th + math.pi) % (2 * math.pi) - math.pi  # + = izquierda
            if r["tipo"] == "puerta":
                n = np.array(r["normal"])
                hacia = -np.array([dx, dy]) / max(dist, 1e-6)
                if float(hacia @ n) < math.cos(math.radians(72)) or dist > 4.5:
                    continue  # se ve muy de lado o muy lejos: el letrero no se alcanza a leer
                # El borde de abajo de la caja del detector es el punto de la puerta más cercano a la
                # cámara (no la distancia perpendicular a la pared, que de lado sale demasiado corta).
                t_pared = np.array([-n[1], n[0]])
                rel = np.array([origen[0] - r["x"], origen[1] - r["y"]])
                s_borde = max(-r["radio"], min(r["radio"], float(rel @ t_pared)))
                cerca = max(float(np.linalg.norm(rel - s_borde * t_pared)), 0.05)
            else:
                if dist > 6.5:
                    continue
                cerca = max(dist - r["radio"], 0.05)
            radio_ang = math.atan2(r["radio"], max(dist, 1e-3))
            if abs(rumbo) - radio_ang * 0.5 > FOV / 2:
                continue
            # ¿Lo tapa una pared u otro objeto?
            d = np.array([[math.cos(th + rumbo), math.sin(th + rumbo)]])
            d_muro, _, _ = self._lanzar_rayos(origen, d, self.muro_a, self.muro_b)
            limite = dist - (r["radio"] if r["tipo"] != "puerta" else 0.02)
            if d_muro[0] < limite - 0.05:
                continue
            tapado = False
            for o in self.objetos:
                if o.tipo == "silla" or (o.nombre == r["nombre"] and abs(o.cx - r["x"]) < 1e-6):
                    continue  # la silla deja ver por debajo y entre las patas
                if o.tipo == "cono":  # redondo: tapa si el rayo pasa cerca de su centro
                    rel = np.array([o.cx, o.cy]) - origen
                    proy = float(d[0] @ rel)
                    if 0.05 < proy < limite - 0.05 and abs(d[0, 0] * rel[1] - d[0, 1] * rel[0]) < o.radio * 0.8:
                        tapado = True
                        break
                    continue
                t, _ = self._impactos(origen, d, o.esquinas, np.roll(o.esquinas, -1, axis=0))
                if np.isfinite(t).any() and t.min() < limite - 0.05:
                    tapado = True
                    break
            if tapado:
                continue
            x = -math.tan(rumbo) / math.tan(FOV / 2)
            z = max(cerca * math.cos(rumbo), 0.05)
            fila = alto / 2 + foco * ALTURA_CAMARA / z
            cand = {"visto": True, "existe": True, "nombre": r["nombre"], "x": max(-1.0, min(1.0, x)),
                    "ancho": min(1.0, 2 * radio_ang / FOV), "abajo": min(1.0, fila / alto),
                    "distancia_real": round(cerca, 3), "rumbo_real": round(rumbo, 3)}
            if mejor is None or cerca < mejor["distancia_real"]:
                mejor = cand
        return mejor or resultado

    def distancia_a_objetivo(self, objetivo: str) -> tuple[float, float] | None:
        """Distancia real (m) de la cámara a la superficie del objetivo más cercano, y su rumbo (+ = izquierda)."""
        origen = self.origen_camara()
        mejor = None
        for r in self.reconocibles():
            if not coincide(objetivo, r["etiquetas"]):
                continue
            dx, dy = r["x"] - origen[0], r["y"] - origen[1]
            dist = math.hypot(dx, dy)
            if r["tipo"] == "puerta":
                d = max(0.0, float(-np.array([dx, dy]) @ np.array(r["normal"])))
                lateral = math.sqrt(max(dist * dist - d * d, 0.0))
                d = d if lateral < 0.5 else dist
            else:
                d = max(0.0, dist - r["radio"])
            rumbo = (math.atan2(dy, dx) - self.carro.th + math.pi) % (2 * math.pi) - math.pi
            if mejor is None or d < mejor[0]:
                mejor = (d, rumbo)
        return mejor

    # ---------------------------------------------------------- panel
    def geometria(self) -> dict:
        def r(arr):
            return np.round(np.asarray(arr, dtype=float), 3).tolist()

        if self.pista is not None:
            return {
                "escenario": self.escenario,
                "interior": r(self.pista.interior),
                "exterior": r(self.pista.exterior),
                "centro": r(self.pista.centro[::3]),
                "salida": r(np.array([self.pista.interior[0], self.pista.exterior[0]])),
                "obstaculos": [r(ob.esquinas) for ob in self.obstaculos],
                "paredes": [], "objetos": [], "puertas": [],
            }
        ancho, alto = self.dimensiones
        return {
            "escenario": self.escenario,
            "exterior": r([[0, 0], [ancho, 0], [ancho, alto], [0, alto]]),
            "interior": [],
            "centro": [],
            "salida": [],
            "obstaculos": [],
            "paredes": [r([a, b]) for a, b, mat, _ in self.paredes if mat == MAT_PARED],
            "puertas": [{"texto": l.texto, "a": r(l.a), "b": r(l.b)} for l in self.letreros],
            "objetos": [{"nombre": o.nombre, "tipo": o.tipo, "color": list(o.color), "esquinas": r(o.esquinas)}
                        for o in self.objetos],
        }

    def estado(self) -> dict:
        c = self.carro
        n = len(self.pista.centro) if self.pista is not None else 1
        return {
            "escenario": self.escenario,
            "semilla": self.semilla,
            "carro": {"x": round(c.x, 3), "y": round(c.y, 3), "th": round(c.th, 3),
                      "v_izq": round(c.v_izq, 3), "v_der": round(c.v_der, 3), "radio": RADIO_CARRO},
            "tiempo": round(self.tiempo, 2),
            "choques": self.choques,
            "chocando": self.chocando,
            "vueltas": self.vueltas,
            "progreso_vuelta": round((self.progreso % n) / n, 3) if self.pista is not None and self.progreso >= 0 else 0.0,
            "sentido_contrario": self.progreso < -5,
            "tiempos_vuelta": self.tiempos_vuelta,
            "largo_pista": round(self.pista.largo, 2) if self.pista is not None else 0.0,
            "rastro": self.rastro[-300:],
            "obstaculos": len(self.obstaculos) if self.pista is not None else
            sum(1 for o in self.objetos if o.tipo == "carton"),
        }
