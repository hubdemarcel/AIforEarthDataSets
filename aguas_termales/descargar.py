"""Descarga las capas de agua (cuencas y ríos) y las recorta a Jalisco y Nayarit.

Fuentes:
- CONABIO / INEGI–CNA: regiones hidrológicas (1:250 000), cuencas (1:250 000) y
  subcuencas (1:1 000 000), con nombre oficial.
- HydroRIVERS v1.0 (Norteamérica): red de ríos con área de aporte y caudal medio modelado.
- HydroBASINS v1c nivel 10 (Norteamérica): microcuencas de ~100–300 km².

Los archivos crudos se guardan en aguas_termales/datos_externos/crudos/ (no se suben al
repositorio); los recortes quedan en aguas_termales/datos/agua.gpkg.

Uso:
    python -m aguas_termales.descargar
"""

import argparse
import urllib.request
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd

RAIZ = Path(__file__).parent
CRUDOS = RAIZ / "datos_externos" / "crudos"
SALIDA = RAIZ / "datos" / "agua.gpkg"
MUNICIPIOS = RAIZ.parent / "agricultura" / "datos_externos" / "municipios_estados_do.geojson"
ESTADOS = ("Jalisco", "Nayarit")
MARGEN_GRADOS = 0.25  # se recorta con un margen para no cortar cuencas en la orilla

FUENTES = {
    "regiones": ("http://www.conabio.gob.mx/informacion/gis/maps/geo/rh250kgw.zip", "rh250kgw.shp"),
    "cuencas": ("http://www.conabio.gob.mx/informacion/gis/maps/geo/cue250kgw.zip", "cue250kgw.shp"),
    "subcuencas": ("http://www.conabio.gob.mx/informacion/gis/maps/geo/subcu1mgw.zip", "subcu1mgw.shp"),
    "rios": ("https://data.hydrosheds.org/file/HydroRIVERS/HydroRIVERS_v10_na_shp.zip",
             "HydroRIVERS_v10_na.shp"),
    "microcuencas": ("https://data.hydrosheds.org/file/HydroBASINS/standard/hybas_na_lev10_v1c.zip",
                     "hybas_na_lev10_v1c.shp"),
}


def estados():
    m = gpd.read_file(MUNICIPIOS)
    m = m[m.estado.isin(ESTADOS)]
    return m.dissolve("estado").reset_index()[["estado", "geometry"]]


def bajar(nombre):
    url, shp = FUENTES[nombre]
    zip_ = CRUDOS / Path(url).name
    carpeta = CRUDOS / zip_.stem
    if not carpeta.exists():
        CRUDOS.mkdir(parents=True, exist_ok=True)
        if not zip_.exists():
            print(f"bajando {url}")
            urllib.request.urlretrieve(url, zip_)
        with zipfile.ZipFile(zip_) as z:
            z.extractall(carpeta)
    return next(carpeta.rglob(Path(shp).name))


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    edos = estados()
    x0, y0, x1, y1 = edos.total_bounds
    caja = (x0 - MARGEN_GRADOS, y0 - MARGEN_GRADOS, x1 + MARGEN_GRADOS, y1 + MARGEN_GRADOS)
    union = edos.union_all()
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    edos.to_file(SALIDA, layer="estados", driver="GPKG")

    capas = {}
    for nombre in FUENTES:
        ruta = bajar(nombre)
        cod = "cp850" if nombre in ("regiones", "cuencas", "subcuencas") else None
        g = gpd.read_file(ruta, bbox=caja, encoding=cod).to_crs(4326)
        if nombre == "rios":
            g = g[g.intersects(union.buffer(0.05))]
        else:
            g = g[g.intersects(union)]
        capas[nombre] = g

    # Nombres y columnas legibles. Las capas de CONABIO vienen partidas en varios polígonos
    # por cuenca: se unen por nombre.
    rh = capas["regiones"].rename(columns={"CLAVE": "clave_rh", "NOMBRE": "region"})
    rh["clave_rh"] = rh.clave_rh.astype(int)
    rh = rh.dissolve(["clave_rh", "region"]).reset_index()[["clave_rh", "region", "geometry"]]

    cu = capas["cuencas"].rename(columns={"IDCUENCA": "id_cuenca", "CUENCA": "cuenca", "ID_RH": "clave_rh", "REGION": "region"})
    cu = cu.dissolve(["clave_rh", "region", "id_cuenca", "cuenca"]).reset_index()
    cu = cu[["clave_rh", "region", "id_cuenca", "cuenca", "geometry"]]

    sc = capas["subcuencas"]
    col_desc = [c for c in sc.columns if c.upper().startswith("DESCRIP")][0]
    sc = sc.rename(columns={"NOMBRE": "subcuenca", col_desc: "descripcion"})
    sc = sc[sc.TIPO.str.lower().str.startswith("subcuenca")] if "TIPO" in sc else sc
    sc = sc.dissolve(["subcuenca", "descripcion"]).reset_index()[["subcuenca", "descripcion", "geometry"]]

    rios = capas["rios"][["HYRIV_ID", "NEXT_DOWN", "MAIN_RIV", "LENGTH_KM", "UPLAND_SKM", "DIS_AV_CMS", "ORD_STRA",
                          "ORD_FLOW", "geometry"]]
    rios.columns = ["id_rio", "siguiente", "rio_principal", "largo_km", "area_aporte_km2", "caudal_m3s",
                    "orden_strahler", "orden_caudal", "geometry"]

    micro = capas["microcuencas"][["HYBAS_ID", "NEXT_DOWN", "MAIN_BAS", "SUB_AREA", "UP_AREA", "ENDO", "geometry"]]
    micro.columns = ["id_microcuenca", "siguiente", "cuenca_principal", "area_km2", "area_aporte_km2", "endorreica",
                     "geometry"]

    for nombre, g in (("regiones", rh), ("cuencas", cu), ("subcuencas", sc), ("rios", rios), ("microcuencas", micro)):
        g.to_file(SALIDA, layer=nombre, driver="GPKG")
        print(f"{nombre}: {len(g)}")
    print(f"listo: {SALIDA}")


if __name__ == "__main__":
    main()
