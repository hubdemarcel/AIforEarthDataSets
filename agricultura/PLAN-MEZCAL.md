# Plan: agave para mezcal (DO del mezcal)

Objetivo: medir el agave cultivado para mezcal con el mismo método satelital que el del
tequila (Sentinel-2 2018–2026 y, si sirve, Landsat 2009–2017), empezando por Oaxaca.

## Por qué es más difícil que el tequila

| | Tequila (agave azul) | Mezcal |
|---|---|---|
| Especie | Una (*A. tequilana* Weber azul) | Sobre todo espadín (*A. angustifolia*); además tobalá, tepeztate, arroqueño y otros, muchos silvestres |
| Parcela típica | 5–50 ha, en hileras | 0.5–3 ha, a veces intercalada con milpa |
| Terreno | Valles y lomeríos | Valles semiáridos y laderas con pendiente fuerte |
| Vegetación vecina | Maíz, pastizal, bosque | Matorral xerófilo y selva baja, que en secas se parecen al agave |
| Ciclo | 5–7 años | Espadín 6–8 años; los silvestres no se plantan, se recolectan |
| Referencia oficial | SIAP por municipio, CRT | SIAP por municipio (Oaxaca: 12,138 ha sembradas en 2025), COMERCAM (Oaxaca: 90.7 % de la producción 2024) |

Consecuencias para el método:
- A 20 m un pixel mide 0.04 ha; una parcela de 1 ha son unos 25 pixeles, con mucha orilla
  mezclada. Conviene probar rojo e infrarrojo cercano a 10 m (Sentinel-2 los tiene).
- Landsat (30 m) probablemente no alcanza para fechar plantaciones chicas. La historia
  2009–2017 queda como opcional y solo en zonas de parcelas grandes.
- Los silvestres no tienen "fecha de plantación" y no se pueden contar con estas reglas.
  El resultado será agave **cultivado**, sobre todo espadín.
- Las reglas actuales están calibradas en Jalisco. Sin puntos de verificación en Oaxaca no
  hay forma de saber si los umbrales sirven.

## Fases

0. **Datos de referencia** (sin bajar imágenes)
   - Hecho: municipios de Oaxaca (`datos_externos/municipios_oaxaca.geojson`, 569 de 570).
   - Hecho: SIAP municipal y COMERCAM ya están en `datos_externos/`.
   - Falta: lista oficial de municipios de la DO del mezcal fuera de Oaxaca
     (Guerrero, Durango, San Luis Potosí y Zacatecas completos; partes de Guanajuato,
     Tamaulipas, Michoacán, Puebla, Morelos, Aguascalientes, Sinaloa y Estado de México).
   - Falta: **puntos de verificación** de espadín y de lo que no es agave (matorral, milpa,
     selva baja), unos 200 en la zona de prueba. Es lo que más mejora el resultado.

1. **Prueba con las reglas actuales en 14QQD** (una corrida, ~1.5 h)
   - El mosaico cubre Santiago Matatlán, Tlacolula, Miahuatlán, Ejutla y Sola de Vega.
   - Comparar por municipio contra el SIAP (Miahuatlán 1,265 ha, Matatlán 797, Tlacolula 666).
   - Solo dice qué tan lejos estamos; no se publica como resultado.
   - **Hecho (2026-10-21)**, en `resultados/mezcal/14QQD/`. En los 115 municipios cubiertos al
     95 %+ las reglas del tequila ven 26,573 ha de agave contra 5,865 ha sembradas del SIAP
     (4.5 veces). Más de la mitad es la cohorte "2024" (14,413 ha), probablemente matorral
     que se ve verde en secas con 2025–2026 húmedos; sin ella quedan 12,162 ha (2 veces).
     Matatlán (566 vs 796) y Tlacolula sale por debajo; Ejutla (2,886 vs 279), Sola de Vega
     y Miahuatlán muy por arriba. Las reglas no sirven tal cual: hace falta la fase 2.

2. **Ajuste de reglas para espadín**
   - **Avance (2026-11-12), sin etiquetas humanas, con AlphaEarth** (`mezcal_alphaearth.py`,
     `mezcal_anomalias.py`; resultados en `resultados/mezcal/14QQD/ALPHAEARTH.md` y `ANOMALIAS.md`):
     - La cohorte "2024" no es agave: AlphaEarth confirma 5 % de sus 20,648 ha. Sin ella las reglas
       quedan en 2.1 veces el SIAP (antes 4.5) y 12 de 27 municipios a ±50 % del SIAP (antes 4).
     - Exceso sobre el SIAP por municipio (agave 2018–2023 comparado con el del núcleo
       Matatlán–Tlacolula–San Juan del Río–San Luis Amatlán, forma de parcela y cambio 2018→2025):
       Zoquitlán pasa las tres pruebas (~590 ha probables contra 330 del SIAP): candidato fuerte a
       agave no reportado. Ejutla: ~550 ha parecidas al agave del núcleo (SIAP 279) y otro 44 %
       parecido a cultivo anual (¿espadín intercalado con milpa?). Sola de Vega: el exceso es casi
       todo selva baja; lo parecido al agave (~180 ha) coincide con el SIAP (176).
     - Mapa de agave probable (`mezcal_probable.py`: reglas 2018–2023 + parecido al núcleo + cambio
       2018→2025), `AGAVE_PROBABLE.md` en cada mosaico. 14QQD: correlación con el SIAP por municipio
       sube de 0.57 a 0.73; total 0.7 veces el SIAP (esperable: solo cuenta plantaciones desde 2018).
       Candidatos a agave no reportado: Coatecas Altas (124 ha contra 24 del SIAP), La Pe (123 / 25),
       Ocotlán (132 / 52), Ejutla (509 / 279), Zoquitlán (536 / 330); en 14QRD, San Pedro Quiatoni
       (1,063 / 525).
   - Calibrar umbrales de verdor de secas y amplitud con los puntos de verificación.
   - Probar rojo/infrarrojo a 10 m.
   - Separar matorral xerófilo (verdor estable pero más bajo y disperso) y milpa intercalada.
   - Usar la pendiente: el espadín también se planta en ladera, así que no sirve la regla
     de selva baja que se usa en Jalisco tal cual.

3. **Escalar en Oaxaca**
   - Región mezcalera: 14QQD, 14QRD, 14QPD y vecinos al sur (unos 6–8 mosaicos).
   - Mismo esquema de cola que el tequila (`cola_mosaicos.txt`, `nocturno.py`).

4. **Resto de la DO** según prioridad (Guerrero, Durango, Puebla, Michoacán, San Luis Potosí).

## Decisiones pendientes

- De dónde salen los puntos de verificación: recorridos de campo, contactos en Oaxaca,
  o marcarlos a mano sobre imágenes de alta resolución.
- Si la prueba de la fase 1 se corre ya, antes de tener puntos, solo para ver el orden de
  magnitud.
- Orden de los estados después de Oaxaca.

## Cómo retomar (estado al 2026-12-27)

Rama: `claude/cloud-credit-session-8fee9m`. Hecho y subido: 14QQD y 14QRD con reglas, AlphaEarth
2018 y 2025, agave probable, pruebas de anomalías y validación con la altura de Meta
(`resultados/mezcal/validacion_meta/README.md`: el agave probable estaba en terreno abierto,
7 % con árboles contra 44 % de la selva baja; sin señal de desmonte para plantar).

Los `.tif` no se suben (los de AlphaEarth pesan ~1.7 GB). Para regenerar un mosaico, en este orden
(en una máquina de 15 GB usar `--simultaneos 1` en `mosaico.py`, si no se queda sin memoria):

```bash
M=14QQD; D=agricultura/resultados/mezcal/$M
python -m agricultura.mosaico --mosaico $M --salida $D --simultaneos 1          # ~1 h, reglas
python -m agricultura.alphaearth_mosaico --mosaico $M --anio 2025 --salida $D    # ~7 min
python -m agricultura.alphaearth_mosaico --mosaico $M --anio 2018 --salida $D    # ~7 min
python -m agricultura.mezcal_probable --mosaico $D --referencia agricultura/resultados/mezcal/14QQD
python -m agricultura.mezcal_anomalias --mosaico $D                              # solo 14QQD
python -m agricultura.validar_altura_meta --mosaicos agricultura/resultados/mezcal/14QQD \
    agricultura/resultados/mezcal/14QRD --salida agricultura/resultados/mezcal/validacion_meta
```

Acceso a datos sin cuenta: Sentinel-2 y Copernicus DEM (AWS), AlphaEarth (Source Cooperative por
`s3.us-west-2.amazonaws.com/us-west-2.opendata.source.coop`), altura de Meta
(`dataforgood-fb-data`). Bloqueados en el entorno: Planetary Computer, NASA Earthdata (GEDI),
imagen de alta resolución (Esri, Google, Bing).

Pendientes, en orden:
1. Escalar el agave probable a 14QPD y los mosaicos vecinos al sur de Oaxaca.
2. Página con los municipios candidatos a agave no reportado (Coatecas Altas, La Pe, Ocotlán,
   Ejutla, Zoquitlán, Quiatoni) y sus manchas.
3. Aplicar en Oaxaca: sacar la cohorte 2024 del conteo o pedir que AlphaEarth la confirme.
4. Sin etiquetas humanas (0 respuestas en la página de mezcal): si algún día hay quien marque, la
   comparación por punto está lista con `analisis_embeddings.py`.
