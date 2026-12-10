"""Validación con el mapa de altura de dosel de Meta (1 m) de las clases y del agave probable.

Meta / World Resources Institute publicaron un mapa global de altura de vegetación a ~1 m
(Tolan et al. 2024), hecho con imagen Maxar y lidar (aéreo y GEDI), abierto en AWS
(`dataforgood-fb-data/forests/v1/alsgedi_global_v6_float`, CC-BY 4.0, sin cuenta). Trae la
fecha de la imagen usada en cada lugar (`CHM_acquisition_date.tif`, años desde 2000): en
Oaxaca es de fines de 2017 a 2020, así que para casi todo el agave plantado después muestra
lo que había ANTES de la plantación.

Por mosaico se toman puntos al azar de cada categoría y se lee la altura en el pixel de
20 m (≈ 17 × 17 pixeles de Meta):

- clases estables de las reglas: selva baja, bosque, pastizal / matorral, cultivo anual;
- agave probable (`mezcal_probable.py`), separado en plantado antes de la imagen (debe verse
  bajo, < 2 m, sin árboles) y después (lo que había antes: ¿monte alto desmontado o terreno
  abierto?);
- agave de las reglas que el filtro descartó, y la cohorte 2024.

Por punto: altura mediana, percentil 90 y fracción con 3 m o más (árboles).

Uso:
    python -m agricultura.validar_altura_meta --mosaicos agricultura/resultados/mezcal/14QQD \
        agricultura/resultados/mezcal/14QRD --salida agricultura/resultados/mezcal/validacion_meta
"""

import argparse
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyproj
import rasterio

from .mezcal_probable import cargar

META = "https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float"
POR_CATEGORIA = 400
CANDIDATOS = ["Coatecas Altas", "La Pe", "Ocotlán de Morelos", "Heroica Ciudad de Ejutla de Crespo",
              "Santa María Zoquitlán", "San Pedro Quiatoni", "Villa Sola de Vega"]
_local = threading.local()


def abrir(url):
    if not hasattr(_local, "abiertos"):
        _local.env = rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4",
                                  GDAL_HTTP_RETRY_DELAY="3")
        _local.env.__enter__()
        _local.abiertos = {}
    if url not in _local.abiertos:
        _local.abiertos[url] = rasterio.open(url)
    return _local.abiertos[url]


def categorias(mapa, clase, est):
    return {
        "agave probable": mapa == 3,
        "agave de las reglas descartado": (mapa >= 1) & (mapa < 3) & (est >= 2018) & (est <= 2023),
        "cohorte 2024 (reglas)": (mapa >= 1) & (est >= 2024),
        "selva baja": clase == 7,
        "bosque": clase == 3,
        "pastizal / matorral": clase == 8,
        "cultivo anual": clase == 6,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mosaicos", type=Path, nargs="+", required=True)
    p.add_argument("--salida", type=Path, required=True)
    p.add_argument("--simultaneos", type=int, default=12)
    args = p.parse_args(argv)
    rng = np.random.default_rng(0)
    args.salida.mkdir(parents=True, exist_ok=True)
    tiles = gpd.read_file(f"{META}/tiles.geojson")

    puntos = []
    for carpeta in args.mosaicos:
        uso, est, mun, ids = cargar(carpeta)
        with rasterio.open(carpeta / "agave_probable.tif") as src:
            mapa = src.read(1)
        clase = uso.values
        from .municipios import _area_propia
        propio = _area_propia(uso)
        nombre = np.asarray(mun.municipio)
        cand_ids = set(np.flatnonzero(np.isin(nombre, CANDIDATOS)))
        tr = pyproj.Transformer.from_crs(uso.rio.crs, 4326, always_xy=True)
        T = uso.rio.transform()
        for cat, m in categorias(mapa, clase, est).items():
            m = m & propio
            todos = np.flatnonzero(m.ravel())
            sel = list(rng.choice(todos, min(POR_CATEGORIA, len(todos)), replace=False)) if len(todos) else []
            if cat in ("agave probable", "agave de las reglas descartado"):  # más puntos en los candidatos
                en_cand = np.flatnonzero(m.ravel() & np.isin(ids, list(cand_ids)).ravel())
                if len(en_cand):
                    sel += list(rng.choice(en_cand, min(POR_CATEGORIA, len(en_cand)), replace=False))
            for k in set(sel):
                i, j = divmod(int(k), clase.shape[1])
                x, y = T * (j + 0.5, i + 0.5)
                lon, lat = tr.transform(x, y)
                puntos.append({"mosaico": carpeta.name, "categoria": cat, "lon": lon, "lat": lat,
                               "municipio": nombre[ids[i, j]] if ids[i, j] >= 0 else "",
                               "establecimiento": int(est[i, j]) if est[i, j] else None})
    pts = gpd.GeoDataFrame(pd.DataFrame(puntos), geometry=gpd.points_from_xy(
        [q["lon"] for q in puntos], [q["lat"] for q in puntos]), crs=4326)
    pts = gpd.sjoin(pts, tiles[["tile", "geometry"]], predicate="within", how="left").drop(columns="index_right")
    pts = pts[~pts.index.duplicated()]
    print(f"{len(pts)} puntos en {pts.tile.nunique()} mosaicos de Meta", flush=True)

    with rasterio.open(f"{META}/CHM_acquisition_date.tif") as d:
        fechas = d.read(1)
        filas, cols = rasterio.transform.rowcol(d.transform, pts.lon.values, pts.lat.values)
        pts["anio_imagen"] = 2000 + fechas[np.clip(filas, 0, d.height - 1), np.clip(cols, 0, d.width - 1)]

    a3857 = pyproj.Transformer.from_crs(4326, 3857, always_xy=True)
    t0, hechos, candado = time.time(), [0], threading.Lock()

    def altura(r):
        if pd.isna(r.tile):
            return None
        X, Y = a3857.transform(r.lon, r.lat)
        media = 10 / np.cos(np.radians(r.lat))  # 10 m en el terreno, en metros de la proyección 3857
        for intento in range(4):
            try:
                ds = abrir(f"{META}/chm/{r.tile}.tif")
                w = rasterio.windows.from_bounds(X - media, Y - media, X + media, Y + media, ds.transform) \
                    .round_offsets().round_lengths()
                a = ds.read(1, window=w).astype(float)
                break
            except Exception:
                getattr(_local, "abiertos", {}).clear()
                if intento == 3:
                    return None
                time.sleep(3 * (intento + 1))
        with candado:
            hechos[0] += 1
            if hechos[0] % 500 == 0:
                print(f"{hechos[0]}/{len(pts)} ({(time.time() - t0) / 60:.0f} min)", flush=True)
        if not a.size:
            return None
        return np.median(a), np.percentile(a, 90), (a >= 3).mean()

    with ThreadPoolExecutor(args.simultaneos) as ex:
        res = list(ex.map(altura, [r for _, r in pts.iterrows()]))
    pts["altura_mediana"] = [x[0] if x else np.nan for x in res]
    pts["altura_p90"] = [x[1] if x else np.nan for x in res]
    pts["arboles_3m"] = [x[2] if x else np.nan for x in res]
    pts = pts.dropna(subset=["altura_mediana"])
    # ¿la imagen es posterior a la plantación? (la plantación se ve desde el año siguiente al valle)
    ag = pts.categoria.eq("agave probable")
    pts.loc[ag, "categoria"] = np.where(pts.loc[ag, "establecimiento"] + 1 <= pts.loc[ag, "anio_imagen"],
                                        "agave probable, plantado antes de la imagen",
                                        "agave probable, plantado después (lo que había antes)")
    pd.DataFrame(pts.drop(columns="geometry")).round(3).to_csv(args.salida / "puntos_altura_meta.csv", index=False)

    def resumen(g):
        return pd.Series({"puntos": len(g), "altura_mediana_m": g.altura_mediana.median(),
                          "p90_m": g.altura_p90.median(),
                          "con_arboles_pct": 100 * (g.arboles_3m >= 0.3).mean()})

    por_cat = pts.groupby("categoria").apply(resumen).round(1)
    orden = ["agave probable, plantado antes de la imagen", "agave probable, plantado después (lo que había antes)",
             "agave de las reglas descartado", "cohorte 2024 (reglas)", "cultivo anual", "pastizal / matorral",
             "selva baja", "bosque"]
    por_cat = por_cat.reindex([o for o in orden if o in por_cat.index])
    cand = pts[pts.municipio.isin(CANDIDATOS) & pts.categoria.str.startswith("agave")]
    por_mun = cand.groupby(["municipio", "categoria"]).apply(resumen).round(1)
    por_cat.to_csv(args.salida / "altura_por_categoria.csv")
    por_mun.to_csv(args.salida / "altura_candidatos.csv")

    lineas = ["# Validación con el mapa de altura de dosel de Meta (1 m)\n",
              "Generado por `validar_altura_meta.py`. Imagen de Meta en la zona: "
              f"{pts.anio_imagen.min():.1f}–{pts.anio_imagen.max():.1f} (mediana {pts.anio_imagen.median():.1f}). "
              "Altura en el pixel de 20 m; \"con árboles\" = 30 % o más del pixel con 3 m o más.\n",
              "## Por categoría (14QQD y 14QRD)\n",
              "| categoría | puntos | altura mediana (m) | percentil 90 (m) | con árboles |", "|---|---|---|---|---|"]
    for c, r in por_cat.iterrows():
        lineas.append(f"| {c} | {r.puntos:.0f} | {r.altura_mediana_m} | {r.p90_m} | {r.con_arboles_pct:.0f} % |")
    lineas += ["\n## Municipios candidatos a agave no reportado\n",
               "| municipio | categoría | puntos | altura mediana (m) | percentil 90 (m) | con árboles |",
               "|---|---|---|---|---|---|"]
    for (m, c), r in por_mun.iterrows():
        lineas.append(f"| {m} | {c} | {r.puntos:.0f} | {r.altura_mediana_m} | {r.p90_m} | {r.con_arboles_pct:.0f} % |")
    (args.salida / "README.md").write_text("\n".join(lineas) + "\n")
    print("\n".join(lineas))


if __name__ == "__main__":
    main()
