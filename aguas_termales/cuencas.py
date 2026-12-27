"""Cruza las aguas termales con las cuencas y ríos de Jalisco y Nayarit, y hace los mapas.

Para cada sitio del catálogo: región hidrológica, cuenca, subcuenca, microcuenca
(HydroBASINS nivel 10), río más cercano (distancia, área de aporte, caudal medio) y altitud.
Para cada cuenca: superficie dentro de los dos estados, sitios, manifestaciones y
temperatura máxima registrada.

Necesita antes:
    python -m aguas_termales.descargar
    python -m aguas_termales.catalogo

Uso:
    python -m aguas_termales.cuencas --salida aguas_termales/resultados
"""

import argparse
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import LightSource
from matplotlib.lines import Line2D
from rasterio.merge import merge

RAIZ = Path(__file__).parent
AGUA = RAIZ / "datos" / "agua.gpkg"
SITIOS = RAIZ / "datos" / "catalogo.geojson"
DEM_BUCKET = "https://copernicus-dem-90m.s3.amazonaws.com"
CRS_METROS = 6372  # Lambert cónica de México (INEGI), en metros
TEMP_MAX_ESCALA = (25, 95)
ZOOM = (-103.95, 20.1, -102.8, 20.85)  # lon0, lat0, lon1, lat1

COLOR_REGION = {
    "Presidio-San Pedro": "#d9e7d0", "Lerma-Santiago": "#d6e2ef", "Lerma Santiago": "#d6e2ef",
    "Huicicila": "#f2e3cf", "Ameca": "#e8d9ec", "Rio Ameca": "#e8d9ec", "Costa de Jalisco": "#f5efc8",
    "Armeria-Coahuayana": "#f3d7d3", "Balsas": "#e0e0e0", "El Salado": "#ece4dc", "Costa de Michoacán": "#e5ecd9",
}


# ---------------------------------------------------------------- relieve
def dem(caja, carpeta):
    """Mosaico del Copernicus DEM de 90 m para la caja (lon0, lat0, lon1, lat1), guardado en carpeta."""
    ruta = carpeta / "dem90.tif"
    if ruta.exists():
        return ruta
    x0, y0, x1, y1 = caja
    urls = []
    for lat in range(int(np.floor(y0)), int(np.ceil(y1))):
        for lon in range(int(np.floor(x0)), int(np.ceil(x1))):
            ns, ew = ("N" if lat >= 0 else "S"), ("E" if lon >= 0 else "W")
            nombre = f"Copernicus_DSM_COG_30_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"
            urls.append(f"{DEM_BUCKET}/{nombre}/{nombre}.tif")
    fuentes = []
    for u in urls:
        try:
            fuentes.append(rasterio.open(u))
        except rasterio.errors.RasterioIOError:
            pass  # mosaico en el mar: no existe
    # remuestreado a ~270 m: suficiente para el relieve de los mapas estatales
    datos, transf = merge(fuentes, bounds=caja, res=0.0025, nodata=-9999)
    perfil = fuentes[0].profile | {"driver": "GTiff", "height": datos.shape[1], "width": datos.shape[2],
                                   "transform": transf, "nodata": -9999, "compress": "deflate", "tiled": True}
    perfil.pop("blockxsize", None), perfil.pop("blockysize", None)
    with rasterio.open(ruta, "w", **perfil) as d:
        d.write(datos)
    return ruta


def relieve(ax, ruta_dem, caja=None):
    with rasterio.open(ruta_dem) as d:
        z = d.read(1).astype(float)
        b = d.bounds
    z[z <= -9999] = np.nan
    mar = np.isnan(z) | (z <= 0)
    z = np.where(mar, 0, z)
    hs = LightSource(azdeg=315, altdeg=40).hillshade(z, vert_exag=0.02, dx=1, dy=1)
    hs = np.where(mar, np.nan, hs)
    ax.imshow(hs, cmap="gray", vmin=0, vmax=1.2, alpha=0.45, extent=[b.left, b.right, b.bottom, b.top],
              interpolation="bilinear", zorder=1)


def altitud(ruta_dem, puntos):
    with rasterio.open(ruta_dem) as d:
        v = np.array([x[0] for x in d.sample(list(zip(puntos.geometry.x, puntos.geometry.y)))], dtype=float)
    v[v <= -9999] = np.nan
    return v


# ---------------------------------------------------------------- cruces
def cruzar(sitios, capas):
    s = sitios.copy()
    for nombre, cols in (("regiones", ["clave_rh", "region"]), ("cuencas", ["id_cuenca", "cuenca"]),
                         ("subcuencas", ["subcuenca"]), ("microcuencas", ["id_microcuenca", "area_aporte_km2"])):
        j = gpd.sjoin(s[["id", "geometry"]], capas[nombre][cols + ["geometry"]], how="left", predicate="within")
        j = j[~j.index.duplicated()]
        for c in cols:
            s[c if nombre != "microcuencas" or c == "id_microcuenca" else "aporte_microcuenca_km2"] = j[c]
    # río más cercano (en metros)
    rios = capas["rios"].to_crs(CRS_METROS)
    sm = s.to_crs(CRS_METROS)
    j = gpd.sjoin_nearest(sm[["id", "geometry"]], rios[["id_rio", "area_aporte_km2", "caudal_m3s", "orden_strahler",
                                                          "geometry"]], how="left", distance_col="dist_rio_m")
    j = j[~j.index.duplicated()]
    s["dist_rio_m"] = j.dist_rio_m.round(0)
    s["rio_area_aporte_km2"] = j.area_aporte_km2.round(0)
    s["rio_caudal_m3s"] = j.caudal_m3s.round(2)
    s["rio_orden"] = j.orden_strahler
    return s


def resumen_cuencas(sitios, capas, estados):
    cu = capas["cuencas"].to_crs(CRS_METROS)
    dentro = gpd.overlay(cu, estados.to_crs(CRS_METROS)[["estado", "geometry"]], how="intersection")
    dentro["km2"] = dentro.area / 1e6
    area = dentro.pivot_table(index="id_cuenca", columns="estado", values="km2", aggfunc="sum").fillna(0).round(0)
    area.columns = [f"km2_{c.lower()}" for c in area.columns]
    g = sitios.groupby("id_cuenca")
    t = pd.DataFrame({
        "sitios": g.size(),
        "manifestaciones_registradas": g.n_manifestaciones.sum(min_count=1),
        "temp_max_c": g.temp_max_c.max(),
        "lista": g.apply(lambda d: "; ".join(f"{r.id} {r.nombre}" for r in d.itertuples()), include_groups=False),
    })
    r = cu.drop(columns="geometry").set_index("id_cuenca").join(area).join(t)
    r["sitios"] = r.sitios.fillna(0).astype(int)
    r = r[(r.filter(like="km2_").sum(axis=1) >= 1)]
    return r.sort_values(["sitios", "temp_max_c"], ascending=False).reset_index()


# ---------------------------------------------------------------- mapas
def puntos(ax, s, tamaño=60, etiquetas=True, fs=7):
    cmap = plt.get_cmap("inferno_r")
    norma = plt.Normalize(*TEMP_MAX_ESCALA)
    con_t = s[s.temp_max_c.notna()]
    sin_t = s[s.temp_max_c.isna()]
    dudosa = s.precision.str.contains("dudosa|municipio")
    ax.scatter(sin_t.geometry.x, sin_t.geometry.y, s=tamaño * 0.7, c="white", edgecolor="#333", lw=1, zorder=6,
               marker="o")
    sc = ax.scatter(con_t.geometry.x, con_t.geometry.y, s=tamaño, c=con_t.temp_max_c, cmap=cmap, norm=norma,
                    edgecolor="#222", lw=0.8, zorder=7)
    d = s[dudosa]
    ax.scatter(d.geometry.x, d.geometry.y, s=tamaño * 2.4, facecolor="none", edgecolor="#c0392b", lw=0.9,
               ls=(0, (2, 2)), zorder=5)
    if etiquetas:
        for r in s.itertuples():
            ax.annotate(r.id, (r.geometry.x, r.geometry.y), xytext=(4, 3), textcoords="offset points", fontsize=fs,
                        zorder=8, bbox={"boxstyle": "round,pad=0.12", "fc": "white", "ec": "none", "alpha": 0.7})
    return sc


def rios_mapa(ax, rios, umbral_km2, escala=1.0):
    r = rios[rios.area_aporte_km2 >= umbral_km2]
    ancho = escala * (0.25 + 0.55 * np.log10(r.area_aporte_km2 / umbral_km2 + 1))
    r.plot(ax=ax, color="#2b7bba", linewidth=ancho, zorder=3)


def mapa_general(s, capas, estados, ruta_dem, ruta, caja):
    fig, ax = plt.subplots(figsize=(13, 13))
    cu = capas["cuencas"]
    cu.plot(ax=ax, color=[COLOR_REGION.get(r, "#eeeeee") for r in cu.region], edgecolor="none", zorder=0)
    relieve(ax, ruta_dem)
    capas["subcuencas"].boundary.plot(ax=ax, color="#7a8a99", lw=0.25, zorder=2)
    cu.boundary.plot(ax=ax, color="#33475b", lw=0.9, zorder=4)
    rios_mapa(ax, capas["rios"], 300)
    estados.boundary.plot(ax=ax, color="#111", lw=1.6, zorder=4)
    for r in cu.itertuples():
        p = r.geometry.representative_point()
        if caja[0] < p.x < caja[2] and caja[1] < p.y < caja[3]:
            ax.text(p.x, p.y, r.cuenca, fontsize=7.5, style="italic", color="#33475b", ha="center", zorder=4,
                    bbox={"boxstyle": "round,pad=0.1", "fc": "white", "ec": "none", "alpha": 0.55})
    sc = puntos(ax, s)
    ax.set_xlim(caja[0], caja[2])
    ax.set_ylim(caja[1], caja[3])
    ax.set_aspect(1 / np.cos(np.radians((caja[1] + caja[3]) / 2)))
    cb = fig.colorbar(sc, ax=ax, shrink=0.35, pad=0.01)
    cb.set_label("Temperatura máxima registrada (°C)")
    leyenda = [Line2D([], [], marker="o", ls="", mfc="white", mec="#333", label="Sin temperatura registrada"),
               Line2D([], [], marker="o", ls="", mfc="none", mec="#c0392b", ms=12, label="Ubicación aproximada o dudosa"),
               Line2D([], [], color="#2b7bba", lw=2, label="Ríos (área de aporte ≥ 300 km²)"),
               Line2D([], [], color="#33475b", lw=1, label="Cuenca (INEGI–CNA)"),
               Line2D([], [], color="#7a8a99", lw=0.5, label="Subcuenca")]
    ax.legend(handles=leyenda, loc="upper right", bbox_to_anchor=(1, 0.995), fontsize=8, framealpha=0.9)
    ax.set_title("Aguas termales y cuencas de Jalisco y Nayarit", fontsize=15)
    ax.set_xlabel("Longitud")
    ax.set_ylabel("Latitud")
    ax.text(0, -0.075, "Fuentes: INEGI 2000 (CNA 1996); Nájera-Rocha et al. 2023; OpenStreetMap; CONABIO/INEGI "
            "cuencas; HydroRIVERS; Copernicus DEM 90 m.", fontsize=7, color="#555", transform=ax.transAxes)

    # Acercamiento: el grupo Zacoalco–Villa Corona–Chapala–Guadalajara, donde se enciman las etiquetas
    z = ZOOM
    ax.add_patch(plt.Rectangle((z[0], z[1]), z[2] - z[0], z[3] - z[1], fill=False, ec="#c0392b", lw=1.2, zorder=9))
    ins = ax.inset_axes([0.01, 0.01, 0.40, 0.37])
    capas["cuencas"].plot(ax=ins, color=[COLOR_REGION.get(r, "#eeeeee") for r in cu.region], edgecolor="none")
    relieve(ins, ruta_dem)
    capas["subcuencas"].boundary.plot(ax=ins, color="#7a8a99", lw=0.3, zorder=2)
    cu.boundary.plot(ax=ins, color="#33475b", lw=1, zorder=4)
    rios_mapa(ins, capas["rios"], 50)
    puntos(ins, s, tamaño=45, fs=6.5)
    ins.set_xlim(z[0], z[2])
    ins.set_ylim(z[1], z[3])
    ins.set_aspect(1 / np.cos(np.radians((z[1] + z[3]) / 2)))
    ins.set_xticks([]), ins.set_yticks([]), ins.set_xlabel(""), ins.set_ylabel("")
    for lado in ins.spines.values():
        lado.set_edgecolor("#c0392b")
    fig.savefig(ruta, dpi=160, bbox_inches="tight")
    plt.close(fig)


def rango(t0, t1):
    if pd.isna(t1):
        return ""
    return f"{t1:.0f} °C" if pd.isna(t0) or t0 == t1 else f"{t0:.0f}–{t1:.0f} °C"


def mapa_cuenca(fila, s, capas, estados, ruta_dem, ruta):
    cu = capas["cuencas"]
    geom = cu[cu.id_cuenca == fila.id_cuenca].geometry.iloc[0]
    x0, y0, x1, y1 = geom.bounds
    m = 0.05
    caja = (x0 - m, y0 - m, x1 + m, y1 + m)
    fig, ax = plt.subplots(figsize=(10, 10))
    cu.plot(ax=ax, color="#f4f4f4", edgecolor="none", zorder=0)
    gpd.GeoSeries([geom], crs=4326).plot(ax=ax, color="#dcebf7", zorder=0)
    relieve(ax, ruta_dem)
    sc_ = capas["subcuencas"]
    sc_ = sc_[sc_.intersects(geom)]
    sc_.boundary.plot(ax=ax, color="#5b6d7e", lw=0.6, zorder=2)
    for r in sc_.itertuples():
        p = r.geometry.intersection(geom).representative_point() if r.geometry.intersects(geom) else None
        if p is not None and not p.is_empty:
            ax.text(p.x, p.y, r.subcuenca, fontsize=6.5, color="#4a5a6a", ha="center", zorder=4, alpha=0.9)
    gpd.GeoSeries([geom], crs=4326).boundary.plot(ax=ax, color="#1f3b57", lw=1.8, zorder=4)
    rios_mapa(ax, capas["rios"], 20, escala=0.9)
    estados.boundary.plot(ax=ax, color="#111", lw=1.2, ls="--", zorder=4)
    sitios = s[s.id_cuenca == fila.id_cuenca]
    sc = puntos(ax, sitios, tamaño=90, fs=8)
    ax.set_xlim(caja[0], caja[2])
    ax.set_ylim(caja[1], caja[3])
    ax.set_aspect(1 / np.cos(np.radians((caja[1] + caja[3]) / 2)))
    fig.colorbar(sc, ax=ax, shrink=0.4, pad=0.01).set_label("Temperatura máxima (°C)")
    t = f"Cuenca {fila.cuenca} (RH {int(fila.clave_rh)} {fila.region})"
    ax.set_title(t + f"\n{len(sitios)} sitios termales · ríos con aporte ≥ 20 km²", fontsize=12)
    filas = [f"{r.id}  {r.nombre}  {rango(r.temp_min_c, r.temp_max_c)}" for r in sitios.itertuples()]
    ax.set_xlabel("Longitud")
    ax.set_ylabel("Latitud")
    ax.text(1.02, 0.0, "\n".join(filas), transform=ax.transAxes, fontsize=7.5, va="bottom", family="monospace")
    fig.savefig(ruta, dpi=140, bbox_inches="tight")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--salida", default=str(RAIZ / "resultados"))
    a = ap.parse_args()
    salida = Path(a.salida)
    (salida / "cuencas").mkdir(parents=True, exist_ok=True)

    capas = {n: gpd.read_file(AGUA, layer=n) for n in ("estados", "regiones", "cuencas", "subcuencas", "rios",
                                                      "microcuencas")}
    estados = capas.pop("estados")
    sitios = gpd.read_file(SITIOS)
    x0, y0, x1, y1 = estados.total_bounds
    caja = (x0 - 0.15, y0 - 0.15, x1 + 0.15, y1 + 0.15)
    ruta_dem = dem(caja, RAIZ / "datos_externos" / "crudos")

    s = cruzar(sitios, capas)
    s["altitud_m"] = altitud(ruta_dem, s).round(0)
    cols = ["id", "nombre", "estado", "municipio", "tipo", "n_manifestaciones", "temp_min_c", "temp_max_c", "gasto_lps",
            "quimica", "ph", "lat", "lon", "precision", "altitud_m", "region", "cuenca", "subcuenca", "id_microcuenca",
            "aporte_microcuenca_km2", "dist_rio_m", "rio_area_aporte_km2", "rio_caudal_m3s", "rio_orden", "fuente", "nota"]
    s[cols].drop(columns=[]).to_csv(salida / "sitios_por_cuenca.csv", index=False)
    s[cols + ["geometry"]].to_file(salida / "sitios_por_cuenca.geojson", driver="GeoJSON")

    r = resumen_cuencas(s, capas, estados)
    r.to_csv(salida / "resumen_cuencas.csv", index=False)
    print(r.drop(columns="lista").to_string(index=False))

    mapa_general(s, capas, estados, ruta_dem, salida / "mapa_aguas_termales_cuencas.png", caja)
    for fila in r[r.sitios > 0].itertuples():
        nombre = f"{int(fila.id_cuenca):03d}_" + "".join(ch if ch.isalnum() else "_" for ch in fila.cuenca).strip("_")
        mapa_cuenca(fila, s, capas, estados, ruta_dem, salida / "cuencas" / f"{nombre}.png")
    print(f"listo: {salida}")


if __name__ == "__main__":
    main()
