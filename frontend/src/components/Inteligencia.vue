<script setup>
import { computed } from 'vue'

const props = defineProps({ robot: Object })
const vlm = computed(() => props.robot?.vlm)
const llm = computed(() => props.robot?.llm)
const orden = computed(() => props.robot?.ultima_orden)
const errores = computed(() => props.robot?.errores || {})
const a = computed(() => props.robot?.analisis)
const pct = (v) => (v == null ? '—' : Math.round(v * 100) + ' %')
</script>

<template>
  <section class="panel">
    <header>
      <h2>Microservicios de IA</h2>
      <span class="chip" :class="props.robot?.ms_vla != null ? 'ok' : 'aviso'">VLA {{ props.robot?.ms_vla != null ? props.robot.ms_vla + ' ms' : '—' }}</span>
    </header>

    <article>
      <h3><span class="sello vlm">VLM</span> Lo que ve <small class="tenue">{{ vlm?.motor || '' }}</small></h3>
      <p>{{ vlm?.descripcion || 'Sin descripción todavía.' }}</p>
      <p v-if="errores.vlm" class="error">{{ errores.vlm }}</p>
    </article>

    <article v-if="a">
      <h3><span class="sello vla">VLA</span> Piso libre por zona</h3>
      <div class="zonas">
        <div v-for="z in ['izquierda', 'centro', 'derecha']" :key="z">
          <span class="tenue">{{ z }}</span>
          <span class="barra"><span :style="{ width: (a.zonas?.[z] ?? 0) * 100 + '%' }"></span></span>
          <span class="mono">{{ pct(a.zonas?.[z]) }}</span>
        </div>
      </div>
      <p class="tenue">Despeje al frente: {{ a.despeje_frente_m != null ? a.despeje_frente_m.toFixed(2) + ' m' : '—' }} · Sentido: {{ a.sentido || '—' }}</p>
      <p v-if="errores.vla" class="error">{{ errores.vla }}</p>
    </article>

    <article>
      <h3><span class="sello llm">LLM</span> Supervisor <small class="tenue">{{ llm?.motor || '' }}</small></h3>
      <p>{{ llm?.comentario || 'Revisa el recorrido cada 5 s.' }}</p>
      <p v-if="llm?.velocidad_sugerida" class="tenue">Velocidad sugerida: {{ llm.velocidad_sugerida }}</p>
      <p v-if="errores.llm" class="error">{{ errores.llm }}</p>
    </article>

    <article v-if="orden">
      <h3>Última orden</h3>
      <p class="cita">«{{ orden.texto }}»</p>
      <p :class="orden.entendida ? '' : 'error'">{{ orden.respuesta }}</p>
    </article>
  </section>
</template>

<style scoped>
article { padding: 8px 0; border-top: 1px solid var(--borde); }
article:first-of-type { border-top: 0; padding-top: 0; }
h3 { font-size: .9rem; display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
p { margin: 4px 0; font-size: .9rem; line-height: 1.45; }
.sello { font-size: .7rem; padding: 2px 7px; border-radius: 6px; font-weight: 700; color: #020617; }
.sello.vlm { background: var(--violeta); } .sello.vla { background: var(--cian); } .sello.llm { background: var(--amarillo); }
.zonas { display: flex; flex-direction: column; gap: 4px; }
.zonas div { display: grid; grid-template-columns: 70px 1fr 44px; align-items: center; gap: 8px; font-size: .82rem; }
.barra { height: 8px; border-radius: 4px; background: #0a1120; border: 1px solid var(--borde); overflow: hidden; }
.barra span { display: block; height: 100%; background: var(--verde); }
.cita { font-style: italic; color: var(--tenue); }
.error { color: var(--rojo); }
</style>
