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
import re
import time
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


OVERPASS_MIRRORS = [
    "https://overpass.private.coffee/api",
    "https://overpass.kumi.systems/api",
    "https://maps.mail.ru/osm/tools/overpass/api",
    "https://overpass-api.de/api",
]
TENTATIVES_PAR_MIROIR = 3
ATTENTE_INITIALE_S = 15
# Petites requetes : la zone est decoupee en tuiles d'environ 150 km2.
# Les miroirs refusent les grosses requetes et les timeouts trop longs.
TAILLE_TUILE_M2 = 150_000_000
TIMEOUT_OVERPASS_S = 120
# Messages qui signalent une base Overpass cassee : inutile de reessayer.
ERREURS_SERVEUR_CASSE = ("open64", "osm3s_osm_base", "Unix_Socket", "<!DOCTYPE")

# --- Solution de secours sans Overpass : extrait Geofabrik du Maroc ----------
GEOFABRIK_URL = "https://download.geofabrik.de/africa/morocco-latest.osm.pbf"
PBF_MAROC = OSM_DIR / "morocco-latest.osm.pbf"


def _resume_erreur(erreur: Exception) -> str:
    """Extrait le message utile d'une erreur Overpass (souvent une page HTML)."""
    texte = str(erreur)
    trouve = re.findall(r"<strong[^>]*>(?:Error|Erreur)</strong>:?([^<]+)", texte)
    if trouve:
        return "Overpass : " + " | ".join(t.strip() for t in trouve)[:300]
    texte = re.sub(r"<[^>]+>", " ", texte)
    return re.sub(r"\s+", " ", texte).strip()[:300]


def _requete_overpass(fonction, description: str):
    """Execute une requete osmnx en essayant plusieurs serveurs Overpass.

    - la zone est decoupee en petites tuiles (``TAILLE_TUILE_M2``) ;
    - chaque miroir est essaye ``TENTATIVES_PAR_MIROIR`` fois avec une attente
      croissante ;
    - les tuiles deja telechargees restent dans le cache osmnx (dossier
      ``cache/``), donc une relance reprend la ou elle s'est arretee.
    """
    sauvegarde = {
        "overpass_url": ox.settings.overpass_url,
        "requests_timeout": ox.settings.requests_timeout,
        "overpass_rate_limit": ox.settings.overpass_rate_limit,
        "max_query_area_size": ox.settings.max_query_area_size,
        "use_cache": ox.settings.use_cache,
    }
    ox.settings.requests_timeout = TIMEOUT_OVERPASS_S
    ox.settings.overpass_rate_limit = False
    ox.settings.max_query_area_size = TAILLE_TUILE_M2
    ox.settings.use_cache = True
    attente = ATTENTE_INITIALE_S
    derniere_erreur: Optional[Exception] = None
    try:
        for miroir in OVERPASS_MIRRORS:
            ox.settings.overpass_url = miroir
            for essai in range(1, TENTATIVES_PAR_MIROIR + 1):
                try:
                    logger.info(
                        "%s via %s (essai %d/%d)...",
                        description,
                        miroir,
                        essai,
                        TENTATIVES_PAR_MIROIR,
                    )
                    return fonction()
                except Exception as erreur:  # noqa: BLE001 - erreurs reseau variees
                    derniere_erreur = erreur
                    resume = _resume_erreur(erreur)
                    if any(m in resume for m in ERREURS_SERVEUR_CASSE):
                        logger.warning(
                            "Serveur %s hors service (%s) : serveur suivant.",
                            miroir,
                            resume,
                        )
                        break
                    logger.warning(
                        "Echec sur %s : %s. Nouvel essai dans %d s.",
                        miroir,
                        resume,
                        attente,
                    )
                    time.sleep(attente)
                    attente = min(attente * 2, 90)
    finally:
        for cle, valeur in sauvegarde.items():
            setattr(ox.settings, cle, valeur)
    raise RuntimeError(
        f"{description} : echec sur les {len(OVERPASS_MIRRORS)} serveurs Overpass. "
        "Solution : recuperer data/raw/osm/routes_al_hoceima.parquet aupres d'un "
        "membre de l'equipe et le copier dans data/raw/osm/."
    ) from derniere_erreur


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
    graph = _requete_overpass(
        lambda: ox.graph_from_polygon(polygone, network_type="all", simplify=True),
        "Reseau routier OSM",
    )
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


def extraire_poi_osm(polygone: BaseGeometry) -> gpd.GeoDataFrame:
    """Extrait les ecoles et centres de sante OSM et les exporte en GeoJSON."""
    OSM_DIR.mkdir(parents=True, exist_ok=True)
    if POI_GEOJSON.exists() and POI_GEOJSON.stat().st_size > 0:
        logger.info("POI OSM deja presents, extraction ignoree : %s", POI_GEOJSON)
        return gpd.read_file(POI_GEOJSON)
    logger.info("Extraction des points d'interet OSM (ecoles, sante)...")

    bbox = tuple(polygone.bounds)  # (minx, miny, maxx, maxy)
    poi = _requete_overpass(
        lambda: ox.features_from_bbox(bbox, tags=POI_TAGS),
        "Points d'interet OSM",
    )

    poi = poi.reset_index()
    poi = poi.set_crs("EPSG:4326", allow_override=True)
    poi = poi[poi.geometry.intersects(polygone)].copy()
    poi.to_file(POI_GEOJSON, driver="GeoJSON")
    logger.info("Points d'interet OSM : %d entites -> %s", len(poi), POI_GEOJSON)
    return poi


def telecharger_pbf(url: str = GEOFABRIK_URL) -> Path:
    """Telecharge l'extrait OpenStreetMap du Maroc (Geofabrik, environ 250 Mo)."""
    OSM_DIR.mkdir(parents=True, exist_ok=True)
    if PBF_MAROC.exists() and PBF_MAROC.stat().st_size > 1_000_000:
        logger.info("Extrait Geofabrik deja present : %s", PBF_MAROC)
        return PBF_MAROC
    logger.info("Telechargement de l'extrait Geofabrik : %s", url)
    requete = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    temporaire = PBF_MAROC.with_suffix(".part")
    with urllib.request.urlopen(requete, timeout=600) as reponse:
        total = int(reponse.headers.get("Content-Length", 0))
        lu, dernier = 0, -10
        with open(temporaire, "wb") as fichier:
            while bloc := reponse.read(1024 * 1024):
                fichier.write(bloc)
                lu += len(bloc)
                if total and 100 * lu // total >= dernier + 10:
                    dernier = 100 * lu // total
                    logger.info("Geofabrik : %d/%d Mo", lu >> 20, total >> 20)
    temporaire.replace(PBF_MAROC)
    return PBF_MAROC


def extraire_depuis_pbf(
    polygone: BaseGeometry, chemin_pbf: Optional[Path] = None
) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """Extrait routes et POI de la zone depuis un fichier .osm.pbf (sans Overpass).

    Necessite ``pip install osmium`` (roues disponibles pour Windows et
    Python 3.10 a 3.14).
    """
    import osmium
    from shapely.geometry import LineString, Point

    if ROUTES_PARQUET.exists() and POI_GEOJSON.exists():
        logger.info("Routes et POI OSM deja presents, extraction ignoree.")
        return gpd.read_parquet(ROUTES_PARQUET), gpd.read_file(POI_GEOJSON)
    chemin_pbf = Path(chemin_pbf or telecharger_pbf())
    minx, miny, maxx, maxy = polygone.bounds
    marge = 0.02
    minx, miny, maxx, maxy = minx - marge, miny - marge, maxx + marge, maxy + marge

    def dans_bbox(lon: float, lat: float) -> bool:
        return minx <= lon <= maxx and miny <= lat <= maxy

    amenites = set(POI_TAGS["amenity"])
    routes, poi = [], []
    logger.info("Lecture de %s (quelques minutes)...", chemin_pbf)
    processeur = (
        osmium.FileProcessor(str(chemin_pbf))
        .with_locations()
        .with_filter(osmium.filter.KeyFilter("highway", "amenity", "healthcare"))
    )
    for obj in processeur:
        tags = obj.tags
        amenity = tags.get("amenity")
        est_poi = amenity in amenites or "healthcare" in tags
        if obj.is_node():
            if est_poi and dans_bbox(obj.location.lon, obj.location.lat):
                poi.append(
                    {
                        "osmid": obj.id,
                        "element": "node",
                        "amenity": amenity,
                        "healthcare": tags.get("healthcare"),
                        "name": tags.get("name"),
                        "geometry": Point(obj.location.lon, obj.location.lat),
                    }
                )
        elif obj.is_way():
            coords = [(n.lon, n.lat) for n in obj.nodes if n.location.valid()]
            if len(coords) < 2 or not any(dans_bbox(x, y) for x, y in coords):
                continue
            if "highway" in tags:
                routes.append(
                    {
                        "osmid": obj.id,
                        "highway": tags.get("highway"),
                        "name": tags.get("name"),
                        "surface": tags.get("surface"),
                        "oneway": tags.get("oneway"),
                        "maxspeed": tags.get("maxspeed"),
                        "ref": tags.get("ref"),
                        "geometry": LineString(coords),
                    }
                )
            if est_poi:
                xs, ys = zip(*coords)
                poi.append(
                    {
                        "osmid": obj.id,
                        "element": "way",
                        "amenity": amenity,
                        "healthcare": tags.get("healthcare"),
                        "name": tags.get("name"),
                        "geometry": Point(sum(xs) / len(xs), sum(ys) / len(ys)),
                    }
                )

    gdf_routes = gpd.GeoDataFrame(routes, geometry="geometry", crs="EPSG:4326")
    gdf_routes = gdf_routes[gdf_routes.geometry.intersects(polygone)].copy()
    gdf_poi = gpd.GeoDataFrame(poi, geometry="geometry", crs="EPSG:4326")
    if not gdf_poi.empty:
        gdf_poi = gdf_poi[gdf_poi.geometry.intersects(polygone)].copy()

    OSM_DIR.mkdir(parents=True, exist_ok=True)
    gdf_routes.to_parquet(ROUTES_PARQUET)
    gdf_poi.to_file(POI_GEOJSON, driver="GeoJSON")
    logger.info(
        "Extrait Geofabrik : %d troncons -> %s, %d POI -> %s",
        len(gdf_routes),
        ROUTES_PARQUET,
        len(gdf_poi),
        POI_GEOJSON,
    )
    return gdf_routes, gdf_poi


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


def executer_collecte(tout: bool = False, pbf: bool = False) -> None:
    """Execute la chaine de collecte complete pour la zone pilote."""
    if tout:
        # Chaque sous-etape est sautee si son fichier de sortie existe deja.
        if Path("data/processed/hcp_communes_al_hoceima_rgph2024.csv").exists():
            logger.info("HCP deja collecte, etape ignoree.")
        else:
            collecter_hcp()
        if Path("data/processed/etablissements_officiels_al_hoceima.csv").exists():
            logger.info("Listes officielles deja presentes, etape ignoree.")
        else:
            collecter_etablissements_officiels()
        if ZONE_GEOJSON.exists():
            logger.info("Contours communaux deja presents, etape ignoree.")
        else:
            preparer_limites()

    gdf_zone = charger_zone_etude()
    logger.info("Zone d'etude : %d communes", len(gdf_zone))
    polygone = polygone_zone(gdf_zone)

    if pbf:
        extraire_depuis_pbf(polygone)
    else:
        try:
            extraire_reseau_osm(polygone)
            extraire_poi_osm(polygone)
        except RuntimeError as erreur:
            logger.warning("%s", erreur)
            logger.warning("Overpass indisponible : bascule sur l'extrait Geofabrik.")
            extraire_depuis_pbf(polygone)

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
    parser.add_argument(
        "--pbf",
        action="store_true",
        help="Routes et POI depuis l'extrait Geofabrik du Maroc, sans Overpass.",
    )
    args = parser.parse_args()
    executer_collecte(tout=args.tout, pbf=args.pbf)


if __name__ == "__main__":
    main()
