<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { cadaTanto, leer } from './api.js'
import Camara from './components/Camara.vue'
import Mapa from './components/Mapa.vue'
import MapaCamara from './components/MapaCamara.vue'
import Controles from './components/Controles.vue'
import Esp32 from './components/Esp32.vue'
import Decisiones from './components/Decisiones.vue'
import Inteligencia from './components/Inteligencia.vue'
import Estadisticas from './components/Estadisticas.vue'
import Arquitectura from './components/Arquitectura.vue'

const robot = ref(null)        // /api/robot/estado     (nodo ROS 2)
const sim = ref(null)          // /api/simulador/estado (robot virtual)
const geometria = ref(null)    // /api/simulador/geometria
const datos = ref(null)        // /api/datos/estadisticas (Spring Boot)
const salud = ref({})
const errores = ref({ robot: '', sim: '', datos: '' })
const paradas = []

async function cargarGeometria() {
  try { geometria.value = await leer('/api/simulador/geometria') } catch { geometria.value = null }
}

onMounted(() => {
  paradas.push(cadaTanto(async () => {
    try { robot.value = await leer('/api/robot/estado'); errores.value.robot = '' } catch (e) { errores.value.robot = e.message; throw e }
  }, 250))
  paradas.push(cadaTanto(async () => {
    try {
      const nuevo = await leer('/api/simulador/estado')
      const m0 = sim.value?.mundo, m1 = nuevo.mundo
      // Otro escenario, otra semilla o cajas nuevas: hay que volver a pedir el dibujo del lugar.
      if (!geometria.value || m1.obstaculos !== m0?.obstaculos || m1.escenario !== m0?.escenario || m1.semilla !== m0?.semilla) {
        await cargarGeometria()
      }
      sim.value = nuevo; errores.value.sim = ''
    } catch (e) { sim.value = null; errores.value.sim = e.message; throw e }
  }, 200))
  paradas.push(cadaTanto(async () => {
    try { datos.value = await leer('/api/datos/estadisticas'); errores.value.datos = '' } catch (e) { errores.value.datos = e.message; throw e }
  }, 3000))
  paradas.push(cadaTanto(async () => {
    const r = {}
    for (const s of ['llm', 'vlm', 'vla']) {
      try { r[s] = await leer(`/api/${s}/salud`) } catch { r[s] = null }
    }
    salud.value = r
  }, 5000))
})
onBeforeUnmount(() => paradas.forEach((p) => p()))

const modoVirtual = computed(() => !!sim.value)
const rosOk = computed(() => !!robot.value?.ros?.robot_conectado || (robot.value?.ros?.edad_foto_s ?? 99) < 1)
</script>

<template>
  <div class="pagina">
    <header class="cabecera">
      <div>
        <h1>Carrito ESP32 autónomo</h1>
        <p class="tenue">Cámara por WiFi → VLA decide a<sub>t</sub> = π(s<sub>t</sub>) → ROS 2 → ESP32 → 2 motores. LLM para las órdenes, VLM para describir la escena.</p>
      </div>
      <div class="chips">
        <span class="chip" :class="robot ? 'ok' : 'mal'">ROS 2 {{ robot ? 'en línea' : 'sin conexión' }}</span>
        <span class="chip" :class="rosOk ? 'ok' : 'aviso'">Robot {{ modoVirtual ? 'virtual' : 'real' }} {{ rosOk ? 'conectado' : 'sin datos' }}</span>
        <span class="chip" :class="salud.vla ? 'ok' : 'mal'">VLA</span>
        <span class="chip" :class="salud.vlm ? 'ok' : 'mal'">VLM · {{ salud.vlm?.motor || '—' }}</span>
        <span class="chip" :class="salud.llm ? 'ok' : 'mal'">LLM · {{ salud.llm?.motor || '—' }}</span>
        <span class="chip" :class="datos ? 'ok' : 'mal'">Spring Boot + MongoDB</span>
      </div>
    </header>

    <main class="rejilla">
      <Camara class="a-camara" :robot="robot" :sim="sim" />
      <Mapa class="a-mapa" :sim="sim" :geometria="geometria" :robot="robot" />
      <Controles class="a-controles" :robot="robot" :sim="sim" @cambio-mundo="cargarGeometria" />
      <Esp32 class="a-esp32" :sim="sim" :robot="robot" />
      <Inteligencia class="a-ia" :robot="robot" />
      <MapaCamara class="a-mapacam" :geometria="geometria" :robot="robot" />
      <Decisiones class="a-decisiones" :robot="robot" />
      <Estadisticas class="a-datos" :datos="datos" :error="errores.datos" />
      <Arquitectura class="a-arquitectura" :robot="robot" :sim="sim" :salud="salud" :datos="datos" />
    </main>

    <footer class="tenue pie">
      Simulación para clase: el robot virtual usa los mismos tópicos de ROS 2 que la ESP32-WROOM-32 real.
      El VLA es una política escrita a mano con la interfaz de un VLA aprendido; el VLM y el LLM usan reglas locales salvo que se active Gemini en <code>.env</code>.
    </footer>
  </div>
</template>

<style scoped>
.pagina { max-width: 1500px; margin: 0 auto; padding: 18px 16px 28px; }
.cabecera { display: flex; flex-wrap: wrap; gap: 12px 24px; align-items: flex-end; justify-content: space-between; margin-bottom: 16px; }
.cabecera h1 { font-size: 1.6rem; background: linear-gradient(90deg, var(--cian), var(--violeta)); -webkit-background-clip: text; background-clip: text; color: transparent; }
.cabecera p { margin: 4px 0 0; max-width: 760px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.rejilla {
  display: grid; gap: 14px;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  grid-template-areas:
    "cam cam cam cam cam mapa mapa mapa mapa ctl ctl ctl"
    "esp esp esp esp esp ia ia ia ia ctl ctl ctl"
    "mpc mpc mpc mpc mpc mpc mpc dec dec dec dec dec"
    "dat dat dat dat dat dat dat dat dat dat dat dat"
    "arq arq arq arq arq arq arq arq arq arq arq arq";
}
.a-camara { grid-area: cam; } .a-mapa { grid-area: mapa; } .a-controles { grid-area: ctl; }
.a-esp32 { grid-area: esp; } .a-ia { grid-area: ia; } .a-decisiones { grid-area: dec; }
.a-datos { grid-area: dat; } .a-mapacam { grid-area: mpc; } .a-arquitectura { grid-area: arq; }
@media (max-width: 1100px) {
  .rejilla { grid-template-columns: 1fr 1fr; grid-template-areas: "cam mapa" "ctl ctl" "mpc mpc" "esp ia" "dec dec" "dat dat" "arq arq"; }
}
@media (max-width: 700px) {
  .rejilla { grid-template-columns: 1fr; grid-template-areas: "cam" "mapa" "ctl" "mpc" "esp" "ia" "dec" "dat" "arq"; }
}
.pie { margin-top: 18px; line-height: 1.5; }
</style>
