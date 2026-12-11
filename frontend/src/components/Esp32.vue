<script setup>
import { computed } from 'vue'

const props = defineProps({ sim: Object, robot: Object })
const fw = computed(() => props.sim?.firmware)

// Puente H (L298N / TB6612): IN1-IN2 mueven el motor izquierdo, IN3-IN4 el derecho.
// El firmware manda los pines en orden IN1..IN4 con su número real (ESP32-WROOM-32 DevKit: 33, 25, 26, 27).
const FUNCIONES = ['IN1 · izq. adelante', 'IN2 · izq. atrás', 'IN3 · der. adelante', 'IN4 · der. atrás']
const PINES_POR_DEFECTO = ['GPIO33', 'GPIO25', 'GPIO26', 'GPIO27']
const pines = computed(() => {
  const p = fw.value?.pines || {}
  const nombres = Object.keys(p).length === 4 ? Object.keys(p) : PINES_POR_DEFECTO
  return nombres.map((pin, i) => ({ pin, fn: FUNCIONES[i], v: p[pin] ?? 0 }))
})
const motor = (a, b) => (a > 0 ? `adelante ${Math.round((a / 255) * 100)} %` : b > 0 ? `atrás ${Math.round((b / 255) * 100)} %` : 'quieto')
const motores = computed(() => {
  const [i1, i2, i3, i4] = pines.value.map((x) => x.v)
  return { izq: motor(i1, i2), der: motor(i3, i4) }
})
const ros = computed(() => props.robot?.ros)
</script>

<template>
  <section class="panel">
    <header>
      <h2>ESP32 · firmware</h2>
      <span v-if="fw" class="chip" :class="fw.watchdog_activo ? 'aviso' : 'ok'">
        {{ fw.watchdog_activo ? 'Watchdog: motores apagados' : 'Recibiendo órdenes' }}
      </span>
      <span v-else class="chip" :class="ros?.robot_conectado ? 'ok' : 'mal'">ESP32-WROOM-32 real {{ ros?.robot_conectado ? 'conectada' : 'sin datos' }}</span>
    </header>

    <template v-if="fw">
      <div class="comando">
        <div>
          <span class="tenue">Último comando</span>
          <strong class="accion-nombre" :class="'accion-' + fw.nombre">{{ fw.nombre }}</strong>
        </div>
        <div class="mono bits" :aria-label="'Código ' + fw.codigo + ' en binario ' + fw.binario">
          <span v-for="(b, i) in fw.binario" :key="i" :class="{ uno: b === '1' }">{{ b }}</span>
        </div>
        <div><span class="tenue">PWM</span><strong class="mono">{{ fw.velocidad }}</strong></div>
      </div>

      <ul class="pines">
        <li v-for="p in pines" :key="p.pin">
          <span class="mono nombre">{{ p.pin }}</span>
          <span class="tenue fn">{{ p.fn }}</span>
          <span class="barra"><span :style="{ width: (p.v / 255) * 100 + '%' }"></span></span>
          <span class="mono valor">{{ p.v }}</span>
        </li>
      </ul>
      <p class="motores">Motor izquierdo: <strong>{{ motores.izq }}</strong> · Motor derecho: <strong>{{ motores.der }}</strong></p>

      <dl class="cuenta">
        <div><dt>Paquetes</dt><dd class="mono">{{ fw.paquetes_recibidos }}</dd></div>
        <div><dt>Descartados</dt><dd class="mono">{{ fw.paquetes_descartados }}</dd></div>
        <div><dt>Disparos watchdog</dt><dd class="mono">{{ fw.watchdog_disparos }}</dd></div>
        <div><dt>Último paquete</dt><dd class="mono">{{ fw.ms_desde_ultimo_paquete }} ms</dd></div>
      </dl>
    </template>
    <p v-else class="tenue">
      En modo real el estado de los pines lo maneja la placa. El panel ve los mensajes de ROS 2:
      {{ ros?.mensajes_publicados ?? 0 }} comandos publicados, última foto hace {{ ros?.edad_foto_s ?? '—' }} s.
    </p>
  </section>
</template>

<style scoped>
.comando { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 12px; }
.comando > div { display: flex; flex-direction: column; gap: 2px; }
.comando strong { font-size: 1.1rem; }
.comando > .bits { flex-direction: row; gap: 4px; }
.bits span { width: 26px; height: 32px; display: grid; place-items: center; border-radius: 6px; background: #0a1120; border: 1px solid var(--borde); color: var(--tenue); font-weight: 700; }
.bits span.uno { color: #020617; background: var(--cian); border-color: var(--cian); box-shadow: 0 0 10px #22d3ee88; }
.pines { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.pines li { display: grid; grid-template-columns: 62px 1fr 90px 34px; align-items: center; gap: 8px; font-size: .85rem; }
.fn { font-size: .78rem; }
.barra { height: 10px; border-radius: 5px; background: #0a1120; border: 1px solid var(--borde); overflow: hidden; }
.barra span { display: block; height: 100%; background: linear-gradient(90deg, var(--verde), var(--cian)); transition: width .1s linear; }
.valor { text-align: right; }
.motores { margin: 10px 0; font-size: .88rem; }
.cuenta { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; margin: 0; }
.cuenta div { background: #0a1120; border: 1px solid var(--borde); border-radius: 8px; padding: 5px 7px; }
dt { font-size: .66rem; color: var(--tenue); text-transform: uppercase; }
dd { margin: 2px 0 0; font-weight: 700; }
@media (max-width: 500px) { .cuenta { grid-template-columns: repeat(2, minmax(0, 1fr)); } .pines li { grid-template-columns: 58px 1fr 34px; } .fn { display: none; } }
</style>
