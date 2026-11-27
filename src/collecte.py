"""Collecte des donnees d'entree du projet Territoires Oublies (Etape 1).

Ce module orchestre la constitution du jeu de donnees brut pour la zone pilote
(province d'Al Hoceima) :

1. Import des indicateurs officiels HCP (RGPH 2024) et des listes officielles
   d'etablissements (``src/crawler_hcp.py`` et ``src/download_official_data.py``).
2. Preparation des limites communales officielles (``src/prepare_geojson.py``).
3. Extraction du reseau routier et des points d'interet (ecoles, sante) depuis
   OpenStreetMap via ``osmnx`` (source non conventionnelle).
4. Telechargement et decoupage de la grille de population WorldPop.

Les sorties brutes sont ecrites dans ``data/raw/`` et les sorties consolidees
dans ``data/processed/``. Aucune donnee n'est versionnee (voir ``.gitignore``).
"""

from __future__ import annotations

import argparse
import logging
import urllib.request
from pathlib import Path
from typing import Iterable, Optional

import geopandas as gpd
import osmnx as ox
import pandas as pd
from shapely.geometry.base import BaseGeometry

from src import crawler_hcp, download_official_data, prepare_geojson

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

# --- Chemins de sortie -------------------------------------------------------
ZONE_GEOJSON = Path("data/processed/limites_communes_al_hoceima.geojson")
OSM_DIR = Path("data/raw/osm")
ROUTES_PARQUET = OSM_DIR / "routes_al_hoceima.parquet"
POI_GEOJSON = OSM_DIR / "poi_ecoles_sante_al_hoceima.geojson"

WORLDPOP_DIR = Path("data/raw/worldpop")
WORLDPOP_TIF = WORLDPOP_DIR / "mar_ppp_2020.tif"
WORLDPOP_URL = (
    "https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/MAR/"
    "mar_ppp_2020.tif"
)
POP_COMMUNES_CSV = Path("data/processed/worldpop_population_communes.csv")

# --- Cles primaires / etiquettes OSM ----------------------------------------
POI_TAGS = {
    "amenity": [
        "school",
        "college",
        "university",
        "kindergarten",
        "hospital",
        "clinic",
        "doctors",
        "health_post",
        "pharmacy",
    ],
    "healthcare": True,
}

USER_AGENT = "Mozilla/5.0 (compatible; TerritoiresOublies/1.0)"


def _premier_si_liste(valeur: object) -> object:
    """OSM renvoie parfois une liste pour une etiquette : on garde la 1re valeur."""
    if isinstance(valeur, (list, tuple)):
        return valeur[0] if valeur else None
    return valeur


def _aplatir_colonnes_listes(
    gdf: gpd.GeoDataFrame, colonnes: Iterable[str]
) -> gpd.GeoDataFrame:
    """Aplatit les colonnes OSM pouvant contenir des listes."""
    for col in colonnes:
        if col in gdf.columns:
            gdf[col] = gdf[col].apply(_premier_si_liste)
    return gdf


def charger_zone_etude() -> gpd.GeoDataFrame:
    """Charge les limites communales officielles de la zone pilote (EPSG:4326)."""
    if not ZONE_GEOJSON.exists():
        raise FileNotFoundError(
            f"Limites communales introuvables : {ZONE_GEOJSON}. "
            "Executez d'abord prepare_geojson (ou 'python -m src.collecte --tout')."
        )
    gdf = gpd.read_file(ZONE_GEOJSON)
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    return gdf.to_crs("EPSG:4326")


def polygone_zone(gdf_zone: gpd.GeoDataFrame) -> BaseGeometry:
    """Retourne le polygone (union) de la zone d'etude."""
    return gdf_zone.geometry.union_all()


def collecter_hcp() -> None:
    """Importe les indicateurs RGPH 2024 (HCP) pour les communes d'Al Hoceima."""
    logger.info("Collecte des indicateurs HCP (RGPH 2024)...")
    crawler_hcp.main()


def collecter_etablissements_officiels() -> None:
    """Importe les listes officielles d'etablissements (data.gov.ma)."""
    logger.info("Collecte des listes officielles d'etablissements...")
    download_official_data.download_files()
    download_official_data.process_al_hoceima()


def preparer_limites() -> None:
    """Prepare les contours communaux officiels enrichis (HCP + RGPH 2024)."""
    logger.info("Preparation des contours communaux...")
    prepare_geojson.download_and_process()


def extraire_reseau_osm(polygone: BaseGeometry) -> gpd.GeoDataFrame:
    """Extrait le reseau routier OSM (toutes voies) et l'exporte en parquet.

    Le fichier produit (``data/raw/osm/routes_al_hoceima.parquet``) est le point
    d'entree attendu par ``src/graphe.py`` pour construire le graphe.
    """
    OSM_DIR.mkdir(parents=True, exist_ok=True)
    if ROUTES_PARQUET.exists() and ROUTES_PARQUET.stat().st_size > 0:
        logger.info("Reseau OSM deja present, extraction ignoree : %s", ROUTES_PARQUET)
        return gpd.read_parquet(ROUTES_PARQUET)
    logger.info("Extraction du reseau routier OSM (network_type='all')...")
    graph = ox.graph_from_polygon(polygone, network_type="all", simplify=True)
    _, edges = ox.graph_to_gdfs(graph, nodes=True, edges=True)
    edges = edges.reset_index()
    edges = _aplatir_colonnes_listes(
        edges,
        [
            "osmid",
            "highway",
            "name",
            "surface",
            "oneway",
            "reversed",
            "lanes",
            "maxspeed",
            "ref",
            "junction",
            "service",
            "access",
            "bridge",
            "tunnel",
        ],
    )
    edges = edges.set_crs("EPSG:4326", allow_override=True)
    edges.to_parquet(ROUTES_PARQUET)
    logger.info("Reseau OSM : %d troncons exportes vers %s", len(edges), ROUTES_PARQUET)
    return edges


OVERPASS_MIRRORS = [
    "https://maps.mail.ru/osm/tools/overpass/api",
    "https://overpass-api.de/api",
    "https://overpass.kumi.systems/api",
    "https://overpass.private.coffee/api",
]


def extraire_poi_osm(polygone: BaseGeometry) -> gpd.GeoDataFrame:
    """Extrait les ecoles et centres de sante OSM et les exporte en GeoJSON."""
    OSM_DIR.mkdir(parents=True, exist_ok=True)
    if POI_GEOJSON.exists() and POI_GEOJSON.stat().st_size > 0:
        logger.info("POI OSM deja presents, extraction ignoree : %s", POI_GEOJSON)
        return gpd.read_file(POI_GEOJSON)
    logger.info("Extraction des points d'interet OSM (ecoles, sante)...")

    ancien_url = ox.settings.overpass_url
    ancien_timeout = ox.settings.requests_timeout
    ox.settings.requests_timeout = 60

    poi = None
    derniere_erreur: Optional[Exception] = None
    try:
        for miroir in OVERPASS_MIRRORS:
            ox.settings.overpass_url = miroir
            try:
                logger.info("Requete Overpass POI via %s...", miroir)
                bbox = tuple(polygone.bounds)  # (minx, miny, maxx, maxy)
                poi = ox.features_from_bbox(bbox, tags=POI_TAGS)
                break
            except Exception as erreur:
                derniere_erreur = erreur
                logger.warning("Echec Overpass sur %s : %s", miroir, erreur)
    finally:
        ox.settings.overpass_url = ancien_url
        ox.settings.requests_timeout = ancien_timeout

    if poi is None:
        raise RuntimeError(
            f"Impossible d'extraire les POI OSM apres essai de {len(OVERPASS_MIRRORS)} miroirs."
        ) from derniere_erreur

    poi = poi.reset_index()
    poi = poi.set_crs("EPSG:4326", allow_override=True)
    poi = poi[poi.geometry.intersects(polygone)].copy()
    poi.to_file(POI_GEOJSON, driver="GeoJSON")
    logger.info("Points d'interet OSM : %d entites -> %s", len(poi), POI_GEOJSON)
    return poi


def telecharger_worldpop(url: str = WORLDPOP_URL) -> Path:
    """Telecharge la grille de population WorldPop (GeoTIFF) si absente."""
    WORLDPOP_DIR.mkdir(parents=True, exist_ok=True)
    if WORLDPOP_TIF.exists() and WORLDPOP_TIF.stat().st_size > 0:
        logger.info("WorldPop deja present : %s", WORLDPOP_TIF)
        return WORLDPOP_TIF

    logger.info("Telechargement de WorldPop : %s", url)
    requete = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    temporaire = WORLDPOP_TIF.with_suffix(".tif.part")
    with urllib.request.urlopen(requete, timeout=600) as reponse:
        total = int(reponse.headers.get("Content-Length", 0))
        with open(temporaire, "wb") as fichier:
            lu = 0
            while True:
                bloc = reponse.read(1024 * 1024)
                if not bloc:
                    break
                fichier.write(bloc)
                lu += len(bloc)
                if total:
                    logger.info(
                        "WorldPop : %d/%d Mo (%.0f%%)",
                        lu // 1024 // 1024,
                        total // 1024 // 1024,
                        100 * lu / total,
                    )
    temporaire.replace(WORLDPOP_TIF)
    logger.info("WorldPop sauvegarde : %s", WORLDPOP_TIF)
    return WORLDPOP_TIF


def agreger_population_communes(
    gdf_zone: gpd.GeoDataFrame, chemin_tif: Optional[Path] = None
) -> pd.DataFrame:
    """Agrege la population WorldPop par commune (somme des cellules)."""
    from rasterstats import zonal_stats

    chemin_tif = chemin_tif or WORLDPOP_TIF
    if not chemin_tif.exists():
        raise FileNotFoundError(f"Raster WorldPop introuvable : {chemin_tif}")

    logger.info("Agregation de la population WorldPop par commune...")
    stats = zonal_stats(
        gdf_zone.geometry,
        str(chemin_tif),
        stats=["sum"],
        nodata=0,
        all_touched=True,
    )
    resultat = pd.DataFrame(
        {
            "code_commune": gdf_zone.get("code_commune"),
            "libelle_commune": gdf_zone.get("libelle_commune"),
            "population_worldpop": [s.get("sum") for s in stats],
        }
    )
    POP_COMMUNES_CSV.parent.mkdir(parents=True, exist_ok=True)
    resultat.to_csv(POP_COMMUNES_CSV, index=False, encoding="utf-8-sig")
    logger.info("Population par commune exportee : %s", POP_COMMUNES_CSV)
    return resultat


def executer_collecte(tout: bool = False) -> None:
    """Execute la chaine de collecte complete pour la zone pilote."""
    if tout:
        collecter_hcp()
        collecter_etablissements_officiels()
        preparer_limites()

    gdf_zone = charger_zone_etude()
    logger.info("Zone d'etude : %d communes", len(gdf_zone))
    polygone = polygone_zone(gdf_zone)

    extraire_reseau_osm(polygone)
    extraire_poi_osm(polygone)

    try:
        telecharger_worldpop()
        agreger_population_communes(gdf_zone)
    except Exception as erreur:  # pragma: no cover - depend du reseau
        logger.warning("WorldPop indisponible, etape ignoree : %s", erreur)

    logger.info("Collecte terminee.")


def main() -> None:
    """Point d'entree CLI de la collecte."""
    parser = argparse.ArgumentParser(description="Collecte des donnees (Etape 1).")
    parser.add_argument(
        "--tout",
        action="store_true",
        help="Importe aussi HCP, listes officielles et contours communaux.",
    )
    args = parser.parse_args()
    executer_collecte(tout=args.tout)


if __name__ == "__main__":
    main()
