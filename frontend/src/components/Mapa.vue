<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({ sim: Object, geometria: Object, robot: Object })
const lienzo = ref(null)
const mundo = computed(() => props.sim?.mundo)
const esSalon = computed(() => props.geometria?.escenario === 'salon')

function transformacion(g, W, H) {
  const pts = g.exterior
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity
  for (const [x, y] of pts) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y) }
  const m = 14
  const s = Math.min((W - 2 * m) / (x1 - x0), (H - 2 * m) / (y1 - y0))
  const ox = (W - s * (x1 - x0)) / 2, oy = (H - s * (y1 - y0)) / 2
  return { s, a: ([x, y]) => [ox + (x - x0) * s, H - (oy + (y - y0) * s)] }
}

function camino(ctx, pts, a) {
  pts.forEach((p, i) => { const [x, y] = a(p); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y) })
  ctx.closePath()
}

function circuito(ctx, g, a) {
  // Pista: polígono exterior menos el interior.
  ctx.beginPath(); camino(ctx, g.exterior, a); camino(ctx, g.interior, a)
  ctx.fillStyle = '#2a3140'; ctx.fill('evenodd')
  ctx.lineWidth = 3
  ctx.beginPath(); camino(ctx, g.exterior, a); ctx.strokeStyle = '#ef4444'; ctx.stroke()
  ctx.beginPath(); camino(ctx, g.interior, a); ctx.strokeStyle = '#3b82f6'; ctx.stroke()
  if (g.centro?.length) {
    ctx.setLineDash([6, 8]); ctx.lineWidth = 1; ctx.strokeStyle = '#94a3b855'
    ctx.beginPath(); camino(ctx, g.centro, a); ctx.stroke(); ctx.setLineDash([])
  }
  if (g.salida?.length === 2) {
    const [s0, s1] = g.salida.map(a)
    ctx.strokeStyle = '#f8fafc'; ctx.lineWidth = 4; ctx.beginPath(); ctx.moveTo(...s0); ctx.lineTo(...s1); ctx.stroke()
  }
  for (const caja of g.obstaculos) {
    ctx.beginPath(); camino(ctx, caja, a); ctx.fillStyle = '#fb923c'; ctx.fill()
  }
}

function salon(ctx, g, a, s) {
  ctx.beginPath(); camino(ctx, g.exterior, a); ctx.fillStyle = '#2a3140'; ctx.fill()
  ctx.lineWidth = 4; ctx.strokeStyle = '#64748b'; ctx.stroke()
  ctx.lineCap = 'round'
  for (const [p, q] of g.paredes) {
    const [x0, y0] = a(p), [x1, y1] = a(q)
    ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke()
  }
  // Puertas con letrero: un tramo de color y su texto.
  ctx.font = '600 12px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
  for (const pu of g.puertas) {
    const [x0, y0] = a(pu.a), [x1, y1] = a(pu.b)
    ctx.strokeStyle = '#a78bfa'; ctx.lineWidth = 6
    ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke()
    const mx = (x0 + x1) / 2, my = (y0 + y1) / 2, w = ctx.measureText(pu.texto).width + 10
    ctx.fillStyle = '#0a1322ee'; ctx.fillRect(mx - w / 2, my - 9, w, 18)
    ctx.fillStyle = '#e9d5ff'; ctx.fillText(pu.texto, mx, my)
  }
  ctx.lineCap = 'butt'
  for (const o of g.objetos) {
    ctx.beginPath(); camino(ctx, o.esquinas, a)
    ctx.fillStyle = `rgb(${o.color.join(',')})`; ctx.fill()
    ctx.strokeStyle = '#020617aa'; ctx.lineWidth = 1; ctx.stroke()
    if (o.tipo === 'cono' || o.tipo === 'silla') {
      const n = o.esquinas.length
      const [cx, cy] = a([o.esquinas.reduce((t, p) => t + p[0], 0) / n, o.esquinas.reduce((t, p) => t + p[1], 0) / n])
      ctx.font = '11px system-ui'; ctx.fillStyle = '#cbd5e1'
      ctx.fillText(o.nombre, cx, cy - Math.max(0.25 * s, 10))
    }
  }
}

function dibujar() {
  const c = lienzo.value, g = props.geometria, m = mundo.value
  if (!c) return
  const ctx = c.getContext('2d'), W = c.width, H = c.height
  ctx.clearRect(0, 0, W, H)
  if (!g) {
    ctx.fillStyle = '#8fa1bf'; ctx.font = '15px system-ui'; ctx.textAlign = 'center'
    ctx.fillText('Modo robot real: no hay mapa del simulador', W / 2, H / 2)
    return
  }
  const { s, a } = transformacion(g, W, H)
  if (g.escenario === 'salon') salon(ctx, g, a, s)
  else circuito(ctx, g, a)
  if (!m) return
  if (m.rastro?.length > 1) {
    ctx.strokeStyle = '#22d3ee88'; ctx.lineWidth = 2; ctx.beginPath()
    m.rastro.forEach((p, i) => { const [x, y] = a(p); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y) })
    ctx.stroke()
  }
  const car = m.carro, [cx, cy] = a([car.x, car.y]), r = Math.max(car.radio * s, 5)
  // Cono de visión de la cámara (70°).
  ctx.fillStyle = '#22d3ee22'; ctx.beginPath(); ctx.moveTo(cx, cy)
  ctx.arc(cx, cy, r * 6, -car.th - 0.61, -car.th + 0.61); ctx.closePath(); ctx.fill()
  ctx.fillStyle = m.chocando ? '#f87171' : '#22d3ee'
  ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill()
  ctx.strokeStyle = '#020617'; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(cx, cy)
  ctx.lineTo(cx + Math.cos(-car.th) * r, cy + Math.sin(-car.th) * r); ctx.stroke()
}
watch(() => [props.sim, props.geometria], dibujar, { flush: 'post' })

const vueltaActual = computed(() => {
  const t = mundo.value?.tiempos_vuelta
  return t?.length ? t[t.length - 1].toFixed(1) + ' s' : '—'
})

// Búsqueda de un objetivo («ve al cono naranja»): la fase la decide el VLA.
const FASES = {
  buscar: 'Buscando', ir: 'Yendo hacia allá', acercar: 'Acercándose despacio', verificar: 'Comprobando que llegó',
  llegue: 'Llegó', no_encontrado: 'No lo encontró', bloqueado: 'Bloqueado',
}
const busqueda = computed(() => {
  const b = props.robot?.busqueda, e = b?.estado
  const objetivo = b?.objetivo || e?.objetivo
  if (!objetivo || !e?.fase) return null
  const partes = [FASES[e.fase] || e.fase]
  if (e.distancia_m != null) partes.push(`a ~${e.distancia_m.toFixed(1)} m`)
  if (e.segundos != null) partes.push(`${Math.round(e.segundos)} s de 120`)
  return {
    objetivo, texto: partes.join(' · '), mensaje: e.mensaje || '',
    clase: e.fase === 'llegue' ? 'ok' : ['no_encontrado', 'bloqueado'].includes(e.fase) ? 'mal' : 'aviso',
  }
})
</script>

<template>
  <section class="panel">
    <header>
      <h2>{{ esSalon ? 'Salón' : 'Circuito' }}</h2>
      <span v-if="mundo?.sentido_contrario && !esSalon" class="chip mal">Sentido contrario</span>
      <span v-else-if="mundo?.chocando" class="chip mal">¡Choque!</span>
      <span v-else-if="mundo" class="chip ok">Sin choque</span>
    </header>
    <p v-if="busqueda" class="busqueda" :class="busqueda.clase" role="status">
      <strong>«{{ busqueda.objetivo }}»</strong> — {{ busqueda.texto }}
      <span v-if="busqueda.mensaje" class="msg">{{ busqueda.mensaje }}</span>
    </p>
    <canvas ref="lienzo" width="720" height="460" role="img"
            :aria-label="esSalon ? 'Mapa del salón con puertas, objetos y la posición del carrito' : 'Mapa del circuito con la posición del carrito'"></canvas>
    <dl v-if="mundo" class="cifras">
      <template v-if="!esSalon">
        <div><dt>Vueltas</dt><dd>{{ mundo.vueltas }}</dd></div>
        <div><dt>Progreso</dt><dd>{{ Math.round(mundo.progreso_vuelta * 100) }} %</dd></div>
      </template>
      <div v-else><dt>Escenario</dt><dd>semilla {{ mundo.semilla }}</dd></div>
      <div><dt>Choques</dt><dd :class="{ malo: mundo.choques }">{{ mundo.choques }}</dd></div>
      <div v-if="!esSalon"><dt>Última vuelta</dt><dd>{{ vueltaActual }}</dd></div>
      <div><dt>Velocidad</dt><dd>{{ (((mundo.carro.v_izq + mundo.carro.v_der) / 2) * 100).toFixed(0) }} cm/s</dd></div>
    </dl>
  </section>
</template>

<style scoped>
canvas { width: 100%; height: auto; display: block; background: #0a1322; border-radius: 10px; border: 1px solid var(--borde); }
.busqueda { margin: 0 0 8px; padding: 7px 10px; border-radius: 8px; border: 1px solid var(--borde); background: #0a1120; font-size: .9rem; }
.busqueda.ok { border-color: var(--verde); }
.busqueda.mal { border-color: var(--rojo); }
.busqueda.aviso { border-color: var(--cian); }
.busqueda .msg { display: block; color: var(--tenue); font-size: .82rem; margin-top: 2px; }
.cifras { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 6px; margin: 10px 0 0; }
.cifras div { background: #0a1120; border: 1px solid var(--borde); border-radius: 8px; padding: 6px 8px; }
dt { font-size: .7rem; color: var(--tenue); text-transform: uppercase; letter-spacing: .04em; }
dd { margin: 2px 0 0; font-weight: 700; font-size: 1.05rem; }
dd.malo { color: var(--rojo); }
@media (max-width: 500px) { .cifras { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
</style>
