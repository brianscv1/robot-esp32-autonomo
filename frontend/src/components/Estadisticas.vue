<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { leer } from '../api.js'

const props = defineProps({ datos: Object, error: String })
const episodios = ref([])

async function cargarEpisodios() {
  try { episodios.value = await leer('/api/datos/episodios?limite=6') } catch { /* el error ya se ve arriba */ }
}
onMounted(cargarEpisodios)
watch(() => props.datos?.episodios, cargarEpisodios)
watch(() => props.datos?.vueltasTotales, cargarEpisodios)

const acciones = computed(() => {
  const m = props.datos?.accionesPorTipo || {}
  const total = Object.values(m).reduce((a, b) => a + b, 0) || 1
  return Object.entries(m).map(([nombre, n]) => ({ nombre, n, pct: (n / total) * 100 }))
})
const seg = (v) => (v == null ? '—' : Number(v).toFixed(1) + ' s')
const hora = (iso) => (iso ? new Date(iso).toLocaleString('es-CO', { hour12: false, month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '')
const estado = { en_curso: 'en curso', terminado: 'terminado' }
</script>

<template>
  <section class="panel">
    <header>
      <h2>Backend Spring Boot · MongoDB</h2>
      <span class="chip" :class="error ? 'mal' : datos ? 'ok' : 'aviso'">{{ error ? 'Sin conexión' : 'DAO en línea' }}</span>
    </header>
    <p v-if="error" class="error">{{ error }}</p>
    <template v-else-if="datos">
      <dl class="cifras">
        <div><dt>Decisiones</dt><dd>{{ datos.decisiones.toLocaleString('es-CO') }}</dd></div>
        <div><dt>Episodios</dt><dd>{{ datos.episodios }}</dd></div>
        <div><dt>Vueltas</dt><dd>{{ datos.vueltasTotales }}</dd></div>
        <div><dt>Choques</dt><dd>{{ datos.choquesTotales }}</dd></div>
        <div><dt>Mejor vuelta</dt><dd>{{ seg(datos.mejorVueltaS) }}</dd></div>
        <div><dt>VLA promedio</dt><dd>{{ datos.msPromedioVla != null ? datos.msPromedioVla.toFixed(1) + ' ms' : '—' }}</dd></div>
      </dl>

      <div v-if="acciones.length" class="acciones" aria-label="Acciones elegidas por el VLA">
        <div v-for="a in acciones" :key="a.nombre" class="accion">
          <span class="accion-nombre" :class="'accion-' + a.nombre">{{ a.nombre }}</span>
          <span class="barra"><span :style="{ width: a.pct + '%' }"></span></span>
          <span class="mono tenue">{{ a.n }}</span>
        </div>
      </div>

      <h3>Episodios recientes</h3>
      <ul class="episodios">
        <li v-for="e in episodios" :key="e.id">
          <span class="mono tenue">{{ hora(e.inicio) }}</span>
          <span>{{ e.vueltas }}/{{ e.vueltasMeta ?? '∞' }} vueltas · {{ e.choques }} choques · {{ e.velocidad }}</span>
          <span class="tenue">{{ e.fuenteCamara }} · {{ estado[e.estado] || e.estado }}</span>
        </li>
        <li v-if="!episodios.length" class="tenue">Aún no hay episodios guardados.</li>
      </ul>
    </template>
    <p v-else class="tenue">Cargando…</p>
  </section>
</template>

<style scoped>
.cifras { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin: 0 0 12px; }
.cifras div { background: #0a1120; border: 1px solid var(--borde); border-radius: 8px; padding: 6px 8px; }
dt { font-size: .68rem; color: var(--tenue); text-transform: uppercase; }
dd { margin: 2px 0 0; font-weight: 700; font-size: 1.05rem; }
.acciones { display: flex; flex-direction: column; gap: 4px; margin-bottom: 12px; font-size: .82rem; }
.accion { display: grid; grid-template-columns: 96px 1fr 60px; gap: 8px; align-items: center; }
.barra { height: 8px; border-radius: 4px; background: #0a1120; border: 1px solid var(--borde); overflow: hidden; }
.barra span { display: block; height: 100%; background: linear-gradient(90deg, var(--violeta), var(--cian)); }
h3 { font-size: .8rem; color: var(--tenue); text-transform: uppercase; margin: 6px 0; }
.episodios { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 4px; font-size: .84rem; }
.episodios li { display: grid; grid-template-columns: 110px 1fr auto; gap: 8px; padding: 4px 0; border-bottom: 1px solid #1a2740; }
.error { color: var(--rojo); }
@media (max-width: 600px) { .episodios li { grid-template-columns: 1fr; gap: 0; } }
</style>
