<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { cadaTanto, enviar, leer } from '../api.js'

// Mapa que arma el carrito con su cámara mientras explora. Se dibuja encima del
// circuito real (opcional) para comparar cuánto acierta.
const props = defineProps({ geometria: Object, robot: Object })
const lienzo = ref(null)
const datos = ref(null)
const comparar = ref(true)
const mensaje = ref('')
const error = ref('')
const ocupado = ref(false)
let parar = null

const activo = computed(() => !!datos.value?.activo)
const hayMapa = computed(() => !!datos.value?.mapa)

onMounted(() => {
  parar = cadaTanto(async () => {
    try { datos.value = await leer('/api/robot/mapa') } catch (e) { error.value = e.message; throw e }
  }, 1000)
})
onBeforeUnmount(() => parar && parar())

async function hacer(fn, ok) {
  ocupado.value = true; error.value = ''; mensaje.value = ''
  try { await fn(); mensaje.value = ok; datos.value = await leer('/api/robot/mapa') }
  catch (e) { error.value = e.message }
  finally { ocupado.value = false }
}
const explorar = () => hacer(() => enviar('/api/robot/mapa/explorar'), 'El carrito salió a explorar: el mapa se pinta en vivo.')
const detener = () => hacer(() => enviar('/api/robot/detener'), 'Exploración detenida.')

// ---------- geometría ----------
function dentro([x, y], pol) {
  let si = false
  for (let i = 0, j = pol.length - 1; i < pol.length; j = i++) {
    const [xi, yi] = pol[i], [xj, yj] = pol[j]
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) si = !si
  }
  return si
}
function area(pol) {
  let s = 0
  for (let i = 0, j = pol.length - 1; i < pol.length; j = i++) s += pol[j][0] * pol[i][1] - pol[i][0] * pol[j][1]
  return Math.abs(s) / 2
}
// Piso transitable: dentro del borde exterior, fuera del interior (circuito), de las cajas y de los objetos (salón).
const enPista = (p, g) => dentro(p, g.exterior) && !dentro(p, g.interior) && !g.obstaculos.some((c) => dentro(p, c))
  && !(g.objetos || []).some((o) => dentro(p, o.esquinas))

function limites() {
  const g = props.geometria, d = datos.value
  if (g) return g.exterior
  if (d?.mapa) {
    const { x0, y0, ancho, alto } = d.mapa, r = d.resolucion
    return [[x0, y0], [x0 + ancho * r, y0 + alto * r]]
  }
  return [[-1, -1], [1, 1]]
}
function transformacion(pts, W, H) {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity
  for (const [x, y] of pts) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y) }
  const m = 14
  const s = Math.min((W - 2 * m) / (x1 - x0), (H - 2 * m) / (y1 - y0))
  const ox = (W - s * (x1 - x0)) / 2, oy = (H - s * (y1 - y0)) / 2
  return { s, a: ([x, y]) => [ox + (x - x0) * s, H - (oy + (y - y0) * s)] }
}
function camino(ctx, pts, a, cerrar = true) {
  pts.forEach((p, i) => { const [x, y] = a(p); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y) })
  if (cerrar) ctx.closePath()
}

// Celdas decodificadas: 0 sin ver, 1 piso libre, 2 pared u obstáculo. Fila 0 = y más bajo.
const celdas = computed(() => {
  const m = datos.value?.mapa
  if (!m) return null
  const bin = atob(m.celdas), c = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) c[i] = bin.charCodeAt(i)
  return c
})

// Comparación con el circuito real (solo en el simulador).
const cache = new Map()
const comparacion = computed(() => {
  const g = props.geometria, m = datos.value?.mapa, c = celdas.value
  if (!g || !m || !c || !datos.value.salida_conocida) return null
  const r = datos.value.resolucion
  let libres = 0, bien = 0
  for (let f = 0; f < m.alto; f++) {
    for (let k = 0; k < m.ancho; k++) {
      if (c[f * m.ancho + k] !== 1) continue
      libres++
      const p = [m.x0 + (k + 0.5) * r, m.y0 + (f + 0.5) * r]
      const clave = `${Math.round(p[0] * 1000)},${Math.round(p[1] * 1000)}`
      let si = cache.get(clave)
      if (si === undefined) { si = enPista(p, g); cache.set(clave, si) }
      if (si) bien++
    }
  }
  const pista = area(g.exterior) - area(g.interior) - g.obstaculos.reduce((s, o) => s + area(o), 0)
    - (g.objetos || []).reduce((s, o) => s + area(o.esquinas), 0)
  return {
    cobertura: Math.min(100, Math.round((bien * r * r * 100) / pista)),
    acierto: libres ? Math.round((bien * 100) / libres) : 0,
  }
})
watch(() => props.geometria, () => cache.clear())

function dibujar() {
  const cv = lienzo.value, g = props.geometria, d = datos.value
  if (!cv) return
  const ctx = cv.getContext('2d'), W = cv.width, H = cv.height
  ctx.clearRect(0, 0, W, H)
  const { s, a } = transformacion(limites(), W, H)
  if (g && comparar.value) {
    ctx.beginPath(); camino(ctx, g.exterior, a); camino(ctx, g.interior, a)
    ctx.fillStyle = '#1b2333'; ctx.fill('evenodd')
    ctx.lineWidth = 2; ctx.globalAlpha = 0.45
    ctx.beginPath(); camino(ctx, g.exterior, a); ctx.strokeStyle = '#ef4444'; ctx.stroke()
    ctx.beginPath(); camino(ctx, g.interior, a); ctx.strokeStyle = '#3b82f6'; ctx.stroke()
    for (const caja of g.obstaculos) { ctx.beginPath(); camino(ctx, caja, a); ctx.strokeStyle = '#fb923c'; ctx.stroke() }
    ctx.strokeStyle = '#94a3b8'
    for (const pared of g.paredes || []) { ctx.beginPath(); camino(ctx, pared, a, false); ctx.stroke() }
    for (const o of g.objetos || []) { ctx.beginPath(); camino(ctx, o.esquinas, a); ctx.strokeStyle = `rgb(${o.color.join(',')})`; ctx.stroke() }
    ctx.globalAlpha = 1
  }
  if (!d) return
  const m = d.mapa, c = celdas.value
  if (m && c) {
    // Una imagen del tamaño de la rejilla, escalada sin suavizar: cada celda es un cuadro.
    const img = new ImageData(m.ancho, m.alto)
    for (let f = 0; f < m.alto; f++) {
      for (let k = 0; k < m.ancho; k++) {
        const v = c[f * m.ancho + k]
        if (!v) continue
        const i = ((m.alto - 1 - f) * m.ancho + k) * 4
        if (v === 1) { img.data[i] = 52; img.data[i + 1] = 211; img.data[i + 2] = 153; img.data[i + 3] = 150 }
        else { img.data[i] = 250; img.data[i + 1] = 204; img.data[i + 2] = 21; img.data[i + 3] = 255 }
      }
    }
    const tmp = document.createElement('canvas'); tmp.width = m.ancho; tmp.height = m.alto
    tmp.getContext('2d').putImageData(img, 0, 0)
    const r = d.resolucion, [px, py] = a([m.x0, m.y0 + m.alto * r])
    ctx.imageSmoothingEnabled = false
    ctx.drawImage(tmp, px, py, m.ancho * r * s, m.alto * r * s)
  }
  if (comparar.value && d.real?.length > 1) {
    ctx.setLineDash([5, 6]); ctx.strokeStyle = '#22d3ee'; ctx.lineWidth = 1.5
    ctx.beginPath(); camino(ctx, d.real, a, false); ctx.stroke(); ctx.setLineDash([])
  }
  if (d.estimada?.length > 1) {
    ctx.strokeStyle = '#c4b5fd'; ctx.lineWidth = 2
    ctx.beginPath(); camino(ctx, d.estimada, a, false); ctx.stroke()
  }
  if (d.recorrido_m > 0 || d.activo) {
    const [x, y, th] = d.pose, [cx, cy] = a([x, y]), rr = Math.max(0.12 * s, 5)
    ctx.fillStyle = '#a78bfa'; ctx.beginPath(); ctx.arc(cx, cy, rr, 0, Math.PI * 2); ctx.fill()
    ctx.strokeStyle = '#020617'; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(cx, cy)
    ctx.lineTo(cx + Math.cos(-th) * rr, cy + Math.sin(-th) * rr); ctx.stroke()
  }
}
watch(() => [datos.value, props.geometria, comparar.value], dibujar, { flush: 'post' })
</script>

<template>
  <section class="panel">
    <header>
      <h2>Mapa hecho con la cámara</h2>
      <span v-if="activo" class="chip aviso">Explorando…</span>
      <span v-else-if="hayMapa" class="chip ok">Mapa listo</span>
      <span v-else class="chip">Sin mapa</span>
    </header>

    <div class="botones">
      <button class="boton primario" :disabled="ocupado || activo" @click="explorar">
        {{ hayMapa ? 'Reconstruir mapa' : 'Explorar y mapear' }}
      </button>
      <button class="boton peligro" :disabled="ocupado || !activo" @click="detener">Detener</button>
      <label v-if="geometria" class="casilla">
        <input v-model="comparar" type="checkbox" /> Circuito real, para comparar
      </label>
    </div>
    <p class="estado" role="status">{{ error || mensaje || datos?.estado || 'Cargando…' }}</p>

    <canvas ref="lienzo" width="720" height="460" role="img" aria-label="Mapa del circuito armado con la cámara del carrito"></canvas>

    <ul class="leyenda tenue">
      <li><i style="background:#34d39996"></i>Piso que vio la cámara</li>
      <li><i style="background:#facc15"></i>Pared o caja</li>
      <li><i style="background:#c4b5fd"></i>Dónde cree el carrito que anduvo</li>
      <li v-if="geometria && comparar"><i class="raya"></i>Dónde anduvo de verdad</li>
    </ul>

    <dl v-if="datos" class="cifras">
      <div><dt>Recorrido</dt><dd>{{ datos.recorrido_m.toFixed(1) }} m</dd></div>
      <div><dt>Tiempo</dt><dd>{{ Math.round(datos.tiempo_s) }} s</dd></div>
      <div><dt>Fotos usadas</dt><dd>{{ datos.fotos }}</dd></div>
      <div v-if="comparacion"><dt>Pista cubierta</dt><dd>{{ comparacion.cobertura }} %</dd></div>
      <div v-if="comparacion"><dt>Piso bien ubicado</dt><dd>{{ comparacion.acierto }} %</dd></div>
      <div v-if="datos.error_posicion_m != null"><dt>Desvío de posición</dt><dd>{{ Math.round(datos.error_posicion_m * 100) }} cm</dd></div>
    </dl>

    <p class="nota tenue">
      El carrito no lee el mapa del simulador. Calcula dónde está con los comandos que manda a los motores
      (odometría) y pinta lo que la cámara ve como piso y dónde el piso termina. Termina solo al volver a la salida.
      Con el tiempo la posición se desvía, sobre todo si choca: por eso el mapa se tuerce un poco.
    </p>
  </section>
</template>

<style scoped>
.botones { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 6px; }
.casilla { display: flex; align-items: center; gap: 6px; font-size: .85rem; color: var(--tenue); cursor: pointer; }
.estado { margin: 4px 0 8px; font-size: .9rem; min-height: 1.3em; }
canvas { width: 100%; height: auto; display: block; background: #0a1322; border-radius: 10px; border: 1px solid var(--borde); }
.leyenda { display: flex; flex-wrap: wrap; gap: 4px 14px; list-style: none; padding: 0; margin: 8px 0 0; font-size: .8rem; }
.leyenda i { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }
.leyenda i.raya { height: 0; border-top: 2px dashed #22d3ee; border-radius: 0; vertical-align: 3px; }
.cifras { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 6px; margin: 10px 0 0; }
.cifras div { background: #0a1120; border: 1px solid var(--borde); border-radius: 8px; padding: 6px 8px; }
dt { font-size: .7rem; color: var(--tenue); text-transform: uppercase; letter-spacing: .04em; }
dd { margin: 2px 0 0; font-weight: 700; font-size: 1.05rem; }
.nota { font-size: .8rem; line-height: 1.45; margin: 10px 0 0; }
</style>
