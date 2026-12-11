<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({ robot: Object, sim: Object })
const lienzo = ref(null)
const fuenteVideo = ref('/api/simulador/camara.mjpg')
const fotoReal = ref('')
let temporizador = null
let reintento = null

const virtual = computed(() => !!props.sim)
const fuente = computed(() => props.sim?.camara?.fuente || (virtual.value ? 'virtual' : 'esp32cam'))
const etiquetaFuente = computed(() => ({ virtual: 'Cámara virtual del simulador', celular: 'Cámara WiFi del celular', esp32cam: 'Cámara WiFi del celular' }[fuente.value]))
const accion = computed(() => props.robot?.accion)
const errorCamara = computed(() => props.sim?.camara?.error)

// Con el robot real no hay simulador: se muestra la última foto que llegó por ROS 2.
function refrescarReal() {
  if (!virtual.value) fotoReal.value = `/api/robot/camara.jpg?t=${Date.now()}`
}
onMounted(() => { temporizador = setInterval(refrescarReal, 200) })
onBeforeUnmount(() => { clearInterval(temporizador); clearTimeout(reintento) })

function videoCaido() {
  clearTimeout(reintento)
  reintento = setTimeout(() => { fuenteVideo.value = `/api/simulador/camara.mjpg?r=${Date.now()}` }, 1500)
}

// Capa encima del video: piso libre, caja detectada y rumbo elegido por el VLA.
function dibujar() {
  const c = lienzo.value
  if (!c) return
  const ctx = c.getContext('2d')
  const W = c.width, H = c.height
  ctx.clearRect(0, 0, W, H)
  const a = props.robot?.analisis
  if (!a || !props.robot?.mision?.activa) return
  const perfil = a.perfil_libre || []
  const ancho = W / Math.max(perfil.length, 1)
  perfil.forEach((v, i) => {
    const alto = v * H * 0.45
    ctx.fillStyle = v > 0.35 ? 'rgba(52,211,153,0.28)' : 'rgba(248,113,113,0.32)'
    ctx.fillRect(i * ancho + 1, H - alto, ancho - 2, alto)
  })
  if (a.obstaculo && a.obstaculo.x_min != null) {
    const x0 = a.obstaculo.x_min * W, x1 = a.obstaculo.x_max * W
    ctx.strokeStyle = '#fb923c'; ctx.lineWidth = 3
    ctx.strokeRect(x0, H * 0.35, Math.max(x1 - x0, 4), H * 0.45)
    ctx.fillStyle = '#fb923c'; ctx.font = '600 13px system-ui'
    ctx.fillText(a.obstaculo.cerca ? 'CAJA CERCA' : 'caja', x0 + 4, H * 0.35 - 6)
  }
  const d = Math.max(-1, Math.min(1, a.direccion_sugerida ?? 0))
  const ang = d * (Math.PI / 180) * 35
  const x = W / 2, y = H - 8, largo = H * 0.42
  ctx.strokeStyle = '#22d3ee'; ctx.lineWidth = 4; ctx.lineCap = 'round'
  ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + Math.sin(ang) * largo, y - Math.cos(ang) * largo); ctx.stroke()
  ctx.beginPath(); ctx.arc(x + Math.sin(ang) * largo, y - Math.cos(ang) * largo, 6, 0, Math.PI * 2); ctx.fillStyle = '#22d3ee'; ctx.fill()
}
watch(() => props.robot?.analisis, dibujar)
watch(() => props.robot?.mision?.activa, dibujar)
</script>

<template>
  <section class="panel">
    <header>
      <h2>Cámara · estado s<sub>t</sub></h2>
      <span class="chip" :class="errorCamara ? 'mal' : 'ok'">{{ etiquetaFuente }}</span>
    </header>
    <div class="marco">
      <img v-if="virtual" :src="fuenteVideo" alt="Video de la cámara del carrito" @error="videoCaido" />
      <img v-else-if="fotoReal" :src="fotoReal" alt="Última foto de la cámara del carrito" @error="() => {}" />
      <canvas ref="lienzo" width="640" height="480" aria-hidden="true"></canvas>
      <div v-if="accion" class="rotulo">
        <span class="accion-nombre" :class="'accion-' + accion.nombre">{{ accion.nombre }}</span>
        <span class="mono">cód {{ accion.codigo }} · {{ accion.binario }} · PWM {{ accion.velocidad }}</span>
      </div>
    </div>
    <p v-if="errorCamara" class="error">{{ errorCamara }} El controlador frena el carrito si pasa más de 1 s sin foto.</p>
    <p v-else class="tenue razon">{{ accion?.razon || 'Esperando la primera decisión…' }}</p>
  </section>
</template>

<style scoped>
.marco { position: relative; aspect-ratio: 4 / 3; border-radius: 10px; overflow: hidden; background: #000; border: 1px solid var(--borde); }
.marco img, .marco canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
.marco img { object-fit: cover; image-rendering: auto; }
.rotulo {
  position: absolute; left: 10px; top: 10px; display: flex; flex-direction: column; gap: 2px;
  padding: 6px 10px; border-radius: 8px; background: rgba(5, 10, 20, .72); font-size: .85rem;
}
.razon { margin: 10px 0 0; min-height: 2.6em; }
.error { margin: 10px 0 0; color: var(--rojo); font-size: .9rem; }
</style>
