<script setup>
import { computed } from 'vue'

const props = defineProps({ robot: Object, sim: Object, salud: Object, datos: Object })

const ok = computed(() => ({
  vue: true,
  gateway: !!(props.robot || props.datos || props.salud?.vla),
  llm: !!props.salud?.llm,
  vlm: !!props.salud?.vlm,
  vla: !!props.salud?.vla,
  spring: !!props.datos,
  mongo: !!props.datos,
  ros: !!props.robot,
  esp: !!props.robot?.ros?.robot_conectado,
}))

const nodos = computed(() => [
  { id: 'vue', x: 24, y: 168, w: 140, t: 'Vue 3', s: 'panel web' },
  { id: 'gateway', x: 196, y: 168, w: 150, t: 'API Gateway', s: 'Nginx' },
  { id: 'llm', x: 388, y: 30, w: 170, t: 'LLM', s: `órdenes · ${props.salud?.llm?.motor || '—'}` },
  { id: 'vlm', x: 388, y: 118, w: 170, t: 'VLM', s: `describe · ${props.salud?.vlm?.motor || '—'}` },
  { id: 'vla', x: 388, y: 206, w: 170, t: 'VLA', s: props.robot?.ms_vla != null ? `decide · ${props.robot.ms_vla} ms` : 'decide la acción' },
  { id: 'spring', x: 388, y: 304, w: 170, t: 'Spring Boot', s: 'backend · DAO' },
  { id: 'mongo', x: 604, y: 266, w: 160, t: 'MongoDB', s: props.datos ? `${props.datos.decisiones.toLocaleString('es-CO')} decisiones` : 'datos' },
  { id: 'ros', x: 604, y: 96, w: 160, t: 'ROS 2 Humble', s: 'π(aₜ | sₜ) · 8 Hz' },
  { id: 'esp', x: 952, y: 96, w: 214, t: props.sim ? 'ESP32 virtual' : 'ESP32-WROOM-32 real', s: props.sim ? 'simulador · mismos tópicos' : 'micro-ROS por WiFi' },
])

// Cada flecha: [desde, hasta, camino SVG]
const flechas = [
  ['vue', 'gateway', 'M164 198 H196'],
  ['gateway', 'llm', 'M346 190 C366 190 366 60 388 60'],
  ['gateway', 'vlm', 'M346 194 C368 194 368 148 388 148'],
  ['gateway', 'vla', 'M346 204 C368 204 368 236 388 236'],
  ['gateway', 'spring', 'M346 210 C366 210 366 334 388 334'],
  ['gateway', 'ros', 'M271 168 C271 20 590 20 640 96'],
  ['llm', 'mongo', 'M558 60 C590 60 590 280 604 284'],
  ['vlm', 'mongo', 'M558 148 C584 148 584 288 604 290'],
  ['vla', 'mongo', 'M558 236 C580 236 580 294 604 296'],
  ['spring', 'mongo', 'M558 334 C580 334 580 304 604 302'],
  ['ros', 'vla', 'M604 140 C580 140 580 230 558 230'],
  ['ros', 'vlm', 'M604 126 C584 126 584 142 558 142'],
  ['ros', 'llm', 'M620 96 C620 60 580 54 558 54'],
  ['ros', 'spring', 'M684 166 C684 250 600 328 558 328'],
]
const activa = (a, b) => ok.value[a] && ok.value[b]
const enMision = computed(() => !!props.robot?.mision?.activa)
</script>

<template>
  <section class="panel">
    <header>
      <h2>Arquitectura en vivo</h2>
      <span class="tenue">verde = responde · rojo = sin respuesta</span>
    </header>
    <div class="lienzo">
      <svg viewBox="0 0 1190 380" role="img" aria-label="Diagrama: Vue, API Gateway, microservicios LLM, VLM y VLA, Spring Boot, MongoDB y ROS 2 dentro de Docker, conectados por WiFi al ESP32">
        <defs>
          <marker id="punta" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10 z" fill="#64748b" />
          </marker>
        </defs>
        <rect x="8" y="8" width="788" height="364" rx="16" class="docker" />
        <text x="22" y="30" class="titulo-grupo">Docker · docker compose</text>
        <rect x="376" y="20" width="194" height="256" rx="12" class="grupo" />
        <text x="473" y="292" class="nota" text-anchor="middle">microservicios de IA</text>

        <path v-for="f in flechas" :key="f[0] + f[1]" :d="f[2]" class="flecha" :class="{ viva: activa(f[0], f[1]) && enMision, caida: !activa(f[0], f[1]) }" marker-end="url(#punta)" />

        <!-- Tópicos de ROS 2 por WiFi -->
        <path d="M764 120 H952" class="flecha topico" :class="{ viva: ok.esp && enMision, caida: !ok.esp }" marker-end="url(#punta)" />
        <path d="M952 150 H764" class="flecha topico" :class="{ viva: ok.esp, caida: !ok.esp }" marker-end="url(#punta)" />
        <text x="858" y="110" class="topico-txt" text-anchor="middle">/car/command · /car/speed</text>
        <text x="858" y="170" class="topico-txt" text-anchor="middle">/camera/image/compressed</text>
        <text x="858" y="186" class="topico-txt" text-anchor="middle">/robot/estado</text>
        <text x="858" y="86" class="nota" text-anchor="middle">tópicos ROS 2 · WiFi (UDP)</text>

        <g v-for="n in nodos" :key="n.id" :class="['nodo', ok[n.id] ? 'ok' : 'mal']">
          <rect :x="n.x" :y="n.y" :width="n.w" height="60" rx="10" />
          <circle :cx="n.x + 14" :cy="n.y + 18" r="5" />
          <text :x="n.x + 26" :y="n.y + 23" class="t">{{ n.t }}</text>
          <text :x="n.x + 14" :y="n.y + 45" class="s">{{ n.s }}</text>
        </g>

        <g class="hardware">
          <rect x="952" y="216" width="214" height="96" rx="10" />
          <text x="966" y="240" class="s">Pines del puente H</text>
          <text x="966" y="262" class="t">2 motores DC</text>
          <text x="966" y="282" class="s">IN1–IN4: D33 · D25 · D26 · D27</text>
          <text x="966" y="300" class="s">cámara: {{ sim?.camara?.fuente === 'celular' ? 'celular por WiFi' : sim ? 'virtual' : 'celular por WiFi' }}</text>
          <path d="M1059 156 V216" class="flecha" marker-end="url(#punta)" />
        </g>
      </svg>
    </div>
  </section>
</template>

<style scoped>
.lienzo { overflow-x: auto; }
svg { width: 100%; min-width: 760px; height: auto; display: block; }
.docker { fill: #0b1a2e66; stroke: #2496ed; stroke-dasharray: 6 6; stroke-width: 1.5; }
.grupo { fill: #a78bfa0d; stroke: #a78bfa55; }
.titulo-grupo { fill: #2496ed; font-size: 13px; font-weight: 700; letter-spacing: .04em; }
.nota { fill: var(--tenue); font-size: 11px; }
.nodo rect { fill: #0e1a2f; stroke-width: 1.5; }
.nodo.ok rect { stroke: #34d39999; } .nodo.mal rect { stroke: #f8717199; }
.nodo.ok circle { fill: var(--verde); } .nodo.mal circle { fill: var(--rojo); }
.t { fill: var(--texto); font-size: 14px; font-weight: 700; }
.s { fill: var(--tenue); font-size: 11.5px; }
.hardware rect { fill: #0e1a2f; stroke: #facc1599; stroke-width: 1.5; }
.flecha { fill: none; stroke: #475569; stroke-width: 1.6; }
.flecha.caida { stroke: #f8717166; stroke-dasharray: 3 5; }
.flecha.viva { stroke: var(--cian); stroke-dasharray: 7 6; animation: fluir 0.9s linear infinite; }
.topico { stroke-width: 2.2; }
.topico-txt { fill: var(--amarillo); font-size: 11px; font-family: "JetBrains Mono", Consolas, monospace; }
@keyframes fluir { to { stroke-dashoffset: -13; } }
</style>
