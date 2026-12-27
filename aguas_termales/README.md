# Aguas termales y cuencas de Jalisco y Nayarit

Catálogo de manantiales termales, fumarolas y zonas geotérmicas de Jalisco y Nayarit, cruzado con
las cuencas oficiales (INEGI–CNA), los ríos y el relieve. Se organiza como la vertical `agricultura/`:
scripts que se corren en orden y resultados en `resultados/`.

![Mapa general](resultados/mapa_aguas_termales_cuencas.png)

## Cómo se regenera

```bash
pip install -r agricultura/requirements.txt
python -m aguas_termales.descargar    # cuencas, subcuencas, ríos y microcuencas recortados (datos/agua.gpkg)
python -m aguas_termales.catalogo     # ubica datos/catalogo.csv -> datos/catalogo.geojson
python -m aguas_termales.cuencas      # cruces, tablas y mapas en resultados/
```

Los archivos crudos (~230 MB) se bajan a `datos_externos/crudos/`, que no se sube al repositorio.

## Qué hay

| Archivo | Contenido |
|---|---|
| `datos/catalogo.csv` | **El catálogo, editable a mano.** 31 sitios: 16 zonas geotérmicas de Jalisco (CNA), 5 sitios de Nayarit de estudios geotérmicos y 10 balnearios o manantiales de OpenStreetMap y prensa de turismo |
| `datos/sin_ubicar.csv` | Sitios del catálogo que todavía no tienen ubicación (Los Pozos, Jalisco) |
| `datos/agua.gpkg` | Capas recortadas: `estados`, `regiones` (8), `cuencas` (26), `subcuencas` (178), `rios` (6,445 tramos), `microcuencas` (872) |
| `resultados/sitios_por_cuenca.csv/.geojson` | Cada sitio con su región hidrológica, cuenca, subcuenca, microcuenca, altitud y río más cercano (distancia, área de aporte, caudal medio) |
| `resultados/resumen_cuencas.csv` | Cada cuenca: km² en Jalisco y en Nayarit, sitios, manifestaciones registradas y temperatura máxima |
| `resultados/mapa_aguas_termales_cuencas.png` | Mapa general con relieve, cuencas, subcuencas, ríos y sitios por temperatura, con acercamiento a Guadalajara–Chapala |
| `resultados/cuencas/*.png` | Un mapa por cada cuenca que tiene sitios: subcuencas con nombre, ríos con aporte ≥ 20 km² y la lista de sitios |

## Primeros resultados

| Cuenca | Región hidrológica | Sitios | Temperatura máxima | Sitios principales |
|---|---|---|---|---|
| Lago Chapala | Lerma-Santiago | 10 | 92 °C | Villa Corona (12 manantiales), Zacoalco (San Marcos Evangelista, 43–92 °C), Chapala Norte (64–85 °C), San Juan Cosalá |
| Río Huicicila-San Blas | Huicicila | 5 | 91 °C | El Molote (14 manantiales, 65–91 °C), Jamurca en Las Varas (49 °C), Nuevo Ixtlán |
| Río Santiago Guadalajara | Lerma-Santiago | 4 | 95 °C | La Soledad (29–95 °C), Colimilla (46–48 °C), Poncitlán |
| Río Ameca-Atenguillo | Ameca | 3 | 92 °C | Fumarolas del Ceboruco (82–92 °C), Graben de Compostela / Domo San Pedro |
| La Vega-Cocula | Ameca | 2 | 93 °C | La Primavera–Río Caliente (26–93 °C), Estipac |
| Río Armería | Armería-Coahuayana | 1 | 78 °C | Agua Caliente (14 manifestaciones; ubicación dudosa) |

- Casi todo lo caliente está sobre el **Eje Neovolcánico**: el arco Ceboruco–Compostela–El Molote en Nayarit
  y el grupo La Primavera–Villa Corona–Chapala en Jalisco.
- Las cuencas de la costa de Jalisco (Tomatlán, San Nicolás, Chacala-Purificación) y las del norte
  (Acaponeta, San Pedro, Huaynamota, Bolaños) no tienen ningún sitio registrado en este catálogo. No quiere
  decir que no haya manantiales ahí: puede ser que las fuentes no los registren.

## Fuentes

- **Zonas geotérmicas de Jalisco:** INEGI, *Estudio hidrológico del estado de Jalisco* (2000), cuadro 6.2,
  con datos de la CNA (1996): número de manifestaciones, temperatura, gasto, composición y pH de 16 zonas.
- **Nayarit:** Nájera-Rocha, Caetano y Totolhua-Ramírez (2023), *Delimitación de zonas con potencial
  geotérmico… Caso de estudio Nayarit*, Quivera 25(1): El Molote, Los Hervores, Jamurca, Graben de Compostela
  y Ceboruco, con coordenadas aproximadas de cada zona.
- **Balnearios y manantiales sueltos:** OpenStreetMap (`natural=hot_spring`, `amenity=public_bath`) y prensa
  de turismo. Sin temperatura medida, salvo San Juan Cosalá.
- **Cuencas:** CONABIO, a partir de INEGI–CNA. Regiones hidrológicas y cuencas 1:250 000, subcuencas 1:1 000 000.
- **Ríos y microcuencas:** HydroRIVERS v1.0 y HydroBASINS v1c nivel 10 (WWF/HydroSHEDS).
- **Relieve y altitud:** Copernicus DEM 90 m (AWS), remuestreado a ~270 m.

## Limitaciones

- **La ubicación es de la zona o del pueblo, no del manantial.** Solo 7 sitios traen coordenadas de la fuente.
  Los demás se ubicaron por el nombre de la localidad con el geocodificador de OpenStreetMap (columna
  `precision`). Cuatro están marcados como **dudosos**: Chapala Sur, Agua Caliente y La Soledad, porque su nombre
  se repite en varios lugares, y Nuevo Ixtlán, que no tiene coordenadas publicadas. El Venado (Acatic) solo
  se pudo ubicar por municipio. En los mapas llevan un círculo rojo punteado.
- Los datos de Jalisco son de 1996. Algunos manantiales pueden haberse secado o estar ya captados por pozos.
- Para Nayarit no se encontró una tabla equivalente a la de la CNA, así que hay menos sitios con temperatura.

## Siguientes pasos

1. **Fijar las ubicaciones dudosas.** La mejor fuente sería el plano de zonas geotérmicas del mismo estudio
   del INEGI, o el inventario de manifestaciones termales de la CFE o del Servicio Geológico Mexicano.
2. **Buscar manantiales no registrados con satélite.** Un manantial caliente calienta el suelo y el agua que
   lo rodean. Con la temperatura de superficie de Landsat 8/9 (banda térmica, 2013–2026, varias fechas de secas
   y de noche cuando haya) se pueden buscar puntos calientes junto a los arroyos. Es lo que hicieron Nájera-Rocha
   et al. en Nayarit, pero con una sola fecha. La vertical `agricultura/` ya baja Landsat (`landsat.py`).
3. **Agua superficial** (JRC Global Surface Water) y **disponibilidad de agua por acuífero** (CONAGUA, DOF),
   para ver cuánta agua hay en cada cuenca y cuánta está concesionada.
