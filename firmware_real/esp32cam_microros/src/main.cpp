// ESP32-WROOM-32 DevKit (sin cámara): nodo micro-ROS por WiFi que mueve 2 motores con un puente H L298N.
//
// Es el "Real Robot" de la arquitectura. Usa EXACTAMENTE los mismos tópicos que el robot virtual:
//   suscribe  /car/command  std_msgs/UInt8  código 0..6 (ALTO, ADELANTE, ATRÁS, IZQUIERDA, DERECHA, CURVA_IZQ, CURVA_DER)
//   suscribe  /car/speed    std_msgs/UInt8  PWM 0..255
//   publica   /robot/estado std_msgs/String JSON con pines, watchdog y paquetes
// La placa no tiene cámara: la cámara es un celular con IP Webcam, que manda la foto por WiFi directo al
// contenedor `puente_camara` (URL_CAMARA del .env), y este la publica en /camera/image/compressed.
//
// Seguridad: si pasan 500 ms sin /car/command, los motores se apagan (watchdog). Un código fuera de
// la tabla se descarta. Si se pierde el agente, también se apagan.
//
// Probado el 10/12/2026 en una ESP32-WROOM-32 DevKit con L298N, en la pista real (ver README).

#include <Arduino.h>
#include <WiFi.h>
#if __has_include(<micro_ros_platformio.h>)
#include <micro_ros_platformio.h>
#else
#include <micro_ros_arduino.h>  // micro-ROS precompilado (platformio.ini)
#endif
#include <rcl/rcl.h>
#include <rclc/rclc.h>
#include <rclc/executor.h>
#include <rmw_microros/rmw_microros.h>
#include <std_msgs/msg/u_int8.h>
#include <std_msgs/msg/string.h>
#include "secretos.h"
#ifndef ROS_DOMINIO
#define ROS_DOMINIO 7  // ROS_DOMAIN_ID del .env
#endif

// ---------- Pines del puente H (L298N; también MX1508 o DRV8833: PWM en IN1..IN4) ----------
// ESP32 DevKit (celular como cámara): el cableado del carrito usa cuatro pines del lado izquierdo de la placa.
// D33→IN1 (amarillo), D25→IN2 (negro), D26→IN3 (azul), D27→IN4 (rojo). Ninguno es pin de arranque ni de solo lectura.
static const int PIN_IN1 = 33, PIN_IN2 = 25, PIN_IN3 = 26, PIN_IN4 = 27;
// Zona muerta: con la pila de 9 V y el L298N (que pierde unos 2 V) un motor TT no arranca por debajo de
// ~30 % de PWM. Cualquier potencia mayor que 0 se lleva al tramo PWM_MINIMO..255, así la rueda de adentro de
// una curva (35 %) y los giros en el sitio sí mueven la rueda. 0 sigue siendo 0 (ALTO).
static const uint8_t PWM_MINIMO = 80;
static const int PINES[4] = {PIN_IN1, PIN_IN2, PIN_IN3, PIN_IN4};
// Canales LEDC de los motores (el 0 queda libre).
static const int CANALES[4] = {2, 3, 4, 5};
static const int PWM_FRECUENCIA = 5000;
static const int PWM_BITS = 8;
static const uint32_t WATCHDOG_MS = 500;

// Mezcla (izquierdo, derecho) en milésimas, con signo: igual que MEZCLA_MOTORES en comun/protocolo.py.
static const int16_t MEZCLA[7][2] = {
    {0, 0},        // 0 ALTO
    {1000, 1000},  // 1 ADELANTE
    {-1000, -1000},// 2 ATRÁS
    {-1000, 1000}, // 3 IZQUIERDA (gira en el sitio)
    {1000, -1000}, // 4 DERECHA
    {350, 1000},   // 5 CURVA_IZQ
    {1000, 350},   // 6 CURVA_DER
};
static const char *NOMBRES[7] = {"ALTO", "ADELANTE", "ATRÁS", "IZQUIERDA", "DERECHA", "CURVA_IZQ", "CURVA_DER"};

// ---------- Estado ----------
static volatile uint8_t codigo = 0, velocidad = 0;
static volatile uint32_t ultimoPaquete = 0;
static bool watchdogActivo = true;
static uint32_t paquetesRecibidos = 0, paquetesDescartados = 0, disparosWatchdog = 0;
static uint8_t duty[4] = {0, 0, 0, 0};

// ---------- PWM compatible con el núcleo Arduino 2.x y 3.x ----------
static void pwmIniciar() {
  for (int i = 0; i < 4; i++) {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcAttachChannel(PINES[i], PWM_FRECUENCIA, PWM_BITS, CANALES[i]);
#else
    ledcSetup(CANALES[i], PWM_FRECUENCIA, PWM_BITS);
    ledcAttachPin(PINES[i], CANALES[i]);
#endif
  }
}

static void pwmEscribir(int i, uint8_t valor) {
  duty[i] = valor;
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(PINES[i], valor);
#else
  ledcWrite(CANALES[i], valor);
#endif
}

static void motor(int adelante, int atras, int16_t milesimas, uint8_t pwm) {
  uint8_t d = (uint8_t)((uint32_t)pwm * (uint32_t)abs(milesimas) / 1000);
  if (d > 0) d = (uint8_t)(PWM_MINIMO + (uint32_t)(255 - PWM_MINIMO) * d / 255);
  pwmEscribir(adelante, milesimas > 0 ? d : 0);
  pwmEscribir(atras, milesimas < 0 ? d : 0);
}

static void aplicar(uint8_t c, uint8_t pwm) {
  motor(0, 1, MEZCLA[c][0], pwm);  // izquierdo: IN1 adelante, IN2 atrás
  motor(2, 3, MEZCLA[c][1], pwm);  // derecho:   IN3 adelante, IN4 atrás
}

static void apagarMotores() {
  for (int i = 0; i < 4; i++) pwmEscribir(i, 0);
}

// ---------- micro-ROS ----------
static rcl_allocator_t alloc;
static rclc_support_t soporte;
static rcl_node_t nodo;
static rcl_subscription_t subComando, subVelocidad;
static rcl_publisher_t pubEstado;
static rcl_timer_t temporizador;
static rclc_executor_t ejecutor;
static std_msgs__msg__UInt8 msgComando, msgVelocidad;
static std_msgs__msg__String msgEstado;
static char bufEstado[320];

enum EstadoAgente { ESPERANDO, DISPONIBLE, CONECTADO, DESCONECTADO };
static EstadoAgente agente = ESPERANDO;

static void alComando(const void *m) {
  uint8_t c = ((const std_msgs__msg__UInt8 *)m)->data;
  if (c > 6) {  // fuera de la tabla: se descarta y no alimenta el watchdog
    paquetesDescartados++;
    return;
  }
  codigo = c;
  ultimoPaquete = millis();
  paquetesRecibidos++;
  watchdogActivo = false;
  aplicar(codigo, velocidad);
}

static void alVelocidad(const void *m) {
  velocidad = ((const std_msgs__msg__UInt8 *)m)->data;
}

static void publicarEstado(rcl_timer_t *t, int64_t) {
  if (!t) return;
  int n = snprintf(bufEstado, sizeof(bufEstado),
      "{\"firmware\":{\"codigo\":%u,\"nombre\":\"%s\",\"velocidad\":%u,"
      "\"pines\":{\"GPIO%d\":%u,\"GPIO%d\":%u,\"GPIO%d\":%u,\"GPIO%d\":%u},"
      "\"watchdog_activo\":%s,\"watchdog_disparos\":%lu,\"paquetes_recibidos\":%lu,"
      "\"paquetes_descartados\":%lu},\"ip\":\"%s\"}",
      codigo, NOMBRES[codigo], velocidad, PIN_IN1, duty[0], PIN_IN2, duty[1], PIN_IN3, duty[2], PIN_IN4, duty[3],
      watchdogActivo ? "true" : "false", (unsigned long)disparosWatchdog,
      (unsigned long)paquetesRecibidos, (unsigned long)paquetesDescartados, WiFi.localIP().toString().c_str());
  if (n <= 0 || n >= (int)sizeof(bufEstado)) return;
  msgEstado.data.data = bufEstado;
  msgEstado.data.size = n;
  msgEstado.data.capacity = sizeof(bufEstado);
  rcl_publish(&pubEstado, &msgEstado, nullptr);
}

static bool crearEntidades() {
  alloc = rcl_get_default_allocator();
  // Mismo dominio ROS que el resto del sistema (ROS_DOMAIN_ID en .env, 7 por omisión): sin esto la placa
  // queda en el dominio 0 y ningún nodo la ve.
  rcl_init_options_t opciones = rcl_get_zero_initialized_init_options();
  if (rcl_init_options_init(&opciones, alloc) != RCL_RET_OK) return false;
  if (rcl_init_options_set_domain_id(&opciones, ROS_DOMINIO) != RCL_RET_OK) return false;
  rcl_ret_t inicio = rclc_support_init_with_options(&soporte, 0, nullptr, &opciones, &alloc);
  rcl_init_options_fini(&opciones);
  if (inicio != RCL_RET_OK) return false;
  if (rclc_node_init_default(&nodo, "esp32cam_carrito", "", &soporte) != RCL_RET_OK) return false;
  const rosidl_message_type_support_t *u8 = ROSIDL_GET_MSG_TYPE_SUPPORT(std_msgs, msg, UInt8);
  if (rclc_subscription_init_default(&subComando, &nodo, u8, "/car/command") != RCL_RET_OK) return false;
  if (rclc_subscription_init_default(&subVelocidad, &nodo, u8, "/car/speed") != RCL_RET_OK) return false;
  if (rclc_publisher_init_best_effort(&pubEstado, &nodo, ROSIDL_GET_MSG_TYPE_SUPPORT(std_msgs, msg, String),
                                      "/robot/estado") != RCL_RET_OK) return false;
  if (rclc_timer_init_default(&temporizador, &soporte, RCL_MS_TO_NS(500), publicarEstado) != RCL_RET_OK) return false;
  ejecutor = rclc_executor_get_zero_initialized_executor();
  if (rclc_executor_init(&ejecutor, &soporte.context, 3, &alloc) != RCL_RET_OK) return false;
  rclc_executor_add_subscription(&ejecutor, &subComando, &msgComando, &alComando, ON_NEW_DATA);
  rclc_executor_add_subscription(&ejecutor, &subVelocidad, &msgVelocidad, &alVelocidad, ON_NEW_DATA);
  rclc_executor_add_timer(&ejecutor, &temporizador);
  return true;
}

static void destruirEntidades() {
  rmw_context_t *rmw = rcl_context_get_rmw_context(&soporte.context);
  rmw_uros_set_context_entity_destroy_session_timeout(rmw, 0);
  rcl_subscription_fini(&subComando, &nodo);
  rcl_subscription_fini(&subVelocidad, &nodo);
  rcl_publisher_fini(&pubEstado, &nodo);
  rcl_timer_fini(&temporizador);
  rclc_executor_fini(&ejecutor);
  rcl_node_fini(&nodo);
  rclc_support_fini(&soporte);
}

// ---------- Programa ----------
void setup() {
  Serial.begin(115200);
  pwmIniciar();
  apagarMotores();

  // Conecta el WiFi y deja listo el transporte UDP hacia el agente micro-ROS.
#if __has_include(<micro_ros_platformio.h>)
  IPAddress ipAgente(AGENTE_IP_1, AGENTE_IP_2, AGENTE_IP_3, AGENTE_IP_4);
  set_microros_wifi_transports((char *)WIFI_SSID, (char *)WIFI_CLAVE, ipAgente, AGENTE_PUERTO);
#else
  // micro_ros_arduino pide la IP del agente como texto.
  char ipTexto[16];
  snprintf(ipTexto, sizeof ipTexto, "%u.%u.%u.%u", AGENTE_IP_1, AGENTE_IP_2, AGENTE_IP_3, AGENTE_IP_4);
  set_microros_wifi_transports((char *)WIFI_SSID, (char *)WIFI_CLAVE, ipTexto, AGENTE_PUERTO);
#endif
  WiFi.setSleep(false);  // menos latencia en los comandos
  Serial.printf("WiFi conectado (IP %s). La cámara es el celular (URL_CAMARA del .env).\n",
                WiFi.localIP().toString().c_str());
}

static const int PING_ESPERA_MS = 1000;  // espera máxima de cada ping al agente micro-ROS

void loop() {
  static uint32_t ultimoPing = 0;
  uint32_t ahora = millis();

  switch (agente) {
    case ESPERANDO:
      if (ahora - ultimoPing > 500) {
        ultimoPing = ahora;
        // 1 s de espera: algunas redes (por ejemplo, el punto de acceso de un celular) tardan 300-700 ms en ir y volver.
        if (rmw_uros_ping_agent(PING_ESPERA_MS, 1) == RMW_RET_OK) agente = DISPONIBLE;
      }
      break;
    case DISPONIBLE:
      agente = crearEntidades() ? CONECTADO : ESPERANDO;
      if (agente == ESPERANDO) destruirEntidades();
      else Serial.println("Agente micro-ROS conectado.");
      break;
    case CONECTADO:
      // Si llegan órdenes, el agente está vivo y no se pregunta: el ping bloquea el lazo mientras espera.
      if (ahora - ultimoPing > 2000 && ahora - ultimoPaquete > 1000) {
        ultimoPing = ahora;
        if (rmw_uros_ping_agent(PING_ESPERA_MS, 3) != RMW_RET_OK) agente = DESCONECTADO;
      }
      if (agente == CONECTADO) rclc_executor_spin_some(&ejecutor, RCL_MS_TO_NS(10));
      break;
    case DESCONECTADO:
      apagarMotores();
      destruirEntidades();
      Serial.println("Se perdió el agente micro-ROS: motores apagados.");
      agente = ESPERANDO;
      break;
  }

  // Watchdog: sin comandos válidos durante 500 ms, o sin agente, los motores se apagan.
  if (!watchdogActivo && (agente != CONECTADO || millis() - ultimoPaquete > WATCHDOG_MS)) {
    watchdogActivo = true;
    disparosWatchdog++;
    codigo = 0;
    apagarMotores();
  }
  delay(2);
}
