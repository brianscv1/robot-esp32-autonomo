// Copiar como secretos.h (está en .gitignore) y completar. Nunca subir secretos.h.
#pragma once

#define WIFI_SSID   "nombre-de-la-red"
#define WIFI_CLAVE  "clave-de-la-red"

// IP del computador donde corre `docker compose` con COMPOSE_PROFILES=real (agente micro-ROS en UDP 8888).
#define AGENTE_IP_1 192
#define AGENTE_IP_2 168
#define AGENTE_IP_3 1
#define AGENTE_IP_4 20
#define AGENTE_PUERTO 8888
#define ROS_DOMINIO   7      // igual a ROS_DOMAIN_ID del .env
