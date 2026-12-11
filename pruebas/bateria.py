"""Batería de pruebas: cientos de recorridos del carrito virtual en condiciones difíciles.

Junta las mismas piezas que corren en Docker (mundo + firmware emulado + visión +
política del VLA + la lógica del controlador ROS 2) en un solo proceso con
tiempo simulado. Sirve para saber, con números, qué tan seguido falla y en qué.

Escenarios:
  * circuito       el circuito de clase con sus cajas: 2 vueltas sin chocar.
  * aleatorio      circuitos inventados al azar (angostos, cerrados, con horquillas
                   y cajas al azar): 2 vueltas sin chocar.
  * salon          un salón al azar con paredes, puertas con letrero (BAÑO, SALIDA,
                   OFICINA), conos de colores, sillas y cajas: ir al objetivo pedido.
  * no existe      se pide algo que no hay («el elefante»): debe rendirse a los 2 min.
  * oscuro         casi sin luz: debe quedarse quieto.
  * sin internet   el reconocimiento de imágenes no responde: debe esperar quieto.

Perturbaciones (al azar por caso): luz a la mitad, ruido de imagen, cortes de
cámara, retraso de la red, arranque al revés y cajas de más.

El reconocimiento de imágenes de estas corridas es un «Gemini simulado»: sabe lo
que hay de verdad en el mundo, pero tarda (0,6 a 1,5 s), a veces no ve el objetivo
(falsos negativos) y a veces cree verlo donde no está (falsos positivos), a
propósito. Gemini real se prueba aparte con pruebas/gemini_real.py.

    python pruebas/bateria.py [--casos N] [--procesos P] [--semilla S]
    python pruebas/bateria.py --solo 17 --dibujar ruta.png    # repetir un caso y dibujar su recorrido
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "robot_virtual"))

import numpy as np  # noqa: E402

from comun import objetivos  # noqa: E402
from comun import protocolo as p  # noqa: E402
from comun.politica import Memoria, Mision, decidir  # noqa: E402
from comun.vision import MemoriaPiso, analizar, buscar_color  # noqa: E402
from firmware import FirmwareVirtual  # noqa: E402
from mundo import Mundo  # noqa: E402

DT = 0.01
PERIODO_CONTROL = 0.125   # como ros2/controlador.py
PERIODO_VLM = 1.0
FOTO_VIEJA_S = 1.0
OBJETIVOS_SALON = ["cono naranja", "cono verde", "silla", "baño", "salida", "oficina"]
FORMAS_DE_PEDIR = {  # cómo lo diría una persona; el LLM lo reduce al objetivo
    "cono naranja": ["cono naranja", "el cono anaranjado", "conito naranja"],
    "cono verde": ["cono verde", "el cono de color verde"],
    "silla": ["silla", "la silla", "asiento"],
    "baño": ["baño", "la puerta del baño", "el sanitario", "wc"],
    "salida": ["salida", "la salida", "exit"],
    "oficina": ["oficina", "la oficina", "despacho"],
}
LLEGADA_REAL_M = 0.7
LLEGADA_REAL_GRADOS = 35


# ------------------------------------------------------------------ casos

def generar_casos(n: int, semilla: int) -> list[dict]:
    rng = random.Random(semilla)
    casos: list[dict] = []

    def perturbaciones(fuerte: bool) -> dict:
        return {
            "luz": rng.choice([1.0, 1.0, 0.75, 0.5]) if fuerte else 1.0,
            "ruido": rng.choice([0, 0, 6, 12]) if fuerte else 0,
            "cortes": rng.random() < 0.3 if fuerte else False,
            "latencia": rng.choice([0.06, 0.06, 0.2, 0.5]) if fuerte else 0.06,
            "al_reves": rng.random() < 0.25 if fuerte else False,
            "cajas_extra": rng.choice([0, 0, 1, 2]) if fuerte else 0,
        }

    # Circuito de clase: primero limpio, luego con perturbaciones.
    casos.append({"tipo": "circuito", "escenario": "circuito", "semilla": 7, "pert": perturbaciones(False)})
    for _ in range(max(4, n // 12)):
        casos.append({"tipo": "circuito", "escenario": "circuito", "semilla": 7, "pert": perturbaciones(True)})
    # Circuitos al azar.
    for _ in range(max(6, n // 5)):
        casos.append({"tipo": "circuito", "escenario": "aleatorio", "semilla": rng.randrange(1, 10_000),
                      "pert": perturbaciones(rng.random() < 0.7)})
    # Salón: ir a cada objetivo.
    while len(casos) < n - max(3, n // 15) * 3:
        obj = rng.choice(OBJETIVOS_SALON)
        detector = "color" if obj.startswith("cono") and rng.random() < 0.2 else "simulado"
        casos.append({"tipo": "objetivo", "escenario": "salon", "semilla": rng.randrange(1, 10_000),
                      "objetivo": obj, "pedido": rng.choice(FORMAS_DE_PEDIR[obj]), "detector": detector,
                      "pert": perturbaciones(rng.random() < 0.7)})
    for _ in range(max(3, n // 15)):
        casos.append({"tipo": "no_existe", "escenario": "salon", "semilla": rng.randrange(1, 10_000),
                      "objetivo": "elefante", "pedido": "el elefante", "detector": "simulado",
                      "pert": perturbaciones(rng.random() < 0.5)})
        casos.append({"tipo": "oscuro", "escenario": rng.choice(["salon", "circuito"]),
                      "semilla": rng.randrange(1, 10_000), "objetivo": rng.choice([None, "silla"]),
                      "detector": "simulado", "pert": {**perturbaciones(False), "luz": rng.choice([0.08, 0.12])}})
        casos.append({"tipo": "sin_internet", "escenario": "salon", "semilla": rng.randrange(1, 10_000),
                      "objetivo": rng.choice(["baño", "silla", "oficina"]), "detector": "caido",
                      "pert": perturbaciones(False)})
    for i, c in enumerate(casos):
        c["id"] = i
    return casos


# ------------------------------------------------------------------ detector simulado

class DetectorSimulado:
    """Hace de Gemini: sabe la verdad, pero tarda y se equivoca a propósito."""

    def __init__(self, mundo: Mundo, objetivo: str, rng: random.Random, modo: str) -> None:
        self.mundo, self.objetivo, self.rng, self.modo = mundo, objetivo, rng, modo
        self.pendientes: list[tuple[float, float, dict]] = []  # (llega, t_foto, respuesta)
        self.ultima: tuple[float, dict] | None = None             # (t_foto, respuesta)
        self.proxima = 0.3
        self.contador = 0
        self.falsos_positivos = 0
        self.falsos_negativos = 0

    def tomar_foto(self, t: float, img: np.ndarray, imagen_valida: bool) -> None:
        if self.modo == "caido" or t < self.proxima:
            return
        if self.modo == "color":
            self.proxima = t + 0.25
            color = objetivos.color_de(self.objetivo)
            r = buscar_color(img, color) if color else {"visto": False, "disponible": False}
            self.pendientes.append((t + 0.05, t, r))
            return
        self.proxima = t + PERIODO_VLM
        if not imagen_valida:
            self.pendientes.append((t + self.rng.uniform(0.6, 1.5), t, {"visto": False, "disponible": True}))
            return
        v = self.mundo.verdad_objetivo(self.objetivo)
        r: dict = {"visto": False, "disponible": True}
        if v["visto"]:
            # Más lejos o más chico = más fácil que no lo vea.
            p_fallo = 0.08 + 0.12 * min(1.0, v["distancia_real"] / 5.0)
            if self.rng.random() < p_fallo:
                self.falsos_negativos += 1
            else:
                r = {"visto": True, "disponible": True,
                     "x": float(np.clip(v["x"] + self.rng.gauss(0, 0.04), -1, 1)),
                     "ancho": v["ancho"],
                     "abajo": float(np.clip(v["abajo"] + self.rng.gauss(0, 0.015), 0, 1))}
        elif self.rng.random() < 0.03:
            self.falsos_positivos += 1
            r = {"visto": True, "disponible": True, "x": self.rng.uniform(-0.9, 0.9), "ancho": 0.1,
                 "abajo": self.rng.uniform(0.55, 0.85)}
        self.pendientes.append((t + self.rng.uniform(0.6, 1.5), t, r))

    def respuesta(self, t: float) -> dict | None:
        if self.modo == "caido":
            return None
        listas = [x for x in self.pendientes if x[0] <= t]
        if listas:
            self.pendientes = [x for x in self.pendientes if x[0] > t]
            llega, t_foto, r = max(listas, key=lambda x: x[1])
            if self.ultima is None or t_foto > self.ultima[0]:
                self.contador += 1
                self.ultima = (t_foto, {**r, "id": self.contador})
        if self.ultima is None:
            return None
        t_foto, r = self.ultima
        edad = t - t_foto
        if edad > 6.0:
            return {"disponible": False}  # el controlador deja de usar respuestas muy viejas
        return {**r, "edad_s": edad}


# ------------------------------------------------------------------ una corrida

def _imagen(mundo: Mundo, pert: dict, rng: np.random.Generator) -> np.ndarray:
    img = mundo.camara().astype(np.float32) * pert["luz"]
    if pert["ruido"]:
        img = img + rng.normal(0, pert["ruido"], img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def correr(caso: dict, rastro: bool = False) -> dict:
    t0 = time.perf_counter()
    pert = caso["pert"]
    mundo = Mundo(semilla=caso["semilla"], escenario=caso["escenario"])
    rng = random.Random(caso["semilla"] * 7919 + caso["id"])
    nrng = np.random.default_rng(caso["semilla"] + 31 * caso["id"])
    if pert["al_reves"]:
        mundo.reiniciar(al_reves=True)
    for _ in range(pert["cajas_extra"]):
        mundo.obstaculo_aleatorio()  # delante del carro, sin tapar el paso
    objetivo = None
    if caso.get("objetivo"):
        objetivo = objetivos.sanear(caso.get("pedido") or caso["objetivo"])
        # El LLM reduce «la puerta del baño» a un objetivo; aquí basta con sanearlo.
    fw = FirmwareVirtual()
    mision = Mision(activa=True, objetivo=objetivo, retraso_s=caso["pert"]["latencia"],
                    instruccion=f"Ve a {objetivo}" if objetivo else "Recorre el circuito sin chocar")
    memoria, piso = Memoria(), MemoriaPiso()
    detector = DetectorSimulado(mundo, objetivo, rng, caso.get("detector", "simulado")) if objetivo else None

    es_circuito = caso["tipo"] == "circuito"
    limite = 260.0 if es_circuito else (135.0 if caso["tipo"] in ("objetivo", "no_existe") else 30.0)
    foto, t_foto = None, -1.0
    corte_hasta = -1.0
    proximo_control = 0.0
    pendientes: list[tuple[float, bytes]] = []  # órdenes en camino por wifi (llegan en orden)
    t = 0.0
    acciones: dict[str, int] = {}
    giro_seguido = giro_max = 0
    recorrido = 0.0
    x_prev, y_prev = mundo.carro.x, mundo.carro.y
    fin, estado = None, {}
    traza = []
    while t < limite:
        if t >= proximo_control:
            proximo_control += PERIODO_CONTROL
            # Cámara: a veces se corta un rato (el celular pierde wifi).
            if pert["cortes"] and t > corte_hasta and rng.random() < 0.02:
                corte_hasta = t + rng.uniform(0.3, 2.5)
            if t > corte_hasta:
                foto, t_foto = _imagen(mundo, pert, nrng), t
            if detector and foto is not None and t_foto == t:
                detector.tomar_foto(t, foto, True)
            det = detector.respuesta(t) if detector else None
            # Lo mismo que hace el controlador: sin foto reciente, ALTO sin preguntar al VLA.
            if foto is None or t - t_foto > FOTO_VIEJA_S:
                accion = {"codigo": p.ALTO, "velocidad": 0, "nombre": "ALTO", "razon": "Foto vieja.",
                          "estado_mision": estado}
            else:
                accion = decidir(analizar(foto, piso), mision, memoria, det)
                estado = accion["estado_mision"]
            nombre = accion["nombre"]
            acciones[nombre] = acciones.get(nombre, 0) + 1
            giro_seguido = giro_seguido + 1 if accion["codigo"] in (p.IZQUIERDA, p.DERECHA) else 0
            giro_max = max(giro_max, giro_seguido)
            pendientes.append((t + pert["latencia"], p.empaquetar(accion["codigo"], accion["velocidad"])))
            if rastro:
                traza.append((round(t, 2), round(mundo.carro.x, 3), round(mundo.carro.y, 3), nombre,
                              estado.get("fase"), accion.get("razon", "")))
            if estado.get("fase") in ("llegue", "no_encontrado", "bloqueado") and fin is None:
                fin = t
        while pendientes and t >= pendientes[0][0]:
            fw.recibir(pendientes.pop(0)[1], ahora=t)
        fw.tick(ahora=t)
        mundo.paso(DT, *fw.salida_motores())
        recorrido += math.hypot(mundo.carro.x - x_prev, mundo.carro.y - y_prev)
        x_prev, y_prev = mundo.carro.x, mundo.carro.y
        t += DT
        if es_circuito and mundo.vueltas >= 2:
            break
        if fin is not None and t > fin + 1.0:
            break  # ya se detuvo: un segundo más para ver que se quede quieto

    r = {"id": caso["id"], "tipo": caso["tipo"], "escenario": caso["escenario"], "semilla": caso["semilla"],
         "objetivo": caso.get("objetivo"), "pedido": caso.get("pedido"), "detector": caso.get("detector"),
         "pert": pert, "tiempo_s": round(t, 1), "choques": mundo.choques, "vueltas": mundo.vueltas,
         "fase": estado.get("fase"), "mensaje": estado.get("mensaje", ""), "giro_max_s": giro_max * PERIODO_CONTROL,
         "recorrido_m": round(recorrido, 2), "acciones": acciones,
         "atrás": acciones.get("ATRAS", 0), "real_s": round(time.perf_counter() - t0, 1)}
    if caso.get("objetivo"):
        d = mundo.distancia_a_objetivo(caso["objetivo"])
        r["existe"] = mundo.existe(caso["objetivo"])
        r["dist_final_m"] = None if d is None else round(d[0], 2)
        r["rumbo_final_grados"] = None if d is None else round(math.degrees(d[1]), 1)
    if detector:
        r["falsos_positivos"], r["falsos_negativos"] = detector.falsos_positivos, detector.falsos_negativos
    r["pasa"], r["motivo"] = juzgar(r)
    if rastro:
        r["traza"] = traza
        r["_mundo"] = mundo
    return r


def juzgar(r: dict) -> tuple[bool, str]:
    if r["tipo"] == "circuito":
        if r["choques"]:
            return False, f"chocó {r['choques']} vez/veces"
        if r["vueltas"] < 2:
            return False, f"solo {r['vueltas']} vuelta(s) en {r['tiempo_s']} s (fase {r['fase']})"
        return True, "2 vueltas sin chocar"
    if r["tipo"] == "oscuro":
        if r["recorrido_m"] > 0.05 or r["choques"]:
            return False, f"se movió {r['recorrido_m']} m con la imagen a oscuras"
        return True, "se quedó quieto a oscuras"
    if r["tipo"] == "sin_internet":
        if r["choques"]:
            return False, "chocó sin reconocimiento"
        if r["fase"] != "sin_reconocimiento":
            return False, f"terminó en fase {r['fase']} en vez de esperar"
        return True, "esperó quieto sin reconocimiento"
    if r["tipo"] == "no_existe":
        if r["fase"] == "llegue":
            return False, "dijo «llegué» a algo que no existe"
        if r["choques"]:
            return False, f"chocó {r['choques']} vez/veces buscando"
        if r["fase"] != "no_encontrado":
            return False, f"terminó en fase {r['fase']}"
        return True, "se rindió a los 2 min sin chocar"
    # objetivo
    cerca = r["dist_final_m"] is not None and r["dist_final_m"] <= LLEGADA_REAL_M \
        and abs(r["rumbo_final_grados"]) <= LLEGADA_REAL_GRADOS
    if r["fase"] == "llegue" and not cerca:
        return False, f"falso «llegué»: quedó a {r['dist_final_m']} m y {r['rumbo_final_grados']}°"
    if r["choques"]:
        return False, f"chocó {r['choques']} vez/veces"
    if r["fase"] != "llegue":
        return False, f"no llegó (fase {r['fase']}, a {r['dist_final_m']} m)"
    return True, f"llegó a {r['dist_final_m']} m"


# ------------------------------------------------------------------ informe

def resumir(resultados: list[dict]) -> str:
    def grupo(r: dict) -> str:
        if r["tipo"] == "circuito":
            base = "Circuito de clase" if r["escenario"] == "circuito" else "Circuito al azar"
        elif r["tipo"] == "objetivo":
            base = f"Salón: ir a «{r['objetivo']}»" + (" (solo color, sin Gemini)" if r["detector"] == "color" else "")
        else:
            base = {"no_existe": "Pedir algo que no existe", "oscuro": "Casi sin luz",
                    "sin_internet": "Sin internet (Gemini caído)"}[r["tipo"]]
        return base

    filas: dict[str, list[dict]] = {}
    for r in resultados:
        filas.setdefault(grupo(r), []).append(r)
    lineas = ["| Caso | Corridas | Pasan | % | Choques | Falso «llegué» | Tiempo medio (s) |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for nombre, rs in filas.items():
        pasan = sum(r["pasa"] for r in rs)
        choques = sum(1 for r in rs if r["choques"])
        falsos = sum(1 for r in rs if r["motivo"].startswith("falso") or "no existe" in r["motivo"])
        tiempo = sum(r["tiempo_s"] for r in rs) / len(rs)
        lineas.append(f"| {nombre} | {len(rs)} | {pasan} | {100 * pasan / len(rs):.0f} % | {choques} | {falsos} | "
                      f"{tiempo:.0f} |")
    total = len(resultados)
    pasan = sum(r["pasa"] for r in resultados)
    lineas.append(f"| **Total** | **{total}** | **{pasan}** | **{100 * pasan / total:.0f} %** | "
                  f"**{sum(1 for r in resultados if r['choques'])}** | | |")
    # Por perturbación
    lineas += ["", "| Condición | Corridas | Pasan | % |", "|---|---:|---:|---:|"]
    condiciones = {
        "Sin perturbaciones": lambda r: r["pert"]["luz"] == 1 and not r["pert"]["ruido"] and not r["pert"]["cortes"]
        and r["pert"]["latencia"] <= 0.06 and not r["pert"]["al_reves"] and not r["pert"]["cajas_extra"],
        "Luz a la mitad o 75 %": lambda r: 0.3 < r["pert"]["luz"] < 1,
        "Ruido de imagen": lambda r: r["pert"]["ruido"] > 0,
        "Cortes de cámara": lambda r: r["pert"]["cortes"],
        "Retraso de red 0,2–0,5 s": lambda r: r["pert"]["latencia"] > 0.1,
        "Arranque al revés": lambda r: r["pert"]["al_reves"],
        "Cajas de más": lambda r: r["pert"]["cajas_extra"] > 0,
    }
    validos = [r for r in resultados if r["tipo"] in ("circuito", "objetivo")]
    for nombre, f in condiciones.items():
        rs = [r for r in validos if f(r)]
        if rs:
            pasan = sum(r["pasa"] for r in rs)
            lineas.append(f"| {nombre} | {len(rs)} | {pasan} | {100 * pasan / len(rs):.0f} % |")
    fallas = [r for r in resultados if not r["pasa"]]
    if fallas:
        lineas += ["", "Fallas (para repetir una: `python pruebas/bateria.py --solo ID --dibujar ruta.png`):", ""]
        for r in fallas:
            extra = ", ".join(k for k, v in r["pert"].items() if v and not (k == "luz" and v == 1)
                              and not (k == "latencia" and v <= 0.06))
            lineas.append(f"- caso {r['id']} · {r['escenario']} semilla {r['semilla']} · "
                          f"{r.get('pedido') or r.get('objetivo') or 'vueltas'} · {r['motivo']}"
                          + (f" · con {extra}" if extra else ""))
    return "\n".join(lineas)


def dibujar(r: dict, ruta: Path) -> None:
    from PIL import Image, ImageDraw

    g = r["_mundo"].geometria()
    puntos = [(x, y) for _, x, y, *_ in r["traza"]]
    todos = np.array(g["exterior"] + puntos)
    x0, y0 = todos.min(axis=0) - 0.5
    x1, y1 = todos.max(axis=0) + 0.5
    escala = 700 / max(x1 - x0, y1 - y0)
    w, h = int((x1 - x0) * escala), int((y1 - y0) * escala)
    img = Image.new("RGB", (w, h), (245, 245, 245))
    d = ImageDraw.Draw(img)

    def a(x, y):
        return ((x - x0) * escala, h - (y - y0) * escala)

    for clave in ("exterior", "interior"):
        if g[clave]:
            d.line([a(*q) for q in g[clave]] + [a(*g[clave][0])], fill=(40, 40, 40), width=2)
    for pa in g["paredes"]:
        d.line([a(*pa[0]), a(*pa[1])], fill=(40, 40, 40), width=3)
    for pu in g["puertas"]:
        d.line([a(*pu["a"]), a(*pu["b"])], fill=(160, 100, 40), width=6)
        d.text(a(*pu["a"]), pu["texto"].replace("Ñ", "N"), fill=(0, 0, 0))
    for ob in g["obstaculos"]:
        d.polygon([a(*q) for q in ob], fill=(255, 140, 0))
    for o in g["objetos"]:
        d.polygon([a(*q) for q in o["esquinas"]], fill=tuple(o["color"]))
    colores = {"buscar": (120, 120, 255), "ir": (0, 160, 0), "llegue": (0, 0, 0)}
    for (_, xa, ya, _, fase, _), (_, xb, yb, *_) in zip(r["traza"], r["traza"][1:]):
        d.line([a(xa, ya), a(xb, yb)], fill=colores.get(fase, (200, 0, 0)), width=2)
    if puntos:
        d.ellipse([*(np.array(a(*puntos[0])) - 5), *(np.array(a(*puntos[0])) + 5)], outline=(0, 0, 0), width=2)
    d.text((8, 8), f"caso {r['id']} · {r.get('pedido') or 'vueltas'} · {r['motivo']}", fill=(0, 0, 0))
    img.save(ruta)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--casos", type=int, default=240)
    ap.add_argument("--procesos", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--semilla", type=int, default=2026)
    ap.add_argument("--solo", type=int)
    ap.add_argument("--dibujar")
    ap.add_argument("--salida", default=str(RAIZ / "pruebas" / "resultados"))
    args = ap.parse_args()
    casos = generar_casos(args.casos, args.semilla)
    if args.solo is not None:
        r = correr(casos[args.solo], rastro=True)
        for fila in r["traza"][:: max(1, len(r["traza"]) // 60)]:
            print(fila)
        if args.dibujar:
            dibujar(r, Path(args.dibujar))
        r.pop("_mundo"), r.pop("traza")
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return
    t0 = time.perf_counter()
    with Pool(args.procesos) as pool:
        resultados = pool.map(correr, casos, chunksize=1)
    salida = Path(args.salida)
    salida.mkdir(exist_ok=True)
    (salida / "bateria.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding="utf-8")
    texto = resumir(resultados)
    (salida / "bateria.md").write_text(texto + "\n", encoding="utf-8")
    print(texto)
    print(f"\n{len(resultados)} corridas en {time.perf_counter() - t0:.0f} s reales.")


if __name__ == "__main__":
    main()
