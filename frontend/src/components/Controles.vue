<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { enviar } from '../api.js'

const props = defineProps({ robot: Object, sim: Object })
const emit = defineEmits(['cambio-mundo'])

const velocidad = ref('normal')
const vueltas = ref(2)
const orden = ref('')
const urlCelular = ref('')
const mensaje = ref('')
const error = ref('')
const ocupado = ref(false)

const activa = computed(() => !!props.robot?.mision?.activa)
const virtual = computed(() => !!props.sim)
const fuente = computed(() => props.sim?.camara?.fuente || 'virtual')
const hayCajas = computed(() => (props.sim?.mundo?.obstaculos ?? 0) > 0)
const escenario = computed(() => props.sim?.mundo?.escenario || 'circuito')
const ESCENARIOS = [
  { id: 'circuito', t: 'Circuito de clase' },
  { id: 'aleatorio', t: 'Circuito al azar' },
  { id: 'salon', t: 'Salón con puertas' },
]
const progreso = computed(() => {
  const m = props.robot?.mision, hechas = props.robot?.progreso_mision?.vueltas
  if (!m?.activa) return ''
  return m.vueltas ? `Vuelta ${Math.min((hechas ?? 0) + 1, m.vueltas)} de ${m.vueltas}` : 'Vueltas sin límite'
})

watch(() => props.robot?.mision?.velocidad, (v) => { if (v && activa.value) velocidad.value = v })
watch(() => props.sim?.camara?.url_celular, (u) => { if (u && !urlCelular.value) urlCelular.value = u }, { immediate: true })

async function hacer(fn, ok) {
  ocupado.value = true; error.value = ''; mensaje.value = ''
  try { const r = await fn(); mensaje.value = typeof ok === 'function' ? ok(r) : ok }
  catch (e) { error.value = e.message }
  finally { ocupado.value = false }
}

const arrancar = () => hacer(() => enviar('/api/robot/mision', { activa: true, velocidad: velocidad.value, vueltas: vueltas.value || null }), 'Misión iniciada: el VLA decide cada 125 ms.')
const parar = () => hacer(() => enviar('/api/robot/detener'), 'Carrito detenido.')
const cambiarVelocidad = (v) => {
  velocidad.value = v
  if (activa.value) hacer(() => enviar('/api/robot/mision', { activa: true, velocidad: v }), `Velocidad ${v}.`)
}
const mandarOrden = () => {
  if (!orden.value.trim()) return
  hacer(() => enviar('/api/robot/orden', { texto: orden.value.trim() }), (r) => `LLM (${r.motor}): ${r.respuesta}`)
}
const ejemplos = ['Ve al cono naranja', 'Busca el baño', '¿Dónde está la silla?', 'Da 3 vueltas rápido', 'Detente']

const usarCamara = (f) => hacer(async () => {
  await enviar('/api/simulador/config', f === 'celular' ? { fuente_camara: 'celular', url_celular: urlCelular.value.trim() } : { fuente_camara: 'virtual' })
}, f === 'celular' ? 'Cámara del celular conectada.' : 'Cámara virtual.')

const mundo = (cuerpo, texto) => hacer(async () => { await enviar('/api/simulador/config', cuerpo); emit('cambio-mundo') }, texto)
// Otro lugar: el circuito de clase es siempre el mismo; el circuito al azar y el salón cambian con la semilla.
const semillaNueva = () => Math.floor(Math.random() * 100000)
const elegirEscenario = (id) => mundo({ escenario: id, semilla: semillaNueva() },
  `${ESCENARIOS.find((e) => e.id === id).t}: listo. Detén el carrito antes de cambiar de lugar.`)
const otroLugar = () => mundo({ escenario: escenario.value, semilla: semillaNueva() }, 'Lugar nuevo generado al azar.')

// Control manual: el ESP32 tiene un watchdog de 500 ms, así que se repite la orden mientras se mantiene pulsado.
let repetidor = null
function manualInicio(codigo) {
  manualFin()
  const envio = () => enviar('/api/robot/manual', { codigo, velocidad: 170 }).catch((e) => { error.value = e.message })
  envio(); repetidor = setInterval(envio, 200)
}
function manualFin() {
  if (repetidor) { clearInterval(repetidor); repetidor = null; enviar('/api/robot/manual', { codigo: 0, velocidad: 0 }).catch(() => {}) }
}
onBeforeUnmount(manualFin)
const pad = [
  { c: 5, t: '↖', n: 'Curva izquierda' }, { c: 1, t: '↑', n: 'Adelante' }, { c: 6, t: '↗', n: 'Curva derecha' },
  { c: 3, t: '⟲', n: 'Girar a la izquierda' }, { c: 0, t: '■', n: 'Alto' }, { c: 4, t: '⟳', n: 'Girar a la derecha' },
  { c: null }, { c: 2, t: '↓', n: 'Atrás' }, { c: null },
]
</script>

<template>
  <section class="panel">
    <header>
      <h2>Controles</h2>
      <span class="chip" :class="activa ? 'ok' : 'aviso'">{{ activa ? 'Autónomo' : 'Detenido' }}</span>
    </header>

    <div class="grupo">
      <div class="fila">
        <button class="boton primario grande" :disabled="ocupado || activa" @click="arrancar">▶ Iniciar recorrido</button>
        <button class="boton peligro grande" :disabled="ocupado" @click="parar">■ Detener</button>
      </div>
      <p v-if="progreso" class="tenue">{{ progreso }}</p>
      <div class="fila">
        <span class="etiqueta">Velocidad</span>
        <button v-for="v in ['lenta', 'normal', 'rapida']" :key="v" class="boton chico" :class="{ activo: velocidad === v }" @click="cambiarVelocidad(v)">
          {{ v === 'rapida' ? 'rápida' : v }}
        </button>
      </div>
      <label class="fila">
        <span class="etiqueta">Vueltas</span>
        <input v-model.number="vueltas" class="campo corto" type="number" min="1" max="10" :disabled="activa" />
      </label>
    </div>

    <form class="grupo" @submit.prevent="mandarOrden">
      <label class="etiqueta" for="orden">Orden en lenguaje natural (LLM)</label>
      <div class="fila">
        <input id="orden" v-model="orden" class="campo" maxlength="300" placeholder="Ej.: ve al cono naranja o da dos vueltas despacio" />
        <button class="boton" :disabled="ocupado || !orden.trim()">Enviar</button>
      </div>
      <div class="fila ejemplos">
        <button v-for="e in ejemplos" :key="e" type="button" class="boton chico" @click="orden = e">{{ e }}</button>
      </div>
    </form>

    <div v-if="virtual" class="grupo">
      <span class="etiqueta">Cámara del carrito</span>
      <div class="fila">
        <button class="boton chico" :class="{ activo: fuente === 'virtual' }" @click="usarCamara('virtual')">Virtual</button>
        <button class="boton chico" :class="{ activo: fuente === 'celular' }" :disabled="!urlCelular.trim()" @click="usarCamara('celular')">Celular o casco por WiFi</button>
      </div>
      <input v-model="urlCelular" class="campo" maxlength="200" placeholder="http://192.168.1.50:8080/shot.jpg" aria-label="Dirección de la cámara WiFi" />
      <p class="tenue nota">Celular con «IP Webcam» (<code>/shot.jpg</code> o <code>/video</code>) o cámara de casco por RTSP (<code>rtsp://…</code>). Misma red WiFi; solo direcciones de la red local.</p>
    </div>

    <div v-if="virtual" class="grupo">
      <span class="etiqueta">Lugar de prueba</span>
      <div class="fila">
        <button v-for="e in ESCENARIOS" :key="e.id" class="boton chico" :class="{ activo: escenario === e.id }"
                :disabled="ocupado || activa" @click="elegirEscenario(e.id)">{{ e.t }}</button>
      </div>
      <div class="fila">
        <button v-if="escenario !== 'circuito'" class="boton chico" :disabled="ocupado || activa" @click="otroLugar">Otro al azar</button>
        <button v-if="escenario !== 'salon'" class="boton chico" @click="mundo({ obstaculos: !hayCajas }, hayCajas ? 'Cajas retiradas.' : 'Cajas puestas.')">{{ hayCajas ? 'Quitar cajas' : 'Poner cajas' }}</button>
        <button class="boton chico" @click="mundo({ caja_aleatoria: true }, 'Caja nueva en un lugar al azar.')">Caja al azar</button>
        <button class="boton chico" @click="mundo({ reiniciar: true }, 'Carrito en la salida.')">Reiniciar</button>
      </div>
      <p v-if="activa" class="tenue nota">Para cambiar de lugar, primero detén el carrito.</p>
    </div>

    <div class="grupo">
      <span class="etiqueta">Manual (mantener pulsado)</span>
      <div class="pad" @pointerleave="manualFin">
        <template v-for="(b, i) in pad" :key="i">
          <button v-if="b.c !== null" class="boton" :aria-label="b.n" :title="b.n"
                  @pointerdown.prevent="manualInicio(b.c)" @pointerup="manualFin" @pointercancel="manualFin"
                  @keydown.enter.prevent="manualInicio(b.c)" @keyup.enter="manualFin">{{ b.t }}</button>
          <span v-else></span>
        </template>
      </div>
    </div>

    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-else-if="mensaje" class="ok" role="status">{{ mensaje }}</p>
  </section>
</template>

<style scoped>
.grupo { display: flex; flex-direction: column; gap: 8px; padding: 10px 0; border-top: 1px solid var(--borde); }
.grupo:first-of-type { border-top: 0; padding-top: 0; }
.fila { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.fila .campo { flex: 1; min-width: 140px; }
.etiqueta { font-size: .78rem; color: var(--tenue); text-transform: uppercase; letter-spacing: .04em; min-width: 70px; }
.grande { flex: 1; padding: 11px 14px; }
.chico { padding: 5px 10px; font-size: .85rem; }
.corto { width: 80px; flex: 0 0 auto; }
.ejemplos .boton { font-size: .78rem; color: var(--tenue); }
.nota { margin: 0; font-size: .78rem; }
.pad { display: grid; grid-template-columns: repeat(3, 52px); gap: 6px; touch-action: none; user-select: none; }
.pad .boton { height: 46px; font-size: 1.2rem; padding: 0; }
.pad .boton:active { background: #0e3a4a; border-color: var(--cian); }
.error { color: var(--rojo); margin: 6px 0 0; font-size: .9rem; }
.ok { color: var(--verde); margin: 6px 0 0; font-size: .9rem; }
</style>
