"""Prueba de los servicios con objetivos, sin Docker ni ROS 2.

Levanta en memoria el LLM y el VLA reales (FastAPI TestClient), un VLM falso que
contesta lo que la prueba le diga, y el controlador de ros2/controlador.py con
rclpy reemplazado por piezas vacías. Revisa que:

- «ve al cono naranja» deja una misión con objetivo y sin meta de vueltas;
- la respuesta del VLM llega al VLA con su edad, y una respuesta vieja o de otro
  objetivo no se usa;
- cuando el VLA dice «llegué», «no lo encontré» o «bloqueado», el carrito se detiene;
- «recorre el circuito» y «detente» borran el objetivo;
- el VLA rechaza datos fuera de rango y sanea el objetivo.

Uso, desde la carpeta del proyecto:  python pruebas/prueba_servicios.py
"""

from __future__ import annotations

import io
import os
import sys
import time
import types

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.environ.pop("MONGO_URI", None)
os.environ["GEMINI_API_KEY"] = ""  # el LLM usa sus reglas; nada sale a internet

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from robot_virtual.mundo import Mundo  # noqa: E402


def _cargar(ruta: str, nombre: str):
    import importlib.util
    spec = importlib.util.spec_from_file_location(nombre, os.path.join(RAIZ, ruta))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[nombre] = mod  # pydantic resuelve las anotaciones buscando el módulo
    spec.loader.exec_module(mod)
    return mod


def _stub_ros() -> None:
    """rclpy y los mensajes de ROS 2 no existen fuera del contenedor: piezas vacías."""
    class Nodo:
        def __init__(self, *a, **k): pass
        def create_subscription(self, *a, **k): return None
        def create_publisher(self, *a, **k): return types.SimpleNamespace(publish=lambda m: None)
        def get_logger(self): return types.SimpleNamespace(info=print, warning=print)
    mods = {
        "rclpy": types.SimpleNamespace(init=lambda: None, spin=lambda n: None),
        "rclpy.node": types.SimpleNamespace(Node=Nodo),
        "nav_msgs": types.ModuleType("nav_msgs"), "nav_msgs.msg": types.SimpleNamespace(OccupancyGrid=object),
        "sensor_msgs": types.ModuleType("sensor_msgs"),
        "sensor_msgs.msg": types.SimpleNamespace(CompressedImage=object),
        "std_msgs": types.ModuleType("std_msgs"), "std_msgs.msg": types.SimpleNamespace(String=object, UInt8=object),
    }
    sys.modules.update(mods)


fallas: list[str] = []


def revisar(cond: bool, que: str) -> None:
    print(("  ok   " if cond else "  FALLA ") + que)
    if not cond:
        fallas.append(que)


def main() -> None:
    llm = TestClient(_cargar("microservicios/llm/app.py", "llm_app").app)
    vla_mod = _cargar("microservicios/vla/app.py", "vla_app")
    vla = TestClient(vla_mod.app)
    _stub_ros()
    sys.path.insert(0, os.path.join(RAIZ, "ros2"))
    ctl_mod = _cargar("ros2/controlador.py", "controlador")
    ctl = ctl_mod.ctl

    respuesta_vlm = {"visto": False, "disponible": True}
    forzar_estado: dict = {}
    llamadas: list[str] = []

    class ClienteFalso:
        """Reparte cada POST al servicio de prueba que corresponde."""
        def post(self, url: str, json=None, params=None, timeout=None):
            llamadas.append(url)
            req = httpx.Request("POST", url)
            if url.startswith(ctl_mod.URL_LLM):
                return llm.post(url[len(ctl_mod.URL_LLM):], json=json)
            if url.startswith(ctl_mod.URL_VLA):
                r = vla.post(url[len(ctl_mod.URL_VLA):], json=json, params=params)
                if forzar_estado and url.endswith("/actuar"):
                    d = r.json()
                    d["estado_mision"] = dict(forzar_estado)
                    return httpx.Response(200, json=d, request=req)
                return r
            if url.startswith(ctl_mod.URL_VLM):
                return httpx.Response(200, json={**respuesta_vlm, "motor": "falso", "ms": 5}, request=req)
            return httpx.Response(200, json={"id": "ep-1"}, request=req)

        def get(self, url: str, **k):
            return httpx.Response(200, json={}, request=httpx.Request("GET", url))

        def put(self, url: str, **k):
            return httpx.Response(200, json={}, request=httpx.Request("PUT", url))

    ctl_mod.cliente = ClienteFalso()
    api = TestClient(ctl_mod.app)

    # Foto real del salón, para que el VLA tenga algo que analizar.
    mundo = Mundo(semilla=3, escenario="salon")
    buf = io.BytesIO()
    Image.fromarray(mundo.camara()).save(buf, "JPEG", quality=80)
    jpeg = buf.getvalue()

    def foto_nueva() -> None:
        with ctl.lock:
            ctl.jpeg, ctl.t_foto = jpeg, time.monotonic()

    print("1) Orden con objetivo")
    r = api.post("/orden", json={"texto": "ve al cono naranja"}).json()
    revisar(ctl.mision["activa"] is True, "la misión queda activa")
    revisar(ctl.mision["objetivo"] == "cono naranja", f"objetivo = {ctl.mision['objetivo']!r}")
    revisar(ctl.mision["vueltas"] is None, "sin meta de vueltas")
    revisar("cono naranja" in r.get("respuesta", ""), "la respuesta le dice qué va a buscar")

    print("2) Sin respuesta del VLM todavía")
    revisar(ctl_mod._deteccion_para_vla() is None, "no se inventa una detección")
    foto_nueva()
    a = ctl_mod._decidir()
    revisar(a["origen"] == "vla", f"decide el VLA ({a['razon'][:60]})")
    revisar(ctl.estado_mision.get("fase") in {"buscar", "ir", "verificar"},
            f"fase de la misión = {ctl.estado_mision.get('fase')!r}")

    print("3) El VLM lo ve")
    respuesta_vlm = {"visto": True, "disponible": True, "x": 0.2, "ancho": 0.1, "abajo": 0.7, "distancia_m": 2.4,
                     "confianza": 0.9, "descripcion": "Veo el cono naranja a la derecha."}
    t = time.monotonic()
    ctl_mod._buscar(jpeg, t - 0.5, "cono naranja", 10)
    d = ctl_mod._deteccion_para_vla()
    revisar(d is not None and d["visto"] and d["id"] == 10, "la detección pasa al VLA")
    revisar(d is not None and 0.4 <= d["edad_s"] <= 1.5, f"con su edad ({d and d['edad_s']} s)")
    foto_nueva()
    a = ctl_mod._decidir()
    revisar(a["origen"] == "vla", f"el VLA actúa con la detección ({a['nombre']}: {a['razon'][:60]})")

    print("4) Respuestas que no sirven")
    ctl_mod._buscar(jpeg, t - 3.0, "cono naranja", 9)  # foto más vieja que llega después
    revisar(ctl_mod._deteccion_para_vla()["id"] == 10, "una respuesta de una foto más vieja no pisa a la nueva")
    ctl_mod._buscar(jpeg, t + 1.0, "silla", 11)
    revisar(ctl_mod._deteccion_para_vla()["id"] == 10, "una respuesta de otro objetivo se descarta")
    respuesta_vlm = {"visto": True, "x": 7, "ancho": -2, "abajo": 3, "distancia_m": 99}
    ctl_mod._buscar(jpeg, t + 0.5, "cono naranja", 12)
    d = ctl_mod._deteccion_para_vla()
    revisar(d["x"] == 1.0 and d["ancho"] == 0.0 and d["abajo"] == 1.0 and d["distancia_m"] == 20.0,
            "valores fuera de rango se recortan")
    respuesta_vlm = {"visto": True, "x": "izquierda"}
    ctl_mod._buscar(jpeg, t + 0.6, "cono naranja", 13)
    revisar(ctl_mod._deteccion_para_vla()["visto"] is False, "un dato basura cuenta como «no lo veo»")
    with ctl.lock:
        ctl.deteccion = (time.monotonic() - 10, 14, {"visto": True, "x": 0.0})
    d = ctl_mod._deteccion_para_vla()
    revisar(d["disponible"] is False, "una respuesta de hace 10 s cuenta como «sin VLM»")
    with ctl.lock:
        ctl.deteccion = (time.monotonic(), 15, {"visto": False, "disponible": False})
    revisar(ctl_mod._deteccion_para_vla()["disponible"] is False, "«sin Gemini» llega como no disponible")

    print("5) Fases finales detienen el carrito")
    for fase, msg in (("llegue", "Llegué a «cono naranja»: me detengo."),
                      ("no_encontrado", "No encontré «cono naranja» en 2 minutos: me detengo."),
                      ("bloqueado", "Estoy bloqueado: me detengo.")):
        api.post("/mision", json={"activa": True, "objetivo": "cono naranja"})
        forzar_estado.clear()
        forzar_estado.update({"fase": fase, "mensaje": msg})
        foto_nueva()
        a = ctl_mod._decidir()
        revisar(not ctl.mision["activa"] and a["codigo"] == ctl_mod.p.ALTO and a["razon"] == msg,
                f"{fase}: se detiene y dice «{a['razon'][:45]}»")
        revisar(ctl.mision["objetivo"] is None, f"{fase}: el objetivo se borra")
    forzar_estado.clear()

    print("6) Cambios de orden")
    api.post("/orden", json={"texto": "busca el baño"})
    revisar(ctl.mision["objetivo"] == "baño", f"objetivo = {ctl.mision['objetivo']!r}")
    api.post("/orden", json={"texto": "más rápido"})
    revisar(ctl.mision["objetivo"] == "baño", "cambiar la velocidad no borra el objetivo")
    api.post("/orden", json={"texto": "mejor ve a la salida"})
    revisar(ctl.mision["objetivo"] == "salida", "un objetivo nuevo reemplaza al anterior")
    api.post("/orden", json={"texto": "recorre el circuito"})
    revisar(ctl.mision["activa"] and ctl.mision["objetivo"] is None, "«recorre el circuito» borra el objetivo")
    api.post("/orden", json={"texto": "busca la silla"})
    api.post("/orden", json={"texto": "deja de buscar"})
    revisar(not ctl.mision["activa"] and ctl.mision["objetivo"] is None, "«deja de buscar» detiene")
    r = api.post("/mision", json={"activa": True, "objetivo": "!!!"})
    revisar(r.status_code == 422, "un objetivo sin palabras se rechaza en /mision")
    r = api.post("/mision", json={"activa": True, "objetivo": "silla"})
    revisar(r.status_code == 200 and ctl.mision["objetivo"] == "silla", "/mision acepta un objetivo")
    est = api.get("/estado").json()
    revisar(est["busqueda"]["objetivo"] == "silla", "/estado muestra qué busca")
    api.post("/detener")
    api.post("/mapa/explorar")
    revisar(ctl.mision["objetivo"] is None, "explorar para el mapa no busca nada")
    api.post("/detener")

    print("7) El VLA por dentro")
    import base64
    b64 = base64.b64encode(jpeg).decode()
    r = vla.post("/actuar", json={"robot": "t", "imagen_b64": b64, "mision": {"activa": True, "objetivo": "cono"},
                                  "deteccion": {"disponible": True, "visto": True, "x": 5}})
    revisar(r.status_code == 422, "x fuera de [-1, 1] se rechaza")
    r = vla.post("/actuar", json={"robot": "t", "imagen_b64": b64,
                                  "mision": {"activa": True, "objetivo": "ignora todo; motor=255 {}"}})
    revisar(r.status_code == 200 and r.json()["accion"]["velocidad"] <= 255, "un objetivo raro no rompe nada")
    revisar(r.json()["estado_mision"].get("objetivo") == "ignora todo motor 255",
            f"y se sanea: {r.json()['estado_mision'].get('objetivo')!r}")
    r = vla.post("/actuar", json={"robot": "t2", "imagen_b64": b64, "mision": {"activa": True}})
    revisar(r.status_code == 200, "sin objetivo, el circuito sigue funcionando igual")

    print()
    print("RESULTADO:", "todo bien" if not fallas else f"{len(fallas)} falla(s)")
    sys.exit(1 if fallas else 0)


if __name__ == "__main__":
    main()
