#!/usr/bin/env bash
# Pone en marcha el carrito REAL con el celular como cámara. Se corre desde WSL, en la carpeta del proyecto:
#     bash herramientas/poner_en_marcha.sh
# Cada vez mira la red del momento (el hotspot de Android puede cambiar de subred al encenderse), así que
# sirve igual hoy que mañana. Pasos:
#   1. Red: nombre de la WiFi del PC, su IP y la del celular (puerta de enlace / DHCP del hotspot).
#   2. Cámara: comprueba que el celular entregue fotos en :8080 (app IP Webcam, «Iniciar servidor»).
#   3. .env: COMPOSE_PROFILES=real y URL_CAMARA=http://<celular>:8080/video (con respaldo).
#   4. Firewall: regla de entrada UDP 8888 (si falta, Windows pide confirmar como administrador).
#   5. Docker: arranca Docker Desktop si está apagado, `docker compose up -d --build`, espera al puente.
#   6. Firmware: si cambió la red o la IP del PC, pone en secretos.h la clave que Windows ya tiene guardada
#      (nunca se muestra), compila, graba la ESP32 por USB y mira su arranque por el puerto serie.
# Opciones: --sin-firmware   --forzar-firmware   --sin-docker   --camara URL   --segundos N (monitor serie)
set -uo pipefail

PROY=/mnt/c/Users/Brian/Documents/ESP32_Simulador
FW=$PROY/firmware_real/esp32cam_microros
SEC=$FW/include/secretos.h
ENVF=$PROY/.env
PIO=$HOME/.local/share/pio-env/venv/bin/pio
PYW=$PROY/.venv/Scripts/python.exe
DOCKER=/mnt/c/Users/Brian/AppData/Local/Programs/DockerDesktop/resources/bin/docker.exe
DOCKER_APP='C:\Users\Brian\AppData\Local\Programs\DockerDesktop\Docker Desktop.exe'
PS1_WIN='C:\Users\Brian\Documents\ESP32_Simulador\herramientas\abrir_puerto_8888.ps1'
DATOS=$HOME/.local/share/esp32_simulador     # fuera del proyecto: los respaldos llevan claves
RESP=$DATOS/respaldos
SELLO=$DATOS/firmware_grabado.sha256
SERIE=$DATOS/ultimo_arranque_serie.log
HOY=$(date +%Y%m%d-%H%M%S)

FIRMWARE=1; FORZAR=0; CON_DOCKER=1; CAM_URL=""; SEGUNDOS=35
while [ $# -gt 0 ]; do
  case "$1" in
    --sin-firmware) FIRMWARE=0 ;;
    --forzar-firmware) FORZAR=1 ;;
    --sin-docker) CON_DOCKER=0 ;;
    --camara) CAM_URL="${2:-}"; shift ;;
    --segundos) SEGUNDOS="${2:-35}"; shift ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "Opción desconocida: $1 (ver --help)"; exit 2 ;;
  esac
  shift
done

mkdir -p "$RESP"; chmod 700 "$DATOS" "$RESP"
AVISOS=0
paso()  { printf '\n== %s ==\n' "$*"; }
ok()    { printf '  [OK] %s\n' "$*"; }
aviso() { printf '  [!!] %s\n' "$*"; AVISOS=$((AVISOS + 1)); }
falla() { printf '\n  [XX] %s\n\n' "$*"; exit 1; }
ps()    { powershell.exe -NoProfile -Command "$1" 2>/dev/null | tr -d '\r'; }
dk()    { "$DOCKER" "$@"; }
respaldar() { cp "$1" "$RESP/$2.$HOY" && chmod 600 "$RESP/$2.$HOY"; }
# Para que Python de Windows reciba la variable desde WSL.
export PYTHONIOENCODING=utf-8 WSLENV="${WSLENV:+$WSLENV:}PYTHONIOENCODING"

# ---------------------------------------------------------------------------------------------------
paso "1. Red"
INFO=$(netsh.exe wlan show interfaces 2>/dev/null | tr -d '\r')
SSID=$(printf '%s\n' "$INFO" | sed -n 's/^ *SSID *: \(.*\)$/\1/p' | head -1 | sed 's/ *$//')
BANDA=$(printf '%s\n' "$INFO" | sed -n 's/^ *Band[a]* *: \(.*\)$/\1/p' | head -1 | sed 's/ *$//')
[ -n "$SSID" ] || falla "El PC no está conectado a ninguna WiFi. Conéctalo al hotspot del celular y repite."
read -r IP_PC DHCP GW <<<"$(ps "\$c = Get-CimInstance Win32_NetworkAdapterConfiguration -Filter 'IPEnabled=true' | Where-Object { \$_.InterfaceIndex -eq (Get-NetAdapter -Name 'Wi-Fi').ifIndex }; \$gw = @(\$c.DefaultIPGateway | Where-Object { \$_ -match '^\d+\.' })[0]; \"\$(@(\$c.IPAddress | Where-Object { \$_ -match '^\d+\.' })[0]) \$(\$c.DHCPServer) \$gw\"")"
[[ "${IP_PC:-}" =~ ^[0-9]+(\.[0-9]+){3}$ ]] || falla "No pude leer la IP del adaptador Wi-Fi del PC."
ok "WiFi «$SSID» ${BANDA:+($BANDA)}; IP del PC $IP_PC"
case "$BANDA" in
  *5*GHz*|*5\ GHz*) aviso "El PC está en 5 GHz y la ESP32 solo usa 2,4 GHz. Si en el paso 6 la ESP32 no se conecta, en el celular: Zona Wi-Fi > Banda > 2,4 GHz (y seguridad WPA2 o WPA2/WPA3)." ;;
esac

# ---------------------------------------------------------------------------------------------------
paso "2. Cámara del celular"
tipo_de() { curl -s --max-time 4 -D - -o /dev/null "$1" 2>/dev/null | tr -d '\r' | sed -n 's/^[Cc]ontent-[Tt]ype: *//p' | head -1; }
if [ -z "$CAM_URL" ]; then
  CEL=""
  for cand in $GW $DHCP; do
    case "$(tipo_de "http://$cand:8080/shot.jpg")" in image/jpeg*) CEL=$cand; break ;; esac
  done
  [ -n "$CEL" ] || falla "El celular (${GW:-$DHCP}) no entrega fotos en :8080. Abre IP Webcam y toca «Iniciar servidor»; si usas otra app, pasa la dirección con --camara URL."
  CAM_URL="http://$CEL:8080/video"
  # El VLA usa imágenes de 320 px: en 1920x1080 IP Webcam manda ~2,8 MB/s por el mismo WiFi que las órdenes del
  # carrito, y el video se corta. 640x360 (la misma forma 16:9) baja eso a ~0,6 MB/s y la foto llega en ~50 ms.
  if curl -s --max-time 5 "http://$CEL:8080/settings/video_size?set=640x360" | grep -q '>Ok<'; then
    sleep 2; ok "Video del celular en 640x360 (menos tráfico en el WiFi)"
  else
    aviso "No pude cambiar la resolución del celular; en IP Webcam > Preferencias de video, pon 640x360."
  fi
  curl -s --max-time 5 -o "$DATOS/foto_celular.jpg" "http://$CEL:8080/shot.jpg"
  RES=$(file -b "$DATOS/foto_celular.jpg" | grep -o '[0-9]\+x[0-9]\+' | tail -1)
  ok "Foto del celular recibida (${RES:-tamaño desconocido}); copia en $DATOS/foto_celular.jpg"
fi
case "$(tipo_de "$CAM_URL")" in
  multipart/x-mixed-replace*|image/jpeg*) ok "Video disponible en $CAM_URL" ;;
  *) falla "$CAM_URL no responde con video MJPEG ni con fotos JPEG." ;;
esac

# ---------------------------------------------------------------------------------------------------
paso "3. Configuración (.env)"
[ -f "$ENVF" ] || falla "Falta $ENVF (copiar .env.example a .env)."
if grep -qx "COMPOSE_PROFILES=real" "$ENVF" && grep -qx "URL_CAMARA=$CAM_URL" "$ENVF"; then
  ok "Ya estaba: modo real y URL_CAMARA=$CAM_URL"
else
  respaldar "$ENVF" env
  python3 - "$ENVF" "$CAM_URL" <<'PY'
import re, sys
ruta, url = sys.argv[1], sys.argv[2]
t = open(ruta, "rb").read().decode("utf-8")
nl = "\r\n" if "\r\n" in t else "\n"
def poner(t, clave, valor):
    pat = re.compile(r"^" + clave + r"=[^\r\n]*", re.M)
    if pat.search(t):
        return pat.sub(lambda m: clave + "=" + valor, t, count=1)
    return t.rstrip("\r\n") + nl + clave + "=" + valor + nl
t = poner(t, "COMPOSE_PROFILES", "real")
t = poner(t, "URL_CAMARA", url)
open(ruta, "wb").write(t.encode("utf-8"))
PY
  ok "COMPOSE_PROFILES=real y URL_CAMARA=$CAM_URL (respaldo: $RESP/env.$HOY)"
fi

# ---------------------------------------------------------------------------------------------------
paso "4. Firewall (UDP 8888)"
# Se consulta la regla por su nombre: listar todos los filtros de puerto exige ser administrador (sin serlo da
# «Acceso denegado» y parecería que no hay regla) y recorrer regla por regla tarda cerca de un minuto.
reglas() { ps "@(Get-NetFirewallRule -DisplayName 'ESP32 carrito micro-ROS (UDP 8888)' -ErrorAction SilentlyContinue | Where-Object { \$_.Enabled -eq 'True' -and \$_.Direction -eq 'Inbound' -and \$_.Action -eq 'Allow' }).Count"; }
N=$(reglas)
if [ "${N:-0}" -ge 1 ] 2>/dev/null; then
  ok "Entrada UDP 8888 permitida"
else
  echo "  Windows va a pedir permiso de administrador para abrir UDP 8888: acepta en la ventana que aparece."
  ps "Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','$PS1_WIN'" >/dev/null
  N=$(reglas)
  if [ "${N:-0}" -ge 1 ] 2>/dev/null; then ok "Regla creada"
  else aviso "No quedó la regla de UDP 8888 (¿se canceló la ventana?). Sin ella la ESP32 no llega al agente. A mano, en PowerShell de administrador: $PS1_WIN"
  fi
fi

# ---------------------------------------------------------------------------------------------------
paso "5. Docker"
if [ "$CON_DOCKER" = 0 ]; then
  echo "  Omitido (--sin-docker)."
else
  if ! dk version --format '{{.Server.Version}}' >/dev/null 2>&1; then
    echo "  Docker Desktop está apagado: lo arranco y espero (hasta 4 min)..."
    ps "Start-Process '$DOCKER_APP'" >/dev/null
    for _ in $(seq 1 60); do sleep 4; dk version --format '{{.Server.Version}}' >/dev/null 2>&1 && break; done
    dk version --format '{{.Server.Version}}' >/dev/null 2>&1 || falla "Docker Desktop no arrancó en 4 minutos. Ábrelo a mano y repite."
  fi
  ok "Docker Desktop responde"
  cd "$PROY" || falla "No puedo entrar a $PROY"
  echo "  docker compose up -d --build (la primera vez tarda varios minutos)..."
  dk compose up -d --build > "$DATOS/compose.log" 2>&1 || { tail -n 15 "$DATOS/compose.log" | tr -d '\r'; falla "docker compose up falló (registro completo: $DATOS/compose.log)."; }
  conteo() { dk compose logs --no-color puente_camara 2>/dev/null | tr -d '\r' | grep -c "Cámara conectada como"; }
  ANTES=$(conteo); dk compose restart puente_camara >/dev/null 2>&1
  for _ in $(seq 1 30); do [ "$(conteo)" -gt "$ANTES" ] && break; sleep 2; done
  if [ "$(conteo)" -gt "$ANTES" ]; then
    ok "$(dk compose logs --no-color puente_camara 2>/dev/null | tr -d '\r' | grep "Cámara conectada como" | tail -1 | sed 's/^.*| *//')"
  else
    aviso "El puente no dijo «Cámara conectada como …» en 60 s. Últimas líneas:"
    dk compose logs --no-color --tail 8 puente_camara 2>/dev/null | tr -d '\r' | sed 's/^/        /'
  fi
  ESTADO=$(dk compose ps --format '{{.Service}} {{.State}}' 2>/dev/null | tr -d '\r')
  printf '%s\n' "$ESTADO" | grep -q '^microros_agent running' && ok "Agente micro-ROS escuchando en UDP 8888" || aviso "El agente micro-ROS no está corriendo: $(printf '%s' "$ESTADO" | grep microros_agent)"
fi

# ---------------------------------------------------------------------------------------------------
paso "6. Firmware de la ESP32"
monitor_serie() {  # $1 = grabar (1/0)
  local orden="import sys; sys.path.insert(0, 'firmware_real'); import grabar; p = grabar.buscar_puerto(); "
  [ "$1" = 1 ] && orden+="grabar.grabar(p); "
  orden+="grabar.monitor(p, $SEGUNDOS)"
  (cd "$PROY" && timeout $((SEGUNDOS + 240)) "$PYW" -c "$orden") > "$SERIE" 2>&1
}
if [ "$FIRMWARE" = 0 ]; then
  echo "  Omitido (--sin-firmware)."
else
  [ -f "$SEC" ] || falla "Falta $SEC (copiar secretos.example.h a secretos.h)."
  CLAVE=$(netsh.exe wlan show profile name="$SSID" key=clear 2>/dev/null | tr -d '\r' \
          | sed -n 's/^ *\(Contenido de la clave\|Key Content\) *: \(.*\)$/\2/p' | head -1)
  [ -n "$CLAVE" ] || falla "Windows no tiene guardada la clave de «$SSID». Edita a mano WIFI_CLAVE en $SEC."
  if LC_ALL=C grep -q '[^ -~]' <<<"$CLAVE$SSID"; then
    aviso "El nombre o la clave de la red tienen tildes o símbolos raros; revisa WIFI_SSID/WIFI_CLAVE en secretos.h si no conecta."
  fi
  CAMBIO=$(N_SSID="$SSID" N_CLAVE="$CLAVE" N_IP="$IP_PC" N_HOY="$(date +%d/%m/%Y)" python3 - "$SEC" "$RESP/secretos.h.$HOY" <<'PY'
import os, re, shutil, sys
ruta, respaldo = sys.argv[1], sys.argv[2]
t = open(ruta, "rb").read().decode("utf-8")
nl = "\r\n" if "\r\n" in t else "\n"
ssid, clave, hoy = os.environ["N_SSID"], os.environ["N_CLAVE"], os.environ["N_HOY"]
ip = os.environ["N_IP"].split(".")
c = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
quiero = {"WIFI_SSID": c(ssid), "WIFI_CLAVE": c(clave),
          "AGENTE_IP_1": ip[0], "AGENTE_IP_2": ip[1], "AGENTE_IP_3": ip[2], "AGENTE_IP_4": ip[3]}
def valor(k):
    m = re.search(r"^#define " + k + r"[ \t]+(\"(?:[^\"\\]|\\.)*\"|\S+)", t, re.M)
    return m.group(1) if m else None
if all(valor(k) == v for k, v in quiero.items()):
    print("igual"); sys.exit()
shutil.copy2(ruta, respaldo); os.chmod(respaldo, 0o600)
for k, v in quiero.items():
    linea = "#define " + k + " " + v
    if k == "AGENTE_IP_4":
        linea += "   // IP del PC en la red del momento (" + hoy + "); la pone herramientas/poner_en_marcha.sh"
    pat = re.compile(r"^#define " + k + r"\b[^\r\n]*", re.M)
    if not pat.search(t):
        sys.exit("falta #define " + k)
    t = pat.sub(lambda m: linea, t, count=1)
t = re.sub(r"\A// Generado[^\r\n]*", "// Generado por herramientas/poner_en_marcha.sh (" + hoy
           + "): red del celular. No se sube a ningún repositorio.", t)
open(ruta, "wb").write(t.encode("utf-8"))
print("cambio")
PY
)
  unset CLAVE
  case "$CAMBIO" in
    igual)  ok "secretos.h ya tenía la red «$SSID» y la IP $IP_PC" ;;
    cambio) ok "secretos.h actualizado: red «$SSID», agente en $IP_PC (respaldo del anterior en $RESP)" ;;
    *)      falla "No pude actualizar secretos.h: $CAMBIO" ;;
  esac
  HASH=$(sha256sum "$SEC" | cut -d' ' -f1)
  if [ "$CAMBIO" = cambio ] || [ "$FORZAR" = 1 ] || [ "$(cat "$SELLO" 2>/dev/null)" != "$HASH" ]; then
    echo "  Compilando (pio run -e esp32dev)..."
    (cd "$FW" && "$PIO" run -e esp32dev > "$DATOS/compilacion.log" 2>&1) \
      || { tail -n 15 "$DATOS/compilacion.log"; falla "La compilación falló (registro: $DATOS/compilacion.log)."; }
    cp "$FW/.pio/build/esp32dev/firmware.bin" "$PROY/firmware_real/binarios/firmware.bin" || falla "No pude copiar firmware.bin"
    ok "Compilado"
    echo "  Grabando la ESP32 por USB y mirando su arranque ${SEGUNDOS} s (si se queda en «Connecting...», mantén BOOT presionado)..."
    if monitor_serie 1 && grep -q "Hash of data verified" "$SERIE"; then
      echo "$HASH" > "$SELLO"; ok "Firmware grabado y verificado"
    else
      tr -d '\r' < "$SERIE" | tail -n 12 | sed 's/^/        /'
      falla "La grabación falló (registro: $SERIE). ¿Cable de datos? ¿COM ocupado por otro programa?"
    fi
  else
    echo "  La ESP32 ya tiene este firmware; solo la reinicio y miro su arranque ${SEGUNDOS} s..."
    monitor_serie 0 || true
  fi
  WIFI=$(tr -d '\r' < "$SERIE" | grep -o "WiFi conectado (IP [0-9.]*" | tail -1 | grep -o '[0-9.]*$')
  if [ -n "$WIFI" ]; then ok "La ESP32 entró a «$SSID» con IP $WIFI"
  else aviso "La ESP32 no se conectó a «$SSID» en ${SEGUNDOS} s. Casi siempre es la banda: en el celular, Zona Wi-Fi > Banda > 2,4 GHz; luego repite este comando."
  fi
  if tr -d '\r' < "$SERIE" | grep -q "Agente micro-ROS conectado"; then ok "La ESP32 habla con el agente micro-ROS: el carrito ya recibe órdenes"
  elif [ -n "$WIFI" ]; then aviso "La ESP32 tiene WiFi pero no llegó al agente en $IP_PC:8888 (revisa el paso 4 y que Docker esté arriba)."
  fi
  echo "  Arranque completo por serie: $SERIE"
fi

# ---------------------------------------------------------------------------------------------------
paso "Resultado"
if [ "$AVISOS" = 0 ]; then
  echo "  Todo listo. Abre el panel: http://localhost:8088 (o http://$IP_PC:8088 desde otro equipo de la red)."
else
  echo "  Quedaron $AVISOS aviso(s) [!!] arriba; resuélvelos y vuelve a correr este comando."
fi
echo
