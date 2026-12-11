"""Prueba sin interfaz: el carrito virtual debe dar vueltas al circuito sin chocar.

Junta las mismas piezas que corren en Docker (mundo + firmware emulado +
visión + política del VLA), pero en un solo proceso y con tiempo simulado,
así que tarda segundos y no necesita Docker.

    python pruebas/prueba_vuelta.py [vueltas] [--sin-obstaculos]
"""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "robot_virtual"))

from comun import protocolo as p  # noqa: E402
from comun.politica import Memoria, Mision, decidir  # noqa: E402
from comun.vision import MemoriaPiso, analizar  # noqa: E402
from firmware import FirmwareVirtual  # noqa: E402
from mundo import Mundo  # noqa: E402

DT = 0.01
PERIODO_CONTROL = 0.125   # 8 decisiones por segundo, como el nodo ROS 2
LATENCIA = 0.06           # cámara -> VLA -> tópico -> ESP32


def correr(vueltas_meta: int, obstaculos: bool, limite_s: float = 400.0) -> dict:
    mundo = Mundo()
    mundo.alternar_obstaculos(obstaculos)
    fw = FirmwareVirtual()
    mision, memoria, piso = Mision(activa=True), Memoria(), MemoriaPiso()
    proximo_control, pendiente = 0.0, None
    acciones: dict[str, int] = {}
    t = 0.0
    while t < limite_s and mundo.vueltas < vueltas_meta:
        if t >= proximo_control:
            accion = decidir(analizar(mundo.camara(), piso), mision, memoria)
            acciones[accion["nombre"]] = acciones.get(accion["nombre"], 0) + 1
            pendiente = (t + LATENCIA, p.empaquetar(accion["codigo"], accion["velocidad"]))
            proximo_control += PERIODO_CONTROL
        if pendiente and t >= pendiente[0]:
            fw.recibir(pendiente[1], ahora=t)
            pendiente = None
        fw.tick(ahora=t)
        mundo.paso(DT, *fw.salida_motores())
        t += DT
    return {
        "vueltas": mundo.vueltas,
        "choques": mundo.choques,
        "tiempos_vuelta_s": mundo.tiempos_vuelta,
        "tiempo_s": round(t, 1),
        "acciones": acciones,
        "watchdog_disparos": fw.watchdog_disparos,
    }


if __name__ == "__main__":
    meta = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 2
    con_obstaculos = "--sin-obstaculos" not in sys.argv
    r = correr(meta, con_obstaculos)
    print(r)
    ok = r["vueltas"] >= meta and r["choques"] == 0
    print("RESULTADO:", "PASA" if ok else "FALLA")
    sys.exit(0 if ok else 1)
