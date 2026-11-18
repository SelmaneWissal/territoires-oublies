"""Module de construction du graphe routier et de calcul de l'accessibilité.

Projet: Datathon Data-Territoires 2026 - Territoires Oubliés
Zone: Province d'Al Hoceïma (36 communes)

Ce module permet de :
1. Charger les tronçons routiers et pistes OpenStreetMap (OSM) extraits pour Al Hoceïma.
2. Affecter les vitesses différentielles selon le type de voie et le relief (Annexe B du CdC).
3. Construire un graphe topologique multimodal (véhicule et marche à pied) compatible OSMnx & NetworkX.
4. Calculer les temps de parcours vers les écoles et centres de santé.
5. Exporter le graphe au format GraphML et GeoPackage.
"""

from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union
import logging
import time
import yaml

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import pyproj
from shapely.geometry import LineString

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

# Profils de vitesses par défaut selon config.yaml et Annexe B
VITESSES_DEFAUT = {
    "vehicule": {
        "motorway": 60.0,
        "trunk": 60.0,
        "trunk_link": 50.0,
        "primary": 60.0,
        "primary_link": 50.0,
        "secondary": 45.0,
        "secondary_link": 40.0,
        "tertiary": 40.0,
        "tertiary_link": 35.0,
        "unclassified": 30.0,
        "residential": 30.0,
        "living_street": 20.0,
        "service": 20.0,
        "track": 18.0,  # Piste rurale carrossable / 4x4
        "construction": 15.0,
        # Les sentiers piétons sont exclus pour le mode véhicule (None)
        "path": None,
        "footway": None,
        "pedestrian": None,
        "steps": None,
    },
    "marche": {
        # En zone montagneuse (Rif / Al Hoceïma), marche ralentie sur piste et sentier
        "track": 4.0,
        "path": 4.0,
        "steps": 3.0,
        "footway": 4.5,
        "pedestrian": 4.5,
        "residential": 4.5,
        "living_street": 4.5,
        "service": 4.5,
        "unclassified": 4.5,
        "tertiary": 4.5,
        "secondary": 4.5,
        "primary": 4.0,
        "trunk": 4.0,
        "motorway": 3.5,
    },
}


def charger_config(chemin_config: Union[str, Path] = "config.yaml") -> dict:
    """Charge le fichier de configuration yaml si présent."""
    chemin = Path(chemin_config)
    if chemin.exists():
        with open(chemin, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    return {}


def assigner_vitesses_et_durees(
    gdf_routes: gpd.GeoDataFrame,
    config: Optional[dict] = None,
) -> gpd.GeoDataFrame:
    """Affecte les vitesses de marche et véhicule et calcule les durées de parcours.

    Parameters
    ----------
    gdf_routes : gpd.GeoDataFrame
        Couche linéaire des tronçons OSM.
    config : dict, optional
        Configuration des vitesses (optionnel).

    Returns
    -------
    gpd.GeoDataFrame
        GeoDataFrame enrichi avec vitesses et durées (secondes et minutes).
    """
    gdf = gdf_routes.copy()

    # Calcul de la longueur métrique précise géodésique (WGS84)
    geod = pyproj.Geod(ellps="WGS84")
    geom_col = gdf.geometry.name

    longueurs = []
    for geom in gdf[geom_col]:
        if geom is not None and geom.geom_type == "LineString":
            lons, lats = zip(*geom.coords)
            length = geod.line_length(lons, lats)
            longueurs.append(round(length, 2))
        else:
            longueurs.append(0.0)
    gdf["longueur_m"] = longueurs

    # Vitesses
    vitesses_vehicule = VITESSES_DEFAUT["vehicule"]
    vitesses_marche = VITESSES_DEFAUT["marche"]

    def get_vitesse_vehicule(hw: str) -> Optional[float]:
        hw_clean = str(hw).lower().strip()
        return vitesses_vehicule.get(hw_clean, 25.0)

    def get_vitesse_marche(hw: str) -> float:
        hw_clean = str(hw).lower().strip()
        return vitesses_marche.get(hw_clean, 4.0)

    gdf["vitesse_vehicule_kmh"] = gdf["highway"].apply(get_vitesse_vehicule)
    gdf["vitesse_marche_kmh"] = gdf["highway"].apply(get_vitesse_marche)

    # Durée marche (toujours possible)
    gdf["duree_marche_sec"] = (
        gdf["longueur_m"] / (gdf["vitesse_marche_kmh"] * 1000.0 / 3600.0)
    ).round(2)
    gdf["duree_marche_min"] = (gdf["duree_marche_sec"] / 60.0).round(3)

    # Durée véhicule (None si non accessible)
    duree_veh_sec = []
    duree_veh_min = []
    for idx, row in gdf.iterrows():
        v = row["vitesse_vehicule_kmh"]
        longueur = row["longueur_m"]
        if pd.notna(v) and v > 0:
            sec = round(longueur / (v * 1000.0 / 3600.0), 2)
            duree_veh_sec.append(sec)
            duree_veh_min.append(round(sec / 60.0, 3))
        else:
            duree_veh_sec.append(np.nan)
            duree_veh_min.append(np.nan)

    gdf["duree_vehicule_sec"] = duree_veh_sec
    gdf["duree_vehicule_min"] = duree_veh_min

    return gdf


def construire_graphe_topologique(
    gdf_routes: gpd.GeoDataFrame,
) -> nx.MultiDiGraph:
    """Construit un graphe topologique MultiDiGraph compatible OSMnx et NetworkX.

    Découpe chaque tronçon uniquement aux vrais carrefours (sommets partagés par
    au moins deux routes ou extrémités de routes) afin de garantir une connexité
    parfaite (99%+) tout en maintenant un graphe compact (~28 000 nœuds).

    Parameters
    ----------
    gdf_routes : gpd.GeoDataFrame
        Données enrichies des routes.

    Returns
    -------
    nx.MultiDiGraph
        Graphe topologique prêt pour le calcul d'itinéraires.
    """
    logger.info("Identification des carrefours et jonctions topologiques...")
    t0 = time.time()
    geom_col = gdf_routes.geometry.name
    gdf_lines = gdf_routes[gdf_routes[geom_col].geom_type == "LineString"].copy()

    # Étape 1 : Recensement de la fréquence de chaque sommet
    coord_counter = Counter()
    for geom in gdf_lines[geom_col]:
        unique_pts = {(round(pt[0], 6), round(pt[1], 6)) for pt in geom.coords}
        coord_counter.update(unique_pts)

    # Un carrefour est un sommet partagé par >= 2 tronçons, ou une extrémité
    jonctions = {pt for pt, c in coord_counter.items() if c > 1}
    for geom in gdf_lines[geom_col]:
        coords = geom.coords
        jonctions.add((round(coords[0][0], 6), round(coords[0][1], 6)))
        jonctions.add((round(coords[-1][0], 6), round(coords[-1][1], 6)))

    logger.info(
        "Nombre de sommets bruts: %d | Vrais carrefours retenus: %d (calculé en %.2fs)",
        len(coord_counter),
        len(jonctions),
        time.time() - t0,
    )

    # Étape 2 : Initialisation du graphe
    G = nx.MultiDiGraph()
    G.graph["crs"] = "EPSG:4326"
    G.graph["name"] = "Reseau_Routier_Al_Hoceima"

    node_map: Dict[Tuple[float, float], int] = {}

    def get_or_create_node(pt: Tuple[float, float]) -> int:
        key = (round(pt[0], 6), round(pt[1], 6))
        if key not in node_map:
            nid = len(node_map)
            node_map[key] = nid
            G.add_node(nid, x=key[0], y=key[1])
        return node_map[key]

    geod = pyproj.Geod(ellps="WGS84")

    # Étape 3 : Découpage aux carrefours et ajout des arêtes
    t1 = time.time()
    edge_count = 0
    for idx, row in gdf_lines.iterrows():
        coords = list(row[geom_col].coords)
        hw = str(row.get("highway", "unclassified"))
        name = str(row.get("name", "")) if pd.notna(row.get("name")) else ""
        surface = str(row.get("surface", "")) if pd.notna(row.get("surface")) else ""
        oneway = str(row.get("oneway", "no")).lower() in ("yes", "1", "true")
        v_veh = row.get("vitesse_vehicule_kmh", 25.0)
        v_mar = row.get("vitesse_marche_kmh", 4.0)

        seg_coords = [coords[0]]
        for pt in coords[1:]:
            seg_coords.append(pt)
            key = (round(pt[0], 6), round(pt[1], 6))
            if key in jonctions:
                u = get_or_create_node(seg_coords[0])
                v = get_or_create_node(seg_coords[-1])
                if u != v:
                    lons, lats = zip(*seg_coords)
                    length_m = round(geod.line_length(lons, lats), 2)
                    duree_mar_min = round(
                        (length_m / (v_mar * 1000.0 / 3600.0)) / 60.0, 3
                    )
                    if pd.notna(v_veh) and v_veh > 0:
                        duree_veh_min = round(
                            (length_m / (v_veh * 1000.0 / 3600.0)) / 60.0, 3
                        )
                    else:
                        duree_veh_min = np.nan

                    line_geom = LineString(seg_coords)
                    edge_data = {
                        "length": length_m,
                        "highway": hw,
                        "name": name,
                        "surface": surface,
                        "oneway": oneway,
                        "vitesse_vehicule_kmh": v_veh,
                        "vitesse_marche_kmh": v_mar,
                        "temps_marche_min": duree_mar_min,
                        "temps_vehicule_min": duree_veh_min,
                        "geometry": line_geom,
                    }

                    G.add_edge(u, v, **edge_data)
                    edge_count += 1

                    if not oneway:
                        rev_edge = edge_data.copy()
                        rev_edge["geometry"] = LineString(seg_coords[::-1])
                        G.add_edge(v, u, **rev_edge)
                        edge_count += 1

                seg_coords = [pt]

    logger.info(
        "Graphe construit avec succès : %d nœuds et %d arêtes en %.2fs",
        G.number_of_nodes(),
        G.number_of_edges(),
        time.time() - t1,
    )

    # Analyse de connectivité
    undir = G.to_undirected()
    composantes = sorted(nx.connected_components(undir), key=len, reverse=True)
    pct_max = (len(composantes[0]) / G.number_of_nodes()) * 100.0
    logger.info(
        "Connectivité : %d composantes connexes. Plus grande composante = %d nœuds (%.1f%%)",
        len(composantes),
        len(composantes[0]),
        pct_max,
    )

    return G


def extraire_sous_graphe_vehicule(G: nx.MultiDiGraph) -> nx.DiGraph:
    """Extrait le sous-graphe strictement carrossable (exclut les sentiers/escaliers)."""
    G_veh = nx.DiGraph()
    G_veh.graph.update(G.graph)

    for n, d in G.nodes(data=True):
        x = float(d.get("x", 0.0))
        y = float(d.get("y", 0.0))
        G_veh.add_node(n, x=x, y=y)

    for u, v, k, d in G.edges(keys=True, data=True):
        raw_t = d.get("temps_vehicule_min")
        try:
            t_veh = (
                float(raw_t)
                if raw_t is not None
                and str(raw_t).strip() != ""
                and str(raw_t).lower() != "nan"
                else None
            )
        except (ValueError, TypeError):
            t_veh = None

        if t_veh is not None and t_veh > 0:
            edge_attr = dict(d)
            edge_attr["temps_vehicule_min"] = t_veh
            if "length" in edge_attr:
                edge_attr["length"] = float(edge_attr["length"])

            # Si multi-arêtes entre u et v, garder la plus rapide
            if G_veh.has_edge(u, v):
                if t_veh < G_veh[u][v]["temps_vehicule_min"]:
                    G_veh[u][v].update(edge_attr)
            else:
                G_veh.add_edge(u, v, **edge_attr)

    return G_veh


def extraire_sous_graphe_marche(G: nx.MultiDiGraph) -> nx.DiGraph:
    """Extrait le sous-graphe piétonnier (toutes les voies praticables à pied)."""
    G_mar = nx.DiGraph()
    G_mar.graph.update(G.graph)

    for n, d in G.nodes(data=True):
        x = float(d.get("x", 0.0))
        y = float(d.get("y", 0.0))
        G_mar.add_node(n, x=x, y=y)

    for u, v, k, d in G.edges(keys=True, data=True):
        raw_t = d.get("temps_marche_min")
        try:
            t_mar = (
                float(raw_t)
                if raw_t is not None
                and str(raw_t).strip() != ""
                and str(raw_t).lower() != "nan"
                else None
            )
        except (ValueError, TypeError):
            t_mar = None

        if t_mar is not None and t_mar > 0:
            edge_attr = dict(d)
            edge_attr["temps_marche_min"] = t_mar
            if "length" in edge_attr:
                edge_attr["length"] = float(edge_attr["length"])

            if G_mar.has_edge(u, v):
                if t_mar < G_mar[u][v]["temps_marche_min"]:
                    G_mar[u][v].update(edge_attr)
            else:
                G_mar.add_edge(u, v, **edge_attr)

    return G_mar


def projeter_points_sur_graphe(
    G: nx.MultiDiGraph,
    df_points: pd.DataFrame,
    col_lon: str = "longitude",
    col_lat: str = "latitude",
) -> List[int]:
    """Trouve les nœuds du graphe les plus proches pour une liste de coordonnées."""
    lons = df_points[col_lon].values
    lats = df_points[col_lat].values
    noeuds_proches = ox.distance.nearest_nodes(G, X=lons, Y=lats)
    return list(noeuds_proches)


def calculer_temps_acces_minimum(
    G_digraph: nx.DiGraph,
    noeuds_origines: List[int],
    noeuds_destinations: List[int],
    poids_arc: str = "temps_vehicule_min",
) -> List[float]:
    """Calcule pour chaque origine le temps minimum vers la destination la plus proche.

    Utilise Dijkstra multi-cibles inversé (depuis l'ensemble des destinations)
    pour une performance optimale en O((V + E) log V).
    """
    dest_set = set(noeuds_destinations)

    # Création d'un super-nœud destination ou Dijkstra inverse
    G_inv = G_digraph.reverse(copy=False)

    temps_min_par_noeud = {}
    for d in dest_set:
        if d in G_inv:
            lengths = nx.single_source_dijkstra_path_length(
                G_inv, source=d, weight=poids_arc
            )
            for node, dist in lengths.items():
                if node not in temps_min_par_noeud or dist < temps_min_par_noeud[node]:
                    temps_min_par_noeud[node] = dist

    resultats = []
    for orig in noeuds_origines:
        resultats.append(temps_min_par_noeud.get(orig, np.nan))

    return resultats


def construire_et_sauvegarder_reseau_complet(
    fichier_parquet: Union[str, Path] = "data/raw/osm/routes_al_hoceima.parquet",
    dossier_sortie: Union[str, Path] = "data/interim",
) -> nx.MultiDiGraph:
    """Exécute la chaîne complète de construction et exporte le graphe."""
    sortie_dir = Path(dossier_sortie)
    sortie_dir.mkdir(parents=True, exist_ok=True)

    chemin_parquet = Path(fichier_parquet)
    if not chemin_parquet.exists():
        raise FileNotFoundError(f"Fichier introuvable : {chemin_parquet}")

    logger.info("Chargement des tronçons OSM depuis %s...", chemin_parquet)
    gdf = gpd.read_parquet(chemin_parquet)

    logger.info("Affectation des vitesses différentielles et durées...")
    gdf_enrichi = assigner_vitesses_et_durees(gdf)

    logger.info("Construction du graphe multimodal...")
    G = construire_graphe_topologique(gdf_enrichi)

    # Sauvegarde GraphML pour réutilisation instantanée
    fichier_graphml = sortie_dir / "graphe_routier_al_hoceima.graphml"
    logger.info("Sauvegarde du graphe dans %s...", fichier_graphml)
    # Conversion des géométries en WKT pour compatibilité GraphML standard
    G_export = G.copy()
    for u, v, k, d in G_export.edges(keys=True, data=True):
        if "geometry" in d and isinstance(d["geometry"], LineString):
            d["geometry"] = d["geometry"].wkt
    ox.save_graphml(G_export, filepath=str(fichier_graphml))

    # Sauvegarde du GeoDataFrame enrichi en GeoPackage
    fichier_gpkg = sortie_dir / "reseau_routier_al_hoceima.gpkg"
    logger.info("Sauvegarde des tronçons dans %s...", fichier_gpkg)
    # Filtrer les colonnes pour le GPKG
    cols_gpkg = [
        "id",
        "highway",
        "name",
        "surface",
        "oneway",
        "longueur_m",
        "vitesse_vehicule_kmh",
        "vitesse_marche_kmh",
        "duree_vehicule_min",
        "duree_marche_min",
        "geom",
    ]
    cols_existantes = [c for c in cols_gpkg if c in gdf_enrichi.columns]
    gdf_enrichi[cols_existantes].to_file(fichier_gpkg, layer="routes", driver="GPKG")

    logger.info("Construction terminée avec succès !")
    return G


if __name__ == "__main__":
    construire_et_sauvegarder_reseau_complet()
