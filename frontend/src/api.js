// Todo pasa por el API Gateway (Nginx): el panel nunca habla directo con un contenedor.
async function pedir(url, opciones = {}) {
  const r = await fetch(url, { cache: 'no-store', ...opciones })
  const datos = await r.json().catch(() => ({}))
  if (!r.ok) {
    const detalle = typeof datos.detail === 'string' ? datos.detail : datos.error
    throw new Error(detalle || (r.status === 422 ? 'Datos inválidos.' : `Error ${r.status}`))
  }
  return datos
}

export const leer = (url) => pedir(url)
export const enviar = (url, cuerpo = {}) =>
  pedir(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) })

/** Repite fn cada `ms` sin encimar peticiones. Devuelve la función para pararlo. */
export function cadaTanto(fn, ms) {
  let vivo = true
  const vuelta = async () => {
    if (!vivo) return
    try { await fn() } catch { /* el panel muestra el error en su estado */ }
    if (vivo) setTimeout(vuelta, ms)
  }
  vuelta()
  return () => { vivo = false }
}
