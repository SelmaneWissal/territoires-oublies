"""Calcul de l'accessibilite territoriale (Etape 2 du cahier des charges).

Ce module relie la demande (population WorldPop) et l'offre (ecoles et centres
de sante) au reseau routier construit par ``src/graphe.py``, puis calcule le
temps de trajet minimal vers le service le plus proche, pour la marche et le
vehicule. Les resultats sont agreges par commune et exportes dans le jeu de
donnees ``communes_accessibilite``.

Chaine :

1. Construire le graphe multimodal depuis les troncons OSM nettoyes (Etape 1).
2. Projeter chaque cellule de population (WorldPop) sur le noeud le plus proche
   et ponderer par la population.
3. Projeter les services (POI OSM) sur le graphe.
4. Calculer le temps minimal pour les 4 combinaisons mode x service.
5. Agreger par commune : temps moyen pondere, population hors seuil, couverture.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import rasterio
from rasterio.mask import mask as rio_mask
from shapely.geometry import Point

from src import graphe

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

ROUTES_PARQUET = Path("data/raw/osm/routes_al_hoceima.parquet")
POI_PROPRES = Path("data/interim/poi_ecoles_sante_propres.geojson")
ZONE_GEOJSON = Path("data/processed/limites_communes_al_hoceima.geojson")
WORLDPOP_TIF = Path("data/raw/worldpop/mar_ppp_2020.tif")
ETABLISSEMENTS_CSV = Path("data/processed/etablissements_officiels_al_hoceima.csv")

SORTIE_CSV = Path("data/processed/communes_accessibilite.csv")
SORTIE_GEOJSON = Path("data/processed/communes_accessibilite.geojson")

MODES = {"marche": "temps_marche_min", "vehicule": "temps_vehicule_min"}
SERVICES = ("ecole", "sante")


def charger_graphe(chemin: Path = ROUTES_PARQUET) -> nx.MultiDiGraph:
    """Construit le graphe multimodal a partir des troncons OSM nettoyes."""
    chemin = Path(chemin)
    if not chemin.exists():
        raise FileNotFoundError(
            f"Reseau OSM introuvable : {chemin}. Executez d'abord 'make run' "
            "(collecte) puis le nettoyage."
        )
    logger.info("Construction du graphe depuis %s...", chemin)
    gdf = gpd.read_parquet(chemin)
    gdf = gdf.set_crs("EPSG:4326", allow_override=True)
    gdf = graphe.assigner_vitesses_et_durees(gdf)
    return graphe.construire_graphe_topologique(gdf)


def _graphe_par_mode(G: nx.MultiDiGraph, mode: str) -> nx.DiGraph:
    """Retourne le sous-graphe correspondant au mode (marche / vehicule)."""
    if mode == "vehicule":
        return graphe.extraire_sous_graphe_vehicule(G)
    return graphe.extraire_sous_graphe_marche(G)


def extraire_cellules_population(
    gdf_zone: gpd.GeoDataFrame, chemin_tif: Path = WORLDPOP_TIF
) -> gpd.GeoDataFrame:
    """Extrait les cellules WorldPop peuplees (population > 0) de la zone."""
    chemin_tif = Path(chemin_tif)
    if not chemin_tif.exists():
        raise FileNotFoundError(f"Raster WorldPop introuvable : {chemin_tif}")

    logger.info("Lecture des cellules de population WorldPop...")
    with rasterio.open(chemin_tif) as src:
        zone = gdf_zone.to_crs(src.crs)
        donnees, transform = rio_mask(
            src, zone.geometry, crop=True, nodata=0, filled=True
        )
        bande = donnees[0]
        lignes, colonnes = np.where(bande > 0)
        valeurs = bande[lignes, colonnes]
        xs, ys = rasterio.transform.xy(transform, lignes, colonnes)
        crs_raster = src.crs

    cellules = gpd.GeoDataFrame(
        {"population": valeurs.astype(float)},
        geometry=gpd.points_from_xy(xs, ys),
        crs=crs_raster,
    ).to_crs("EPSG:4326")
    logger.info("Cellules de population : %d", len(cellules))
    return cellules


def projeter_demande(G: nx.MultiDiGraph, cellules: gpd.GeoDataFrame) -> pd.DataFrame:
    """Rattache chaque cellule au noeud le plus proche et somme la population."""
    logger.info("Projection de la demande sur le graphe...")
    noeuds = ox.distance.nearest_nodes(G, X=cellules.geometry.x, Y=cellules.geometry.y)
    demande = pd.DataFrame({"noeud": noeuds, "population": cellules["population"]})
    agrege = (
        demande.groupby("noeud", as_index=False)["population"]
        .sum()
        .reset_index(drop=True)
    )
    logger.info("Noeuds de demande : %d", len(agrege))
    return agrege


def projeter_services(
    G: nx.MultiDiGraph, chemin_poi: Path = POI_PROPRES
) -> Dict[str, List[int]]:
    """Projette les POI OSM (ecoles, sante) sur les noeuds du graphe."""
    chemin_poi = Path(chemin_poi)
    if not chemin_poi.exists():
        raise FileNotFoundError(
            f"POI nettoyes introuvables : {chemin_poi}. Executez le nettoyage "
            "(Etape 1)."
        )
    poi = gpd.read_file(chemin_poi)
    if poi.crs is None:
        poi = poi.set_crs("EPSG:4326")
    poi = poi.to_crs("EPSG:4326")
    points = poi.copy()
    points["geometry"] = points.geometry.representative_point()

    services: Dict[str, List[int]] = {}
    for service in SERVICES:
        sous_ensemble = points[points["categorie_service"] == service]
        if sous_ensemble.empty:
            services[service] = []
            continue
        noeuds = ox.distance.nearest_nodes(
            G, X=sous_ensemble.geometry.x, Y=sous_ensemble.geometry.y
        )
        services[service] = list(np.atleast_1d(noeuds))
    logger.info(
        "Services projetes : %d ecoles, %d sante",
        len(services.get("ecole", [])),
        len(services.get("sante", [])),
    )
    return services


def calculer_temps(
    G: nx.MultiDiGraph,
    noeuds_demande: Iterable[int],
    noeuds_service: Iterable[int],
    mode: str,
) -> List[float]:
    """Calcule le temps minimal (mode donne) vers le service le plus proche."""
    poids = MODES[mode]
    sous_graphe = _graphe_par_mode(G, mode)
    return graphe.calculer_temps_acces_minimum(
        sous_graphe, list(noeuds_demande), list(noeuds_service), poids_arc=poids
    )


def seuils_par_couple(config: Optional[dict] = None) -> Dict[Tuple[str, str], float]:
    """Retourne le seuil d'acces (minutes) pour chaque couple (service, mode)."""
    config = config or graphe.charger_config()
    seuils = config.get("seuils_minutes", {})
    ecole = seuils.get("ecole_pied_max", 45)
    sante = seuils.get("sante_vehicule_max", 60)
    return {
        ("ecole", "marche"): ecole,
        ("ecole", "vehicule"): ecole,
        ("sante", "marche"): sante,
        ("sante", "vehicule"): sante,
    }


def agreger_par_commune(
    df: pd.DataFrame, col_temps: str, seuil_min: float
) -> pd.DataFrame:
    """Agrege la demande par commune pour un temps d'acces donne.

    Parameters
    ----------
    df : DataFrame
        Colonnes ``commune``, ``population`` et ``col_temps`` (minutes).
    col_temps : str
        Nom de la colonne de temps d'acces.
    seuil_min : float
        Seuil d'accessibilite en minutes.

    Returns
    -------
    DataFrame indexe par ``commune`` avec le temps moyen pondere par la
    population, la population totale, la population hors seuil et la part
    desservie.
    """
    donnees = df[["commune", "population", col_temps]].copy()
    donnees["hors_seuil"] = donnees[col_temps].isna() | (donnees[col_temps] > seuil_min)

    lignes = []
    for commune, groupe in donnees.groupby("commune"):
        pop = groupe["population"].sum()
        pop_hors = groupe.loc[groupe["hors_seuil"], "population"].sum()
        atteignables = groupe[~groupe["hors_seuil"]]
        poids = atteignables["population"].sum()
        if poids > 0:
            temps_moyen = float(
                np.average(atteignables[col_temps], weights=atteignables["population"])
            )
        else:
            temps_moyen = float("nan")
        lignes.append(
            {
                "commune": commune,
                "population": float(pop),
                "temps_moyen_pondere": round(temps_moyen, 2),
                "pop_hors_seuil": float(pop_hors),
                "part_hors_seuil": round(pop_hors / pop, 4)
                if pop > 0
                else float("nan"),
            }
        )
    return pd.DataFrame(lignes).set_index("commune")


def _commune_par_noeud(
    G: nx.MultiDiGraph, noeuds: Iterable[int], gdf_zone: gpd.GeoDataFrame
) -> pd.DataFrame:
    """Associe chaque noeud de demande a sa commune (jointure spatiale)."""
    noeuds = list(noeuds)
    points = gpd.GeoDataFrame(
        {"noeud": noeuds},
        geometry=[Point(G.nodes[n]["x"], G.nodes[n]["y"]) for n in noeuds],
        crs="EPSG:4326",
    )
    nom_col = "libelle_commune" if "libelle_commune" in gdf_zone.columns else "name"
    jointure = gpd.sjoin(
        points, gdf_zone[[nom_col, "geometry"]], how="left", predicate="within"
    )
    jointure = jointure.rename(columns={nom_col: "commune"})
    return jointure[["noeud", "commune"]]


def construire_tableau_accessibilite(
    G: nx.MultiDiGraph,
    gdf_zone: gpd.GeoDataFrame,
    cellules: gpd.GeoDataFrame,
    services: Dict[str, List[int]],
    config: Optional[dict] = None,
) -> pd.DataFrame:
    """Construit le tableau d'accessibilite par commune (4 combinaisons)."""
    demande = projeter_demande(G, cellules)
    noeuds_demande = demande["noeud"].tolist()
    correspondance = _commune_par_noeud(G, noeuds_demande, gdf_zone)
    demande = demande.merge(correspondance, on="noeud", how="left")

    seuils = seuils_par_couple(config)
    resultat = pd.DataFrame(index=demande["commune"].dropna().unique())
    resultat.index.name = "commune"

    for service in SERVICES:
        noeuds_service = services.get(service, [])
        for mode in MODES:
            temps = calculer_temps(G, noeuds_demande, noeuds_service, mode)
            col = f"temps_{service}_{mode}_min"
            demande[col] = temps
            agrege = agreger_par_commune(demande, col, seuils[(service, mode)])
            resultat[f"temps_{service}_{mode}_min"] = agrege["temps_moyen_pondere"]
            resultat[f"pop_hors_seuil_{service}"] = agrege["pop_hors_seuil"]
            resultat[f"part_hors_seuil_{service}"] = agrege["part_hors_seuil"]

    population = demande.groupby("commune")["population"].sum().rename("population")
    resultat = resultat.join(population)
    return resultat.reset_index()


def _etendue_zone() -> Tuple[gpd.GeoDataFrame, Optional[gpd.GeoDataFrame]]:
    """Charge la zone d'etude et, si presente, les listes officielles (F13)."""
    gdf_zone = gpd.read_file(ZONE_GEOJSON)
    if gdf_zone.crs is None:
        gdf_zone = gdf_zone.set_crs("EPSG:4326")
    officiel = None
    if ETABLISSEMENTS_CSV.exists():
        officiel = pd.read_csv(ETABLISSEMENTS_CSV)
    return gdf_zone, officiel


def executer_accessibilite() -> pd.DataFrame:
    """Execute la chaine complete de l'Etape 2 et exporte les resultats."""
    gdf_zone, _ = _etendue_zone()
    G = charger_graphe()
    cellules = extraire_cellules_population(gdf_zone)
    services = projeter_services(G)
    tableau = construire_tableau_accessibilite(G, gdf_zone, cellules, services)

    SORTIE_CSV.parent.mkdir(parents=True, exist_ok=True)
    tableau.to_csv(SORTIE_CSV, index=False, encoding="utf-8-sig")

    nom_col = "libelle_commune" if "libelle_commune" in gdf_zone.columns else "name"
    geo = gdf_zone.merge(tableau, left_on=nom_col, right_on="commune", how="left")
    geo.to_file(SORTIE_GEOJSON, driver="GeoJSON")

    logger.info("Accessibilite exportee : %s et %s", SORTIE_CSV, SORTIE_GEOJSON)
    return tableau


if __name__ == "__main__":
    executer_accessibilite()
