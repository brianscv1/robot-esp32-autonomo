"""Protocolo compartido entre el ESP32 (real o virtual) y los microservicios.

Es el mismo para la placa física y para el emulador: el nodo de control de
ROS 2 y los servicios LLM/VLM/VLA no saben si del otro lado hay una placa
real (por micro-ROS, WiFi y UDP 8888) o el robot virtual.

Tópicos de ROS 2:
  /car/command               std_msgs/UInt8   código de movimiento 0..6 (tabla de abajo; cabe en 3 bits)
  /car/speed                 std_msgs/UInt8   ciclo útil del PWM 0..255
  /camera/image/compressed   sensor_msgs/CompressedImage   foto JPEG de la cámara
  /robot/estado              std_msgs/String  JSON con pines, watchdog y (en el virtual) posición

Seguridad: si el ESP32 pasa WATCHDOG_MS sin recibir /car/command, detiene los
motores. Un código fuera de la tabla se descarta.
"""

ALTO = 0
ADELANTE = 1
ATRAS = 2
IZQUIERDA = 3
DERECHA = 4
CURVA_IZQ = 5
CURVA_DER = 6

NOMBRES = {
    ALTO: "ALTO",
    ADELANTE: "ADELANTE",
    ATRAS: "ATRÁS",
    IZQUIERDA: "IZQUIERDA",
    DERECHA: "DERECHA",
    CURVA_IZQ: "CURVA_IZQ",
    CURVA_DER: "CURVA_DER",
}
CODIGOS_VALIDOS = frozenset(NOMBRES)

# Pines del L298N en la ESP32-WROOM-32 DevKit, iguales al firmware real: D33, D25, D26, D27.
PIN_IN1, PIN_IN2, PIN_IN3, PIN_IN4 = 33, 25, 26, 27

# Fracción del PWM que recibe cada motor (izquierdo, derecho), con signo.
# +1 = adelante, -1 = atrás. Los códigos 0-4 son la tabla del plan;
# 5 y 6 son la extensión para curvas suaves (un motor más lento que el otro).
MEZCLA_MOTORES = {
    ALTO: (0.0, 0.0),
    ADELANTE: (1.0, 1.0),
    ATRAS: (-1.0, -1.0),
    IZQUIERDA: (-1.0, 1.0),
    DERECHA: (1.0, -1.0),
    CURVA_IZQ: (0.35, 1.0),
    CURVA_DER: (1.0, 0.35),
}

WATCHDOG_MS = 500

TOPICO_COMANDO = "/car/command"
TOPICO_VELOCIDAD = "/car/speed"
TOPICO_CAMARA = "/camera/image/compressed"
TOPICO_ESTADO = "/robot/estado"


def empaquetar(codigo: int, velocidad: int) -> bytes:
    """Arma el par (código, PWM) que aplica el firmware. Lanza ValueError si no es válido."""
    if codigo not in CODIGOS_VALIDOS:
        raise ValueError(f"código de motor inválido: {codigo}")
    if not 0 <= velocidad <= 255:
        raise ValueError(f"velocidad fuera de rango: {velocidad}")
    return bytes((codigo, velocidad))


def desempaquetar(paquete: bytes) -> tuple[int, int] | None:
    """Devuelve (codigo, velocidad) o None si el paquete no es válido."""
    if len(paquete) != 2 or paquete[0] not in CODIGOS_VALIDOS:
        return None
    return paquete[0], paquete[1]


def binario(codigo: int) -> str:
    return format(codigo, "03b")
