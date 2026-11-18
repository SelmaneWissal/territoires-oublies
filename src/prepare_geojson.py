"""
Téléchargement et préparation des contours géographiques GeoJSON des 36 communes
de la province d'Al Hoceima (alignés sur le RGPH 2024).
Enrichissement direct avec les indicateurs officiels HCP pour la cartographie.
"""

import os
import json
import ssl
import urllib.request
import pandas as pd

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

RAW_GEOJSON_PATH = os.path.join("data", "raw", "hcp", "communes_maroc_rgph2024.geojson")
PROCESSED_GEOJSON_PATH = os.path.join(
    "data", "processed", "limites_communes_al_hoceima.geojson"
)
HCP_CSV_PATH = os.path.join("data", "processed", "hcp_communes_al_hoceima_rgph2024.csv")

GEOJSON_URL = "https://raw.githubusercontent.com/i-emek/Morocco-Geospatial-Visualisations/main/data/rgph-2024/communes.geojson"


def download_and_process():
    os.makedirs(os.path.dirname(RAW_GEOJSON_PATH), exist_ok=True)
    os.makedirs(os.path.dirname(PROCESSED_GEOJSON_PATH), exist_ok=True)

    print("1. Téléchargement du découpage communal officiel Maroc (RGPH 2024)...")
    req = urllib.request.Request(GEOJSON_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    with open(RAW_GEOJSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    print(
        f"  -> Sauvegardé : {RAW_GEOJSON_PATH} ({len(data.get('features', []))} communes nationales)"
    )

    print("\n2. Filtrage des communes de la province d'Al Hoceïma (Code MA-01-051)...")
    feats = data.get("features", [])

    # Lecture des données consolidées HCP pour jointure
    df_hcp = pd.read_csv(HCP_CSV_PATH)
    # Création d'une clé normalisée : 'MA-01-051-0101' -> 'MA010510101'
    df_hcp["clean_code"] = (
        df_hcp["code_commune"].astype(str).str.replace("-", "").str.upper()
    )
    hcp_dict = df_hcp.set_index("clean_code").to_dict(orient="index")

    al_hoceima_features = []
    for f in feats:
        props = f.get("properties", {})
        code = str(props.get("code", "")).strip()
        clean_code = code.replace("-", "").upper()

        # Filtre province Al Hoceïma (Région 01, Province 051)
        if clean_code.startswith("MA01051") or clean_code in hcp_dict:
            # Enrichissement avec les données HCP
            if clean_code in hcp_dict:
                hcp_data = hcp_dict[clean_code]
                for k, v in hcp_data.items():
                    if k != "clean_code":
                        props[k] = None if pd.isna(v) else v
            al_hoceima_features.append(f)

    print(f"  -> {len(al_hoceima_features)} communes trouvées pour Al Hoceïma.")

    output_geojson = {
        "type": "FeatureCollection",
        "crs": {
            "type": "name",
            "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"},
        },
        "features": al_hoceima_features,
    }

    with open(PROCESSED_GEOJSON_PATH, "w", encoding="utf-8") as f:
        json.dump(output_geojson, f, ensure_ascii=False, indent=2)

    print(f"\n[SUCCÈS] GeoJSON final généré : {PROCESSED_GEOJSON_PATH}")
    print(f"Taille du fichier : {os.path.getsize(PROCESSED_GEOJSON_PATH)} octets")
    print("\nExemple de commune enrichie :")
    sample_props = al_hoceima_features[0].get("properties", {})
    for k in [
        "code",
        "name_fr",
        "name_ar",
        "population_totale",
        "distance_route_goudronnee_km",
        "taux_scolarisation_6_11_pct",
        "taux_prevalence_handicap_pct",
    ]:
        print(f"  - {k} : {sample_props.get(k)}")


if __name__ == "__main__":
    download_and_process()
