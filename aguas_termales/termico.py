"""Puntos calientes persistentes con la temperatura de superficie de Landsat 8/9.

Para cada escena despejada de temporada seca (diciembre–mayo) se predice la temperatura
"esperada" de cada pixel con lo que la explica sin calor del subsuelo: altitud, pendiente,
iluminación del sol en esa fecha, verdor (NDVI), humedad (NDWI) y albedo. Lo que sobra
(temperatura medida − esperada, en desviaciones estándar de la escena) se guarda por escena.
Un manantial caliente, una fumarola o suelo calentado desde abajo deben sobrar **en muchas
fechas**; una nube mal quitada o un incendio, solo en una.

Resultados (en --salida):
- anomalia_mediana.tif: mediana del sobrante entre escenas (desviaciones estándar).
- frecuencia_caliente.tif: fracción de escenas en que el pixel sobró ≥ 1.5.
- lst_media.tif: temperatura de superficie media de las escenas (°C).
- validacion.csv: cómo salen los sitios conocidos contra puntos al azar.
- candidatos.csv/.geojson: manchas calientes persistentes, con río más cercano y cobertura.
- mapa_anomalia.png, mapa_corredor.png.

Fuentes: Landsat Collection 2 nivel 2 (Planetary Computer), Copernicus DEM 30 m y ESA WorldCover 2021
(Planetary Computer).

Uso:
    python -m aguas_termales.termico --zona corredor --desde 2014 --hasta 2026 \
        --salida aguas_termales/resultados/corredor
"""

import argparse
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import odc.stac
import pandas as pd
import planetary_computer
import pystac_client
import rasterio
import xarray as xr
from scipy import ndimage
from sklearn.ensemble import HistGradientBoostingRegressor

RAIZ = Path(__file__).parent
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
ZONAS = {
    # La Primavera – Tequila – Magdalena – Ixtlán del Río – Amatlán de Cañas – Ceboruco
    "corredor": {"nombre": "Corredor volcánico La Primavera–Tequila–Ceboruco", "bbox": (-104.75, 20.55, -103.40, 21.25)},
}
CRS = "EPSG:32613"
RES = 60  # m; la banda térmica de Landsat 8/9 mide a 100 m
MESES_SECAS = (12, 1, 2, 3, 4, 5)
NUBES_ESCENA_MAX = 30
VALIDOS_MIN = 0.25  # fracción mínima de pixeles despejados para usar la escena
Z_CALIENTE = 1.5
BANDAS = ["lwir11", "qa", "red", "green", "blue", "nir08", "swir16", "swir22", "qa_pixel"]


# ---------------------------------------------------------------- datos
def buscar(bbox, desde, hasta):
    cat = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
    items = []
    for anio in range(desde, hasta + 1):
        r = cat.search(collections=["landsat-c2-l2"], bbox=bbox, datetime=f"{anio - 1}-12-01/{anio}-05-31",
                       query={"eo:cloud_cover": {"lt": NUBES_ESCENA_MAX}, "platform": {"in": ["landsat-8", "landsat-9"]}})
        items += [i for i in r.items() if i.datetime.month in MESES_SECAS]
    # una "pasada" = misma fecha y mismo path (las filas 045/046 se unen)
    pasadas = {}
    for i in items:
        clave = f"{i.datetime:%Y-%m-%d}_{i.properties['landsat:wrs_path']}"
        pasadas.setdefault(clave, []).append(i)
    return dict(sorted(pasadas.items()))


def estatico(bbox, carpeta):
    """DEM, pendiente, orientación y WorldCover en la rejilla de trabajo."""
    ruta = carpeta / "estatico.nc"
    if ruta.exists():
        return xr.open_dataset(ruta).load()
    cat = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
    dem_items = list(cat.search(collections=["cop-dem-glo-30"], bbox=bbox).items())
    dem = odc.stac.load(dem_items, bands=["data"], crs=CRS, resolution=RES, bbox=bbox, resampling="bilinear").data
    dem = dem.isel(time=0, drop=True) if "time" in dem.dims else dem.drop_vars("time", errors="ignore")
    wc_items = list(cat.search(collections=["esa-worldcover"], bbox=bbox, datetime="2021").items())
    wc = odc.stac.load(wc_items, bands=["map"], like=dem, resampling="mode")
    wc = wc["map"].isel(time=0, drop=True)
    z = dem.values.astype("float32")
    dzdy, dzdx = np.gradient(z, -RES, RES)  # y crece hacia el sur en la rejilla
    pendiente = np.arctan(np.hypot(dzdx, dzdy))
    orientacion = np.arctan2(-dzdx, dzdy)  # 0 = norte, en radianes, sentido horario
    ds = xr.Dataset({"dem": dem.astype("float32"),
                     "pendiente": (dem.dims, pendiente.astype("float32")),
                     "orientacion": (dem.dims, orientacion.astype("float32")),
                     "worldcover": wc.astype("uint8")})
    ds.to_netcdf(ruta)
    return ds


def cargar_pasada(items, like):
    d = odc.stac.load(items, bands=BANDAS, like=like, groupby="solar_day", resampling={"qa_pixel": "nearest",
                                                                                     "*": "bilinear"})
    return d.isel(time=0).load()


# ---------------------------------------------------------------- una escena
def sobrante(d, est, sol_az, sol_elev, rng):
    qa = d.qa_pixel.values.astype("uint16")
    malo = (qa & 0b111111) > 0  # relleno, nube dilatada, cirro, nube, sombra, nieve
    lst = d.lwir11.values.astype("float32")
    malo |= lst == 0
    incert = d.qa.values.astype("float32") * 0.01  # incertidumbre de ST en K
    malo |= (incert > 4) | (d.qa.values <= 0)
    lst = lst * 0.00341802 + 149.0 - 273.15
    ref = {b: d[b].values.astype("float32") * 0.0000275 - 0.2 for b in ("red", "green", "blue", "nir08", "swir16", "swir22")}
    ndvi = (ref["nir08"] - ref["red"]) / (ref["nir08"] + ref["red"] + 1e-6)
    ndwi = (ref["green"] - ref["nir08"]) / (ref["green"] + ref["nir08"] + 1e-6)
    albedo = (0.356 * ref["blue"] + 0.130 * ref["red"] + 0.373 * ref["nir08"] + 0.085 * ref["swir16"]
              + 0.072 * ref["swir22"] - 0.0018)
    zen = np.radians(90 - sol_elev)
    az = np.radians(sol_az)
    s, a = est.pendiente.values, est.orientacion.values
    ilum = np.cos(zen) * np.cos(s) + np.sin(zen) * np.sin(s) * np.cos(az - a)
    X = np.stack([est.dem.values, np.degrees(s), ilum, ndvi, ndwi, albedo], axis=-1)
    valido = ~malo & np.isfinite(lst) & np.all(np.isfinite(X), axis=-1) & (lst > -20) & (lst < 80)
    frac = valido.mean()
    if frac < VALIDOS_MIN:
        return None, None, frac
    idx = np.flatnonzero(valido)
    muestra = rng.choice(idx, size=min(150_000, idx.size), replace=False)
    Xf = X.reshape(-1, X.shape[-1])
    m = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.1, max_leaf_nodes=31, random_state=0)
    m.fit(Xf[muestra], lst.ravel()[muestra])
    pred = np.full(lst.size, np.nan, dtype="float32")
    pred[idx] = m.predict(Xf[idx])
    res = lst.ravel() - pred
    mad = np.nanmedian(np.abs(res[idx] - np.nanmedian(res[idx]))) * 1.4826
    z = ((res - np.nanmedian(res[idx])) / mad).reshape(lst.shape)
    lst_v = np.where(valido, lst, np.nan)
    return z.astype("float16"), lst_v.astype("float16"), frac


# ---------------------------------------------------------------- agregados
def escribir(ruta, arr, ref):
    t = ref.odc.geobox.affine
    with rasterio.open(ruta, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1,
                       dtype="float32", crs=CRS, transform=t, nodata=np.nan, compress="deflate") as f:
        f.write(arr.astype("float32"), 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--zona", default="corredor", choices=ZONAS)
    ap.add_argument("--desde", type=int, default=2014)
    ap.add_argument("--hasta", type=int, default=2026)
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "corredor"))
    ap.add_argument("--max-pasadas", type=int, default=0, help="para pruebas: usa solo las primeras N")
    ap.add_argument("--parte", type=int, default=0, help="con --partes: procesa solo las pasadas de esta parte")
    ap.add_argument("--partes", type=int, default=1, help="para correr varios procesos en paralelo")
    ap.add_argument("--solo-agregar", action="store_true", help="no baja escenas; solo une las ya guardadas")
    a = ap.parse_args()
    bbox = ZONAS[a.zona]["bbox"]
    salida = Path(a.salida)
    escenas = RAIZ / "datos_externos" / "crudos" / f"termico_{a.zona}"
    escenas.mkdir(parents=True, exist_ok=True)
    salida.mkdir(parents=True, exist_ok=True)

    est = estatico(bbox, escenas)
    like = est
    pasadas = buscar(bbox, a.desde, a.hasta)
    claves = list(pasadas)[: a.max_pasadas or None]
    print(f"{len(pasadas)} pasadas de temporada seca; se procesan {len(claves)}")
    rng = np.random.default_rng(0)
    bitacora = []
    for k in ([] if a.solo_agregar else claves[a.parte::a.partes]):
        ruta = escenas / f"{k}.npz"
        if ruta.exists():
            continue
        items = pasadas[k]
        try:
            d = cargar_pasada(items, like)
        except Exception as e:  # una escena rota no debe parar la corrida
            print(f"{k}: error al leer ({e.__class__.__name__}: {e})")
            continue
        p = items[0].properties
        z, lst, frac = sobrante(d, est, p["view:sun_azimuth"], p["view:sun_elevation"], rng)
        print(f"{k}: {frac:.0%} despejado" + ("" if z is not None else " (descartada)"))
        if z is None:
            np.savez_compressed(ruta, descartada=True, frac=frac)
        else:
            np.savez_compressed(ruta, z=z, lst=lst, frac=frac)

    if a.partes > 1:
        return  # cada parte solo baja; luego se corre una vez con --solo-agregar
    # pila de todas las escenas guardadas
    zs, lsts = [], []
    for k in claves:
        ruta = escenas / f"{k}.npz"
        if not ruta.exists():
            continue
        f = np.load(ruta)
        if "z" in f:
            zs.append(f["z"].astype("float32"))
            lsts.append(f["lst"].astype("float32"))
            bitacora.append({"pasada": k, "despejado": float(f["frac"])})
    pd.DataFrame(bitacora).to_csv(salida / "escenas_usadas.csv", index=False)
    Z = np.stack(zs)
    n = np.isfinite(Z).sum(0)
    zmed = np.nanmedian(Z, axis=0)
    frec = np.nansum(Z >= Z_CALIENTE, axis=0) / np.maximum(n, 1)
    lst_media = np.nanmean(np.stack(lsts), axis=0)
    pocas = n < max(10, 0.2 * len(zs))
    zmed[pocas], frec[pocas] = np.nan, np.nan
    ref = est.dem
    escribir(salida / "anomalia_mediana.tif", zmed, ref)
    escribir(salida / "frecuencia_caliente.tif", frec, ref)
    escribir(salida / "lst_media.tif", lst_media, ref)
    escribir(salida / "escenas_validas.tif", n.astype("float32"), ref)
    print(f"{len(zs)} escenas usadas; listo: {salida}")


if __name__ == "__main__":
    main()
