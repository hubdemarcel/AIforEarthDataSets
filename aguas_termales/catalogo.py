"""Ubica en el mapa el catálogo de aguas termales (datos/catalogo.csv).

Las filas con lat/lon ya las traen de la fuente (estudio o nodo de OpenStreetMap). Las demás
se ubican con el geocodificador de OpenStreetMap (Nominatim) a partir del campo `consulta`,
que es el nombre de la localidad o del municipio: la posición es la del pueblo, no la del
manantial, y así queda marcado en `precision`.

Las respuestas de Nominatim se guardan en datos/geocodificacion.json para no repetir
consultas (su política pide como máximo una por segundo).

Uso:
    python -m aguas_termales.catalogo
"""

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import geopandas as gpd
import pandas as pd

RAIZ = Path(__file__).parent
CATALOGO = RAIZ / "datos" / "catalogo.csv"
CACHE = RAIZ / "datos" / "geocodificacion.json"
SALIDA = RAIZ / "datos" / "catalogo.geojson"
AGENTE = "aiforearth-aguas-termales/0.1"


def nominatim(consulta, cache):
    if consulta in cache:
        return cache[consulta]
    params = urllib.parse.urlencode({"q": consulta + ", México", "format": "json", "limit": 5,
                                     "countrycodes": "mx", "addressdetails": 1})
    req = urllib.request.Request(f"https://nominatim.openstreetmap.org/search?{params}", headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    time.sleep(1.1)
    cache[consulta] = res
    return res


def elegir(resultados, estado):
    """Prefiere un poblado (place) en el estado correcto; si no hay, el municipio."""
    en_estado = [r for r in resultados if r.get("address", {}).get("state") == estado]
    for clase, precision in (("place", "localidad"), ("boundary", "municipio")):
        for r in en_estado:
            if r["class"] == clase:
                return float(r["lat"]), float(r["lon"]), precision, r["display_name"]
    if en_estado:
        r = en_estado[0]
        return float(r["lat"]), float(r["lon"]), "otro", r["display_name"]
    return None


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    cat = pd.read_csv(CATALOGO)
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    precision, ubicado = [], []
    for i, f in cat.iterrows():
        if pd.notna(f.lat):
            precision.append("fuente")
            ubicado.append(f.fuente)
            continue
        r = elegir(nominatim(f.consulta, cache), f.estado) if pd.notna(f.consulta) else None
        if r is None:
            precision.append("sin ubicar")
            ubicado.append("")
            print(f"sin ubicar: {f.id} {f.consulta}")
            continue
        cat.loc[i, ["lat", "lon"]] = r[0], r[1]
        precision.append(r[2])
        ubicado.append(r[3])
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    cat["precision"] = precision
    cat["ubicado_en"] = ubicado
    # "dudosa" si la nota de la fuente lo dice: el nombre se repite en varias localidades
    cat.loc[cat.nota.fillna("").str.contains("dudosa"), "precision"] += " (dudosa)"
    cat[cat.lat.isna()].to_csv(RAIZ / "datos" / "sin_ubicar.csv", index=False)
    cat = cat[cat.lat.notna()]
    g = gpd.GeoDataFrame(cat, geometry=gpd.points_from_xy(cat.lon, cat.lat), crs=4326)
    g.to_file(SALIDA, driver="GeoJSON")
    print(g[["id", "nombre", "precision", "lat", "lon"]].to_string(index=False))
    print(f"listo: {SALIDA} ({len(g)} sitios)")


if __name__ == "__main__":
    main()
