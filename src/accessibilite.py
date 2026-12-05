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
3. Projeter les services sur le graphe : POI OSM + points officiels geolocalises
   (geoportail), afin de couvrir l'offre au mieux.
4. Calculer le temps minimal pour les 4 combinaisons mode x service.
5. Agreger par commune : temps moyen pondere, population hors seuil, couverture
   et taux de completude OSM vs listes officielles (exigence F13).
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
ROUTES_PROPRES = Path("data/interim/routes_al_hoceima_propres.parquet")
POI_PROPRES = Path("data/interim/poi_ecoles_sante_propres.geojson")
ZONE_GEOJSON = Path("data/processed/limites_communes_al_hoceima.geojson")
WORLDPOP_TIF = Path("data/raw/worldpop/mar_ppp_2020.tif")
ETABLISSEMENTS_CSV = Path("data/processed/etablissements_officiels_al_hoceima.csv")
COORDONNEES_OFFICIELLES = Path(
    "data/processed/coordonnees_administrations_al_hoceima.csv"
)
COMPLETUDE_CSV = Path("data/processed/completude_osm_communes.csv")

SORTIE_CSV = Path("data/processed/communes_accessibilite.csv")
SORTIE_GEOJSON = Path("data/processed/communes_accessibilite.geojson")

MODES = {"marche": "temps_marche_min", "vehicule": "temps_vehicule_min"}
SERVICES = ("ecole", "sante")
# Couples (service, mode) retenus pour la population hors seuil (Annexe B).
MODE_REFERENCE = {("ecole", "marche"), ("sante", "vehicule")}

MOTS_ECOLE = (
    "ecole",
    "école",
    "lycee",
    "lycée",
    "college",
    "collège",
    "scolaire",
    "faculte",
    "faculté",
    "primaire",
    "institut",
)
MOTS_SANTE = (
    "sante",
    "santé",
    "hopital",
    "hôpital",
    "medical",
    "médical",
    "dispensaire",
    "clinique",
)


def _resoudre_routes(chemin: Optional[Path] = None) -> Path:
    """Retourne le reseau nettoye (Etape 1) si present, sinon le brut OSM."""
    if chemin is not None:
        return Path(chemin)
    if ROUTES_PROPRES.exists():
        return ROUTES_PROPRES
    return ROUTES_PARQUET


def charger_graphe(chemin: Optional[Path] = None) -> nx.MultiDiGraph:
    """Construit le graphe multimodal a partir des troncons OSM nettoyes."""
    chemin = _resoudre_routes(chemin)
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


def _classer_service(libelle: str) -> Optional[str]:
    """Devine le type de service (ecole / sante) a partir d'un libelle."""
    texte = str(libelle).lower()
    if any(mot in texte for mot in MOTS_SANTE):
        return "sante"
    if any(mot in texte for mot in MOTS_ECOLE):
        return "ecole"
    return None


def charger_services_officiels(
    chemin: Path = COORDONNEES_OFFICIELLES,
) -> gpd.GeoDataFrame:
    """Charge les points officiels geolocalises (geoportail) classes par service.

    Les listes officielles d'etablissements (``ETABLISSEMENTS_CSV``) ne portent
    pas de coordonnees ; on utilise donc le fichier de coordonnees du geoportail
    pour completer l'offre OSM.
    """
    chemin = Path(chemin)
    if not chemin.exists():
        logger.warning("Coordonnees officielles absentes : %s", chemin)
        return gpd.GeoDataFrame(
            {"categorie_service": [], "source": []},
            geometry=[],
            crs="EPSG:4326",
        )
    df = pd.read_csv(chemin)
    col_lon = next((c for c in df.columns if c.lower() == "longitude"), None)
    col_lat = next((c for c in df.columns if c.lower() == "latitude"), None)
    col_nom = next(
        (c for c in df.columns if "nom" in c.lower()),
        df.columns[0],
    )
    if col_lon is None or col_lat is None:
        logger.warning("Colonnes de coordonnees introuvables dans %s", chemin)
        return gpd.GeoDataFrame(
            {"categorie_service": [], "source": []}, geometry=[], crs="EPSG:4326"
        )
    df = df.dropna(subset=[col_lon, col_lat])
    df["categorie_service"] = df[col_nom].map(_classer_service)
    df = df.dropna(subset=["categorie_service"])
    gdf = gpd.GeoDataFrame(
        df[["categorie_service", col_nom]].rename(columns={col_nom: "nom"}),
        geometry=gpd.points_from_xy(df[col_lon], df[col_lat]),
        crs="EPSG:4326",
    )
    gdf["source"] = "officiel"
    logger.info("Services officiels geolocalises : %d", len(gdf))
    return gdf


def projeter_services(
    G: nx.MultiDiGraph,
    chemin_poi: Path = POI_PROPRES,
    chemin_officiel: Optional[Path] = COORDONNEES_OFFICIELLES,
) -> Dict[str, List[int]]:
    """Projette les services (POI OSM + points officiels) sur le graphe."""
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
    points = poi[["categorie_service", "geometry"]].copy()
    points["geometry"] = points.geometry.representative_point()
    points["source"] = "osm"

    if chemin_officiel is not None:
        officiels = charger_services_officiels(chemin_officiel).to_crs("EPSG:4326")
        if not officiels.empty:
            points = pd.concat(
                [points, officiels[["categorie_service", "source", "geometry"]]],
                ignore_index=True,
            )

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
        "Services projetes : %d ecoles, %d sante (OSM + officiel)",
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
    jointure = jointure.drop_duplicates(subset=["noeud"], keep="first")
    return jointure[["noeud", "commune"]]


def _normaliser_commune(nom: object) -> str:
    """Normalise un libelle de commune pour les jointures."""
    import re
    import unicodedata

    texte = unicodedata.normalize("NFKD", str(nom))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    texte = re.sub(r"[^a-z0-9]+", " ", texte.lower())
    return re.sub(r"\s+", " ", texte).strip()


def charger_completude(chemin: Path = COMPLETUDE_CSV) -> Optional[pd.DataFrame]:
    """Charge le taux de couverture OSM vs listes officielles (F13), si present."""
    chemin = Path(chemin)
    if not chemin.exists():
        logger.warning("Controle de completude F13 absent : %s", chemin)
        return None
    df = pd.read_csv(chemin)
    col_commune = next(
        (c for c in df.columns if "commune" in c.lower() and "norm" not in c.lower()),
        df.columns[0],
    )
    col_taux = next(
        (c for c in df.columns if "taux" in c.lower() or "couverture" in c.lower()),
        None,
    )
    if col_taux is None:
        return None
    df = df.rename(columns={col_commune: "commune", col_taux: "taux_couverture_osm"})
    df["_cle"] = df["commune"].map(_normaliser_commune)
    return df[["_cle", "taux_couverture_osm"]]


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
            # Population hors seuil : uniquement pour le mode de reference du
            # cahier des charges (ecole a pied, sante en vehicule). Sans ce filtre,
            # le mode vehicule ecrasait la valeur de l'ecole a pied.
            if (service, mode) in MODE_REFERENCE:
                resultat[f"pop_hors_seuil_{service}"] = agrege["pop_hors_seuil"]
                resultat[f"part_hors_seuil_{service}"] = agrege["part_hors_seuil"]

    population = demande.groupby("commune")["population"].sum().rename("population")
    resultat = resultat.join(population)
    resultat = resultat.reset_index()

    completude = charger_completude()
    if completude is not None:
        resultat["_cle"] = resultat["commune"].map(_normaliser_commune)
        resultat = resultat.merge(completude, on="_cle", how="left").drop(
            columns="_cle"
        )
    return resultat


def _etendue_zone() -> gpd.GeoDataFrame:
    """Charge la zone d'etude (limites communales)."""
    gdf_zone = gpd.read_file(ZONE_GEOJSON)
    if gdf_zone.crs is None:
        gdf_zone = gdf_zone.set_crs("EPSG:4326")
    return gdf_zone


def executer_accessibilite() -> pd.DataFrame:
    """Execute la chaine complete de l'Etape 2 et exporte les resultats."""
    gdf_zone = _etendue_zone()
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
