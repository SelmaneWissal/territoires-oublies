"""Chargement des données pour le tableau de bord.

Ordre de priorité :
1. Sorties réelles du pipeline dans ``data/processed/`` (``make run``).
2. À défaut, un jeu de démonstration FICTIF, généré sur les vrais contours des
   36 communes, pour que l'application s'ouvre même sans données. Le mode est
   signalé en permanence dans l'interface.

Le dossier de données peut être changé avec la variable d'environnement
``TERRITOIRES_DATA_DIR``.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path

import calculs  # module voisin (app/ est dans sys.path avec streamlit run)
import numpy as np
import pandas as pd
import yaml

RACINE = Path(__file__).resolve().parents[1]
DOSSIER = Path(os.environ.get("TERRITOIRES_DATA_DIR", RACINE / "data" / "processed"))
DEMO_GEOJSON = (
    Path(__file__).resolve().parent / "demo" / "limites_communes_demo.geojson"
)

FICHIERS = {
    "score": "communes_score_priorite.csv",
    "accessibilite": "communes_accessibilite.csv",
    "hcp": "hcp_communes_al_hoceima_rgph2024.csv",
    "clustering": "communes_clustering.csv",
    "diagnostics": "diagnostics_clustering.csv",
    "sensibilite": "sensibilite_poids.csv",
    "completude": "completude_osm_communes.csv",
    "limites": "limites_communes_al_hoceima.geojson",
    "officiels": "coordonnees_administrations_al_hoceima.csv",
    "routes_geojson": "routes_structurantes.geojson",
}

COMMUNES_URBAINES = {"al hoceima", "imzouren", "bni bouayach", "ajdir", "targuist"}
MOTS_ECOLE = ("ecole", "lycee", "college", "scolaire", "enseignement", "cpge", "bts")
MOTS_SANTE = (
    "sante",
    "hopital",
    "medical",
    "dispensaire",
    "clinique",
    "centre de sante",
    "csr",
    "csu",
)


@dataclass
class Donnees:
    communes: pd.DataFrame
    geojson: dict
    diagnostics: pd.DataFrame | None
    sensibilite_pipeline: pd.DataFrame | None
    config: dict
    demo: bool
    sources: dict = field(default_factory=dict)
    equipements: pd.DataFrame = field(default_factory=pd.DataFrame)
    routes: dict[str, tuple[list[float | None], list[float | None]]] = field(
        default_factory=dict
    )


def charger_config() -> dict:
    chemin = RACINE / "config.yaml"
    if chemin.exists():
        with open(chemin, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


def _lire_csv(nom: str) -> pd.DataFrame | None:
    chemin = DOSSIER / FICHIERS[nom]
    if chemin.exists():
        return pd.read_csv(chemin, encoding="utf-8-sig")
    return None


def _nom_feature(props: dict) -> str:
    for cle in ("libelle_commune", "commune", "name_fr", "name", "NOM"):
        if props.get(cle):
            return str(props[cle])
    return ""


def _preparer_geojson(gj: dict) -> dict:
    """Ajoute ``_cle`` (nom normalisé) et ``surface_km2`` à chaque feature."""
    for f in gj["features"]:
        p = f.setdefault("properties", {})
        p["_nom"] = _nom_feature(p)
        p["_cle"] = calculs.normaliser_nom(p["_nom"])
        p["_surface_km2"] = _surface_km2(f["geometry"])
        p["_centre"] = _centre(f["geometry"])
    return gj


def _anneaux(geom: dict) -> list[list[list[float]]]:
    if geom["type"] == "Polygon":
        return [geom["coordinates"][0]]
    if geom["type"] == "MultiPolygon":
        return [poly[0] for poly in geom["coordinates"]]
    return []


def _surface_km2(geom: dict) -> float:
    """Surface approchée (projection équivalente locale) ; suffisante pour la densité."""
    total = 0.0
    for ring in _anneaux(geom):
        lat0 = math.radians(sum(pt[1] for pt in ring) / len(ring))
        xs = [pt[0] * 111.32 * math.cos(lat0) for pt in ring]
        ys = [pt[1] * 110.57 for pt in ring]
        total += (
            abs(
                sum(xs[i] * ys[i + 1] - xs[i + 1] * ys[i] for i in range(len(ring) - 1))
            )
            / 2
        )
    return round(total, 2)


def _centre(geom: dict) -> list[float]:
    pts = [pt for ring in _anneaux(geom) for pt in ring]
    return [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]


# --- Données réelles ----------------------------------------------------------
def _charger_reel() -> tuple[pd.DataFrame, dict] | None:
    sources = {}
    df = _lire_csv("score")
    if df is not None:
        sources["score"] = FICHIERS["score"]
    else:
        acc, hcp = _lire_csv("accessibilite"), _lire_csv("hcp")
        if acc is None or hcp is None:
            return None
        acc["_cle"] = acc["commune"].map(calculs.normaliser_nom)
        hcp["_cle"] = hcp["libelle_commune"].map(calculs.normaliser_nom)
        df = acc.merge(hcp, on="_cle", how="inner", suffixes=("", "_hcp")).drop(
            columns="_cle"
        )
        sources["accessibilite"] = FICHIERS["accessibilite"]
        sources["hcp"] = FICHIERS["hcp"]
    if "distance_route_goudronnee_km" in df:
        df["distance_route_goudronnee_km"] = df["distance_route_goudronnee_km"].fillna(
            0.0
        )
    return calculs.ajouter_composantes(df), sources


# --- Jeu de démonstration (fictif) -------------------------------------------
def _generer_demo(gj: dict) -> pd.DataFrame:
    """Valeurs FICTIVES mais plausibles : l'enclavement croît vers le sud-ouest
    montagneux (Ketama, Issaguen) et décroît près du littoral et des villes."""
    rng = np.random.default_rng(2026)
    lignes = []
    for f in gj["features"]:
        p = f["properties"]
        lon, lat = p["_centre"]
        urbain = p["_cle"] in COMMUNES_URBAINES
        # Indice d'éloignement 0-1 : distance à Al Hoceima-ville (-3.93, 35.25)
        eloign = min(1.0, math.hypot((lon + 3.93) * 0.9, lat - 35.25) / 0.75)
        e = 0.15 if urbain else float(np.clip(eloign + rng.normal(0, 0.12), 0.05, 1))
        pop = (
            rng.integers(18_000, 60_000)
            if urbain
            else int(rng.integers(4_000, 22_000) * (1.1 - 0.3 * e))
        )
        if p["_cle"] == "al hoceima":
            pop = 61_000
        t_em = 8 + 55 * e + rng.normal(0, 4)
        t_sv = 6 + 50 * e + rng.normal(0, 4)
        part_e = float(np.clip(0.05 + 0.7 * e + rng.normal(0, 0.07), 0, 0.95))
        part_s = float(np.clip(-0.05 + 0.6 * e + rng.normal(0, 0.07), 0, 0.9))
        lignes.append(
            {
                "commune": p["_nom"],
                "code_commune": p.get("code", ""),
                "type_commune": "urbaine" if urbain else "rurale",
                "population": float(pop),
                "population_totale": float(round(pop * rng.uniform(0.95, 1.08))),
                "population_rurale": 0.0 if urbain else float(pop),
                "temps_ecole_marche_min": round(max(t_em, 4), 1),
                "temps_ecole_vehicule_min": round(max(t_em / 4, 2), 1),
                "temps_sante_marche_min": round(max(t_sv * 4, 10), 1),
                "temps_sante_vehicule_min": round(max(t_sv, 3), 1),
                "part_hors_seuil_ecole": round(part_e, 3),
                "part_hors_seuil_sante": round(part_s, 3),
                "pop_hors_seuil_ecole": round(pop * part_e),
                "pop_hors_seuil_sante": round(pop * part_s),
                "distance_route_goudronnee_km": 0.0
                if urbain
                else round(float(np.clip(1 + 9 * e + rng.normal(0, 1), 0.3, 12)), 1),
                "taux_analphabetisme_10_plus_pct": round(
                    float(np.clip(22 + 30 * e + rng.normal(0, 5), 10, 70)), 1
                ),
                "part_eau_courante_pct": round(
                    float(np.clip(95 - 55 * e + rng.normal(0, 8), 20, 99)), 1
                ),
                "part_electricite_pct": round(
                    float(np.clip(99 - 15 * e + rng.normal(0, 3), 70, 100)), 1
                ),
                "taux_scolarisation_6_11_pct": round(
                    float(np.clip(98 - 12 * e + rng.normal(0, 2), 75, 100)), 1
                ),
                "taux_prevalence_handicap_pct": round(
                    float(np.clip(4 + 3 * e + rng.normal(0, 0.8), 2, 10)), 1
                ),
                "part_moins_15_ans_pct": round(
                    float(np.clip(22 + 8 * e + rng.normal(0, 2), 15, 40)), 1
                ),
                "part_60_ans_et_plus_pct": round(
                    float(np.clip(12 + 3 * e + rng.normal(0, 1.5), 6, 22)), 1
                ),
                "taux_couverture_osm": round(
                    float(np.clip(0.95 - 0.6 * e + rng.normal(0, 0.1), 0.1, 1)), 2
                ),
            }
        )
    return calculs.ajouter_composantes(pd.DataFrame(lignes))


def _classer_libelle_service(libelle: object) -> str | None:
    texte = calculs.normaliser_nom(libelle)
    if any(m in texte for m in MOTS_SANTE):
        return "Centre de santé"
    if any(m in texte for m in MOTS_ECOLE):
        return "École"
    return None


def _point_geojson(geom: dict | None) -> tuple[float, float] | None:
    """Extrait (lon, lat) d'un Point, Polygon ou MultiPolygon sans Shapely."""
    if not geom or not geom.get("coordinates"):
        return None
    gtype = geom.get("type")
    coords = geom["coordinates"]
    if gtype == "Point":
        return float(coords[0]), float(coords[1])
    if gtype == "Polygon" and coords[0]:
        pts = coords[0]
        return (
            sum(float(p[0]) for p in pts) / len(pts),
            sum(float(p[1]) for p in pts) / len(pts),
        )
    if gtype == "MultiPolygon" and coords[0] and coords[0][0]:
        pts = coords[0][0]
        return (
            sum(float(p[0]) for p in pts) / len(pts),
            sum(float(p[1]) for p in pts) / len(pts),
        )
    return None


def _charger_equipements_reels() -> pd.DataFrame:
    lignes: list[dict[str, object]] = []
    poi_path = RACINE / "data" / "interim" / "poi_ecoles_sante_propres.geojson"
    if poi_path.exists():
        with open(poi_path, encoding="utf-8") as f:
            gj = json.load(f)
        for feat in gj.get("features", []):
            pt = _point_geojson(feat.get("geometry"))
            if pt is None:
                continue
            props = feat.get("properties") or {}
            cat = props.get("categorie_service")
            lib_cat = (
                "École"
                if cat == "ecole"
                else "Centre de santé"
                if cat == "sante"
                else None
            )
            if lib_cat is None:
                continue
            nom = props.get("name:fr") or props.get("name") or f"{lib_cat} (OSM)"
            lignes.append(
                {
                    "nom": str(nom),
                    "categorie": lib_cat,
                    "source": "OSM",
                    "lon": pt[0],
                    "lat": pt[1],
                }
            )

    off_df = _lire_csv("officiels")
    if off_df is not None:
        col_lon = next((c for c in off_df.columns if c.lower() == "longitude"), None)
        col_lat = next((c for c in off_df.columns if c.lower() == "latitude"), None)
        col_nom = next(
            (c for c in off_df.columns if "nom" in c.lower()), off_df.columns[0]
        )
        if col_lon and col_lat:
            for _, row in off_df.dropna(subset=[col_lon, col_lat]).iterrows():
                lib_cat = _classer_libelle_service(row[col_nom])
                if lib_cat is None:
                    continue
                lignes.append(
                    {
                        "nom": str(row[col_nom]),
                        "categorie": lib_cat,
                        "source": "Officiel",
                        "lon": float(row[col_lon]),
                        "lat": float(row[col_lat]),
                    }
                )
    return pd.DataFrame(lignes)


def _generer_equipements_demo(communes: pd.DataFrame) -> pd.DataFrame:
    rng = np.random.default_rng(2026)
    lignes: list[dict[str, object]] = []
    for _, r in communes.iterrows():
        for cat in ("École", "Centre de santé"):
            lignes.append(
                {
                    "nom": f"{cat} - {r['commune']} (démo)",
                    "categorie": cat,
                    "source": "Démo",
                    "lon": float(r["lon"]) + float(rng.normal(0, 0.008)),
                    "lat": float(r["lat"]) + float(rng.normal(0, 0.008)),
                }
            )
    return pd.DataFrame(lignes)


def _ajouter_ligne_coords(
    lats: list[float | None],
    lons: list[float | None],
    coords: list[list[float]],
) -> None:
    if not coords:
        return
    for pt in coords:
        lons.append(float(pt[0]))
        lats.append(float(pt[1]))
    lons.append(None)
    lats.append(None)


def _charger_routes_reelles() -> dict[
    str, tuple[list[float | None], list[float | None]]
]:
    principales = {"trunk", "trunk_link", "primary", "primary_link"}
    secondaires = {"secondary", "secondary_link", "tertiary", "tertiary_link"}
    out: dict[str, tuple[list[float | None], list[float | None]]] = {
        "principales": ([], []),
        "secondaires": ([], []),
    }

    gj_path = DOSSIER / FICHIERS["routes_geojson"]
    if gj_path.exists():
        with open(gj_path, encoding="utf-8") as f:
            gj = json.load(f)
        for feat in gj.get("features", []):
            hw = str((feat.get("properties") or {}).get("highway", ""))
            geom = feat.get("geometry") or {}
            if hw in principales:
                lats, lons = out["principales"]
            elif hw in secondaires:
                lats, lons = out["secondaires"]
            else:
                continue
            if geom.get("type") == "LineString":
                _ajouter_ligne_coords(lats, lons, geom.get("coordinates", []))
            elif geom.get("type") == "MultiLineString":
                for part in geom.get("coordinates", []):
                    _ajouter_ligne_coords(lats, lons, part)
        return {k: v for k, v in out.items() if v[0]}

    parquet_path = RACINE / "data" / "interim" / "routes_al_hoceima_propres.parquet"
    if parquet_path.exists():
        try:
            import geopandas as gpd

            gdf = gpd.read_parquet(parquet_path)
            if gdf.crs is not None:
                gdf = gdf.to_crs("EPSG:4326")
            cibles = principales | secondaires
            gdf = gdf[gdf["highway"].isin(cibles)].copy()
            gdf[gdf.geometry.name] = gdf.geometry.simplify(0.0005)
            for _, row in gdf.iterrows():
                hw = str(row["highway"])
                geom = row[gdf.geometry.name]
                if geom is None or geom.is_empty:
                    continue
                lats, lons = (
                    out["principales"] if hw in principales else out["secondaires"]
                )
                if geom.geom_type == "LineString":
                    _ajouter_ligne_coords(lats, lons, list(geom.coords))
                elif geom.geom_type == "MultiLineString":
                    for part in geom.geoms:
                        _ajouter_ligne_coords(lats, lons, list(part.coords))
            return {k: v for k, v in out.items() if v[0]}
        except ImportError:
            return {}
    return {}


# --- Assemblage ---------------------------------------------------------------
def charger() -> Donnees:
    config = charger_config()
    limites = DOSSIER / FICHIERS["limites"]
    reel = _charger_reel()
    demo = reel is None

    if not demo and limites.exists():
        with open(limites, encoding="utf-8") as f:
            gj = json.load(f)
    else:
        with open(DEMO_GEOJSON, encoding="utf-8") as f:
            gj = json.load(f)
    gj = _preparer_geojson(gj)
    geo = pd.DataFrame(
        [
            {
                "_cle": f["properties"]["_cle"],
                "surface_km2": f["properties"]["_surface_km2"],
                "lon": f["properties"]["_centre"][0],
                "lat": f["properties"]["_centre"][1],
            }
            for f in gj["features"]
        ]
    ).drop_duplicates("_cle")

    if demo:
        df, sources = _generer_demo(gj), {}
    else:
        df, sources = reel

    df["_cle"] = df["commune"].map(calculs.normaliser_nom)
    df = df.drop(columns=[c for c in ("surface_km2", "lon", "lat") if c in df])
    df = df.merge(geo, on="_cle", how="left")
    if "densite_hab_km2" not in df or df["densite_hab_km2"].isna().all():
        df["densite_hab_km2"] = (df["population"] / df["surface_km2"]).round(1)
    if "type_commune" not in df:
        df["type_commune"] = np.where(
            df["_cle"].isin(COMMUNES_URBAINES), "urbaine", "rurale"
        )

    # Contrôle de complétude OSM (F13) si absent du fichier principal
    comp = None if demo else _lire_csv("completude")
    if "taux_couverture_osm" not in df and comp is not None:
        col = next((c for c in comp.columns if "commune" in c.lower()), comp.columns[0])
        comp["_cle"] = comp[col].map(calculs.normaliser_nom)
        df = df.merge(comp[["_cle", "taux_couverture_osm"]], on="_cle", how="left")
        sources["completude"] = FICHIERS["completude"]

    # Profils K-means : fichier du pipeline sinon calcul local
    clus = None if demo else _lire_csv("clustering")
    diag = None if demo else _lire_csv("diagnostics")
    if clus is not None:
        clus["_cle"] = clus["commune"].map(calculs.normaliser_nom)
        df = df.drop(columns=[c for c in ("cluster", "profil") if c in df])
        df = df.merge(clus[["_cle", "cluster", "profil"]], on="_cle", how="left")
        sources["clustering"] = FICHIERS["clustering"]
    elif "profil" not in df:
        prof, diag = calculs.kmeans_profils(df)
        df = df.merge(prof[["commune", "cluster", "profil"]], on="commune", how="left")
    if diag is not None and not demo and "diagnostics" not in sources:
        sources["diagnostics"] = FICHIERS["diagnostics"]

    sens = None if demo else _lire_csv("sensibilite")
    if sens is not None:
        sources["sensibilite"] = FICHIERS["sensibilite"]

    df["profil"] = df["profil"].fillna("non classée")
    equipements = (
        _generer_equipements_demo(df) if demo else _charger_equipements_reels()
    )
    routes = {} if demo else _charger_routes_reelles()
    return Donnees(
        communes=df,
        geojson=gj,
        diagnostics=diag,
        sensibilite_pipeline=sens,
        config=config,
        demo=demo,
        sources=sources,
        equipements=equipements,
        routes=routes,
    )
