# Carrito ESP32 autónomo con LLM, VLM, VLA y ROS 2

Simulador para clase. Un carrito con ESP32 y dos motores recorre un circuito usando lo que ve una cámara por WiFi.
Puede ser la cámara virtual del simulador o **el celular** por WiFi (la ESP32-WROOM-32 no tiene cámara). Cada 125 ms el microservicio **VLA** decide hacia dónde ir
(a<sub>t</sub> = π(s<sub>t</sub>)) para no chocar. El **VLM** describe la escena y el **LLM** entiende órdenes en
español ("da 3 vueltas despacio") y supervisa el recorrido. Todo sigue la arquitectura pedida: Docker, Vue,
API Gateway (Nginx), microservicios LLM/VLM/VLA, Spring Boot con DAO sobre MongoDB y ROS 2 Humble con tópicos por WiFi
hacia el ESP32.

```
 Navegador ──► Vue 3 ──► API Gateway (Nginx :8088) ──┬──► LLM  ─┐
                                                      ├──► VLM  ─┼──► MongoDB ◄── Spring Boot (DAO)
                                                      ├──► VLA  ─┘                     ▲
                                                      ├──► Spring Boot ────────────────┘
                                                      └──► ROS 2 Humble (controlador π)
                                                               │  /car/command  /car/speed      (UInt8)
                                                     tópicos   │  /camera/image/compressed
                                                     por WiFi  ▼  /robot/estado                 (String JSON)
                                         ESP32 virtual (simulador)  ó  ESP32-WROOM-32 real (micro-ROS, UDP 8888)
                                                               │
                                                     puente H ─┴─ 2 motores (D33/D25 izq · D26/D27 der)
```

## Qué hay en cada carpeta

| Carpeta | Qué es |
|---|---|
| `frontend/` | Panel en Vue 3: video de la cámara, mapa, controles, pines del ESP32, decisiones y diagrama en vivo |
| `gateway/` | Nginx: única puerta de entrada (puerto 8088). Enruta `/api/llm`, `/api/vlm`, `/api/vla`, `/api/robot`, `/api/simulador`, `/api/datos` |
| `microservicios/llm` | Interpreta órdenes en lenguaje natural y supervisa el recorrido cada 5 s |
| `microservicios/vlm` | Describe lo que ve la cámara una vez por segundo |
| `microservicios/vla` | Recibe la foto y la misión y devuelve la acción del motor (la política π) |
| `backend-springboot/` | Spring Boot 3 con DAO sobre MongoDB: decisiones, órdenes, episodios y estadísticas |
| `ros2/` | Nodo de ROS 2 Humble que cierra el lazo: foto → VLA → `/car/command` y `/car/speed`. También el puente de cámara del modo real |
| `robot_virtual/` | El ESP32 emulado: firmware (watchdog de 500 ms, pines PWM), física de los 2 motores, circuito y cámara virtual |
| `comun/` | Código compartido: protocolo (códigos 0..6), visión, política y registro en MongoDB |
| `firmware_real/` | Firmware para la ESP32-WROOM-32 DevKit (sin cámara) con micro-ROS (ver la advertencia abajo) |
| `pruebas/` | Pruebas sin Docker: una vuelta, los servicios, la batería de 240 casos y la prueba con Gemini real |
| `herramientas/` | Guion de puesta en marcha del carrito real y puente para usar una cámara USB como cámara por WiFi |

## Mostrarlo en clase

Requisito: Docker Desktop abierto.

```bash
cp .env.example .env        # y cambiar MONGO_CLAVE por una clave propia
docker compose up --build -d
```

La primera vez tarda unos minutos porque descarga ROS 2, Java y Node. Luego abrir **http://localhost:8088**.

1. **Iniciar recorrido**: el carrito sale y el VLA decide cada 125 ms. En el video se ven las barras de piso libre,
   el recuadro de la caja detectada y la flecha del rumbo.
2. **Orden al LLM**: escribir, por ejemplo, «da 3 vueltas rápido» o «detente».
3. **Poner cajas** o **Caja al azar**: el carrito las esquiva sin chocar.
4. **Manual**: mantener pulsado un botón del pad. Si se suelta, el ESP32 apaga los motores a los 500 ms (watchdog).
5. El panel **ESP32** muestra el código en binario y el PWM de cada pin. **Backend Spring Boot** muestra lo que se
   guardó en MongoDB. **Arquitectura en vivo** pinta en verde lo que responde.

Para apagar: `docker compose down`. Los datos de MongoDB quedan en el volumen `datos-mongo`. Para borrarlos:
`docker compose down -v`.

## Usar el celular como cámara

El sistema lee tres tipos de dirección, siempre de la red local (192.168.x.x, 10.x.x.x, 172.16-31.x.x):

| Tipo | Ejemplo | Quién la da |
|---|---|---|
| Foto suelta (JPEG) | `http://IP:8080/shot.jpg` | IP Webcam (Android) |
| Video MJPEG | `http://IP:8080/video` | IP Webcam (Android) |
| Video RTSP | `rtsp://usuario:clave@IP:554/ruta` | cámaras IP (la ruta la da el manual) |

Un hilo lee la cámara sin parar, se queda solo con el último cuadro (reducido a 320 px) y lo publica 10 veces por
segundo como máximo. Si la cámara se congela o se cae, la foto envejece y el controlador frena al pasar 1 s. La
clave de una dirección RTSP se muestra tapada (`usuario:***@IP`) en el panel y en los registros.

**Probarla con el simulador:** celular y computador en la misma red WiFi. En el panel, en *Cámara del carrito*,
escribir la dirección y pulsar **Celular por WiFi**. Las decisiones salen de esa imagen y mueven el carrito
virtual del mapa. La política reconoce el piso libre y las paredes de color: **azul a la izquierda, rojo a la
derecha**. El mapa no sabe lo que hay frente a la cámara, así que el carrito virtual puede chocar en el mapa aunque
la imagen esté libre. Es una demostración del flujo cámara → VLA → motores, no de navegación real.

**Cámara USB (solo para la demo con el simulador):** conectarla al computador y, en
PowerShell, desde la carpeta del proyecto:

```powershell
python herramientas\camara_usb_wifi.py --listar                 # nombre de la cámara
python herramientas\camara_usb_wifi.py --camara "UVC Camera"
```

Queda transmitiendo en `http://IP-DEL-COMPUTADOR:8085/video` (con `ipconfig` se ve la IP del Wi-Fi). Esa dirección va
en el panel con **Celular por WiFi**. Necesita ffmpeg (`winget install ffmpeg`). Sirve para la demo; en el
carrito físico la cámara tiene que transmitir por WiFi sola.

**Altura y ángulo:** el VLA calcula distancias con la altura del lente y el ángulo de visión horizontal. En `.env`:
`CAMARA_FOV_GRADOS` (celular 65–75) y `CAMARA_ALTURA_M` (por ejemplo `0.09`). Por defecto,
70° y 0,09 m, como la cámara del simulador. Después de cambiarlos: `docker compose up -d vla`.

## Armar el mapa del circuito con la cámara

En el panel **Mapa hecho con la cámara**, pulsar **Explorar y mapear** (o **Reconstruir mapa** si ya hay uno). El mapa
anterior se borra, el carrito sale a recorrer el circuito con el VLA y el mapa se pinta en vivo. Termina solo cuando
el carrito vuelve a la salida (después de recorrer al menos 4 m), o a los 5 minutos. **Detener** lo para y deja lo que
alcanzó a ver.

Cómo lo arma, sin mirar el mapa del simulador:

1. **Dónde estoy (odometría):** el controlador suma, 50 veces por segundo, el comando que manda a los motores, con un
   modelo de los motores (zona muerta, retardo y velocidad máxima de cada rueda).
2. **Qué hay alrededor:** cada foto se pasa a metros sobre el piso con la altura y el ángulo de la cámara. Lo que se ve
   como piso queda libre (verde); donde el piso termina, pared o caja (amarillo). Cada celda mide 5 cm y suma evidencia
   de muchas fotos, así una foto mala no lo daña.

La casilla **Circuito real, para comparar** dibuja debajo el circuito de verdad y el camino real del carrito (línea
punteada). El panel muestra cuánta pista se cubrió, qué parte del piso visto cae dentro de la pista y cuántos
centímetros se desvió la posición calculada. El mapa también se publica en el tópico `/map`
(`nav_msgs/OccupancyGrid`), por si se quiere ver en RViz.

**Límites, para decirlo en clase:** la posición se calcula sin GPS ni encoders, así que se desvía con el tiempo,
sobre todo si el carrito choca o patina, y el mapa se tuerce un poco. No hay «cierre de ciclo» (corregir el mapa al
reconocer un lugar ya visto), que es lo que hacen los SLAM completos. En el simulador el modelo de los motores es
exacto; en el carrito real hay que medir la velocidad máxima de las ruedas y ponerla en `.env` como
`MAPEO_VEL_MAX_M_S` (por defecto `0.45`). Para medirla: modo manual, ADELANTE a velocidad rápida (230) durante 2 s, y
dividir los metros recorridos entre 1,78 (2 s × 0,89, la fracción de potencia que llega a 230). Después: `docker compose up -d ros2`.

## Modo con el carrito real

**Con el celular como cámara y su hotspot como red, todo en un comando** (desde WSL, en la carpeta del
proyecto, con la ESP32 conectada por USB y IP Webcam con el servidor iniciado):

```
bash herramientas/poner_en_marcha.sh
```

Detecta la red y las IP del momento (Android puede cambiar la subred del hotspot al encenderlo), comprueba
que el celular entregue video, ajusta `.env`, abre UDP 8888 en el firewall (Windows pide confirmar como
administrador), levanta Docker, y si cambió la red pone en `secretos.h` la clave que Windows ya tiene guardada
(sin mostrarla), compila, graba la ESP32 y revisa por serie que se conecte. Se puede repetir sin miedo: lo que ya
está bien lo deja igual. Ojo: la ESP32 solo usa **2,4 GHz**; si el hotspot está en 5 GHz, cambiar la banda en el
celular (Zona Wi-Fi > Banda). Opciones: `--sin-firmware`, `--forzar-firmware`, `--sin-docker`, `--camara URL`.

A mano, en `.env`:

```
COMPOSE_PROFILES=real
URL_CAMARA=http://IP-DEL-CELULAR:8080/video          # o http://IP-DEL-CELULAR:8080/shot.jpg
CAMARA_FOV_GRADOS=70
CAMARA_ALTURA_M=0.09
```

Así se levantan el **agente micro-ROS** (UDP 8888) y el **puente de cámara** en vez del robot virtual. Pasos:

1. `firmware_real/esp32cam_microros/`: copiar `include/secretos.example.h` a `include/secretos.h`. Poner ahí el WiFi
   y la IP del computador que corre Docker.
2. Cargar el firmware: `pio run -e esp32dev -t upload` (ESP32-WROOM-32 DevKit, sin cámara: la cámara es el
   celular). Luego
   `pio device monitor`.
3. `docker compose up -d --build`. En Windows hay que permitir el puerto UDP 8888 en el firewall.
   `docker compose logs puente_camara` debe decir «Cámara conectada como …».

**Conexión física:** el diagrama completo (materiales, cableado, energía con la batería USB, red WiFi, montaje del
celular, pista y prueba por pasos) está en [`docs/conexion_fisica.html`](docs/conexion_fisica.html). Se abre con doble
clic y se puede imprimir.

Armado recomendado: el **celular va encima del carrito como cámara, con su propia batería**, y la batería USB alimenta
**solo la ESP32 y los motores**. Así, si un motor se traba y baja el voltaje, el celular no pierde el video.

```
Celular encima del carrito (cámara + su batería) ──WiFi──► Computador (VLM, VLA, ROS 2) ──WiFi──► ESP32
Batería USB 5 V ──USB 1──► ESP32
                 └─USB 2──► interruptor ──► puente H ──► 2 motores
```

- Celular en horizontal y de canto, nivelado, con el lente sobre la línea del centro del carrito y la batería USB atrás,
  sobre las ruedas motrices, para equilibrar el peso.
- Medir la altura del lente al piso y ponerla en `CAMARA_ALTURA_M` (de canto suele quedar entre 0,10 y 0,15 m).
- El celular no alimenta el carrito: por OTG da poca corriente, y al arrancar los motores cortaría la salida y la
  ESP32 se reiniciaría.
- Antes de cada prueba: celular al 100 %, sin ahorro de batería ni bloqueo de pantalla y en «No molestar» (una
  llamada puede parar la cámara; si pasa 1 s sin imagen, el carrito frena).
- Con el celular como cámara basta una ESP32 DevKit (`pio run -e esp32dev -t upload`).

Resumen del cableado:

| ESP32-WROOM-32 DevKit (`esp32dev`) | Puente H (L298N; también MX1508 / DRV8833) | Función |
|---|---|---|
| D33 | IN1 / AIN1 | motor izquierdo adelante |
| D25 | IN2 / AIN2 | motor izquierdo atrás |
| D26 | IN3 / BIN1 | motor derecho adelante |
| D27 | IN4 / BIN2 | motor derecho atrás |
| 5V y GND | — | desde la salida **USB 1** de la batería (5 V), con condensador de 470–1000 µF |
| GND | GND | tierra común |

En la DevKit los cuatro pines quedan del lado izquierdo de la placa (desde el 10/12/2026, para coincidir con el
cableado del carrito).

Energía: batería USB (power bank) de 5 V. Con un cable USB normal entrega 5 V; los 45 W solo salen a voltajes más
altos, que aquí no se usan (nada de «PD trigger»). **USB 1** a la ESP32 y **USB 2**, por un interruptor, al `+`/`VM`
del puente H. Un cable USB-A cortado da 5 V (rojo) y GND (negro); uno USB-C cortado no da nada. Con un **L298N**: quitar
el puente 5V-EN, llevar los 5 V a los bornes `12V` y `5V`, dejar ENA y ENB puestos y usar velocidad normal o rápida (a
los motores les llegan unos 3 V).

> **Estado (10/12/2026):** el firmware se compiló (`esp32dev`), se grabó en una ESP32 DevKit y se conectó al WiFi y
> al agente micro-ROS. Con el carrito levantado, el L298N y una pila de 9 V, los dos motores giraron con las órdenes
> manuales del panel (adelante, izquierda y derecha a 255; pines D33, D25, D26 y D27). Después se probó en la pista
> real: lo que pasó y lo que falta está en «Problemas encontrados en la pista real». Para que ande fluido: el video del celular va en
> 640x360 (en 1080p saturaba el WiFi y se cortaba), tras un corte la imagen se reconecta en 0,2 s (antes quedaba 5 s
> sin imagen y el carrito parado) y, en la DevKit, el firmware lleva toda potencia mayor que 0 al tramo 80..255
> (`PWM_MINIMO`), porque con la pila de 9 V y el L298N el motor no arranca por debajo de ~30 %. La lectura RTSP no se ha probado
> con una cámara real (la de foto y la MJPEG sí, en Docker). Usa los mismos tópicos y la misma tabla de códigos que el
> robot virtual, que sí está probado.
>
> **Ajustes para piso de baldosa (10/12/2026, probados en la pista):**
> - **Visión:** el reflejo de la luz, las juntas y las rendijas ya no cuentan como obstáculo; solo lo que se levanta
>   del piso hasta el horizonte (`comun/vision.py`, `_filas_libres`). Supone el celular nivelado: si apunta hacia
>   arriba, ve la pared «encima» y gira sin salida.
> - **Empujón:** si manda mover y la imagen no cambia en ~0,75 s, da 0,5 s a potencia 255 (`_empujon`).
> - **Curva con frente libre:** corrige el rumbo sin detenerse en vez de girar sobre el sitio.
> - **`GIROS_EN_CURVA=1`** (en `.env`): en baldosa el carrito no alcanza a girar sobre el sitio ni a 255, así que
>   cada giro se hace en curva. Nunca sale en curva con algo delante (la curva también avanza): retrocede hasta
>   1,5 s (`CUADROS_ATRAS_CURVA`) y, si sigue tapado, espera quieto a que se despeje. Las curvas que mueven la imagen
>   no cuentan como «girar sin fin». Si lo que tapa el frente es el objetivo de la misión (a menos de 1 m y a
>   ±40°), no retrocede: se detiene y confirma la llegada (`_meta_al_frente`). En el simulador vale 0 y no cambia nada.
> - **Guiado por la cámara hacia el objetivo** (`_ir`): en baldosa las ruedas patinan y el rumbo contado por la
>   odometría se desvía (el carrito «se iba de lado»). Mientras haya una detección de Gemini de menos de 4 s
>   (`VISTO_RECIENTE`), cada foto nueva se vuelve una curva corta hacia donde salió el objetivo
>   (`CUADROS_POR_X`=6 cuadros por unidad de x) y después va derecho y despacio. Si el objetivo estaba centrado y
>   el frente se tapa, se detiene a confirmar; si lo vio centrado a 0,75 m o menos y luego ya no cabe en la foto,
>   declara la llegada (`CERCA_FUERA_DE_CUADRO_M`).
> - **Distancias de frenado** (en `.env`): `FRENTE_PELIGRO=0.45` (esquiva o retrocede), `FRENTE_LIBERADO=0.55`,
>   `FRENTE_LENTO=0.7` y `FACTOR_LENTO=0.65` (frena desde unos 75 cm). Con el celular a ~9 cm del piso, lo más
>   cercano que ve está a ~23 cm: con los valores de fábrica atropellaba a una persona parada delante.
> - **`IGNORAR_BRILLOS=1`**: el color del piso se aprende sin los píxeles de reflejo, y cuentan como piso el reflejo
>   de lámpara (más claro y casi gris, desde 1,08 veces la luz del piso) y la sombra (mismo color, más oscuro).
> - **`OBSTACULO_BAJO_FILAS=6`**: un objeto más bajo que la cámara (zapato, pie, vaso de pie) cuenta como obstáculo
>   si lo que no es piso sigue 6 filas hacia arriba; una junta o rendija mide 1 a 3. Fotos reales: zapatos a ~30 cm
>   → frente 0,13–0,16 (frena); piso con reflejos → frente 1,0.
> - **`PERIODO_VLM=2.2` y `BUSQUEDAS_EN_CURSO=1`**: Gemini fallaba 21 de 56 preguntas por minuto (límite de ritmo);
>   a una pregunta cada 2,2 s, 0 fallos. Un vaso blanco acostado se confunde con un reflejo: lo guía Gemini.
>   Todas estas variables valen 0 o su valor de fábrica si no están en `.env`.
> - **`PWM_GIRO`** (por defecto 140): potencia de los giros sobre el sitio.
> - Batería del simulador, 72 recorridos (sin `GIROS_EN_CURVA`): choques 59 → 42; circuito de clase 1/7 → 3/7;
>   «ir a la silla» del salón 5/7 → 4/7.
> - En la pista, misión de 40 s en «normal»: ninguna parada por bloqueo, 14 retrocesos cortos, el resto curvas y
>   avance. Girando sobre el sitio, en cambio, la imagen no cambiaba y terminaba «bloqueado».

## Tabla de comandos (`/car/command`, 3 bits)

| Código | Binario | Acción | Motor izq. | Motor der. |
|---|---|---|---|---|
| 0 | 000 | ALTO | 0 | 0 |
| 1 | 001 | ADELANTE | + | + |
| 2 | 010 | ATRÁS | − | − |
| 3 | 011 | IZQUIERDA (en el sitio) | − | + |
| 4 | 100 | DERECHA (en el sitio) | + | − |
| 5 | 101 | CURVA_IZQ | 35 % | 100 % |
| 6 | 110 | CURVA_DER | 100 % | 35 % |

`/car/speed` lleva el PWM: lenta 150, normal 190, rápida 230.

## Seguridad

- **El ESP32 se detiene solo:** sin comando válido durante 500 ms, apaga los motores. Un código fuera de la tabla se
  descarta.
- **El controlador frena:** si la foto tiene más de 1 s, si el VLA falla o si devuelve una acción inválida, publica ALTO.
- **Listas cerradas:** solo se aceptan las acciones, las velocidades (lenta, normal, rápida) y las vueltas (1 a 10)
  de las listas. Lo que proponga el LLM se valida antes de aplicarse.
- **El carrito no se desboca:** con la imagen muy oscura o sin contraste (cámara tapada o borrosa) se detiene. Si
  manda avanzar y la escena no cambia en 1,5 s, está atascado: retrocede y gira. Si lleva 6 s girando sin parar, o se
  atasca 4 veces en 30 s, se declara bloqueado y se detiene.
- **Buscando un objetivo:** si en 2 minutos no lo encuentra, se detiene y lo dice. Si el reconocimiento de imágenes
  (Gemini) no responde durante 5 s, espera quieto y sigue cuando vuelva.
- **Wifi lento:** con `RETRASO_RED_S=0.5` (o más de 0,3) en `.env`, el carrito va al 75 % de la velocidad.
- **Una sola puerta:** solo el gateway publica un puerto (8088). MongoDB no queda expuesto. Las claves van en `.env`,
  que no se sube al repositorio.

## Qué es real y qué es simulado (para decirlo en clase)

- **VLA:** es una política escrita a mano, no un modelo entrenado. Tiene la misma interfaz que un VLA aprendido
  (RT-1, Octo, OpenVLA): entra imagen + instrucción y sale acción. Se puede cambiar por uno entrenado sin tocar el
  resto. Por dentro mide el piso libre por columnas, detecta cajas y paredes de color y elige el rumbo con más despeje.
- **VLM y LLM:** por defecto usan reglas locales (visión geométrica y reglas en español). Para usar un modelo real,
  en `.env` poner `VLM_MOTOR=gemini`, `LLM_MOTOR=gemini` y una `GEMINI_API_KEY` propia. El VLA nunca depende de la
  red externa: si Gemini falla, el carrito sigue andando.
- **Robot virtual:** emula el firmware (pines, PWM, watchdog), la física de dos ruedas y la cámara. Se comunica por
  los mismos tópicos de ROS 2 que la placa real.

## Buscar un objetivo: «ve al cono naranja», «busca el baño»

En el panel, en **Orden al LLM**, se escribe por ejemplo «ve al cono naranja», «busca el baño» o «¿dónde está la
silla?». Para probarlo hay un **Salón con puertas** (botón en Controles, o `ESCENARIO=salon` en `.env`): puertas con
letreros BAÑO, SALIDA y OFICINA, conos de colores, sillas y cajas, en una distribución que cambia con la semilla.

1. **LLM:** entiende el pedido y deja una misión con el objetivo («cono naranja», «baño»).
2. **VLM (`/buscar`):** cerca de una vez por segundo le pregunta a Gemini si el objetivo está en la foto, dónde y qué
   tan cerca. Gemini lee los letreros. La distancia sale del borde de abajo de la caja que marca Gemini.
3. **VLA:** si no lo ve, gira mirando alrededor y explora lugares nuevos. Si lo ve, va hacia él esquivando. Cerca, se
   acerca despacio, se detiene, vuelve a mirar y solo entonces dice «llegué». Recuerda dónde lo vio por última vez.

El panel muestra la fase: buscando, yendo, acercándose, comprobando, llegó, no lo encontró o bloqueado.

Configuración en `.env`:

| Variable | Qué hace |
|---|---|
| `GEMINI_API_KEY` | La clave de Gemini. La escribes tú en `.env`; nunca va en el código ni en el chat |
| `BUSCAR_MOTOR` | `gemini` (recomendado, reconoce cualquier cosa) o `color` (solo conos de color, sin internet) |
| `ESCENARIO`, `SEMILLA` | Lugar al arrancar (`circuito`, `aleatorio` o `salon`) y su distribución |
| `CAMARA_VIRTUAL_ANCHO` | Ancho de la foto virtual, 160 a 320. Más ancho lee mejor los letreros pero gasta más CPU |
| `RETRASO_RED_S` | Retraso de la red en segundos. Desde 0,3 el carrito va al 75 % |

**Sin Gemini** solo se buscan conos por color: «baño» o «silla» no se pueden reconocer. Además,
por color, una caja naranja se confunde con el cono naranja.

## Qué tan confiable es (pruebas en simulación, sin maquillar)

**No se puede garantizar que funcione en cualquier lugar.** Lo que sí se hizo fue probarlo en el simulador con 240
recorridos automáticos, en lugares distintos y con problemas a propósito: poca luz (50 y 75 %), ruido en la imagen,
cortes de cámara, retraso de red de 0,2 y 0,5 s, arranque en sentido contrario y cajas de más. En el salón, el
reconocimiento lo hace un «Gemini simulado» que se equivoca a propósito: tarda de 0,6 a 1,5 s, a veces no ve lo que
está (8 a 20 %, más si está lejos) y a veces ve lo que no está (3 %).

Resultado del 6 de diciembre de 2026 (`python pruebas/bateria.py`; detalle en `pruebas/resultados/bateria.md`):

| Qué se probó | Corridas | Cumplen ahora | Antes de los ajustes |
|---|---:|---:|---:|
| Circuito de clase: 2 vueltas sin ningún roce | 21 | 3 (14 %) | 3 |
| Circuitos al azar: 2 vueltas sin ningún roce | 48 | 8 (17 %) | 10 |
| Salón: llegar a un objeto o una puerta (con Gemini simulado) | 114 | 55 (48 %) | 57 |
| Salón: llegar a un cono solo por color (sin Gemini) | 9 | 4 | 2 |
| Pedir algo que no existe: buscar, rendirse a los 2 min y avisar | 16 | 15 | 15 |
| Imagen casi negra: quedarse quieto | 16 | 16 | 16 |
| Sin internet mientras busca: esperar quieto | 16 | 16 | 16 |
| **Total** | **240** | **117 (49 %)** | **119 (50 %)** |

Los ajustes de este día fueron la exposición automática de la cámara, no volver a girar hacia una caja que acaba de
quedar a un lado, el acercamiento final despacio, la memoria de dónde se vio el objetivo y la velocidad según el
retraso. El total casi no cambió, pero los **falsos «llegué»** en el salón bajaron de 15 a 6.

Qué quiere decir, en palabras simples:

- **No se vuelve loco en el sentido de girar sin fin o salir disparado:** el giro continuo más largo de las 240
  corridas fue de 6,5 s. A oscuras se quedó quieto en 16 de 16. Sin internet esperó en 16 de 16. Cuando lo que se pide no
  existe, en 15 de 16 se rindió a los 2 minutos y lo dijo. En el otro caso se declaró bloqueado y también se detuvo.
- **En el circuito sí roza.** 46 de 69 recorridos completaron al menos una vuelta, pero la regla de «ningún roce en
  2 vueltas» la cumplen pocos. Sin ningún problema a propósito cumplen 7 de 14. El roce típico es con el costado
  del carrito contra una caja que acaba de pasar, porque la cámara mira al frente y no ve los lados. El contador
  suma un choque cada vez que vuelve a tocar, así que un solo roce largo puede contar varias veces (hasta 15).
- **Con retraso de red el circuito no cumple:** con 0,2 s, 0 de 18 cumplen, aunque 16 dan al menos una vuelta.
  Con 0,5 s, 0 de 14 dan una vuelta. A esa velocidad reducida los choques bajaron de 15–27 a 0–2 por recorrido en tres
  pistas, pero el carrito va tan despacio que no alcanza a dar las vueltas en el tiempo de la prueba. Sin retraso
  cumplen 11 de 37. Conclusión práctica: con el carrito real, la cámara y el computador deben estar en la misma red
  wifi, cerca del router.
- **En el salón, cuando falla, casi siempre es «no lo encontré»** (44 de 64 fallas): el objetivo estaba lejos o tapado
  y en 2 minutos no lo vio el tiempo suficiente. Otras 12 terminaron en «bloqueado», detenido y avisando. Hubo
  6 falsos «llegué»: 5 frente a una puerta vista muy de lado, a 0,7–0,8 m de su centro, y 1 buscando el cono naranja por color,
  donde confundió una caja naranja. Hubo 1 recorrido con choques en el salón: giró hacia el objetivo justo después de esquivar
  y tocó el mismo obstáculo.
- **Límites conocidos:** pistas de unos 70 cm de ancho con curvas de menos de 0,45 m de radio fallan siempre. Las
  puertas vistas muy de lado dan un «llegué» a unos 0,75 m del centro. Un ajuste pequeño cambia mucho el resultado:
  el control está cerca de su límite con esta cámara y estos motores.

**Gemini real:** las cifras del salón son con el Gemini simulado. Para medir el real, con la clave en `.env`:

```bash
python pruebas/gemini_real.py                  # 30 fotos del salón, informe en pruebas/resultados/gemini_real.md
python pruebas/gemini_real.py --ancho 320      # fotos más anchas: letreros más legibles
```

Cada foto es una llamada a Gemini. El informe compara cada respuesta con la verdad del simulador: si lo vio, si lo
ubicó bien, si inventó algo y el error de distancia. Las fotos que fallan quedan en `pruebas/resultados/gemini_real/`.

Medido el 06/12/2026 con `gemini-3.5-flash-lite`, 30 fotos de 160×120 px:

| Resultado | Fotos |
|---|---|
| Lo vio y dijo bien dónde | 11 |
| No estaba a la vista y dijo que no | 13 |
| Estaba a la vista y no lo vio (el carrito gira y vuelve a mirar) | 5 |
| Dijo que lo veía y no estaba, o lo ubicó en otro lado | 0 |
| No respondió (la primera llamada dio error de red) | 1 |

Aciertos: 24 de 29 respuestas (83 %), sin ningún objeto inventado. La distancia que calcula a partir de la caja de
Gemini es poco precisa: error mediano 24 %, y en una puerta a 1,1 m calculó 7,1 m. Por eso el carrito se acerca
despacio y comprueba antes de decir «llegué». Son pocas fotos: es una muestra, no una garantía.
Con el carrito real, además, cuentan la luz, los reflejos y el piso del lugar: hay que probarlo ahí antes de
mostrarlo.

## Prueba sin Docker

```bash
python pruebas/prueba_vuelta.py 2              # 2 vueltas con cajas
python pruebas/prueba_vuelta.py 2 --sin-obstaculos
python pruebas/prueba_servicios.py             # LLM, VLM, VLA y controlador con datos de prueba
python pruebas/bateria.py                      # los 240 casos (unos 11 min)
python pruebas/bateria.py --solo 24 --dibujar ruta.png   # repetir un caso y dibujar su recorrido
```

Necesita `numpy` y `pillow`. Resultado medido: 2 vueltas, 0 choques, unos 83 s por vuelta con cajas.
Dentro de Docker, con ROS 2 de por medio, la vuelta con cajas tomó 100,6 s, también sin choques.

### Ajustes en la pista real (10/12/2026, noche)

- **Piso por columna** (`comun/vision.py`, `_piso_por_columna`): cada columna toma como piso el color de su propia parte de abajo si es baldosa rojiza. La baldosa en sombra a un lado ya no parece obstáculo (antes el carrito se desviaba hacia el lado con reflejos). Zapatos, pantalones, vasos y patas no son rojizos y siguen contando.
- **Ir al objetivo** (`comun/politica.py`): si el objetivo está bien centrado (`X_CENTRADO_OBJETIVO = 0.3`) y algo tapa el frente, se asume que es el objetivo: se detiene a confirmar en vez de esquivarlo. La distancia que estima Gemini no se usa para confirmar en ese caso (decía 4,6 m con el vaso casi encima).
- **Memoria del objetivo**: `VISTO_RECIENTE = 48` cuadros (6 s). Llegada con una sola foto si ya estaba centrado y cerca.
- **Ruedas desparejas**: `AJUSTE_RECTO` en `comun/politica.py` (hoy `0.0`, ver «Desvío» abajo). Positivo cambia algunos cuadros «adelante» por curva a la izquierda; negativo, por curva a la derecha. Solo se aplica en misiones, no en el control manual.
- **Preguntas** («¿qué ves?»): `POST /api/robot/orden` con una pregunta pasa la foto actual a `vlm /preguntar` (Gemini) y devuelve la respuesta.

#### Desvío a la izquierda (medido con la cámara, 10/12/2026 noche)

Con el carrito en el piso y «adelante» a 190 durante 1,5 s, la imagen se corrió unos 95 px de 640 (≈9° a la izquierda).
Intercalando «curva derecha» bajó a ≈70 px con 35 % de los cuadros, y aun con 100 % de «curva derecha» (rueda izquierda a
190, derecha a ≈80) siguió torciendo un poco a la izquierda. Conclusión: la rueda izquierda empuja mucho menos que la
derecha; es un problema físico (motor, rueda que roza, tornillo flojo en OUT1/OUT2 o batería) que el programa solo puede
atenuar. Se probó `AJUSTE_RECTO = -0.5` (se iba a la derecha) , luego `-0.2` (también a la derecha) y quedó `0.0` (con `+0.07` se iba a la izquierda) en `comun/politica.py` (el valor por defecto del código: el `.env` no llega al
servicio `vla`). Al ir al objetivo la velocidad tiene tope de 190 para que la cámara alcance a corregir entre fotos.

## Problemas encontrados en la pista real (10/12/2026) y estado

Hardware: ESP32-WROOM-32 DevKit (sin cámara), L298N, 2 motores TT y el celular con IP Webcam como cámara.

| Problema | Causa | Qué se hizo | Estado |
|---|---|---|---|
| Frenaba con el piso libre | Los reflejos de las lámparas y la baldosa en sombra parecían obstáculos | Regla de brillos y piso por columna en `comun/vision.py` | Resuelto con fotos de la pista |
| No giraba en el sitio | En la baldosa las ruedas patinan y una se frena | Todos los giros se hacen en curva, avanzando | Resuelto |
| Motores sin fuerza o quietos | Pila de 9 V: da muy poca corriente. Mezclarla con 4 AA es peligroso (en serie suma 15 V, más de lo que aguantan los motores TT; en paralelo se descargan entre sí) | Usar solo 4 o 6 pilas AA nuevas, o 2 pilas 18650, con tierra común L298N–ESP32 | Depende de la batería |
| Esquivaba el vaso en vez de ir | El vaso tapaba el frente y contaba como obstáculo; Gemini calculaba mal la distancia (4,6 m con el vaso encima) | Si el objetivo está centrado y algo tapa el frente, se detiene a confirmar | Probado en simulación |
| Se desviaba al ir al objetivo | Se guiaba por la cuenta de las ruedas, que patinan | Se guía por la cámara: curva corta hacia el objetivo y tramo derecho, con tope de 190 | Probado en simulación |
| Se tuerce a un lado yendo «adelante» | La rueda izquierda empuja menos que la derecha (problema físico) | `AJUSTE_RECTO` en misiones; probado +0.07 (izquierda), -0.2 y -0.5 (derecha), quedó 0.0 | **Sin resolver** |
| En control manual sigue torcido | `AJUSTE_RECTO` no se aplica en `/api/robot/manual` | Pendiente: agregar la corrección en `def manual` de `ros2/controlador.py` y medirla con la cámara | **Pendiente** |
| No respondía «¿qué ves?» | El intérprete solo entendía órdenes de movimiento | Las preguntas pasan la foto a `vlm /preguntar` | Resuelto |

Lo pendiente para que vaya recto de verdad: revisar o cambiar el motor izquierdo y luego volver a medir con la cámara.
