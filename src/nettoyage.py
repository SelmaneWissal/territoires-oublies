"""Nettoyage et controle qualite des donnees collectees (Etape 1).

Ce module applique les traitements de qualite exiges par le cahier des charges :

- suppression des doublons ;
- correction des geometries invalides ;
- harmonisation des categories (routes et services) ;
- traitement des valeurs manquantes ;
- projection metrique de la zone d'etude (UTM 30N, EPSG:32630) ;
- controle de completude d'OpenStreetMap (exigence F13).

Il lit les sorties brutes de ``src/collecte.py`` et ecrit des jeux propres dans
``data/interim/`` et ``data/processed/``.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import geopandas as gpd
import pandas as pd

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

CRS_METRIQUE = "EPSG:32630"

ROUTES_PARQUET = Path("data/raw/osm/routes_al_hoceima.parquet")
POI_GEOJSON = Path("data/raw/osm/poi_ecoles_sante_al_hoceima.geojson")
ZONE_GEOJSON = Path("data/processed/limites_communes_al_hoceima.geojson")
ETABLISSEMENTS_CSV = Path("data/processed/etablissements_officiels_al_hoceima.csv")

ROUTES_PROPRES = Path("data/interim/routes_al_hoceima_propres.parquet")
POI_PROPRES = Path("data/interim/poi_ecoles_sante_propres.geojson")
COMMUNES_METRIQUE = Path("data/processed/limites_communes_al_hoceima_utm30n.geojson")
COMPLETUDE_CSV = Path("data/processed/completude_osm_communes.csv")

# Harmonisation des categories de voies (regroupe les variantes OSM)
HIGHWAY_HARMONISE = {
    "motorway_link": "motorway",
    "trunk_link": "trunk",
    "primary_link": "primary",
    "secondary_link": "secondary",
    "tertiary_link": "tertiary",
    "road": "unclassified",
    "living_street": "residential",
}

CATEGORIE_ECOLE = "ecole"
CATEGORIE_SANTE = "sante"

AMENITY_ECOLE = {"school", "college", "university", "kindergarten"}
AMENITY_SANTE = {
    "hospital",
    "clinic",
    "doctors",
    "health_post",
    "pharmacy",
    "dentist",
}


def supprimer_doublons(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Supprime les geometries strictement dupliquees."""
    avant = len(gdf)
    gdf = gdf[~gdf.geometry.duplicated(keep="first")].copy()
    logger.info("Doublons supprimes : %d", avant - len(gdf))
    return gdf


def corriger_geometries(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Corrige les geometries invalides et retire celles restees vides."""
    avant = len(gdf)
    geometrie = gdf.geometry.name
    invalides = ~gdf.geometry.is_valid
    if invalides.any():
        gdf.loc[invalides, geometrie] = gdf.loc[invalides, geometrie].make_valid()
    gdf = gdf[~gdf.geometry.is_empty & gdf.geometry.notna()].copy()
    logger.info("Geometries invalides/vides corrigees : %d", avant - len(gdf))
    return gdf


def harmoniser_categories_routes(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Harmonise les valeurs de l'etiquette ``highway`` et comble les manquants."""
    if "highway" in gdf.columns:
        gdf["highway"] = gdf["highway"].fillna("unclassified").astype(str).str.lower()
        gdf["highway"] = gdf["highway"].replace(HIGHWAY_HARMONISE)
    return gdf


def harmoniser_categories_poi(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Ajoute une colonne ``categorie_service`` (ecole / sante) harmonisee."""

    def classifier(ligne: pd.Series) -> Optional[str]:
        if ligne.get("amenity") in AMENITY_ECOLE:
            return CATEGORIE_ECOLE
        if ligne.get("amenity") in AMENITY_SANTE or pd.notna(ligne.get("healthcare")):
            return CATEGORIE_SANTE
        return None

    gdf = gdf.copy()
    gdf["categorie_service"] = gdf.apply(classifier, axis=1)
    gdf = gdf[gdf["categorie_service"].notna()].copy()
    logger.info("Points d'interet classes : %d", len(gdf))
    return gdf


def projeter_metrique(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Reprojette un GeoDataFrame en projection metrique UTM 30N (EPSG:32630)."""
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    return gdf.to_crs(CRS_METRIQUE)


def nettoyer_routes(chemin: Path = ROUTES_PARQUET) -> gpd.GeoDataFrame:
    """Chaine de nettoyage des troncons routiers OSM."""
    logger.info("Nettoyage des routes depuis %s...", chemin)
    gdf = gpd.read_parquet(chemin)
    gdf = gdf.set_crs("EPSG:4326", allow_override=True)
    gdf = gdf[gdf.geometry.geom_type.isin(["LineString", "MultiLineString"])]
    gdf = corriger_geometries(gdf)
    gdf = harmoniser_categories_routes(gdf)
    gdf = supprimer_doublons(gdf)
    ROUTES_PROPRES.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(ROUTES_PROPRES)
    logger.info("Routes propres : %d troncons -> %s", len(gdf), ROUTES_PROPRES)
    return gdf


def nettoyer_poi(chemin: Path = POI_GEOJSON) -> gpd.GeoDataFrame:
    """Chaine de nettoyage des points d'interet OSM (ecoles et sante)."""
    logger.info("Nettoyage des points d'interet depuis %s...", chemin)
    gdf = gpd.read_file(chemin)
    gdf = gdf.set_crs("EPSG:4326", allow_override=True)
    gdf = corriger_geometries(gdf)
    gdf = harmoniser_categories_poi(gdf)
    gdf = supprimer_doublons(gdf)
    gdf.to_file(POI_PROPRES, driver="GeoJSON")
    logger.info("Points d'interet propres : %d -> %s", len(gdf), POI_PROPRES)
    return gdf


def projeter_communes(chemin: Path = ZONE_GEOJSON) -> gpd.GeoDataFrame:
    """Charge et reprojette les limites communales en EPSG:32630."""
    gdf = gpd.read_file(chemin)
    gdf = projeter_metrique(gdf)
    gdf.to_file(COMMUNES_METRIQUE, driver="GeoJSON")
    logger.info("Limites communales metriques -> %s", COMMUNES_METRIQUE)
    return gdf


def _normaliser_nom(nom: object) -> str:
    """Normalise un nom de commune pour la jointure (minuscules, sans tirets)."""
    if pd.isna(nom):
        return ""
    return (
        str(nom)
        .lower()
        .replace("-", " ")
        .replace("'", " ")
        .replace("(mun.)", "")
        .strip()
    )


def controler_completude_osm(
    poi: gpd.GeoDataFrame,
    chemin_etablissements: Path = ETABLISSEMENTS_CSV,
) -> pd.DataFrame:
    """Compare les ecoles OSM aux listes officielles (controle de completude F13).

    Retourne, par commune, le nombre d'ecoles OSM, le nombre d'ecoles officielles
    et un taux de couverture OSM (borne a 1).
    """
    if not chemin_etablissements.exists():
        raise FileNotFoundError(
            f"Liste officielle introuvable : {chemin_etablissements}. "
            "Executez d'abord 'python -m src.collecte --tout'."
        )

    officiel = pd.read_csv(chemin_etablissements)
    officiel = officiel[officiel["categorie"].str.lower() == "education"].copy()
    officiel["commune_norm"] = officiel["commune"].apply(_normaliser_nom)

    ecoles = poi[poi["categorie_service"] == CATEGORIE_ECOLE].copy()
    communes = gpd.read_file(ZONE_GEOJSON)
    if communes.crs is None:
        communes = communes.set_crs("EPSG:4326")
    nom_col = "libelle_commune" if "libelle_commune" in communes.columns else "name"

    jointure = gpd.sjoin(
        ecoles, communes[[nom_col, "geometry"]], how="left", predicate="within"
    )
    osm_par_commune = (
        jointure.groupby(nom_col).size().rename("ecoles_osm").reset_index()
    )
    osm_par_commune["commune_norm"] = osm_par_commune[nom_col].apply(_normaliser_nom)

    off_par_commune = (
        officiel.groupby("commune_norm")
        .size()
        .rename("ecoles_officielles")
        .reset_index()
    )

    resultat = pd.merge(
        osm_par_commune, off_par_commune, on="commune_norm", how="outer"
    )
    resultat["ecoles_osm"] = resultat["ecoles_osm"].fillna(0).astype(int)
    resultat["ecoles_officielles"] = (
        resultat["ecoles_officielles"].fillna(0).astype(int)
    )
    resultat["taux_couverture_osm"] = (
        (
            resultat["ecoles_osm"]
            / resultat["ecoles_officielles"].replace(0, float("nan"))
        )
        .clip(upper=1.0)
        .astype(float)
        .round(3)
    )

    COMPLETUDE_CSV.parent.mkdir(parents=True, exist_ok=True)
    resultat.to_csv(COMPLETUDE_CSV, index=False, encoding="utf-8-sig")
    logger.info("Controle de completude OSM exporte : %s", COMPLETUDE_CSV)
    return resultat


def executer_nettoyage() -> None:
    """Execute la chaine de nettoyage complete de l'Etape 1."""
    projeter_communes()
    poi = nettoyer_poi()
    nettoyer_routes()
    try:
        controler_completude_osm(poi)
    except FileNotFoundError as erreur:
        logger.warning("Controle de completude ignore : %s", erreur)
    logger.info("Nettoyage termine.")


if __name__ == "__main__":
    executer_nettoyage()
