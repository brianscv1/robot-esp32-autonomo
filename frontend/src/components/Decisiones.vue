<script setup>
import { computed } from 'vue'

const props = defineProps({ robot: Object })
const filas = computed(() => props.robot?.historial || [])
const hora = (iso) => (iso ? new Date(iso).toLocaleTimeString('es-CO', { hour12: false }) : '')
const origen = { vla: 'VLA', manual: 'Manual', seguridad: 'Seguridad', mision: 'Misión', inicio: '—' }
</script>

<template>
  <section class="panel">
    <header>
      <h2>Decisiones a<sub>t</sub> = π(s<sub>t</sub>)</h2>
      <span class="tenue">últimas {{ filas.length }} · se guardan en MongoDB</span>
    </header>
    <div class="tabla" role="table" aria-label="Últimas decisiones del controlador">
      <div class="fila cabeza" role="row">
        <span role="columnheader">Hora</span><span role="columnheader">Origen</span><span role="columnheader">Acción</span>
        <span role="columnheader">Bits</span><span role="columnheader">PWM</span><span role="columnheader">Razón</span>
      </div>
      <div v-for="(d, i) in filas" :key="d.hora + i" class="fila" role="row">
        <span class="mono tenue" role="cell">{{ hora(d.hora) }}</span>
        <span role="cell"><span class="origen" :class="d.origen">{{ origen[d.origen] || d.origen }}</span></span>
        <span class="accion-nombre" :class="'accion-' + d.nombre" role="cell">{{ d.nombre }}</span>
        <span class="mono" role="cell">{{ d.binario }}</span>
        <span class="mono" role="cell">{{ d.velocidad }}</span>
        <span class="razon" role="cell">{{ d.razon }}</span>
      </div>
      <p v-if="!filas.length" class="tenue">Sin decisiones todavía.</p>
    </div>
  </section>
</template>

<style scoped>
.tabla { max-height: 330px; overflow: auto; font-size: .84rem; }
.fila { display: grid; grid-template-columns: 70px 78px 96px 44px 36px 1fr; gap: 8px; padding: 5px 4px; border-bottom: 1px solid #1a2740; align-items: baseline; }
.cabeza { position: sticky; top: 0; background: var(--panel-2); color: var(--tenue); font-size: .72rem; text-transform: uppercase; }
.origen { font-size: .72rem; padding: 1px 7px; border-radius: 999px; border: 1px solid var(--borde); }
.origen.vla { border-color: var(--cian); color: var(--cian); }
.origen.seguridad { border-color: var(--rojo); color: var(--rojo); }
.origen.manual { border-color: var(--amarillo); color: var(--amarillo); }
.razon { color: var(--texto); }
@media (max-width: 700px) { .fila { grid-template-columns: 62px 1fr 40px; } .fila > :nth-child(2), .fila > :nth-child(4), .fila > :nth-child(5) { display: none; } .razon { grid-column: 1 / -1; } }
</style>
