"""Prueba con Gemini REAL: ¿reconoce en las fotos del salón lo que se le pide?

Toma fotos con la cámara virtual del salón (puertas con letrero BAÑO, SALIDA,
OFICINA; conos de colores; sillas; cajas) desde posiciones al azar y le pregunta
a Gemini por un objetivo, con el mismo prompt y la misma lectura del VLM
(microservicios/vlm/app.py, /buscar). Compara cada respuesta con la verdad del
simulador y escribe un informe sin maquillar en pruebas/resultados/gemini_real.md.

Uso (la clave va en .env, en GEMINI_API_KEY; este guion nunca la muestra):
    python pruebas/gemini_real.py                 # 30 fotos a 160 px de ancho
    python pruebas/gemini_real.py --fotos 40 --ancho 320
    python pruebas/gemini_real.py --sin-red       # revisa el guion con un detector perfecto (no prueba Gemini)

Cada foto es una llamada a Gemini: 30 fotos = 30 llamadas (con pausa entre ellas
para no pasar el límite gratuito por minuto).
"""

from __future__ import annotations

import argparse
import base64
import importlib.util
import io
import math
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from robot_virtual.mundo import Mundo  # noqa: E402

NO_EXISTEN = ["refrigerador", "escalera", "cono morado", "puerta de cocina"]
TOLERANCIA_X = 0.35       # error horizontal aceptable (la imagen va de -1 a +1)


def _cargar_env() -> None:
    """Lee solo las variables de Gemini de .env, sin mostrarlas."""
    ruta = RAIZ / ".env"
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if "=" not in linea or linea.lstrip().startswith("#"):
            continue
        k, v = linea.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k in ("GEMINI_API_KEY", "GEMINI_MODEL") and v and not os.environ.get(k):
            os.environ[k] = v


def _cargar_vlm():
    spec = importlib.util.spec_from_file_location("vlm_app", RAIZ / "microservicios" / "vlm" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["vlm_app"] = mod  # pydantic resuelve las anotaciones buscando el módulo
    spec.loader.exec_module(mod)
    return mod


def _consulta(r: dict) -> str:
    """Cómo pediría una persona ese reconocible: «baño», «cono naranja», «silla»."""
    if r["tipo"] == "puerta":
        return r["nombre"].removeprefix("puerta ").lower()
    return r["nombre"]


def _pose(mundo: Mundo, rng: random.Random, apuntar_a: dict | None) -> bool:
    """Pone el carrito en un lugar libre; si hay objetivo, más o menos mirándolo (±25°) a 0,6-4 m."""
    for _ in range(400):
        if apuntar_a is not None:
            d = rng.uniform(0.6, 4.0)
            if apuntar_a["tipo"] == "puerta":  # desde el frente de la puerta, hasta 60° de lado
                n = math.atan2(apuntar_a["normal"][1], apuntar_a["normal"][0])
                ang = n + math.radians(rng.uniform(-60, 60))
            else:
                ang = rng.uniform(-math.pi, math.pi)
            x, y = apuntar_a["x"] + d * math.cos(ang), apuntar_a["y"] + d * math.sin(ang)
            th = math.atan2(apuntar_a["y"] - y, apuntar_a["x"] - x) + math.radians(rng.uniform(-25, 25))
        else:
            ex = np.array(mundo.geometria()["exterior"])
            x, y = rng.uniform(ex[:, 0].min(), ex[:, 0].max()), rng.uniform(ex[:, 1].min(), ex[:, 1].max())
            th = rng.uniform(-math.pi, math.pi)
        if mundo.distancia_libre(x, y) > 0.25:
            mundo.colocar_carro(x, y, th)
            return True
    return False


def _jpeg(rgb: np.ndarray) -> bytes:
    salida = io.BytesIO()
    Image.fromarray(rgb).save(salida, "JPEG", quality=85)  # igual que robot_virtual/nodo.py
    return salida.getvalue()


def _detector_perfecto(verdad: dict):
    """Para --sin-red: responde como Gemini, pero con la verdad del simulador."""
    def generar_json(prompt, imagen, timeout=8.0):
        if not verdad.get("visto"):
            return {"visto": False, "box_2d": None, "confianza": 0.9, "descripcion": "no lo veo"}
        x0 = (verdad["x"] - verdad["ancho"] / 2 + 1) * 500
        x1 = (verdad["x"] + verdad["ancho"] / 2 + 1) * 500
        return {"visto": True, "box_2d": [300, max(0, x0), verdad["abajo"] * 1000, min(1000, x1)],
                "confianza": 0.9, "descripcion": "detector perfecto"}
    return generar_json


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fotos", type=int, default=30)
    ap.add_argument("--ancho", type=int, default=160, choices=[160, 240, 320])
    ap.add_argument("--semilla", type=int, default=11)
    ap.add_argument("--pausa", type=float, default=4.5, help="segundos entre llamadas a Gemini")
    ap.add_argument("--sin-red", action="store_true", help="revisar el guion con un detector perfecto")
    args = ap.parse_args()

    _cargar_env()
    os.environ["BUSCAR_MOTOR"] = "gemini"
    os.environ.pop("MONGO_URI", None)  # esta prueba no guarda en MongoDB
    if not args.sin_red and not os.environ.get("GEMINI_API_KEY"):
        print("No hay GEMINI_API_KEY en .env: escribe la clave ahí (nunca en el chat) y vuelve a correr.")
        print("Para revisar solo el guion, sin Gemini: python pruebas/gemini_real.py --sin-red")
        return 2
    if args.sin_red:
        os.environ.setdefault("GEMINI_API_KEY", "sin-red")  # nunca se usa: generar_json se reemplaza
    vlm = _cargar_vlm()
    alto = args.ancho * 3 // 4
    rng = random.Random(args.semilla)
    salida = RAIZ / "pruebas" / "resultados"
    fotos_dir = salida / "gemini_real"
    fotos_dir.mkdir(parents=True, exist_ok=True)

    filas, cuenta = [], {"bien_visto": 0, "bien_no_visto": 0, "no_lo_vio": 0, "inventado": 0,
                         "lugar_errado": 0, "sin_respuesta": 0}
    errores_dist = []
    for i in range(args.fotos):
        mundo = Mundo(semilla=1000 + i // 3, escenario="salon")
        recon = mundo.reconocibles()
        tipo = rng.random()
        if tipo < 0.12:   # algo que no existe en el salón
            consulta, apuntar = rng.choice(NO_EXISTEN), None
        elif tipo < 0.27:  # algo que existe, desde una posición cualquiera (puede no estar a la vista)
            r = rng.choice(recon)
            consulta, apuntar = _consulta(r), None
        else:              # algo que existe, mirando más o menos hacia él
            r = rng.choice([x for x in recon if x["tipo"] != "caja"] or recon)
            consulta, apuntar = _consulta(r), r
        if not _pose(mundo, rng, apuntar):
            continue
        rgb = mundo.camara(args.ancho, alto)
        jpeg = _jpeg(rgb)
        verdad = mundo.verdad_objetivo(consulta, args.ancho, alto)

        if args.sin_red:
            vlm.gemini.generar_json = _detector_perfecto(verdad)
        elif i:
            time.sleep(args.pausa)
        res = vlm.buscar(vlm.EntradaBuscar(robot="prueba", imagen_b64=base64.b64encode(jpeg).decode(),
                                           objetivo=consulta))
        usado_gemini = res["motor"].startswith("gemini")
        dijo = bool(res.get("visto"))
        if not usado_gemini:
            juicio = "sin_respuesta"  # Gemini falló o tardó: el VLM cayó al color
        elif verdad["visto"] and dijo:
            ex = abs(res["x"] - verdad["x"])
            juicio = "bien_visto" if ex <= TOLERANCIA_X else "lugar_errado"
            if res.get("distancia_m") is not None:
                errores_dist.append((verdad["distancia_real"], res["distancia_m"]))
        elif verdad["visto"]:
            juicio = "no_lo_vio"
        elif dijo:
            juicio = "inventado"
        else:
            juicio = "bien_no_visto"
        cuenta[juicio] += 1
        nombre_foto = f"{i:03d}_{consulta.replace(' ', '_')}.jpg"
        if juicio not in ("bien_visto", "bien_no_visto"):
            (fotos_dir / nombre_foto).write_bytes(jpeg)
        filas.append((i, consulta, verdad, res, juicio, nombre_foto))
        print(f"{i:3d} «{consulta}»: verdad={'sí' if verdad['visto'] else 'no'} "
              f"{'gemini' if usado_gemini else res['motor']}={'sí' if dijo else 'no'} -> {juicio} ({res['ms']} ms)",
              flush=True)

    n = len(filas)
    con_resp = n - cuenta["sin_respuesta"]
    aciertos = cuenta["bien_visto"] + cuenta["bien_no_visto"]
    modelo = "detector perfecto (--sin-red: NO es Gemini)" if args.sin_red else os.environ.get("GEMINI_MODEL", "?")
    lineas = [
        "# Prueba de reconocimiento con Gemini real", "",
        f"- Modelo: {modelo}",
        f"- Fotos: {n} del salón simulado, a {args.ancho}×{alto} px (semilla {args.semilla}).",
        f"- Respondió Gemini en {con_resp} de {n}; aciertos {aciertos} de {con_resp}"
        + (f" ({100 * aciertos / con_resp:.0f} %)." if con_resp else "."), "",
        "| Resultado | Fotos | Qué significa |", "|---|---|---|",
        f"| Lo vio y dijo bien dónde | {cuenta['bien_visto']} | el carrito puede ir hacia él |",
        f"| No estaba a la vista y dijo que no | {cuenta['bien_no_visto']} | el carrito sigue buscando |",
        f"| Estaba a la vista y no lo vio | {cuenta['no_lo_vio']} | pierde tiempo; gira y vuelve a mirar |",
        f"| Lo vio pero en otro lugar de la foto (error > {TOLERANCIA_X}) | {cuenta['lugar_errado']} | iría hacia el lado equivocado |",
        f"| Dijo que lo veía y no estaba | {cuenta['inventado']} | falso positivo: el carrito lo comprueba antes de decir «llegué» |",
        f"| Gemini no respondió a tiempo | {cuenta['sin_respuesta']} | el carrito sigue esquivando sin buscar |",
    ]
    if errores_dist:
        rel = [abs(e - r) / max(r, 0.1) for r, e in errores_dist]
        lineas += ["", f"Distancia estimada (por el borde de abajo de la caja): error mediano "
                       f"{100 * float(np.median(rel)):.0f} %, máximo {100 * max(rel):.0f} %."]
    lineas += ["", "## Detalle", "", "| # | Pedido | Verdad | Respuesta | Juicio |", "|---|---|---|---|---|"]
    for i, consulta, verdad, res, juicio, foto in filas:
        v = f"sí, x={verdad['x']:+.2f}, {verdad['distancia_real']:.1f} m" if verdad["visto"] else (
            "no (existe, fuera de vista)" if verdad["existe"] else "no existe")
        r = (f"sí, x={res['x']:+.2f}" + (f", {res['distancia_m']:.1f} m" if res.get("distancia_m") is not None else "")
             if res.get("visto") else "no")
        desc = str(res.get("descripcion", "")).replace("|", "/")[:90]
        extra = f" (foto: gemini_real/{foto})" if juicio not in ("bien_visto", "bien_no_visto") else ""
        lineas.append(f"| {i} | «{consulta}» | {v} | {r} — {desc} | {juicio}{extra} |")
    informe = salida / ("gemini_real_sin_red.md" if args.sin_red else "gemini_real.md")
    informe.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print(f"\nInforme: {informe}")
    print(f"Aciertos: {aciertos} de {con_resp} con respuesta; sin respuesta: {cuenta['sin_respuesta']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
