"""Corredor volcánico La Primavera–Tequila–Magdalena–Ixtlán del Río–Amatlán de Cañas.

Junta la anomalía térmica persistente de Landsat (termico.py) con las cuencas, ríos y sitios
conocidos del corredor:

1. **Validación:** ¿los sitios termales conocidos salen más calientes que puntos al azar?
   Para cada sitio se toma la anomalía máxima en un radio de 300 m y de 1 km, y se compara con
   la misma medida en 3,000 puntos al azar del corredor (percentil).
2. **Candidatos:** manchas de pixeles con anomalía mediana ≥ 2 y calientes en ≥ 50 % de las
   escenas, fuera de zona urbana. Para cada una: tamaño, anomalía, temperatura media,
   cobertura, distancia al río más cercano, cuenca, subcuenca y sitio conocido más cercano.
3. **Mapas:** anomalía con relieve y ríos; cuencas y subcuencas del corredor con los sitios.

Uso:
    python -m aguas_termales.corredor --entrada aguas_termales/resultados/corredor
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
import xarray as xr
from matplotlib.colors import LightSource
from matplotlib.lines import Line2D
from rasterio.transform import xy
from scipy import ndimage
from shapely.geometry import box

from .termico import CRS, RES, ZONAS

RAIZ = Path(__file__).parent
AGUA = RAIZ / "datos" / "agua.gpkg"
SITIOS = RAIZ / "datos" / "catalogo.geojson"
MUNICIPIOS = RAIZ.parent / "agricultura" / "datos_externos" / "municipios_estados_do.geojson"
WORLDCOVER = {10: "bosque", 20: "matorral", 30: "pastizal", 40: "cultivo", 50: "urbano", 60: "suelo desnudo",
              70: "nieve", 80: "agua", 90: "humedal", 95: "manglar", 100: "musgo"}
Z_CANDIDATO, FREC_CANDIDATO = 2.0, 0.5
# Cumbres de referencia (coordenadas aproximadas)
VOLCANES = {"Volcán de Tequila": (-103.848, 20.790), "Volcán Ceboruco": (-104.508, 21.125),
            "Sierra La Primavera": (-103.555, 20.630), "Cerro Tepetiltic": (-104.68, 21.27)}
MUNICIPIOS_GUIA = ["Zapopan", "Tala", "Tequila", "Magdalena", "Hostotipaquillo", "Etzatlán", "Ixtlán del Río",
                   "Ahuacatlán", "Jala", "Amatlán de Cañas", "Ameca", "Teuchitlán", "San Marcos", "Amatitán",
                   "El Arenal", "Ahualulco de Mercado", "San Juanito de Escobedo", "Santa María del Oro"]


def leer(ruta):
    with rasterio.open(ruta) as f:
        return f.read(1), f.transform, f.bounds


def maximo_en_radio(arr, transform, xs, ys, radio_m):
    r = int(np.ceil(radio_m / RES))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    disco = (xx ** 2 + yy ** 2) * RES ** 2 <= radio_m ** 2
    inv = ~transform
    out = []
    for x, y in zip(xs, ys):
        c, f = inv * (x, y)
        c, f = int(c), int(f)
        f0, f1, c0, c1 = f - r, f + r + 1, c - r, c + r + 1
        if f0 < 0 or c0 < 0 or f1 > arr.shape[0] or c1 > arr.shape[1]:
            out.append(np.nan)
            continue
        v = arr[f0:f1, c0:c1][disco]
        out.append(np.nanmax(v) if np.isfinite(v).any() else np.nan)
    return np.array(out)


def relieve(ax, dem, ext):
    z = np.nan_to_num(dem, nan=0)
    hs = LightSource(azdeg=315, altdeg=45).hillshade(z, vert_exag=1.0, dx=RES, dy=RES)
    ax.imshow(0.55 + 0.45 * hs, cmap="gray", vmin=0, vmax=1, extent=ext, zorder=0, interpolation="bilinear")


def puntos(ax, s, fs=7):
    con = s[s.temp_max_c.notna()]
    sin = s[s.temp_max_c.isna()]
    ax.scatter(sin.geometry.x, sin.geometry.y, s=45, c="white", edgecolor="#111", lw=1, zorder=8)
    sc = ax.scatter(con.geometry.x, con.geometry.y, s=60, c=con.temp_max_c, cmap="inferno_r", vmin=25, vmax=95,
                    edgecolor="#111", lw=0.9, zorder=9)
    d = s[s.precision.str.contains("dudosa|municipio")]
    ax.scatter(d.geometry.x, d.geometry.y, s=150, facecolor="none", edgecolor="#c0392b", lw=1, ls=(0, (2, 2)), zorder=7)
    for r in s.itertuples():
        ax.annotate(f"{r.id} {r.nombre.split(' (')[0][:28]}", (r.geometry.x, r.geometry.y), xytext=(5, 3),
                    textcoords="offset points", fontsize=fs, zorder=10,
                    bbox={"boxstyle": "round,pad=0.12", "fc": "white", "ec": "none", "alpha": 0.75})
    return sc


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--zona", default="corredor", choices=ZONAS)
    ap.add_argument("--entrada", default=str(RAIZ / "resultados" / "corredor"))
    a = ap.parse_args()
    ent = Path(a.entrada)
    bbox = ZONAS[a.zona]["bbox"]

    zmed, T, b = leer(ent / "anomalia_mediana.tif")
    frec, _, _ = leer(ent / "frecuencia_caliente.tif")
    lst, _, _ = leer(ent / "lst_media.tif")
    nval, _, _ = leer(ent / "escenas_validas.tif")
    est = xr.open_dataset(RAIZ / "datos_externos" / "crudos" / f"termico_{a.zona}" / "estatico.nc")
    dem = est.dem.values
    wc = est.worldcover.values
    ext = [b.left, b.right, b.bottom, b.top]
    caja = gpd.GeoSeries([box(*bbox)], crs=4326).to_crs(CRS).iloc[0]

    capas = {n: gpd.read_file(AGUA, layer=n).to_crs(CRS) for n in ("estados", "cuencas", "subcuencas", "rios")}
    capas = {n: g[g.intersects(caja)] for n, g in capas.items()}
    mun = gpd.read_file(MUNICIPIOS).to_crs(CRS)
    mun = mun[mun.intersects(caja)]
    sitios = gpd.read_file(SITIOS).to_crs(CRS)
    sitios = sitios[sitios.within(caja)].copy()

    # ---------------------------------------------------- 1. validación
    rng = np.random.default_rng(0)
    tierra = np.argwhere(np.isfinite(zmed) & (wc != 80))
    sel = tierra[rng.choice(len(tierra), 3000, replace=False)]
    xs_r, ys_r = xy(T, sel[:, 0], sel[:, 1])
    filas = []
    for radio in (300, 1000):
        azar = maximo_en_radio(zmed, T, xs_r, ys_r, radio)
        v = maximo_en_radio(zmed, T, sitios.geometry.x, sitios.geometry.y, radio)
        sitios[f"z_max_{radio}m"] = np.round(v, 2)
        sitios[f"percentil_{radio}m"] = [np.round((azar < x).mean() * 100, 0) if np.isfinite(x) else np.nan for x in v]
        filas.append({"radio_m": radio, "mediana_azar": np.nanmedian(azar), "p90_azar": np.nanpercentile(azar, 90),
                      "mediana_sitios": np.nanmedian(v), "sitios_sobre_p90": int((sitios[f"percentil_{radio}m"] >= 90).sum()),
                      "sitios": int(np.isfinite(v).sum())})
    val = sitios.drop(columns="geometry")[["id", "nombre", "tipo", "temp_max_c", "precision", "z_max_300m",
                                            "percentil_300m", "z_max_1000m", "percentil_1000m"]]
    val.sort_values("percentil_1000m", ascending=False).to_csv(ent / "validacion.csv", index=False)
    pd.DataFrame(filas).round(2).to_csv(ent / "validacion_resumen.csv", index=False)
    print(val.to_string(index=False))
    print(pd.DataFrame(filas).round(2).to_string(index=False))

    # ---------------------------------------------------- 2. candidatos
    mascara = (zmed >= Z_CANDIDATO) & (frec >= FREC_CANDIDATO) & (wc != 50)
    etiquetas, n = ndimage.label(mascara, structure=np.ones((3, 3)))
    regs = []
    for i, sl in enumerate(ndimage.find_objects(etiquetas), start=1):
        m = etiquetas[sl] == i
        if m.sum() < 2:
            continue
        f_, c_ = np.argwhere(m).T
        z_ = zmed[sl][m]
        k = np.argmax(z_)
        x, y = xy(T, f_[k] + sl[0].start, c_[k] + sl[1].start)
        clases = wc[sl][m]
        regs.append({"pixeles": int(m.sum()), "ha": round(m.sum() * RES * RES / 1e4, 1), "z_max": round(float(z_.max()), 2),
                     "z_media": round(float(z_.mean()), 2), "frec_media": round(float(frec[sl][m].mean()), 2),
                     "lst_media_c": round(float(np.nanmean(lst[sl][m])), 1), "altitud_m": round(float(np.nanmean(dem[sl][m]))),
                     "escenas": int(np.nanmedian(nval[sl][m])),
                     "cobertura": WORLDCOVER.get(int(np.bincount(clases).argmax()), "?"), "x": x, "y": y})
    cand = gpd.GeoDataFrame(pd.DataFrame(regs), geometry=gpd.points_from_xy([r["x"] for r in regs],
                                                                             [r["y"] for r in regs]), crs=CRS)
    cand = cand.sort_values(["z_max", "pixeles"], ascending=False).reset_index(drop=True)
    rios = capas["rios"][["area_aporte_km2", "geometry"]]
    j = gpd.sjoin_nearest(cand, rios, how="left", distance_col="dist_rio_m")
    j = j[~j.index.duplicated()]
    cand["dist_rio_m"] = j.dist_rio_m.round(0)
    cand["rio_aporte_km2"] = j.area_aporte_km2.round(0)
    j = gpd.sjoin_nearest(cand, sitios[["id", "nombre", "geometry"]], how="left", distance_col="dist_sitio_m")
    j = j[~j.index.duplicated()]
    cand["sitio_cercano"] = j.id + " " + j.nombre
    cand["dist_sitio_km"] = (j.dist_sitio_m / 1000).round(1)
    for nombre, col in (("cuencas", "cuenca"), ("subcuencas", "subcuenca")):
        j = gpd.sjoin(cand[["geometry"]], capas[nombre][[col, "geometry"]], how="left", predicate="within")
        cand[col] = j[~j.index.duplicated()][col]
    j = gpd.sjoin(cand[["geometry"]], mun[["municipio", "geometry"]], how="left", predicate="within")
    cand["municipio"] = j[~j.index.duplicated()].municipio
    cand.insert(0, "id", [f"C{i + 1:03d}" for i in range(len(cand))])
    geo = cand.to_crs(4326)
    cand["lon"], cand["lat"] = geo.geometry.x.round(5), geo.geometry.y.round(5)
    cols = ["id", "lat", "lon", "municipio", "cuenca", "subcuenca", "pixeles", "ha", "z_max", "z_media", "frec_media",
            "lst_media_c", "altitud_m", "cobertura", "dist_rio_m", "rio_aporte_km2", "sitio_cercano", "dist_sitio_km",
            "escenas"]
    cand[cols].to_csv(ent / "candidatos.csv", index=False)
    geo[cols[:1] + cols[3:] + ["geometry"]].to_file(ent / "candidatos.geojson", driver="GeoJSON")
    print(f"{len(cand)} candidatos; los 25 primeros:")
    print(cand[cols].head(25).to_string(index=False))

    # ---------------------------------------------------- 3. mapas
    x0, y0, x1, y1 = caja.bounds
    asp = (y1 - y0) / (x1 - x0)
    for nombre, capa_fondo in (("mapa_anomalia", "anomalia"), ("mapa_corredor", "cuencas")):
        fig, ax = plt.subplots(figsize=(16, 16 * asp + 1.5))
        relieve(ax, dem, ext)
        if capa_fondo == "anomalia":
            im = ax.imshow(np.where(zmed >= 0.5, zmed, np.nan), cmap="YlOrRd", vmin=0.5, vmax=3.5, extent=ext,
                           alpha=0.75, zorder=1, interpolation="nearest")
            fig.colorbar(im, ax=ax, shrink=0.45, pad=0.01).set_label(
                "Anomalía térmica mediana (desv. estándar sobre lo esperado)")
            top = cand.head(30)
            ax.scatter(top.geometry.x, top.geometry.y, s=220, facecolor="none", edgecolor="#0b5394", lw=1.6, zorder=6)
            for r in top.itertuples():
                ax.annotate(r.id, (r.geometry.x, r.geometry.y), xytext=(-8, -13), textcoords="offset points",
                            fontsize=7.5, color="#0b5394", weight="bold", zorder=10)
            titulo = "Anomalía térmica persistente (Landsat 8/9, temporadas secas)"
        else:
            sc_ = capas["subcuencas"]
            colores = plt.get_cmap("tab20")(np.arange(len(sc_)) % 20)
            sc_.plot(ax=ax, color=colores, alpha=0.22, zorder=1)
            sc_.boundary.plot(ax=ax, color="#4a5a6a", lw=0.6, zorder=3)
            for r in sc_.itertuples():
                p = r.geometry.intersection(caja).representative_point()
                ax.text(p.x, p.y, r.subcuenca, fontsize=8, color="#2c3e50", ha="center", style="italic", zorder=4,
                        bbox={"boxstyle": "round,pad=0.1", "fc": "white", "ec": "none", "alpha": 0.5})
            titulo = "Cuencas y subcuencas del corredor volcánico"
        capas["cuencas"].boundary.plot(ax=ax, color="#1f3b57", lw=1.8, zorder=4)
        r_ = capas["rios"]
        r_ = r_[r_.area_aporte_km2 >= 10]
        r_.plot(ax=ax, color="#2b7bba", lw=0.3 + 0.6 * np.log10(r_.area_aporte_km2 / 10 + 1), zorder=5)
        mun.boundary.plot(ax=ax, color="#555", lw=0.5, ls=":", zorder=4)
        for m in mun[mun.municipio.isin(MUNICIPIOS_GUIA)].itertuples():
            p = m.geometry.intersection(caja).representative_point()
            ax.text(p.x, p.y, m.municipio.upper(), fontsize=7, color="#333", ha="center", alpha=0.85, zorder=4)
        capas["estados"].boundary.plot(ax=ax, color="#111", lw=1.4, zorder=5)
        v = gpd.GeoSeries(gpd.points_from_xy(*zip(*VOLCANES.values())), crs=4326).to_crs(CRS)
        ax.scatter(v.x, v.y, marker="^", s=110, c="#6d4c41", edgecolor="white", lw=0.8, zorder=8)
        for nombre_v, p in zip(VOLCANES, v):
            ax.annotate(nombre_v, (p.x, p.y), xytext=(0, -14), textcoords="offset points", ha="center", fontsize=8,
                        color="#4e342e", weight="bold", zorder=10)
        sc = puntos(ax, sitios)
        if capa_fondo == "cuencas":
            fig.colorbar(sc, ax=ax, shrink=0.45, pad=0.01).set_label("Temperatura máxima registrada (°C)")
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        ax.set_xticks([]), ax.set_yticks([]), ax.set_xlabel(""), ax.set_ylabel("")
        ax.set_title(f"{titulo}\n{ZONAS[a.zona]['nombre']}", fontsize=14)
        leyenda = [Line2D([], [], marker="o", ls="", mfc="#f28c28", mec="#111", label="Sitio termal conocido"),
                   Line2D([], [], marker="o", ls="", mfc="none", mec="#c0392b", ms=11, label="Ubicación dudosa"),
                   Line2D([], [], color="#2b7bba", lw=2, label="Ríos (aporte ≥ 10 km²)"),
                   Line2D([], [], color="#1f3b57", lw=2, label="Cuenca"),
                   Line2D([], [], color="#555", lw=1, ls=":", label="Municipio")]
        if capa_fondo == "anomalia":
            leyenda.insert(1, Line2D([], [], marker="o", ls="", mfc="none", mec="#0b5394", ms=12,
                                     label="Candidato (anomalía ≥ 2 en ≥ 50 % de escenas)"))
        leyenda.insert(1, Line2D([], [], marker="^", ls="", mfc="#6d4c41", mec="white", ms=10, label="Volcán"))
        ax.legend(handles=leyenda, loc="upper right", fontsize=8.5, framealpha=0.9)
        ax.text(0, -0.02, "Fuentes: Landsat Collection 2 (USGS, Planetary Computer); Copernicus DEM; ESA WorldCover; "
                "INEGI–CNA cuencas (CONABIO); HydroRIVERS; catálogo aguas_termales/datos/catalogo.csv.",
                transform=ax.transAxes, fontsize=7, color="#555")
        fig.savefig(ent / f"{nombre}.png", dpi=150, bbox_inches="tight")
        plt.close(fig)
    print(f"listo: {ent}")


if __name__ == "__main__":
    main()
