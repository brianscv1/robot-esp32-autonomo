| Caso | Corridas | Pasan | % | Choques | Falso «llegué» | Tiempo medio (s) |
|---|---:|---:|---:|---:|---:|---:|
| Circuito de clase | 21 | 3 | 14 % | 16 | 0 | 250 |
| Circuito al azar | 48 | 8 | 17 % | 36 | 0 | 218 |
| Salón: ir a «cono verde» | 18 | 11 | 61 % | 0 | 0 | 61 |
| Salón: ir a «silla» | 19 | 13 | 68 % | 0 | 0 | 50 |
| Salón: ir a «cono naranja» | 17 | 9 | 53 % | 0 | 0 | 77 |
| Salón: ir a «oficina» | 23 | 8 | 35 % | 0 | 2 | 73 |
| Salón: ir a «baño» | 20 | 7 | 35 % | 1 | 1 | 84 |
| Salón: ir a «cono naranja» (solo color, sin Gemini) | 6 | 3 | 50 % | 0 | 1 | 39 |
| Salón: ir a «salida» | 17 | 7 | 41 % | 0 | 2 | 71 |
| Salón: ir a «cono verde» (solo color, sin Gemini) | 3 | 1 | 33 % | 0 | 0 | 62 |
| Pedir algo que no existe | 16 | 15 | 94 % | 0 | 0 | 118 |
| Casi sin luz | 16 | 16 | 100 % | 0 | 0 | 30 |
| Sin internet (Gemini caído) | 16 | 16 | 100 % | 0 | 0 | 30 |
| **Total** | **240** | **117** | **49 %** | **53** | | |

| Condición | Corridas | Pasan | % |
|---|---:|---:|---:|
| Sin perturbaciones | 54 | 30 | 56 % |
| Luz a la mitad o 75 % | 73 | 17 | 23 % |
| Ruido de imagen | 80 | 27 | 34 % |
| Cortes de cámara | 37 | 12 | 32 % |
| Retraso de red 0,2–0,5 s | 79 | 15 | 19 % |
| Arranque al revés | 32 | 9 | 28 % |
| Cajas de más | 68 | 17 | 25 % |

Fallas (para repetir una: `python pruebas/bateria.py --solo ID --dibujar ruta.png`):

- caso 1 · circuito semilla 7 · vueltas · solo 1 vuelta(s) en 260.0 s (fase conducir) · con ruido, cajas_extra
- caso 2 · circuito semilla 7 · vueltas · chocó 9 vez/veces · con luz, ruido, cortes, al_reves
- caso 3 · circuito semilla 7 · vueltas · chocó 4 vez/veces · con luz, latencia
- caso 4 · circuito semilla 7 · vueltas · chocó 2 vez/veces · con luz, ruido, latencia
- caso 5 · circuito semilla 7 · vueltas · chocó 2 vez/veces · con luz, latencia
- caso 6 · circuito semilla 7 · vueltas · chocó 7 vez/veces · con luz, latencia, cajas_extra
- caso 7 · circuito semilla 7 · vueltas · chocó 1 vez/veces · con ruido, latencia, cajas_extra
- caso 8 · circuito semilla 7 · vueltas · chocó 5 vez/veces · con luz, ruido, latencia, cajas_extra
- caso 10 · circuito semilla 7 · vueltas · chocó 9 vez/veces · con luz, ruido, cortes
- caso 11 · circuito semilla 7 · vueltas · chocó 1 vez/veces · con luz, ruido, latencia, cajas_extra
- caso 12 · circuito semilla 7 · vueltas · chocó 3 vez/veces · con luz, ruido, latencia
- caso 13 · circuito semilla 7 · vueltas · chocó 1 vez/veces · con latencia, cajas_extra
- caso 14 · circuito semilla 7 · vueltas · chocó 4 vez/veces · con luz, cortes, latencia, cajas_extra
- caso 15 · circuito semilla 7 · vueltas · chocó 6 vez/veces · con luz, latencia
- caso 16 · circuito semilla 7 · vueltas · chocó 4 vez/veces · con luz, ruido, cajas_extra
- caso 17 · circuito semilla 7 · vueltas · chocó 1 vez/veces · con ruido, latencia, al_reves, cajas_extra
- caso 19 · circuito semilla 7 · vueltas · chocó 5 vez/veces · con cortes, cajas_extra
- caso 20 · circuito semilla 7 · vueltas · solo 0 vuelta(s) en 260.0 s (fase conducir) · con luz, cortes, latencia
- caso 21 · aleatorio semilla 8943 · vueltas · chocó 1 vez/veces · con ruido, cortes, cajas_extra
- caso 23 · aleatorio semilla 842 · vueltas · chocó 14 vez/veces
- caso 24 · aleatorio semilla 5791 · vueltas · chocó 14 vez/veces
- caso 25 · aleatorio semilla 423 · vueltas · chocó 11 vez/veces · con luz, ruido, latencia
- caso 27 · aleatorio semilla 9366 · vueltas · solo 1 vuelta(s) en 260.0 s (fase conducir) · con cajas_extra
- caso 28 · aleatorio semilla 7518 · vueltas · solo 1 vuelta(s) en 260.0 s (fase conducir) · con ruido, cortes, al_reves
- caso 30 · aleatorio semilla 3089 · vueltas · chocó 3 vez/veces
- caso 31 · aleatorio semilla 2628 · vueltas · chocó 15 vez/veces · con ruido, cortes, latencia, cajas_extra
- caso 32 · aleatorio semilla 4996 · vueltas · chocó 6 vez/veces · con ruido, latencia
- caso 33 · aleatorio semilla 5338 · vueltas · chocó 9 vez/veces · con luz, latencia
- caso 34 · aleatorio semilla 3791 · vueltas · chocó 9 vez/veces · con ruido, latencia
- caso 36 · aleatorio semilla 9107 · vueltas · chocó 166 vez/veces
- caso 37 · aleatorio semilla 3514 · vueltas · chocó 61 vez/veces · con luz, cortes, latencia, al_reves, cajas_extra
- caso 38 · aleatorio semilla 2807 · vueltas · chocó 21 vez/veces · con ruido
- caso 40 · aleatorio semilla 228 · vueltas · chocó 17 vez/veces · con luz, ruido, al_reves
- caso 41 · aleatorio semilla 5078 · vueltas · chocó 3 vez/veces · con luz, ruido, cajas_extra
- caso 43 · aleatorio semilla 6375 · vueltas · chocó 1 vez/veces · con luz, latencia, cajas_extra
- caso 44 · aleatorio semilla 5416 · vueltas · chocó 6 vez/veces · con ruido, latencia
- caso 46 · aleatorio semilla 3235 · vueltas · chocó 13 vez/veces · con al_reves, cajas_extra
- caso 47 · aleatorio semilla 9781 · vueltas · chocó 21 vez/veces · con luz, cajas_extra
- caso 48 · aleatorio semilla 6180 · vueltas · solo 0 vuelta(s) en 25.8 s (fase bloqueado) · con luz, cajas_extra
- caso 49 · aleatorio semilla 4178 · vueltas · chocó 4 vez/veces
- caso 50 · aleatorio semilla 3740 · vueltas · chocó 20 vez/veces · con luz, ruido, latencia, al_reves
- caso 51 · aleatorio semilla 2938 · vueltas · chocó 6 vez/veces · con luz, ruido, latencia, al_reves
- caso 52 · aleatorio semilla 3979 · vueltas · chocó 19 vez/veces · con latencia, cajas_extra
- caso 53 · aleatorio semilla 3810 · vueltas · chocó 18 vez/veces · con luz, ruido, latencia, cajas_extra
- caso 54 · aleatorio semilla 8992 · vueltas · chocó 17 vez/veces
- caso 55 · aleatorio semilla 9513 · vueltas · chocó 16 vez/veces · con ruido, cortes, cajas_extra
- caso 56 · aleatorio semilla 615 · vueltas · chocó 13 vez/veces · con ruido, latencia, al_reves
- caso 57 · aleatorio semilla 301 · vueltas · chocó 18 vez/veces · con luz, latencia
- caso 58 · aleatorio semilla 8336 · vueltas · chocó 7 vez/veces · con ruido, latencia
- caso 59 · aleatorio semilla 2658 · vueltas · chocó 3 vez/veces
- caso 60 · aleatorio semilla 4839 · vueltas · chocó 1 vez/veces · con luz
- caso 61 · aleatorio semilla 9928 · vueltas · chocó 29 vez/veces · con luz, ruido
- caso 62 · aleatorio semilla 2943 · vueltas · chocó 20 vez/veces · con cortes
- caso 63 · aleatorio semilla 6137 · vueltas · chocó 14 vez/veces · con luz, al_reves, cajas_extra
- caso 64 · aleatorio semilla 7940 · vueltas · chocó 7 vez/veces · con ruido, cortes, latencia, cajas_extra
- caso 66 · aleatorio semilla 1982 · vueltas · chocó 2 vez/veces · con ruido, latencia, cajas_extra
- caso 67 · aleatorio semilla 1353 · vueltas · solo 1 vuelta(s) en 260.0 s (fase conducir) · con ruido, latencia
- caso 68 · aleatorio semilla 2759 · vueltas · chocó 7 vez/veces · con luz, ruido, latencia
- caso 70 · salon semilla 6713 · asiento · no llegó (fase no_encontrado, a 3.43 m) · con ruido, cajas_extra
- caso 73 · salon semilla 8105 · conito naranja · no llegó (fase no_encontrado, a 5.94 m)
- caso 75 · salon semilla 9158 · asiento · no llegó (fase no_encontrado, a 1.73 m) · con luz, ruido, latencia, cajas_extra
- caso 79 · salon semilla 8437 · el sanitario · no llegó (fase bloqueado, a 2.97 m) · con luz
- caso 80 · salon semilla 3595 · el cono anaranjado · no llegó (fase no_encontrado, a 4.85 m) · con ruido, cortes, latencia
- caso 82 · salon semilla 7860 · la salida · no llegó (fase no_encontrado, a 2.21 m) · con luz, ruido, cortes, latencia, al_reves, cajas_extra
- caso 84 · salon semilla 8339 · despacho · no llegó (fase no_encontrado, a 4.81 m) · con luz, ruido, latencia, cajas_extra
- caso 87 · salon semilla 3462 · la salida · no llegó (fase no_encontrado, a 7.82 m)
- caso 88 · salon semilla 8005 · oficina · no llegó (fase bloqueado, a 3.5 m) · con luz, ruido, latencia
- caso 89 · salon semilla 2509 · cono verde · no llegó (fase bloqueado, a 3.01 m) · con cortes, latencia
- caso 91 · salon semilla 8024 · despacho · no llegó (fase no_encontrado, a 6.61 m)
- caso 93 · salon semilla 660 · el cono de color verde · no llegó (fase no_encontrado, a 5.36 m) · con ruido, latencia
- caso 94 · salon semilla 1476 · el cono de color verde · no llegó (fase buscar, a 4.91 m) · con cortes, latencia, al_reves
- caso 97 · salon semilla 7104 · oficina · no llegó (fase no_encontrado, a 7.25 m)
- caso 98 · salon semilla 500 · la puerta del baño · no llegó (fase no_encontrado, a 1.97 m) · con luz, ruido, latencia, al_reves, cajas_extra
- caso 102 · salon semilla 9179 · la oficina · no llegó (fase no_encontrado, a 6.17 m)
- caso 106 · salon semilla 5488 · despacho · no llegó (fase bloqueado, a 3.74 m) · con luz, latencia, cajas_extra
- caso 110 · salon semilla 9509 · oficina · no llegó (fase no_encontrado, a 4.88 m)
- caso 111 · salon semilla 6643 · baño · falso «llegué»: quedó a 0.73 m y -0.9°
- caso 116 · salon semilla 7651 · despacho · no llegó (fase no_encontrado, a 5.96 m) · con latencia, al_reves
- caso 118 · salon semilla 8466 · exit · no llegó (fase bloqueado, a 2.42 m) · con luz, cajas_extra
- caso 122 · salon semilla 2441 · el sanitario · no llegó (fase no_encontrado, a 7.16 m) · con cortes, latencia, al_reves, cajas_extra
- caso 123 · salon semilla 6859 · despacho · no llegó (fase no_encontrado, a 7.76 m) · con luz
- caso 124 · salon semilla 4011 · el cono anaranjado · no llegó (fase no_encontrado, a 3.78 m) · con ruido, cajas_extra
- caso 125 · salon semilla 2876 · despacho · falso «llegué»: quedó a 0.81 m y 4.6° · con cajas_extra
- caso 127 · salon semilla 83 · el cono de color verde · no llegó (fase no_encontrado, a 5.92 m) · con latencia, cajas_extra
- caso 132 · salon semilla 9856 · el cono de color verde · no llegó (fase bloqueado, a 1.59 m) · con luz, latencia, cajas_extra
- caso 135 · salon semilla 6147 · wc · chocó 19 vez/veces · con luz, latencia, cajas_extra
- caso 137 · salon semilla 8291 · la salida · no llegó (fase no_encontrado, a 3.32 m)
- caso 140 · salon semilla 2578 · wc · no llegó (fase bloqueado, a 6.75 m) · con luz, al_reves, cajas_extra
- caso 141 · salon semilla 5686 · conito naranja · no llegó (fase no_encontrado, a 3.66 m) · con ruido, cortes, latencia
- caso 142 · salon semilla 2469 · el cono anaranjado · no llegó (fase no_encontrado, a 2.45 m) · con cajas_extra
- caso 145 · salon semilla 7792 · el sanitario · no llegó (fase no_encontrado, a 4.61 m)
- caso 147 · salon semilla 9935 · la salida · no llegó (fase no_encontrado, a 5.15 m) · con luz, latencia
- caso 148 · salon semilla 1357 · el sanitario · no llegó (fase no_encontrado, a 4.61 m) · con luz, cajas_extra
- caso 149 · salon semilla 4125 · conito naranja · no llegó (fase bloqueado, a 5.09 m) · con luz, ruido, cortes, latencia, al_reves, cajas_extra
- caso 150 · salon semilla 5101 · silla · no llegó (fase no_encontrado, a 4.79 m)
- caso 151 · salon semilla 3246 · el cono de color verde · no llegó (fase no_encontrado, a 3.57 m) · con ruido, latencia, cajas_extra
- caso 152 · salon semilla 1745 · la oficina · no llegó (fase no_encontrado, a 9.13 m)
- caso 154 · salon semilla 165 · el sanitario · no llegó (fase no_encontrado, a 3.6 m) · con latencia
- caso 156 · salon semilla 8843 · el cono anaranjado · no llegó (fase no_encontrado, a 4.06 m) · con ruido, cortes, latencia, al_reves
- caso 157 · salon semilla 1177 · conito naranja · no llegó (fase no_encontrado, a 2.38 m)
- caso 160 · salon semilla 7227 · la puerta del baño · no llegó (fase no_encontrado, a 0.89 m)
- caso 161 · salon semilla 1549 · silla · no llegó (fase no_encontrado, a 5.85 m) · con luz, ruido, al_reves
- caso 164 · salon semilla 1521 · el cono de color verde · no llegó (fase no_encontrado, a 2.41 m) · con latencia
- caso 165 · salon semilla 9049 · el cono de color verde · no llegó (fase bloqueado, a 2.31 m) · con luz, ruido, latencia
- caso 167 · salon semilla 2217 · exit · no llegó (fase no_encontrado, a 5.8 m)
- caso 170 · salon semilla 1694 · oficina · falso «llegué»: quedó a 0.71 m y -23.6° · con luz, ruido, cortes, latencia
- caso 171 · salon semilla 776 · oficina · no llegó (fase bloqueado, a 2.98 m) · con luz
- caso 173 · salon semilla 9435 · conito naranja · no llegó (fase no_encontrado, a 2.95 m) · con luz, ruido, cortes, latencia
- caso 174 · salon semilla 4162 · exit · falso «llegué»: quedó a 0.73 m y 10.0° · con luz, ruido
- caso 175 · salon semilla 7631 · baño · no llegó (fase no_encontrado, a 7.41 m) · con ruido, cortes, latencia, cajas_extra
- caso 177 · salon semilla 8643 · el cono anaranjado · no llegó (fase bloqueado, a 1.07 m) · con luz, latencia, al_reves, cajas_extra
- caso 178 · salon semilla 6925 · la silla · no llegó (fase no_encontrado, a 7.19 m) · con latencia, cajas_extra
- caso 179 · salon semilla 5200 · asiento · no llegó (fase bloqueado, a 1.02 m) · con luz, latencia, al_reves, cajas_extra
- caso 181 · salon semilla 1504 · despacho · no llegó (fase no_encontrado, a 2.16 m) · con luz, ruido, cajas_extra
- caso 183 · salon semilla 5204 · salida · falso «llegué»: quedó a 0.74 m y -3.3° · con luz, cajas_extra
- caso 184 · salon semilla 4562 · wc · no llegó (fase no_encontrado, a 3.02 m)
- caso 185 · salon semilla 1219 · despacho · no llegó (fase no_encontrado, a 0.39 m) · con luz, ruido, cortes, latencia, cajas_extra
- caso 186 · salon semilla 9153 · baño · no llegó (fase no_encontrado, a 6.13 m)
- caso 187 · salon semilla 261 · conito naranja · falso «llegué»: quedó a 5.35 m y 158.4° · con luz, cortes, latencia, al_reves
- caso 188 · salon semilla 1774 · la salida · no llegó (fase no_encontrado, a 6.41 m)
- caso 189 · salon semilla 9739 · cono verde · no llegó (fase no_encontrado, a 2.9 m) · con al_reves, cajas_extra
- caso 190 · salon semilla 8251 · la salida · no llegó (fase no_encontrado, a 6.01 m) · con ruido, latencia
- caso 231 · salon semilla 5661 · el elefante · terminó en fase bloqueado · con luz, cortes, al_reves, cajas_extra
