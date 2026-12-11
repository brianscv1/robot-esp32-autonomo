# Prueba de reconocimiento con Gemini real

- Modelo: gemini-3.5-flash-lite
- Fotos: 30 del salón simulado, a 160×120 px (semilla 11).
- Respondió Gemini en 29 de 30; aciertos 24 de 29 (83 %).

| Resultado | Fotos | Qué significa |
|---|---|---|
| Lo vio y dijo bien dónde | 11 | el carrito puede ir hacia él |
| No estaba a la vista y dijo que no | 13 | el carrito sigue buscando |
| Estaba a la vista y no lo vio | 5 | pierde tiempo; gira y vuelve a mirar |
| Lo vio pero en otro lugar de la foto (error > 0.35) | 0 | iría hacia el lado equivocado |
| Dijo que lo veía y no estaba | 0 | falso positivo: el carrito lo comprueba antes de decir «llegué» |
| Gemini no respondió a tiempo | 1 | el carrito sigue esquivando sin buscar |

Distancia estimada (por el borde de abajo de la caja): error mediano 24 %, máximo 540 %.

## Detalle

| # | Pedido | Verdad | Respuesta | Juicio |
|---|---|---|---|---|
| 0 | «oficina» | sí, x=-0.06, 3.2 m | no — Sin Gemini no puedo reconocer «oficina»: solo busco por color. | sin_respuesta (foto: gemini_real/000_oficina.jpg) |
| 1 | «cono verde» | sí, x=+0.17, 1.0 m | sí, x=+0.17, 1.3 m — cono verde con franja blanca | bien_visto |
| 2 | «cono naranja» | sí, x=+0.05, 1.9 m | no — cono naranja | no_lo_vio (foto: gemini_real/002_cono_naranja.jpg) |
| 3 | «cono naranja» | sí, x=-0.06, 2.4 m | sí, x=-0.07, 2.0 m — cono naranja en el suelo | bien_visto |
| 4 | «cono amarillo» | sí, x=+0.14, 0.5 m | sí, x=+0.14, 0.7 m — un cono amarillo con franja blanca | bien_visto |
| 5 | «caja de cartón» | sí, x=+0.02, 1.9 m | no — caja de cartón en el suelo junto a un cono azul | no_lo_vio (foto: gemini_real/005_caja_de_cartón.jpg) |
| 6 | «caja de cartón» | sí, x=+0.59, 1.7 m | sí, x=+0.58, 3.3 m — caja de cartón marrón en el suelo | bien_visto |
| 7 | «cono morado» | no existe | no — pared y piso vacíos | bien_no_visto |
| 8 | «refrigerador» | no existe | no — pared y piso vacíos | bien_no_visto |
| 9 | «oficina» | sí, x=+0.62, 0.4 m | no — Se ve parcialmente un letrero de oficina pero no la puerta completa hasta el piso. | no_lo_vio (foto: gemini_real/009_oficina.jpg) |
| 10 | «caja de cartón» | sí, x=-0.40, 1.8 m | sí, x=-0.42, 2.2 m — una caja de carton en el suelo | bien_visto |
| 11 | «silla» | sí, x=+0.68, 0.6 m | no — No se observa ninguna silla en la imagen | no_lo_vio (foto: gemini_real/011_silla.jpg) |
| 12 | «cono verde» | sí, x=-0.71, 0.9 m | sí, x=-0.71, 0.7 m — cono verde en el suelo a la izquierda | bien_visto |
| 13 | «oficina» | sí, x=-0.07, 1.1 m | sí, x=-0.06, 7.1 m — Puerta de oficina con letrero | bien_visto |
| 14 | «cono azul» | no (existe, fuera de vista) | no — No se ve ningún cono azul, solo hay un cono verde y uno amarillo. | bien_no_visto |
| 15 | «cono naranja» | sí, x=+0.41, 1.3 m | sí, x=+0.41, 2.7 m — cono naranja en el piso | bien_visto |
| 16 | «cono naranja» | no (existe, fuera de vista) | no — una superficie plana sin objetos visibles | bien_no_visto |
| 17 | «caja de cartón» | no (existe, fuera de vista) | no — paredes o suelo sin objetos visibles | bien_no_visto |
| 18 | «cono naranja» | no (existe, fuera de vista) | no — suelo gris y pared beige vacía | bien_no_visto |
| 19 | «oficina» | sí, x=-0.36, 2.5 m | sí, x=-0.38, 5.0 m — puerta de oficina con letrero | bien_visto |
| 20 | «silla» | no (existe, fuera de vista) | no — una pared blanca y el suelo gris | bien_no_visto |
| 21 | «refrigerador» | no existe | no — una pared y el piso | bien_no_visto |
| 22 | «caja de cartón» | no (existe, fuera de vista) | no — no hay caja de cartón en la imagen | bien_no_visto |
| 23 | «cono amarillo» | no (existe, fuera de vista) | no — una vista borrosa del suelo y la pared | bien_no_visto |
| 24 | «escalera» | no existe | no — pared y suelo vacios | bien_no_visto |
| 25 | «salida» | no (existe, fuera de vista) | no — solo se ve una pared y el suelo sin ninguna salida o letrero | bien_no_visto |
| 26 | «cono amarillo» | sí, x=-0.07, 0.7 m | sí, x=-0.07, 0.9 m — cono amarillo en el suelo frente a una pared | bien_visto |
| 27 | «silla» | no (existe, fuera de vista) | no — pared y piso | bien_no_visto |
| 28 | «caja de cartón» | sí, x=+0.17, 3.6 m | sí, x=+0.17, 3.6 m — una caja de cartón pequeña al fondo del pasillo | bien_visto |
| 29 | «caja de cartón» | sí, x=-0.58, 1.4 m | no — caja de cartón marrón en el suelo | no_lo_vio (foto: gemini_real/029_caja_de_cartón.jpg) |
