"""Política del VLA:  a_t = π(s_t, instrucción).

  s_t        = lo que ve la cámara en el instante t (analizado por comun.vision)
               + la misión vigente (activa, velocidad, objetivo) + lo que el VLM
               dijo del objetivo (deteccion) + la memoria corta del robot.
  a_t        = uno de los 7 códigos de motor de comun.protocolo + PWM (0..255).
  instrucción = la misión que el LLM dejó validada («recorre el circuito sin
               chocar», «ve al cono naranja», «busca el baño»).

Es una política reactiva escrita a mano, con la misma interfaz que tendría un
VLA aprendido (RT-1, Octo): entra imagen + instrucción y sale una acción de una
lista cerrada. Se puede cambiar por un modelo real sin tocar el resto.

Dos modos:
  * Sin objetivo: sigue el camino libre (el circuito) esquivando cajas y bordes.
  * Con objetivo: busca (gira mirando y explora), va hacia él esquivando con la
    visión local y se detiene al llegar. Si no lo encuentra en 2 minutos, para.

Y en los dos, reglas para que no se vuelva loco: se detiene si la imagen está
muy oscura o sin contraste, sale de un atasco retrocediendo, no gira sin fin y
se declara bloqueado si los problemas se repiten.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from comun import protocolo as p
from comun import vision
from comun.mapeo import ADELANTO_CAMARA, Odometria

PWM = {"lenta": 150, "normal": 190, "rapida": 230}
# Girar sobre el sitio pide más fuerza que avanzar (las ruedas arrastran de lado). Se ajusta en .env
# según la batería del carrito real.
PWM_GIRO = int(vision._numero("PWM_GIRO", 140, 60, 255))
# Empujón: si se manda mover y la imagen no cambia en CUADROS_EMPUJON cuadros (rueda metida en una
# rendija o motor sin fuerza para arrancar), se da toda la potencia durante CUADROS_FUERZA cuadros.
# Si ni así se mueve, a los CUADROS_ATASCO se declara el atasco y retrocede.
PWM_EMPUJON = 255
# Compensación de ruedas desparejas: fracción de los cuadros «adelante» que se cambian por una curva.
# Positivo: el carrito se tuerce a la derecha y se compensa con CURVA_IZQ; negativo, al revés.
# Medido el 10/12/2026: con la misma potencia giraba ~10° a la derecha cada 2 s.
AJUSTE_RECTO = vision._numero("AJUSTE_RECTO", 0.0, -0.5, 0.5)  # +0.07 izquierda, -0.2 y -0.5 derecha; medido 10/12 noche: avanzando se tuerce ~9° a la izquierda cada 1,5 s; ni con curva derecha continua va recto (motor izquierdo débil)
CUADROS_EMPUJON = 6
CUADROS_FUERZA = 4
# Con el frente despejado no se gira sobre el sitio: se hace una curva (no se frena ni se queda pegado).
FRENTE_CURVA_LIBRE = 0.7
# Carrito real en piso liso (baldosa): las ruedas no alcanzan a arrastrarlo para girar sobre el sitio
# (medido: ni a 255 cambia la imagen). Con GIROS_EN_CURVA=1 cada giro sobre el sitio se cambia por una
# curva hacia el mismo lado; si hay algo muy cerca al frente, primero retrocede.
GIROS_EN_CURVA = bool(vision._numero("GIROS_EN_CURVA", 0, 0, 1))
CUADROS_ATRAS_CURVA = 12   # en modo curva, retrocede como mucho 1,5 s seguido; si sigue bloqueado, espera quieto
# Con la imagen y las órdenes llegando tarde (wifi lento), el carrito ve el camino «del pasado».
# Medido en la batería: con 0,5 s de retraso, ir al 75 % baja los choques de 15-27 a 0-2 por recorrido;
# con 0,2 s, ir más lento le quita vueltas sin ganar mucho. Por eso solo desde RETRASO_LENTO_S.
RETRASO_LENTO_S = 0.3
FACTOR_RETRASO = 0.75
PERIODO = 0.125            # segundos entre decisiones (8 por segundo)

# Fracción de piso libre al frente (1 = hasta el horizonte). Con la cámara a 9 cm, 0,14 ≈ 26 cm y 0,45 ≈ 41 cm.
# En el carrito real conviene subirlos (.env): la imagen llega por WiFi con retraso y el carro necesita
# frenar antes de llegar a lo que ve.
FRENTE_PELIGRO = vision._numero("FRENTE_PELIGRO", 0.14, 0.05, 0.8)   # algo muy cerca al frente: girar
FRENTE_LIBERADO = max(FRENTE_PELIGRO + 0.05,
                      vision._numero("FRENTE_LIBERADO", 0.26, 0.05, 0.9))  # hasta aquí se mantiene el giro
FRENTE_LENTO = max(FRENTE_LIBERADO, vision._numero("FRENTE_LENTO", 0.35, 0.05, 0.95))  # bajo esto va más lento
FACTOR_LENTO = vision._numero("FACTOR_LENTO", 0.8, 0.3, 1.0)
UMBRAL_RECTO = 0.14
UMBRAL_CURVA = 0.55
CUADROS_CONTRARIO = 4      # cuadros seguidos en sentido contrario antes de dar la vuelta
CUADROS_MEDIA_VUELTA = 14
LATERAL_CERCA = 0.3        # orilla de la imagen con menos piso que esto = borde demasiado cerca
GANANCIA_REPULSION = 2.0
CUADROS_PUNTO_CIEGO = 64   # tras perder de vista una caja cercana, no girar hacia ella: como mucho 8 s...
DIST_PUNTO_CIEGO = 0.55    # ...o hasta haber avanzado esto (la caja ya quedó atrás)

# --- Seguridad
BRILLO_MINIMO = 30         # gris medio 0..255: más oscuro que esto no se ve el piso
CONTRASTE_MINIMO = 6       # desviación del gris: imagen lisa (tapada, desenfocada, en blanco)
CAMBIO_ATASCO = 0.9        # la escena casi no cambia en medio segundo aunque se mande avanzar
CUADROS_ATASCO = 12        # 1,5 s así = atascado
CUADROS_RETROCESO = 5
CUADROS_GIRO_ESCAPE = 4
CUADROS_GIRO_MAXIMO = 48   # 6 s girando sin parar = algo anda mal
VENTANA_EVENTOS = 240      # 30 s
EVENTOS_BLOQUEADO = 4      # tantos atascos o giros sin fin en la ventana = bloqueado
CUADROS_SIN_DETECTOR = 40  # 5 s sin respuesta del reconocimiento de imágenes

# --- Ir a un objetivo
LLEGADA_M = 0.45
LENTO_M = 1.0
ESTIMACION_VIGENTE = 48    # 6 s: después se olvida dónde se vio
CUADROS_LIMITE = 960       # 2 minutos buscando
PASOS_ESCANEO = 7          # 7 pasos de ~54° (la cámara ve 70°): una vuelta completa
CUADROS_PASO_ESCANEO = 3
ESPERA_FOTO_MAX = 12        # 1,5 s quieto: con una foto por segundo, al menos una se tomó ya quieto
CUADROS_EXPLORAR = 160     # 20 s explorando antes de volver a mirar alrededor
CELDA_EXPLORAR = 0.5       # metros: cuadrícula de lugares ya recorridos
ALCANCE_EXPLORAR = 4.0     # a qué distancia se pone cada meta de exploración
LLEGADA_EXPLORAR = 0.4
SECTORES_EXPLORAR = 8      # direcciones posibles, cada 45°
CUADROS_VETO_SECTOR = 240  # 30 s sin volver a intentar una dirección cerrada
ASENTAR_S = 0.15           # la foto debe ser al menos tanto posterior a la parada
GIRO_HACIA_META = math.radians(30)
X_DE_FRENTE = 0.8           # en la foto (-1..1): más afuera que esto, el objetivo está de lado
VERIFICAR_FOTOS = 2         # fotos nuevas, ya quieto, que deben confirmar la llegada
VERIFICAR_MAX = 48          # 6 s esperando esas fotos
VISTO_RECIENTE = 48         # 6 s (Gemini contesta cada ~2,2 s y a veces falla una): una detección así de nueva todavía guía el último tramo
CUADROS_POR_X = 6           # curva por cada unidad de x en la foto (x=1 es el borde, ~35°)
X_CENTRADO_OBJETIVO = 0.3  # objetivo así de centrado + frente tapado = lo que tapa es el objetivo
ACERCAR_RAPIDO_M = 0.8      # más lejos que esto, el último tramo va a la velocidad de la misión
CERCA_FUERA_DE_CUADRO_M = 0.75  # visto a esto o menos y luego ya no cabe en la foto: llegó
VERIFICAR_DIST_M = 0.6      # para decir «llegué», la foto tomada ya quieto debe darlo a esto o menos
ACERCAR_HASTA_M = 0.42      # acercamiento final: avanzar en línea recta hasta quedar a esto...
ACERCAR_MAX_M = 0.5         # ...sin recorrer más que esto de una vez
CUADROS_ACERCAR = 32        # 4 s como mucho; si no avanza, vuelve a mirar
# Memoria de obstáculos: lo que la cámara vio hace poco y ya salió de la imagen por un costado.
CUADROS_MEMORIA_OBST = 32   # 4 s
CUADROS_MEMORIA_ATASCO = 80  # 10 s: donde me atasqué hay algo aunque no lo vea
RADIO_MEMORIA_OBST = 1.2

AVANCE = {p.ADELANTE, p.CURVA_IZQ, p.CURVA_DER}
GIRO = {p.IZQUIERDA, p.DERECHA}
TERMINALES = {"llegue", "no_encontrado", "bloqueado"}


@dataclass
class Memoria:
    girando: int = 0               # -1 izquierda, +1 derecha, 0 no
    contrario: int = 0
    media_vuelta: int = 0
    ultima: int = p.ALTO
    ultimo_pwm: int = 0
    caja_lado: int = 0             # -1 izquierda, +1 derecha: caja cercana que quedó al lado
    caja_cuadros: int = 0
    caja_desde: tuple = (0.0, 0.0)  # dónde estaba el carro (odometría) al ver la caja de cerca
    historial: list = field(default_factory=list)
    # Seguridad
    cuadro: int = 0
    atasco: int = 0
    retroceso: int = 0
    giro_escape: int = 0
    lado_escape: int = 1
    giro_seguido: int = 0
    quieto: int = 0                     # cuadros mandando mover sin que la imagen cambie
    atras_curva: int = 0                # retrocesos seguidos por tener algo muy cerca (modo curva)
    fuerza: int = 0                # cuadros que quedan de empujón a toda potencia
    eventos: list = field(default_factory=list)
    # Objetivo
    objetivo: str | None = None
    fase: str = "conducir"
    inicio: int = 0
    odometria: Odometria = field(default_factory=Odometria)
    meta: tuple | None = None      # (x, y) del objetivo en el marco de la odometría
    meta_cuadro: int = -10_000     # cuándo se vio por última vez
    confirmaciones: int = 0
    no_vistos: int = 0
    ultima_det: object = None      # id de la última respuesta del VLM ya usada
    ultima_det_datos: dict | None = None
    ultima_det_cuadro: int = -10_000
    ultima_det_t_foto: float = -1e9
    lado_visto: int = 1            # hacia dónde girar para buscar (-1 izq, +1 der)
    sin_detector: int = 0
    escaneo_paso: int = 0
    escaneo_giro: int = 0
    escaneo_espera: int = 0
    escaneo_parada: float = 0.0
    explorar: int = 0
    mensaje_final: str = ""
    ultima_det_coincide: bool = False  # la última detección confirmó la meta que ya tenía
    ultima_det_dist: float = 9.0
    visto_x: float = 0.0         # la última vez que el VLM sí vio el objetivo
    visto_abajo: float = 0.0
    visto_dist: float = 9.0
    visto_cuadro: int = -10_000
    pulso_de: int = -10_000      # detección que ya se convirtió en corrección de rumbo
    pulso: int = 0               # cuadros de curva que faltan para apuntar al objetivo
    pulso_lado: int = 0
    tramo_desde: tuple = (0.0, 0.0)
    verif_fallo: int = -10_000
    ajuste_acum: float = 0.0
    entrada_cerca: bool = False
    verif_desde: float = 0.0
    verif_si: int = 0
    verif_no: int = 0
    verif_espera: int = 0
    acercar_desde: tuple = (0.0, 0.0)  # dónde empezó el acercamiento final (odometría)
    acercar_m: float = 0.0
    acercar_giro: int = 0              # -1 curva a la izquierda, 0 recto, +1 curva a la derecha
    acercar_cuadros: int = 0
    pista: tuple | None = None         # dónde estimé el objetivo antes de perderlo de vista
    obstaculos: list = field(default_factory=list)  # (x, y, vence_cuadro) en el marco de la odometría
    rumbo_memoria: "_Rumbo" = field(default_factory=lambda: _Rumbo())
    visitadas: dict = field(default_factory=dict)        # celda (i, j) -> cuadros pasados ahí
    explorar_meta: tuple | None = None                   # (x, y, sector) en el marco de la odometría
    sectores_vetados: dict = field(default_factory=dict)  # sector -> cuadro hasta el que no se intenta


class _Rumbo:
    """Para que vision._elegir_rumbo mantenga el rumbo elegido entre cuadros."""
    rumbo: int | None = None


@dataclass
class Mision:
    activa: bool = False
    velocidad: str = "normal"
    instruccion: str = "Recorre el circuito sin chocar"
    objetivo: str | None = None
    retraso_s: float = 0.0     # retraso de la red (foto + orden), configurado o medido


def _meta_al_frente(m: Memoria) -> bool:
    """¿El objetivo está a menos de 1 m y más o menos al frente?"""
    if not m.objetivo or m.fase != "ir" or m.meta is None:
        return False
    d, rumbo = _hacia_meta(m)
    return d < META_AL_FRENTE_M and abs(rumbo) < math.radians(40)


META_AL_FRENTE_M = 1.0


def decidir(analisis: dict, mision: Mision, memoria: Memoria, deteccion: dict | None = None) -> dict:
    """deteccion (opcional) = respuesta del VLM sobre el objetivo:
    {disponible, visto, x, ancho, abajo, distancia_m?, edad_s, id}. «id» distingue una
    respuesta nueva de la misma repetida; «edad_s» es cuánto hace que se tomó la foto."""
    movia = memoria.ultima != p.ALTO and memoria.ultimo_pwm > 0
    accion = _decidir(analisis, mision, memoria, deteccion)
    if mision.retraso_s >= RETRASO_LENTO_S and accion["codigo"] not in GIRO and accion["velocidad"]:
        accion["velocidad"] = int(accion["velocidad"] * FACTOR_RETRASO)  # los giros en el sitio no cambian
    if GIROS_EN_CURVA and accion["codigo"] != p.ALTO and analisis.get("libre_frente", 1.0) < FRENTE_PELIGRO \
            and _meta_al_frente(memoria):
        # Lo que tapa el frente es, casi seguro, el objetivo mismo: no se retrocede ni se rodea,
        # se detiene y mira quieto para confirmar la llegada (si no era, vuelve a buscar).
        memoria.fase = "verificar"
        memoria.verif_desde = (memoria.cuadro + 1) * PERIODO + ASENTAR_S
        memoria.verif_si = memoria.verif_no = memoria.verif_espera = 0
        accion = _alto(f"Tengo «{memoria.objetivo}» justo al frente: me detengo y miro para confirmarlo.")
    elif GIROS_EN_CURVA and accion["codigo"] in GIRO:
        lado = p.CURVA_IZQ if accion["codigo"] == p.IZQUIERDA else p.CURVA_DER
        if analisis.get("libre_frente", 1.0) < FRENTE_PELIGRO:
            # Nunca se sale en curva con algo delante: la curva también avanza y lo atropellaría.
            if memoria.atras_curva < CUADROS_ATRAS_CURVA:
                memoria.atras_curva += 1
                accion.update(codigo=p.ATRAS, velocidad=PWM["normal"],
                              razon=accion["razon"] + " Tengo algo muy cerca: retrocedo.")
            else:
                accion.update(codigo=p.ALTO, velocidad=0,
                              razon="Sigo con algo muy cerca al frente: espero quieto a que se despeje.")
        else:
            memoria.atras_curva = 0
            accion.update(codigo=lado,
                          velocidad=PWM["normal"], razon=accion["razon"] + " (en curva: en este piso no giro en el sitio)")
    elif GIROS_EN_CURVA:
        memoria.atras_curva = 0
    _empujon(analisis, accion, movia, memoria)
    if accion["codigo"] == p.ADELANTE and AJUSTE_RECTO:
        memoria.ajuste_acum += abs(AJUSTE_RECTO)
        if memoria.ajuste_acum >= 1.0:
            memoria.ajuste_acum -= 1.0
            accion["codigo"] = p.CURVA_IZQ if AJUSTE_RECTO > 0 else p.CURVA_DER
    memoria.ultima = accion["codigo"]
    memoria.ultimo_pwm = accion["velocidad"]
    accion["nombre"] = p.NOMBRES[accion["codigo"]]
    accion["binario"] = p.binario(accion["codigo"])
    accion["estado_mision"] = _estado(memoria)
    return accion


def _empujon(a: dict, accion: dict, movia: bool, m: Memoria) -> None:
    """Rueda trabada (rendija, junta) o motor que no arranca: un golpe corto a toda potencia."""
    if accion["codigo"] == p.ALTO or not accion["velocidad"]:
        m.quieto = m.fuerza = 0
        return
    cambio = a.get("cambio")
    m.quieto = m.quieto + 1 if movia and cambio is not None and cambio < CAMBIO_ATASCO else 0
    if m.fuerza == 0 and m.quieto >= CUADROS_EMPUJON:
        m.fuerza = CUADROS_FUERZA
        m.quieto = 0
    if m.fuerza > 0:
        m.fuerza -= 1
        accion["velocidad"] = PWM_EMPUJON
        accion["razon"] += " Las ruedas no avanzan: doy un empujón con toda la fuerza."


def _estado(m: Memoria) -> dict:
    estado = {"fase": m.fase, "objetivo": m.objetivo}
    if m.meta is not None and m.fase == "ir":
        estado["distancia_m"] = round(_hacia_meta(m)[0], 2)
    if m.objetivo:
        estado["segundos"] = round((m.cuadro - m.inicio) * PERIODO, 1)
    if m.mensaje_final:
        estado["mensaje"] = m.mensaje_final
    return estado


def _alto(razon: str) -> dict:
    return {"codigo": p.ALTO, "velocidad": 0, "razon": razon}


def _giro(direccion: int, razon: str) -> dict:
    return {"codigo": p.IZQUIERDA if direccion < 0 else p.DERECHA, "velocidad": PWM_GIRO, "razon": razon}


def _reiniciar(m: Memoria, objetivo: str | None) -> None:
    nueva = Memoria()
    nueva.objetivo = objetivo
    nueva.fase = "buscar" if objetivo else "conducir"
    m.__dict__.update(nueva.__dict__)


def _decidir(a: dict, mision: Mision, m: Memoria, det: dict | None) -> dict:
    if not mision.activa:
        if m.cuadro or m.objetivo:
            _reiniciar(m, None)
        return _alto("Misión detenida.")
    if mision.objetivo != m.objetivo:
        _reiniciar(m, mision.objetivo)

    # El último comando estuvo aplicado durante el último periodo: se integra en la odometría.
    for _ in range(5):
        m.odometria.avanzar(PERIODO / 5, m.ultima, m.ultimo_pwm, m.cuadro * PERIODO)
    m.cuadro += 1
    m.eventos = [e for e in m.eventos if m.cuadro - e < VENTANA_EVENTOS]

    if m.fase in TERMINALES:
        return _alto(m.mensaje_final)

    # 1. ¿Se puede confiar en la imagen?
    brillo, contraste = a.get("brillo", 128), a.get("contraste", 50)
    if brillo < BRILLO_MINIMO or contraste < CONTRASTE_MINIMO:
        m.atasco = 0
        que = "muy oscura" if brillo < BRILLO_MINIMO else "sin contraste (tapada o borrosa)"
        return _alto(f"La imagen está {que}: me detengo porque no veo el piso.")

    # 2. Salir de un atasco: retroceder y girar.
    if m.retroceso > 0:
        m.retroceso -= 1
        return {"codigo": p.ATRAS, "velocidad": PWM["lenta"], "razon": "Estaba atascado: retrocedo un poco."}
    if m.giro_escape > 0:
        m.giro_escape -= 1
        return _giro(m.lado_escape, "Estaba atascado: giro para buscar otro camino.")
    cambio = a.get("cambio")
    if m.ultima in AVANCE and cambio is not None and cambio < CAMBIO_ATASCO:
        m.atasco += 1
    else:
        m.atasco = 0
    if m.atasco >= CUADROS_ATASCO:
        m.atasco = 0
        m.eventos.append(m.cuadro)
        if _bloqueado(m):
            return _alto(m.mensaje_final)
        z = a["zonas"]
        m.lado_escape = -1 if z["izquierda"] >= z["derecha"] else 1
        cx, cy, th = _camara(m)
        for lateral in (-0.1, -0.05, 0.0, 0.05, 0.1):  # algo invisible justo delante del carro
            m.obstaculos.append((cx + 0.04 * math.cos(th) - lateral * math.sin(th),
                                 cy + 0.04 * math.sin(th) + lateral * math.cos(th),
                                 m.cuadro + CUADROS_MEMORIA_ATASCO))
        m.retroceso = CUADROS_RETROCESO - 1
        m.giro_escape = CUADROS_GIRO_ESCAPE
        m.girando = 0
        return {"codigo": p.ATRAS, "velocidad": PWM["lenta"],
                "razon": "Mando avanzar y la imagen no cambia: estoy atascado, retrocedo."}

    # 3. Decidir según el modo.
    if m.objetivo:
        accion = _con_objetivo(_con_memoria(a, m), mision, m, det)
    else:
        accion = _conducir(a, mision, m)

    # 4. No girar sin fin.
    # En modo curva, un «giro» que mueve la imagen es una curva que avanza: no cuenta como girar sin fin.
    moviendo = GIROS_EN_CURVA and cambio is not None and cambio >= CAMBIO_ATASCO
    m.giro_seguido = m.giro_seguido + 1 if accion["codigo"] in GIRO and not moviendo else 0
    if m.giro_seguido > CUADROS_GIRO_MAXIMO:
        m.giro_seguido = 0
        m.eventos.append(m.cuadro)
        if _bloqueado(m):
            return _alto(m.mensaje_final)
        m.girando = -m.girando
        m.lado_escape = -m.lado_escape
        m.lado_visto = -m.lado_visto
        m.escaneo_paso = PASOS_ESCANEO  # deja de escanear y explora
        return _alto("Llevo demasiado rato girando: paro un momento y cambio de plan.")
    return accion


def _bloqueado(m: Memoria) -> bool:
    if len(m.eventos) >= EVENTOS_BLOQUEADO:
        m.fase = "bloqueado"
        m.mensaje_final = ("Me detengo: me atasqué o di vueltas sin avanzar varias veces en 30 s. "
                           "Necesito que alguien me mueva o despeje el camino.")
        return True
    return False


# ------------------------------------------------------------------ sin objetivo: seguir el camino

def _conducir(a: dict, mision: Mision, m: Memoria, usar_sentido: bool = True, direccion: float | None = None,
              lento_extra: bool = False, aviso_extra: str = "") -> dict:
    base = PWM.get(mision.velocidad, PWM["normal"])
    frente = a["libre_frente"]
    z = a["zonas"]

    # 1. Sentido contrario (solo en el circuito, que tiene bordes azul y rojo): media vuelta.
    if usar_sentido:
        if m.media_vuelta > 0:
            m.media_vuelta -= 1
            if a["sentido"] == "correcto" and m.media_vuelta < CUADROS_MEDIA_VUELTA - 5:
                m.media_vuelta = 0
            else:
                return _giro(m.girando, "Doy media vuelta: iba en sentido contrario.")
        m.contrario = m.contrario + 1 if a["sentido"] == "contrario" else 0
        if m.contrario >= CUADROS_CONTRARIO:
            m.contrario = 0
            m.media_vuelta = CUADROS_MEDIA_VUELTA
            m.girando = -1 if z["izquierda"] >= z["derecha"] else 1
            return _giro(m.girando, "El borde azul quedó a la derecha: voy al revés, doy media vuelta.")

    # 2. Algo muy cerca al frente: girar sobre el sitio hasta ver camino.
    if m.girando and frente < FRENTE_LIBERADO:
        return _giro(m.girando, "Sigo girando hasta tener el frente libre.")
    m.girando = 0
    if frente < FRENTE_PELIGRO:
        m.girando = -1 if z["izquierda"] >= z["derecha"] else 1
        lado = "izquierda" if m.girando < 0 else "derecha"
        return _giro(m.girando, f"Frente bloqueado ({round(frente * 100)} %): giro a la {lado}, que tiene más espacio.")

    # 3. Seguir el camino: apuntar a la columna con más piso libre (o al rumbo pedido).
    # Repulsión de los costados: la cámara casi no ve lo que está al lado,
    # así que si un borde lateral ya se ve muy cerca, se corrige hacia el otro lado.
    o = a["orillas"]
    repulsion = max(0.0, LATERAL_CERCA - o["izquierda"]) - max(0.0, LATERAL_CERCA - o["derecha"])
    ob = a.get("obstaculo")
    if direccion is None:
        direccion = a["direccion_sugerida"]  # ya evita las cajas: rumbo con espacio para el carro
    aviso = ""
    if ob and ob["lado"] != "centro":
        aviso = f" Caja a la {ob['lado']}: la rodeo por el lado con espacio."
    elif ob:
        aviso = " Caja al frente: la rodeo por el lado con espacio."
    e = max(-1.0, min(1.0, direccion + GANANCIA_REPULSION * repulsion))
    # Punto ciego: una caja cercana que sale por un costado de la imagen sigue ahí
    # al lado del carro. No se gira hacia ese lado hasta avanzar DIST_PUNTO_CIEGO (o pasar 8 s).
    if ob and ob["cerca"] and ob["lado"] != "centro":
        m.caja_lado = -1 if ob["lado"] == "izquierda" else 1
        m.caja_cuadros = CUADROS_PUNTO_CIEGO
        m.caja_desde = (m.odometria.x, m.odometria.y)
    elif m.caja_cuadros > 0:
        m.caja_cuadros -= 1
        if math.hypot(m.odometria.x - m.caja_desde[0], m.odometria.y - m.caja_desde[1]) > DIST_PUNTO_CIEGO:
            m.caja_cuadros = 0
        elif not ob and e * m.caja_lado > 0:
            e = 0.0
            aviso = f" La caja quedó a mi {'izquierda' if m.caja_lado < 0 else 'derecha'}: sigo recto hasta pasarla."
    aviso += aviso_extra
    lento = frente < FRENTE_LENTO or bool(ob and ob["cerca"]) or lento_extra
    pwm = int(base * (FACTOR_LENTO if lento else 1.0))
    if abs(e) < UMBRAL_RECTO:
        return {"codigo": p.ADELANTE, "velocidad": pwm, "razon": "Camino libre al frente." + aviso}
    if abs(e) < UMBRAL_CURVA:
        codigo = p.CURVA_IZQ if e < 0 else p.CURVA_DER
        lado = "izquierda" if e < 0 else "derecha"
        return {"codigo": codigo, "velocidad": pwm, "razon": f"Voy hacia la {lado}: curva suave." + aviso}
    if frente >= FRENTE_CURVA_LIBRE and not (ob and ob["cerca"]):
        codigo = p.CURVA_IZQ if e < 0 else p.CURVA_DER
        lado = "izquierda" if e < 0 else "derecha"
        return {"codigo": codigo, "velocidad": pwm,
                "razon": f"Voy hacia la {lado}: el frente está libre, giro sin detenerme." + aviso}
    return _giro(-1 if e < 0 else 1, "Giro fuerte sobre el sitio." + aviso)


# ------------------------------------------------------------------ con objetivo: buscar, ir, llegar

def _camara(m: Memoria) -> tuple[float, float, float]:
    o = m.odometria
    return o.x + ADELANTO_CAMARA * math.cos(o.th), o.y + ADELANTO_CAMARA * math.sin(o.th), o.th


def _hacia_meta(m: Memoria) -> tuple[float, float]:
    """Distancia (m) y rumbo (rad, + = izquierda) desde la cámara hasta la meta estimada."""
    cx, cy, th = _camara(m)
    dx, dy = m.meta[0] - cx, m.meta[1] - cy
    rumbo = (math.atan2(dy, dx) - th + math.pi) % (2 * math.pi) - math.pi
    return math.hypot(dx, dy), rumbo


def _rumbo_de_x(x: float) -> float:
    """x en la imagen (-1 izq .. +1 der) -> rumbo en radianes (+ = izquierda)."""
    return math.atan(-x * math.tan(math.radians(vision.FOV_GRADOS) / 2))


def _registrar_deteccion(m: Memoria, det: dict | None) -> None:
    if det is None or not det.get("disponible", False):
        m.sin_detector += 1
        return
    m.sin_detector = 0
    ident = det.get("id")
    if ident is None or ident == m.ultima_det:
        return  # ya se usó esta respuesta
    m.ultima_det = ident
    t_foto = m.cuadro * PERIODO - max(0.0, float(det.get("edad_s", 0.0)))
    m.ultima_det_datos = det
    m.ultima_det_cuadro = m.cuadro
    m.ultima_det_t_foto = t_foto
    if det.get("visto"):
        x = max(-1.0, min(1.0, float(det.get("x", 0.0))))
        rumbo = _rumbo_de_x(x)
        dist = det.get("distancia_m")
        if dist is None:
            dist = vision.distancia_por_abajo(float(det.get("abajo", 0.5)))
        # Lejos, la distancia por la base de la caja es poco confiable (pocos píxeles bajo el horizonte).
        dist = 3.0 if dist is None else max(0.05, min(5.0, float(dist)))
        m.ultima_det_dist = dist
        m.visto_x, m.visto_abajo, m.visto_dist = x, float(det.get("abajo", 0.0)), dist
        m.visto_cuadro = m.cuadro
        # Dónde estaba la cámara cuando se tomó la foto (la respuesta llega tarde).
        px, py, pth = m.odometria.pose_en(t_foto)
        cx, cy = px + ADELANTO_CAMARA * math.cos(pth), py + ADELANTO_CAMARA * math.sin(pth)
        coincide = False
        if m.meta is not None:
            # Se compara visto desde la misma cámara: el rumbo es fiable, la distancia lejana no tanto.
            d_vieja = max(0.05, math.hypot(m.meta[0] - cx, m.meta[1] - cy))
            r_vieja = (math.atan2(m.meta[1] - cy, m.meta[0] - cx) - pth + math.pi) % (2 * math.pi) - math.pi
            dr = (rumbo - r_vieja + math.pi) % (2 * math.pi) - math.pi
            coincide = abs(dr) < math.radians(15) and (abs(dist - d_vieja) < 0.8 or
                                                        max(dist, d_vieja) / min(dist, d_vieja) < 1.8)
        if coincide:
            rumbo = r_vieja + 0.6 * dr
            dist = d_vieja ** 0.4 * dist ** 0.6
            m.confirmaciones += 1
        else:
            m.confirmaciones = 1
        m.meta = (cx + dist * math.cos(pth + rumbo), cy + dist * math.sin(pth + rumbo))
        m.ultima_det_coincide = coincide
        m.meta_cuadro = m.cuadro
        m.no_vistos = 0
    elif m.meta is not None:
        d, rumbo = _hacia_meta(m)
        # Solo cuenta como «no está» si la meta debería verse en esa foto.
        if abs(rumbo) < math.radians(vision.FOV_GRADOS) / 2 * 0.8 and d > 0.6:
            m.no_vistos += 1
            if m.no_vistos >= 2:
                m.pista = m.meta
                m.meta = None
                m.confirmaciones = m.no_vistos = 0


def _con_objetivo(a: dict, mision: Mision, m: Memoria, det: dict | None) -> dict:
    _registrar_deteccion(m, det)
    _marcar_visitada(m)
    if m.cuadro - m.inicio > CUADROS_LIMITE:
        m.fase = "no_encontrado"
        m.mensaje_final = f"No encontré «{m.objetivo}» en 2 minutos: me detengo. ¿Está en este lugar?"
        return _alto(m.mensaje_final)
    if m.sin_detector > CUADROS_SIN_DETECTOR:
        m.fase = "sin_reconocimiento"
        return _alto("Sin reconocimiento de imágenes (¿se cayó internet?): espero quieto. Sigo cuando vuelva.")
    if m.fase == "verificar":
        return _verificar(m)
    if m.fase == "acercar":
        return _acercar(a, m)
    if m.meta is not None and m.cuadro - m.meta_cuadro > ESTIMACION_VIGENTE:
        m.pista = m.meta
        m.meta = None
        m.confirmaciones = 0
    if m.meta is not None:
        return _ir(a, mision, m)
    return _buscar(a, mision, m)


def _ir(a: dict, mision: Mision, m: Memoria) -> dict:
    m.fase = "ir"
    m.escaneo_paso = m.escaneo_giro = m.escaneo_espera = m.explorar = 0
    m.explorar_meta = None
    d, rumbo = _hacia_meta(m)
    m.lado_visto = -1 if rumbo > 0 else 1  # si se pierde, se busca hacia donde estaba
    frente = a["libre_frente"]
    ult = m.ultima_det_datos or {}

    # ¿Llegué? Pide al menos dos detecciones que coincidan y una reciente.
    if m.confirmaciones >= 2 and m.cuadro - m.meta_cuadro <= 24:
        llego = d <= LLEGADA_M
        if ult.get("visto") and float(ult.get("abajo", 0)) >= 0.97 and abs(float(ult.get("x", 1))) < 0.45 \
                and m.cuadro - m.ultima_det_cuadro <= 16 and d < 0.9:
            llego = True  # lo tengo encima: ya toca el borde de abajo de la foto
        if frente < 0.25 and abs(rumbo) < math.radians(20) and d < 0.8:
            llego = True  # lo que tengo al frente es el objetivo
        if llego and abs(rumbo) > GIRO_HACIA_META:
            llego = False  # está cerca pero al lado: primero quedar de frente (lo hace el giro de abajo)
        x_ult = float(ult.get("x", 0)) if ult.get("visto") and m.cuadro - m.ultima_det_cuadro <= 16 else 0.0
        if llego and abs(x_ult) > X_DE_FRENTE:
            lado = 1 if x_ult > 0 else -1
            return _giro(lado, f"«{m.objetivo}» está cerca pero de lado: giro para quedar de frente.")
        if llego:
            # Antes de decirlo, mirar quieto: dos fotos nuevas deben confirmarlo (una detección
            # falsa suelta no basta para declarar la llegada).
            m.fase = "verificar"
            m.entrada_cerca = False
            m.verif_desde = (m.cuadro + 1) * PERIODO + ASENTAR_S
            m.verif_si = m.verif_no = m.verif_espera = 0
            return _alto(f"Creo que llegué a «{m.objetivo}»: me detengo y miro para confirmarlo.")

    # Guiado por la cámara: en este piso las ruedas patinan y el rumbo contado por la odometría
    # se desvía, así que mientras haya una detección reciente se apunta con ella. Cada foto nueva
    # se convierte en una curva corta hacia donde salió el objetivo y luego se va derecho, despacio.
    # No se esquiva lo que tape el frente si el objetivo está centrado: es el objetivo mismo.
    m.girando = 0
    if m.cuadro - m.visto_cuadro <= VISTO_RECIENTE and m.visto_cuadro > m.verif_fallo:
        if m.pulso_de != m.visto_cuadro:
            m.pulso_de = m.visto_cuadro
            m.pulso = round(abs(m.visto_x) * CUADROS_POR_X) if abs(m.visto_x) > 0.15 else 0
            m.pulso_lado = 1 if m.visto_x > 0 else -1
            m.tramo_desde = (m.odometria.x, m.odometria.y)
        avanzado = math.hypot(m.odometria.x - m.tramo_desde[0], m.odometria.y - m.tramo_desde[1])
        d_vista = m.visto_dist - avanzado
        centrado = abs(m.visto_x) < 0.5
        # Algo tapa el frente: es el objetivo si ya está cerca o si lo tengo bien centrado (Gemini
        # calcula mal la distancia: decía 4,6 m con el vaso casi encima, y el carrito lo esquivaba).
        cerca_vista = d_vista < 1.2 or m.visto_abajo >= 0.9 or abs(m.visto_x) < X_CENTRADO_OBJETIVO
        if centrado and ((frente < FRENTE_PELIGRO and cerca_vista) or d_vista < LLEGADA_M or m.visto_abajo >= 0.97):
            m.fase = "verificar"
            m.entrada_cerca = True
            m.verif_desde = (m.cuadro + 1) * PERIODO + ASENTAR_S
            m.verif_si = m.verif_no = m.verif_espera = 0
            return _alto(f"Tengo «{m.objetivo}» justo al frente: me detengo y miro para confirmarlo.")
        if frente >= FRENTE_PELIGRO or (centrado and cerca_vista):
            # Lejos va a la velocidad de la misión; solo el último tramo, despacio.
            vel = min(PWM.get(mision.velocidad, PWM["normal"]), PWM["normal"]) if d_vista > ACERCAR_RAPIDO_M else PWM["lenta"]  # a 230 se pasaba de largo entre fotos
            if m.pulso > 0:
                m.pulso -= 1
                lado = "derecha" if m.pulso_lado > 0 else "izquierda"
                return {"codigo": p.CURVA_DER if m.pulso_lado > 0 else p.CURVA_IZQ, "velocidad": vel,
                        "razon": f"Vi «{m.objetivo}» a la {lado}: corrijo el rumbo hacia él."}
            return {"codigo": p.ADELANTE, "velocidad": vel,
                    "razon": f"Voy derecho hacia «{m.objetivo}» (a ~{max(0.0, d_vista):.1f} m)."}

    accion = _ir_hacia(a, mision, m, d, rumbo, f"«{m.objetivo}»", f" Voy hacia «{m.objetivo}» (a ~{d:.1f} m).")
    if accion is None:
        return _conducir(a, mision, m, usar_sentido=False, lento_extra=True,
                         aviso_extra=f" Busco por dónde pasar hacia «{m.objetivo}».")
    return accion


def _ir_hacia(a: dict, mision: Mision, m: Memoria, d: float, rumbo: float, que: str, texto: str) -> dict | None:
    """Conduce hacia un punto a distancia d y rumbo dado, rodeando lo que haya en medio.

    Devuelve None si ningún rumbo tiene espacio suficiente (el que llama decide qué hacer).
    """
    if abs(rumbo) > GIRO_HACIA_META:
        lado = -1 if rumbo > 0 else 1
        return _giro(lado, f"{que} quedó a la {'izquierda' if lado < 0 else 'derecha'}: giro hacia allá.")
    despeje = a.get("despeje_rumbos")
    elegido: float | None = rumbo
    if despeje:
        rumbos = vision.RUMBOS
        i = min(range(len(rumbos)), key=lambda k: abs(rumbos[k] - rumbo))
        necesario = max(0.25, min(0.9, d - 0.35))
        if despeje[i] < necesario:
            libres = [k for k in range(len(rumbos)) if despeje[k] >= necesario]
            if libres:
                elegido = float(rumbos[min(libres, key=lambda k: abs(rumbos[k] - rumbo))])
                texto += " Hay algo en medio: lo rodeo."
            else:
                elegido = None
    if elegido is None:
        return None
    direccion = -elegido / (math.radians(vision.FOV_GRADOS) / 2)
    return _conducir(a, mision, m, usar_sentido=False, direccion=direccion, lento_extra=d < LENTO_M,
                     aviso_extra=texto)


def _verificar(m: Memoria) -> dict:
    m.verif_espera += 1
    if m.ultima_det_cuadro == m.cuadro and m.ultima_det_t_foto >= m.verif_desde:
        det = m.ultima_det_datos or {}
        # En baldosa las ruedas patinan y la odometría no sirve para decir si «coincide»: si lo veo
        # centrado y a menos de 1 m, es él.
        # Si entré a mirar porque lo tenía centrado y tapándome el frente, la distancia que da Gemini no cuenta.
        dist_ok = m.ultima_det_dist <= 1.0 or m.entrada_cerca
        if det.get("visto") and dist_ok and (m.ultima_det_coincide or abs(float(det.get("x", 1))) < 0.5):
            x = float(det.get("x", 0))
            if abs(x) > X_DE_FRENTE:
                m.fase = "ir"  # está ahí, pero de lado: vuelvo a ir para quedar de frente
                return _alto(f"«{m.objetivo}» está aquí pero de lado: me acomodo.")
            if m.ultima_det_dist > VERIFICAR_DIST_M:
                # Lo veo de frente pero todavía algo lejos (la odometría se adelantó): me acerco
                # despacio una distancia medida y vuelvo a mirar quieto.
                m.fase = "acercar"
                m.acercar_desde = (m.odometria.x, m.odometria.y)
                m.acercar_m = min(ACERCAR_MAX_M, m.ultima_det_dist - ACERCAR_HASTA_M)
                m.acercar_giro = 0 if abs(x) < 0.25 else (1 if x > 0 else -1)
                m.acercar_cuadros = 0
                m.verif_si = 0
                return _alto(f"«{m.objetivo}» está a ~{m.ultima_det_dist:.1f} m: me acerco un poco más.")
            m.verif_si += 1
        else:
            m.verif_no += 1
            m.verif_desde = m.ultima_det_t_foto + 0.01
            cerca = m.entrada_cerca or m.visto_dist <= CERCA_FUERA_DE_CUADRO_M or m.visto_abajo >= 0.9
            if cerca and not det.get("visto") and m.cuadro - m.visto_cuadro <= VERIFICAR_MAX + VISTO_RECIENTE \
                    and abs(m.visto_x) < 0.5:
                # Venía derecho hacia él, centrado y ya encima: si ahora no cabe en la foto, está delante.
                m.fase = "llegue"
                m.mensaje_final = f"Llegué a «{m.objetivo}»: lo tengo tan cerca que ya no cabe en la cámara."
                return _alto(m.mensaje_final)
    # Si ya lo traía centrado y a menos de 1 m, basta una foto quieta que lo confirme.
    necesarias = 1 if (m.entrada_cerca or m.visto_dist <= 1.0) and abs(m.visto_x) < 0.5 else VERIFICAR_FOTOS
    if m.verif_si >= necesarias:
        m.fase = "llegue"
        m.mensaje_final = f"Llegué a «{m.objetivo}»: me detengo."
        return _alto(m.mensaje_final)
    if m.verif_no >= VERIFICAR_FOTOS or m.verif_espera > VERIFICAR_MAX:
        det = m.ultima_det_datos or {}
        d_meta = _hacia_meta(m)[0] if m.meta is not None else 9.0
        if not det.get("visto") and m.cuadro - m.visto_cuadro <= VERIFICAR_MAX + VISTO_RECIENTE \
                and abs(m.visto_x) < 0.5 and (m.visto_dist <= CERCA_FUERA_DE_CUADRO_M or m.visto_abajo >= 0.9) \
                and d_meta < CERCA_FUERA_DE_CUADRO_M:
            # Lo vi centrado y muy cerca, y ahora ya no cabe en la foto: está justo delante.
            m.fase = "llegue"
            m.mensaje_final = f"Llegué a «{m.objetivo}»: lo tengo tan cerca que ya no cabe en la cámara."
            return _alto(m.mensaje_final)
        m.verif_fallo = m.cuadro  # no volver a verificar con la misma detección vieja
        m.entrada_cerca = False
        if not (det.get("visto") and not m.ultima_det_coincide):
            m.meta = None  # lo que creí ver no estaba: vuelvo a buscar
            m.confirmaciones = 0
        m.fase = "ir" if m.meta is not None else "buscar"
        m.escaneo_paso = m.escaneo_giro = m.escaneo_espera = m.explorar = 0
        return _alto(f"No pude confirmar «{m.objetivo}» aquí: sigo buscando.")
    return _alto(f"Confirmo si llegué a «{m.objetivo}»: miro quieto.")


def _acercar(a: dict, m: Memoria) -> dict:
    m.acercar_cuadros += 1
    hecho = math.hypot(m.odometria.x - m.acercar_desde[0], m.odometria.y - m.acercar_desde[1])
    if hecho >= m.acercar_m or m.acercar_cuadros > CUADROS_ACERCAR or a.get("despeje_frente_m", 1.0) < 0.12:
        m.fase = "verificar"
        m.entrada_cerca = True  # venía de acercarse a menos de 1 m
        m.verif_desde = (m.cuadro + 1) * PERIODO + ASENTAR_S
        m.verif_si = m.verif_no = m.verif_espera = 0
        return _alto(f"Me acerqué a «{m.objetivo}»: me detengo y miro otra vez.")
    codigo = {0: p.ADELANTE, 1: p.CURVA_DER, -1: p.CURVA_IZQ}[m.acercar_giro]
    return {"codigo": codigo, "velocidad": PWM["lenta"], "razon": f"Me acerco despacio a «{m.objetivo}»."}


# ------------------------------------------------------------------ memoria de obstáculos

def _con_memoria(a: dict, m: Memoria) -> dict:
    """Mezcla lo que ve la cámara con lo que vio hace poco (o donde se atascó).

    La cámara no ve lo que está justo al lado del carro: una pata de silla que salió
    de la imagen por un costado sigue ahí. Los puntos se guardan en el marco de la
    odometría y se olvidan a los pocos segundos o al alejarse.
    """
    cx, cy, th = _camara(m)
    c, s_ = math.cos(th), math.sin(th)
    vence = m.cuadro + CUADROS_MEMORIA_OBST
    for adelante, lateral in a.get("puntos_obstaculo") or []:
        m.obstaculos.append((cx + adelante * c - lateral * s_, cy + adelante * s_ + lateral * c, vence))
    m.obstaculos = [o for o in m.obstaculos[-1500:]
                    if o[2] > m.cuadro and math.hypot(o[0] - cx, o[1] - cy) < RADIO_MEMORIA_OBST]
    despeje = a.get("despeje_rumbos")
    if not m.obstaculos or not despeje:
        return a
    pts = np.array([(o[0], o[1]) for o in m.obstaculos]) - (cx, cy)
    adelante = pts[:, 0] * c + pts[:, 1] * s_
    lateral = -pts[:, 0] * s_ + pts[:, 1] * c
    rumbos = vision.RUMBOS[:, None]
    av = adelante * np.cos(rumbos) + lateral * np.sin(rumbos)
    la = -adelante * np.sin(rumbos) + lateral * np.cos(rumbos)
    estorba = (np.abs(la) < vision.MEDIO_ANCHO_CARRO_M) & (av > 0)
    memoria = np.minimum(np.where(estorba, av, np.inf).min(axis=1), vision.ALCANCE_M)
    combinado = np.minimum(np.array(despeje, dtype=float), memoria)
    if np.allclose(combinado, despeje):
        return a
    b = dict(a)
    b["despeje_rumbos"] = [round(float(d), 2) for d in combinado]
    b["direccion_sugerida"] = round(vision._elegir_rumbo(combinado, m.rumbo_memoria), 3)
    centro = float(combinado[len(combinado) // 2])
    if centro < 0.22:  # algo recordado justo delante: cuenta como frente bloqueado
        b["libre_frente"] = min(a["libre_frente"], 0.1)
        z = dict(a["zonas"])
        izq = float(np.mean(combinado[len(combinado) // 2 + 1:]))  # rumbos + = izquierda
        der = float(np.mean(combinado[:len(combinado) // 2]))
        z["izquierda"], z["derecha"] = min(z["izquierda"], izq / vision.ALCANCE_M), min(z["derecha"], der / vision.ALCANCE_M)
        b["zonas"] = z
    return b


def _buscar(a: dict, mision: Mision, m: Memoria) -> dict:
    m.fase = "buscar"
    nombre = m.objetivo
    # Escaneo: girar un poco, parar, esperar una foto tomada ya quieto y volver a girar.
    if m.escaneo_paso < PASOS_ESCANEO:
        if m.escaneo_giro < CUADROS_PASO_ESCANEO:
            m.escaneo_giro += 1
            m.escaneo_espera = 0
            m.escaneo_parada = (m.cuadro + 1) * PERIODO
            return _giro(m.lado_visto, f"Busco «{nombre}»: giro para mirar alrededor.")
        m.escaneo_espera += 1
        foto_quieto = m.ultima_det_cuadro == m.cuadro and m.ultima_det_t_foto >= m.escaneo_parada + ASENTAR_S
        if foto_quieto or m.escaneo_espera >= ESPERA_FOTO_MAX:
            m.escaneo_paso += 1
            m.escaneo_giro = 0
        return _alto(f"Busco «{nombre}»: miro quieto.")
    # Explorar: primero hacia donde lo vi por última vez (si lo perdí de vista);
    # si no, hacia donde menos he estado. Luego volver a mirar.
    if m.pista is not None and m.explorar_meta is None:
        m.explorar_meta = (m.pista[0], m.pista[1], -1)
        m.pista = None
    m.explorar += 1
    if m.explorar >= CUADROS_EXPLORAR:
        return _fin_explorar(a, mision, m)
    for _ in range(SECTORES_EXPLORAR + 1):
        if m.explorar_meta is None and not _elegir_meta_exploracion(m):
            break
        cx, cy, th = _camara(m)
        dx, dy = m.explorar_meta[0] - cx, m.explorar_meta[1] - cy
        d = math.hypot(dx, dy)
        if d < LLEGADA_EXPLORAR:
            return _fin_explorar(a, mision, m)
        rumbo = (math.atan2(dy, dx) - th + math.pi) % (2 * math.pi) - math.pi
        if m.explorar_meta[2] == -1:
            accion = _ir_hacia(a, mision, m, d, rumbo, f"Donde vi «{nombre}»",
                               f" Voy a donde vi «{nombre}» por última vez.")
        else:
            accion = _ir_hacia(a, mision, m, d, rumbo, "La zona sin revisar",
                               f" Exploro una zona que no he revisado buscando «{nombre}».")
        if accion is not None:
            return accion
        # Por ahí está cerrado: se descarta esa dirección un rato y se prueba otra.
        m.sectores_vetados[m.explorar_meta[2]] = m.cuadro + CUADROS_VETO_SECTOR
        m.explorar_meta = None
    return _conducir(a, mision, m, usar_sentido=False, aviso_extra=f" Exploro buscando «{nombre}».")


def _fin_explorar(a: dict, mision: Mision, m: Memoria) -> dict:
    m.escaneo_paso = m.escaneo_giro = m.escaneo_espera = m.explorar = 0
    m.explorar_meta = None
    return _alto(f"Busco «{m.objetivo}»: paro para mirar alrededor otra vez.")


def _celda(x: float, y: float) -> tuple[int, int]:
    return math.floor(x / CELDA_EXPLORAR), math.floor(y / CELDA_EXPLORAR)


def _marcar_visitada(m: Memoria) -> None:
    c = _celda(m.odometria.x, m.odometria.y)
    m.visitadas[c] = m.visitadas.get(c, 0) + 1


def _elegir_meta_exploracion(m: Memoria) -> bool:
    """Pone la meta de exploración en la dirección con menos lugares ya recorridos.

    Devuelve False si todas las direcciones están descartadas por ahora.
    """
    m.sectores_vetados = {k: v for k, v in m.sectores_vetados.items() if v > m.cuadro}
    cx, cy, th = _camara(m)
    mejor, puntaje_mejor = None, float("inf")
    for k in range(SECTORES_EXPLORAR):
        if k in m.sectores_vetados:
            continue
        ang = k * 2 * math.pi / SECTORES_EXPLORAR
        puntaje = 0.0
        pasos = round(ALCANCE_EXPLORAR / CELDA_EXPLORAR)
        for paso in range(1, pasos + 1):  # cada 0,5 m hasta el alcance
            r = ALCANCE_EXPLORAR * paso / pasos
            puntaje += min(m.visitadas.get(_celda(cx + r * math.cos(ang), cy + r * math.sin(ang)), 0), 8)
        giro = abs((ang - th + math.pi) % (2 * math.pi) - math.pi)
        puntaje += giro / math.pi  # a igualdad, la que menos obliga a girar
        if puntaje < puntaje_mejor:
            mejor, puntaje_mejor = k, puntaje
    if mejor is None:
        return False
    ang = mejor * 2 * math.pi / SECTORES_EXPLORAR
    m.explorar_meta = (cx + ALCANCE_EXPLORAR * math.cos(ang), cy + ALCANCE_EXPLORAR * math.sin(ang), mejor)
    return True
