"""Visión por computador ligera (sin modelos pesados) para el carrito.

Idea: el piso que está justo delante del carro es "camino". En cada columna de
la imagen se mide cuánto piso se ve antes de topar con algo (borde, caja,
pared). Mucho piso = libre y lejos; poco piso = algo cerca. Funciona con la
cámara virtual y, de forma aproximada, con la del celular sobre un piso
uniforme.

También reconoce colores: cajas naranjas (obstáculos) y bordes azul/rojo. En
la pista, el borde azul debe quedar a la izquierda; si aparece a la derecha, el
carro va en sentido contrario.
"""

from __future__ import annotations

import io
import os

import numpy as np
from PIL import Image

ANCHO_TRABAJO = 160
N_PERFIL = 32



def _numero(nombre: str, defecto: float, minimo: float, maximo: float) -> float:
    try:
        valor = float(os.environ.get(nombre, defecto))
    except ValueError:
        valor = defecto
    return min(max(valor, minimo), maximo)


# Geometría de la cámara. La virtual es exactamente 70° a 9 cm. Con el carrito real
# se ajusta en .env (CAMARA_FOV_GRADOS, CAMARA_ALTURA_M) según la cámara montada:
# celular ~65-75°, cámara de casco o de acción 120-160° (gran angular). Debe ir
# baja, mirando al frente y nivelada.
FOV_GRADOS = _numero("CAMARA_FOV_GRADOS", 70.0, 40.0, 170.0)
ALTURA_CAMARA_M = _numero("CAMARA_ALTURA_M", 0.09, 0.03, 0.30)
MEDIO_ANCHO_CARRO_M = 0.19   # radio del carro + margen de seguridad
# Piso brillante (baldosa): el reflejo de una lámpara es más claro y menos saturado que el piso y no
# tapa nada; con IGNORAR_BRILLOS=1 se cuenta como piso. En el simulador vale 0.
IGNORAR_BRILLOS = bool(_numero("IGNORAR_BRILLOS", 0, 0, 1))
ALCANCE_M = 0.9              # más allá de esto todo cuenta como libre (la niebla y la resolución no dejan ver más)
RUMBOS = np.radians(np.arange(-32, 33, 2.0))  # rumbos candidatos (+ = izquierda)


def cargar_jpeg(datos: bytes) -> np.ndarray:
    img = Image.open(io.BytesIO(datos)).convert("RGB")
    if img.width != ANCHO_TRABAJO:
        alto = max(1, round(img.height * ANCHO_TRABAJO / img.width))
        img = img.resize((ANCHO_TRABAJO, alto), Image.BILINEAR)
    return np.asarray(img)


def _suavizar(v: np.ndarray, k: int) -> np.ndarray:
    pad = np.pad(v, k // 2, mode="edge")
    return np.convolve(pad, np.ones(k) / k, mode="valid")[: len(v)]


def _lado_medio(mascara: np.ndarray, minimo: int) -> float | None:
    """Posición horizontal media de los píxeles marcados (-1 izq .. +1 der)."""
    cols = np.nonzero(mascara)[1]
    if len(cols) < minimo:
        return None
    return float(cols.mean() / (mascara.shape[1] - 1) * 2 - 1)


def _despeje_por_rumbo(filas_libres: np.ndarray, h: int, w: int) -> np.ndarray:
    """Metros que el carro puede avanzar en cada rumbo de RUMBOS sin tocar nada visible."""
    foco = (w / 2) / np.tan(np.radians(FOV_GRADOS) / 2)
    y = h / 2 - filas_libres - 0.5                  # píxeles bajo el horizonte del primer obstáculo
    hay = (filas_libres < h / 2) & (y > 0.5)
    z = foco * ALTURA_CAMARA_M / np.maximum(y, 0.5)  # distancia hacia adelante
    x = z * (w / 2 - (np.arange(w) + 0.5)) / foco   # + = izquierda
    z, x = z[hay], x[hay]
    if len(z) == 0:
        return np.full(len(RUMBOS), ALCANCE_M)
    cos, sen = np.cos(RUMBOS)[:, None], np.sin(RUMBOS)[:, None]
    avance = z * cos + x * sen
    lateral = -z * sen + x * cos
    estorba = (np.abs(lateral) < MEDIO_ANCHO_CARRO_M) & (avance > 0)
    return np.minimum(np.where(estorba, avance, np.inf).min(axis=1), ALCANCE_M)


def _puntos_obstaculo(filas_libres: np.ndarray, h: int, w: int, cada: int = 4) -> list[list[float]]:
    """Dónde empieza lo que no es piso, en metros desde la cámara: [adelante, lateral (+ = izquierda)].

    Una muestra cada `cada` columnas y solo lo que está a menos de ALCANCE_M. La política
    los recuerda unos segundos para no chocar con lo que sale de la imagen por los costados.
    """
    foco = (w / 2) / np.tan(np.radians(FOV_GRADOS) / 2)
    cols = np.arange(cada // 2, w, cada)
    y = h / 2 - filas_libres[cols] - 0.5
    hay = (filas_libres[cols] < h / 2) & (y > 0.5)
    z = foco * ALTURA_CAMARA_M / np.maximum(y, 0.5)
    x = z * (w / 2 - (cols + 0.5)) / foco
    hay &= np.hypot(z, x) <= ALCANCE_M
    return [[round(float(a), 3), round(float(b), 3)] for a, b in zip(z[hay], x[hay])]


def _elegir_rumbo(despeje: np.ndarray, memoria: "MemoriaPiso | None") -> float:
    """Centro del tramo de rumbos más despejado (-1 izquierda .. +1 derecha).

    Si hay varios tramos, se queda con el que contiene el rumbo anterior (así no
    cambia de idea cuadro a cuadro); si no, con el más ancho y más despejado.
    """
    umbral = 0.85 * float(despeje.max())
    ok = despeje >= umbral
    tramos, inicio = [], None
    for i, v in enumerate(list(ok) + [False]):
        if v and inicio is None:
            inicio = i
        elif not v and inicio is not None:
            tramos.append((inicio, i - 1))
            inicio = None
    anterior = memoria.rumbo if memoria is not None else None
    elegido = None
    if anterior is not None:
        elegido = next((t for t in tramos if t[0] <= anterior <= t[1]), None)
    if elegido is None:
        elegido = max(tramos, key=lambda t: (t[1] - t[0], despeje[t[0]:t[1] + 1].mean()))
    centro = (elegido[0] + elegido[1]) / 2
    if memoria is not None:
        memoria.rumbo = int(round(centro))
    rumbo = float(np.interp(centro, np.arange(len(RUMBOS)), RUMBOS))
    return -rumbo / (np.radians(FOV_GRADOS) / 2)


class MemoriaPiso:
    """Recuerda el color del piso entre cuadros.

    Se calibra con la franja de abajo al centro (lo que está justo delante del
    carro) y solo se actualiza si esa franja se parece a lo ya aprendido. Así,
    si el carro queda pegado a un borde, no confunde el borde con el piso.
    """

    def __init__(self) -> None:
        self.color: np.ndarray | None = None
        self.umbral = 30.0
        self.ganancia = 1.0  # exposición automática (ver _exposicion)
        self.rumbo: int | None = None  # índice en RUMBOS del último rumbo elegido
        # Últimas imágenes en 16x12: si se manda avanzar y en medio segundo la escena no cambia, hay atasco.
        self.miniaturas: list[np.ndarray] = []

    def referencia(self, f: np.ndarray) -> tuple[np.ndarray, float]:
        h, w, _ = f.shape
        muestra = f[int(h * 0.9):, int(w * 0.3):int(w * 0.7)].reshape(-1, 3)
        if IGNORAR_BRILLOS:
            # En un piso brillante, lo de justo delante puede ser el reflejo de una lámpara. Si se
            # aprendiera ese gris claro como piso, la baldosa de verdad parecería un obstáculo y lo
            # blanco o gris (una suela, un vaso) parecería piso. Se aprende sin los reflejos; si el
            # centro es todo reflejo, se mira la franja de abajo completa.
            sin = muestra[~_es_reflejo(muestra)]
            if len(sin) < 0.3 * len(muestra):
                ancha = f[int(h * 0.85):, :].reshape(-1, 3)
                sin = ancha[~_es_reflejo(ancha)]
            if len(sin) >= 0.3 * len(muestra):
                muestra = sin
        actual = np.median(muestra, axis=0)
        dispersion = float(np.std(muestra))
        if self.color is None:
            self.color, self.umbral = actual, max(28.0, 3.0 * dispersion)
        elif np.linalg.norm(actual - self.color) < self.umbral and dispersion < 25:
            self.color = 0.9 * self.color + 0.1 * actual
            self.umbral = 0.9 * self.umbral + 0.1 * max(28.0, 3.0 * dispersion)
        return self.color, self.umbral


def _es_reflejo(px: np.ndarray) -> np.ndarray:
    """Píxeles (N, 3) claros y casi grises: reflejo de una lámpara sobre un piso brillante."""
    mx, mn = px.max(axis=-1), px.min(axis=-1)
    return (px.mean(axis=-1) > 120) & ((mx - mn) / np.maximum(mx, 1.0) < 0.18)


BRILLO_REFERENCIA = 200.0  # lo más claro de una foto bien expuesta (percentil 99 del gris)
GANANCIA_MAXIMA = 3.5


def _exposicion(f: np.ndarray, memoria: MemoriaPiso | None) -> np.ndarray:
    """Exposición automática, como la de cualquier cámara: si la foto sale oscura
    (salón con poca luz), se aclara antes de buscar el piso y los colores.

    Con buena luz no cambia nada (lo más claro ya pasa de ~175). La ganancia se suaviza
    entre cuadros para que el color recordado del piso no salte. Muy oscura o sin
    contraste la sigue rechazando la política con el brillo original.
    """
    p99 = float(np.percentile(f.mean(axis=2), 99))
    g = min(GANANCIA_MAXIMA, max(1.0, BRILLO_REFERENCIA / max(p99, 1.0)))
    if memoria is not None:
        memoria.ganancia = 0.7 * memoria.ganancia + 0.3 * g
        g = memoria.ganancia
    if g < 1.15:
        return f
    return np.minimum(f * g, 255.0)


def _brillo_del_piso(f: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """Reflejo de luz sobre el piso: bastante más claro que el piso y con su mismo tono o casi gris."""
    luz = f.mean(axis=2)
    luz_ref = float(np.mean(ref))
    mx, mn = f.max(axis=2), f.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    sat_ref = float((np.max(ref) - np.min(ref)) / max(float(np.max(ref)), 1.0))
    # el reflejo mezcla el color del piso con blanco: el canal dominante sigue siendo el del piso
    mismo_tono = np.argmax(f, axis=2) == int(np.argmax(ref))
    reflejo = (luz > luz_ref * BRILLO_FACTOR) & ((sat < 0.18) | (mismo_tono & (sat <= sat_ref + 0.05)))
    # Un reflejo ancho de lámpara lava el color del piso: queda casi gris y solo un poco más claro.
    reflejo |= (luz > luz_ref * BRILLO_GRIS_FACTOR) & (sat < 0.12)
    # Sombra o zona con menos luz: el mismo color del piso (misma proporción de rojo, verde y azul),
    # solo que más oscuro. Una pared, una pata o un zapato tienen otra proporción y no entran aquí.
    suma = np.maximum(f.sum(axis=2, keepdims=True), 1.0)
    crom = f / suma
    crom_ref = ref / max(float(ref.sum()), 1.0)
    mismo_color = np.linalg.norm(crom - crom_ref, axis=2) < SOMBRA_CROMA
    sombra = mismo_color & (luz > max(25.0, luz_ref * SOMBRA_MINIMA)) & (luz <= luz_ref * BRILLO_FACTOR)
    return reflejo | sombra


BRILLO_FACTOR = 1.35
BRILLO_GRIS_FACTOR = 1.08
SOMBRA_MINIMA = 0.4  # hasta 2,5 veces más oscuro que el piso aprendido
SOMBRA_CROMA = 0.045
# Filas (de 90) que debe medir de alto un objeto más bajo que la cámara para contar; 0 = solo lo que llega al horizonte.
OBSTACULO_BAJO_FILAS = int(_numero("OBSTACULO_BAJO_FILAS", 0, 0, 45))


def _piso_por_columna(f: np.ndarray, umbral: float) -> np.ndarray:
    """Piso con otra luz en cada lado de la imagen (sombra a un lado, reflejo al otro).

    El color aprendido es uno solo, y en una baldosa brillante el lado en sombra sale mucho más
    oscuro y rojo: parecía un obstáculo y el carrito se desviaba hacia el otro lado. Aquí cada
    columna toma como piso el color de su propia parte de abajo (lo que el carrito tiene encima),
    pero solo si ese color es de baldosa rojiza: un zapato, un pantalón, un vaso o una pata
    pegados a la cámara no son rojizos y siguen contando como obstáculo.
    """
    h, w, _ = f.shape
    abajo = np.median(f[int(h * 0.92):], axis=0)  # (w, 3)
    base = np.empty_like(abajo)
    for x in range(w):  # mediana con las columnas vecinas: las juntas de las baldosas no cuentan
        base[x] = np.median(abajo[max(0, x - 4):x + 5], axis=0)
    crom_base = base / np.maximum(base.sum(axis=1, keepdims=True), 1.0)
    rojizo = (crom_base[:, 0] - np.maximum(crom_base[:, 1], crom_base[:, 2]) > 0.04) & (base.mean(axis=1) > 30)
    parecido = np.linalg.norm(f - base[None], axis=2) < umbral
    crom = f / np.maximum(f.sum(axis=2, keepdims=True), 1.0)
    luz, luz_base = f.mean(axis=2), base.mean(axis=1)[None]
    sombra = (np.linalg.norm(crom - crom_base[None], axis=2) < SOMBRA_CROMA) & (luz > luz_base * SOMBRA_MINIMA) & (luz < luz_base * BRILLO_FACTOR)
    return (parecido | sombra) & rojizo[None, :]


def _filas_libres(f: np.ndarray, memoria: MemoriaPiso | None) -> np.ndarray:
    """Por columna, cuántas filas de piso continuo hay desde abajo (h = piso hasta el horizonte)."""
    h = f.shape[0]
    # 1. Color de referencia del piso (recordado entre cuadros).
    memoria = memoria or MemoriaPiso()
    ref, umbral = memoria.referencia(f)
    piso = np.linalg.norm(f - ref, axis=2) < umbral
    if IGNORAR_BRILLOS:
        piso |= _brillo_del_piso(f, ref)
        piso |= _piso_por_columna(f, umbral)

    # 2. En cada columna, desde abajo hacia arriba, ¿cuánto piso continuo hay?
    no_piso = ~piso[::-1]  # fila 0 = parte de abajo de la imagen
    bloque = np.zeros_like(no_piso, dtype=bool)
    bloque[:-2] = no_piso[:-2] & no_piso[1:-1] & no_piso[2:]  # 3 píxeles seguidos = obstáculo real

    # 3. Lo que está en el piso mismo no es un obstáculo. Con la cámara horizontal, todo lo que se
    #    levanta del piso más que la cámara (caja, pared, pata de silla, borde de la pista) sube en la
    #    imagen sin cortarse hasta el horizonte (la mitad de la imagen). Un reflejo de la luz, una junta
    #    entre baldosas, una rendija o una mancha quedan por debajo, con piso encima: esos se ignoran.
    #    Se perdonan huecos de 1 o 2 filas (ruido de la imagen).
    horizonte = h - h // 2  # filas desde abajo hasta el horizonte
    cerrado = no_piso.copy()
    cerrado[1:-1] |= no_piso[:-2] & no_piso[2:]
    cerrado[1:-2] |= no_piso[:-3] & no_piso[3:]
    sube = np.ones_like(no_piso)
    for fila in range(horizonte - 1, -1, -1):
        sube[fila] = cerrado[fila] & sube[fila + 1]
    if OBSTACULO_BAJO_FILAS:
        # Objetos más bajos que la cámara (un vaso, un zapato, una pila): no llegan al horizonte, pero
        # tienen altura. Cuentan si lo que no es piso sigue hacia arriba al menos tantas filas seguidas;
        # una junta o una rendija mide 1 a 3 filas.
        racha = np.zeros_like(no_piso, dtype=np.int16)
        racha[-1] = cerrado[-1]
        for fila in range(no_piso.shape[0] - 2, -1, -1):
            racha[fila] = np.where(cerrado[fila], racha[fila + 1] + 1, 0)
        sube |= racha >= OBSTACULO_BAJO_FILAS
    bloque &= sube
    hay = bloque.any(axis=0)
    return np.where(hay, np.argmax(bloque, axis=0), h)


def rayos_piso(img: np.ndarray, memoria: MemoriaPiso | None = None, columnas: int = 40,
               alcance: float = ALCANCE_M) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Lo que ve la cámara, pasado a metros sobre el piso, para armar el mapa.

    Para `columnas` columnas de la imagen devuelve el ángulo del rayo (radianes,
    + = izquierda), la distancia de piso libre en ese rayo (metros, hasta `alcance`)
    y si al final del rayo hay algo (pared o caja) dentro del alcance.
    """
    h, w, _ = img.shape
    filas = _filas_libres(_exposicion(img.astype(np.float32), None), memoria)
    foco = (w / 2) / np.tan(np.radians(FOV_GRADOS) / 2)
    cols = np.linspace(1, w - 2, columnas).round().astype(int)
    fl = np.minimum(np.minimum(filas[cols - 1], filas[cols]), filas[cols + 1])  # lo más cercano de 3 columnas
    angulo = np.arctan((w / 2 - (cols + 0.5)) / foco)
    y = h / 2 - fl - 0.5
    toca = (fl < h / 2) & (y > 0.5)
    adelante = foco * ALTURA_CAMARA_M / np.maximum(y, 0.5)
    distancia = np.where(toca, adelante / np.cos(angulo), np.inf)
    toca &= distancia <= alcance
    return angulo, np.minimum(distancia, alcance), toca


def analizar(img: np.ndarray, memoria: MemoriaPiso | None = None) -> dict:
    h, w, _ = img.shape
    original = img.astype(np.float32)
    f = _exposicion(original, memoria)
    filas_libres = _filas_libres(f, memoria)
    libre = np.clip(filas_libres / (h * 0.5), 0, 1)  # 1 = piso hasta el horizonte
    libre_s = _suavizar(libre, 9)

    tercio = w // 3
    zonas = {
        "izquierda": round(float(libre_s[:tercio].mean()), 3),
        "centro": round(float(libre_s[tercio:2 * tercio].mean()), 3),
        "derecha": round(float(libre_s[2 * tercio:].mean()), 3),
    }
    orilla = max(2, int(w * 0.12))
    orillas = {  # lo más lateral que alcanza a ver la cámara
        "izquierda": round(float(libre[:orilla].mean()), 3),
        "derecha": round(float(libre[-orilla:].mean()), 3),
    }
    banda = libre[int(w * 0.36):int(w * 0.64)]
    frente = float(np.percentile(banda, 20))

    # 3. Hacia dónde hay camino: se pasa cada columna a metros sobre el piso
    #    (vista de pájaro) y se prueba qué rumbo deja pasar un carro de este ancho.
    columnas = np.arange(w)
    despeje = _despeje_por_rumbo(filas_libres, h, w)
    direccion = _elegir_rumbo(despeje, memoria)

    # 4. Colores.
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    naranja = (r > 170) & (g > 70) & (g < 190) & (b < 90) & (r - b > 110)
    azul = (b > 140) & (b - r > 70) & (b - g > 40)
    rojo = (r > 150) & (r - g > 80) & (r - b > 80) & ~naranja

    pix_naranja = int(naranja.sum())
    obstaculo = None
    if pix_naranja > w * h * 0.004:
        lado = _lado_medio(naranja, 1)
        filas, cols_n = np.nonzero(naranja)
        obstaculo = {
            "lado": "izquierda" if lado < -0.33 else "derecha" if lado > 0.33 else "centro",
            "posicion": round(lado, 2),
            "tamano": round(pix_naranja / (w * h), 3),
            "cerca": bool(filas.max() > h * 0.75),
            "x_min": round(float(np.percentile(cols_n, 3)) / (w - 1), 3),  # 0 izq .. 1 der
            "x_max": round(float(np.percentile(cols_n, 97)) / (w - 1), 3),
        }

    azul_x = _lado_medio(azul, int(w * h * 0.004))
    rojo_x = _lado_medio(rojo, int(w * h * 0.004))
    if azul_x is not None and rojo_x is not None and abs(azul_x - rojo_x) > 0.25:
        sentido = "correcto" if azul_x < rojo_x else "contrario"
    else:
        sentido = "incierto"

    # 5. Calidad de la imagen y movimiento: muy oscura o sin contraste = no se puede confiar en ella;
    #    si se manda avanzar y la escena no cambia, el carro está atascado.
    gris = original.mean(axis=2)
    brillo = float(gris.mean())
    contraste = float(gris.std())
    mini = _miniatura(gris)
    cambio = None
    if memoria is not None:
        memoria.miniaturas = [m for m in memoria.miniaturas if m.shape == mini.shape][-(CUADROS_CAMBIO - 1):]
        if len(memoria.miniaturas) == CUADROS_CAMBIO - 1:
            cambio = float(np.abs(mini - memoria.miniaturas[0]).mean())
        memoria.miniaturas.append(mini)

    perfil = libre_s.reshape(N_PERFIL, -1).mean(axis=1) if w % N_PERFIL == 0 else \
        np.interp(np.linspace(0, w - 1, N_PERFIL), columnas, libre_s)

    resultado = {
        "perfil_libre": [round(float(x), 3) for x in perfil],
        "zonas": zonas,
        "orillas": orillas,
        "libre_frente": round(frente, 3),
        "direccion_sugerida": round(direccion, 3),
        "despeje_frente_m": round(float(despeje[len(RUMBOS) // 2]), 2),
        "obstaculo": obstaculo,
        "borde_azul_x": None if azul_x is None else round(azul_x, 2),
        "borde_rojo_x": None if rojo_x is None else round(rojo_x, 2),
        "sentido": sentido,
        "brillo": round(brillo, 1),
        "contraste": round(contraste, 1),
        "cambio": None if cambio is None else round(cambio, 2),
        "despeje_rumbos": [round(float(d), 2) for d in despeje],
        "puntos_obstaculo": _puntos_obstaculo(filas_libres, h, w),
    }
    resultado["descripcion"] = describir(resultado)
    return resultado


CUADROS_CAMBIO = 5  # se compara con la imagen de 4 cuadros antes (~0,5 s)


def _miniatura(gris: np.ndarray, ancho: int = 16, alto: int = 12) -> np.ndarray:
    h, w = gris.shape
    fh, fw = max(1, h // alto), max(1, w // ancho)
    recorte = gris[: fh * alto, : fw * ancho]
    return recorte.reshape(alto, fh, ancho, fw).mean(axis=(1, 3)) if recorte.shape == (fh * alto, fw * ancho) \
        else gris[:: max(1, h // alto), :: max(1, w // ancho)]


# ---------------------------------------------------------------- objetos de color (respaldo sin internet)

def mascara_color(f: np.ndarray, color: str) -> np.ndarray | None:
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    naranja = (r > 170) & (g > 70) & (g < 190) & (b < 90) & (r - b > 110)
    if color == "naranja":
        return naranja
    if color == "verde":
        return (g > 110) & (g - r > 50) & (g - b > 35)
    if color == "amarillo":
        return (r > 175) & (g > 155) & (b < 100) & (np.abs(r - g) < 70)
    if color == "azul":
        return (b > 140) & (b - r > 70) & (b - g > 40)
    if color == "rojo":
        return (r > 150) & (r - g > 80) & (r - b > 80) & ~naranja
    return None


def buscar_color(img: np.ndarray, color: str, minimo_px: int = 5) -> dict:
    """Busca un objeto de ese color APOYADO EN EL PISO (su parte de abajo bajo el horizonte).

    Así no confunde un cono verde con el letrero verde de SALIDA, que está más
    alto que la cámara. Devuelve visto, x (-1 izq .. +1 der), ancho (0..1) y abajo
    (fila más baja del objeto, 0 arriba .. 1 abajo), en la misma forma que el VLM.
    """
    h, w, _ = img.shape
    mascara = mascara_color(img.astype(np.float32), color)
    if mascara is None:
        return {"visto": False, "disponible": False}
    por_columna = mascara.sum(axis=0)
    hay = por_columna >= 2
    tramos, inicio = [], None
    for i, v in enumerate(list(hay) + [False]):
        if v and inicio is None:
            inicio = i
        elif not v and inicio is not None:
            tramos.append((inicio, i))
            inicio = None
    mejor = None
    for a, b in tramos:
        sub = mascara[:, a:b]
        filas = np.nonzero(sub.any(axis=1))[0]
        if len(filas) == 0 or sub.sum() < minimo_px:
            continue
        abajo = (filas.max() + 1) / h
        if abajo <= 0.5 + 1.5 / h:
            continue  # está por encima del horizonte: no es un objeto en el piso
        if mejor is None or sub.sum() > mejor[2]:
            mejor = (a, b, int(sub.sum()), abajo)
    if mejor is None:
        return {"visto": False, "disponible": True}
    a, b, pixeles, abajo = mejor
    return {"visto": True, "disponible": True, "x": round((a + b) / w - 1, 3), "ancho": round((b - a) / w, 3),
            "abajo": round(float(abajo), 3), "pixeles": pixeles}


def distancia_por_abajo(abajo: float, ancho_img: int = ANCHO_TRABAJO, alto_img: int = 120) -> float | None:
    """Distancia (m) al punto donde el objeto toca el piso, por la fila de su borde de abajo."""
    foco = (ancho_img / 2) / np.tan(np.radians(FOV_GRADOS) / 2)
    filas_bajo_horizonte = abajo * alto_img - alto_img / 2
    if filas_bajo_horizonte < 0.75:
        return None
    return float(foco * ALTURA_CAMARA_M / filas_bajo_horizonte)


def _palabra(valor: float) -> str:
    if valor > 0.55:
        return "libre"
    if valor > 0.3:
        return "con espacio"
    if valor > 0.15:
        return "estrecho"
    return "bloqueado"


def describir(a: dict) -> str:
    z = a["zonas"]
    partes = [f"Al frente: {_palabra(a['libre_frente'])} ({round(a['libre_frente'] * 100)} %)."]
    partes.append(f"Izquierda {_palabra(z['izquierda'])}, derecha {_palabra(z['derecha'])}.")
    ob = a["obstaculo"]
    if ob:
        cerca = "cerca" if ob["cerca"] else "más adelante"
        partes.append(f"Hay una caja naranja a la {ob['lado']} {cerca}." if ob["lado"] != "centro"
                      else f"Hay una caja naranja al centro {cerca}.")
    if a["sentido"] == "contrario":
        partes.append("El borde azul está a la derecha: voy en sentido contrario.")
    elif a["sentido"] == "correcto":
        partes.append("Borde azul a la izquierda: sentido correcto.")
    return " ".join(partes)
