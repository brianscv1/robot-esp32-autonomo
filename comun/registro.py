"""Registro de inferencias en MongoDB, sin frenar al robot.

Cada microservicio (LLM, VLM, VLA) guarda lo que decidió para que el backend
de Spring Boot lo muestre después. Se escribe en un hilo aparte: si MongoDB
está caído o lento, el servicio sigue respondiendo y solo se pierden registros.
"""

from __future__ import annotations

import logging
import os
import queue
import threading
from datetime import datetime, timezone

log = logging.getLogger("registro")

_cola: "queue.Queue[tuple[str, dict]]" = queue.Queue(maxsize=2000)
_hilo: threading.Thread | None = None


def _trabajar(uri: str, base: str) -> None:
    from pymongo import MongoClient

    cliente = MongoClient(uri, serverSelectionTimeoutMS=2000)
    avisado = False
    while True:
        coleccion, doc = _cola.get()
        try:
            cliente[base][coleccion].insert_one(doc)
            avisado = False
        except Exception as e:  # noqa: BLE001 - el registro nunca debe tumbar el servicio
            if not avisado:
                log.warning("No pude guardar en MongoDB (%s). Sigo sin registrar.", e)
                avisado = True


def registrar(coleccion: str, doc: dict) -> None:
    """Encola un documento; lo guarda el hilo de fondo. Nunca bloquea."""
    global _hilo
    uri = os.environ.get("MONGO_URI")
    if not uri:
        return
    if _hilo is None:
        _hilo = threading.Thread(target=_trabajar, args=(uri, os.environ.get("MONGO_DB", "robot")), daemon=True)
        _hilo.start()
    doc = {**doc, "fecha": datetime.now(timezone.utc)}
    try:
        _cola.put_nowait((coleccion, doc))
    except queue.Full:
        pass
