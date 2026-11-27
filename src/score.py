"""Calcul du score de priorite et analyse de sensibilite des poids (Etape 3).

Ce module met en oeuvre les exigences F7 et F8 du cahier des charges :
1. Calculer un score de priorite composite a partir de trois composantes :
   - difficulte d'acces (w1 = 0.4) ;
   - population concernee (w2 = 0.4) ;
   - besoins socio-economiques HCP (w3 = 0.2).
2. Effectuer une analyse de sensibilite systematique en faisant varier les
   poids (w1, w2, w3) et mesurer la stabilite du classement des 36 communes.
"""

from __future__ import annotations

import logging
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from src import graphe
from src.accessibilite import _normaliser_commune

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

# --- Chemins d'entree et de sortie -------------------------------------------
ACCESSIBILITE_CSV = Path("data/processed/communes_accessibilite.csv")
ACCESSIBILITE_GEOJSON = Path("data/processed/communes_accessibilite.geojson")
HCP_CSV = Path("data/processed/hcp_communes_al_hoceima_rgph2024.csv")
CONFIG_YAML = Path("config.yaml")

SORTIE_SCORE_CSV = Path("data/processed/communes_score_priorite.csv")
SORTIE_SENSIBILITE_CSV = Path("data/processed/sensibilite_poids.csv")


def charger_donnees(
    chemin_acc: Path = ACCESSIBILITE_CSV,
    chemin_hcp: Path = HCP_CSV,
) -> pd.DataFrame:
    """Charge et fusionne les donnees d'accessibilite (Etape 2) et HCP (Etape 1)."""
    if not chemin_acc.exists():
        raise FileNotFoundError(
            f"Fichier d'accessibilite introuvable : {chemin_acc}. "
            "Executez d'abord 'python -m src.accessibilite'."
        )
    if not chemin_hcp.exists():
        raise FileNotFoundError(f"Fichier HCP introuvable : {chemin_hcp}.")

    df_acc = pd.read_csv(chemin_acc)
    df_hcp = pd.read_csv(chemin_hcp)

    df_acc["_cle"] = df_acc["commune"].map(_normaliser_commune)
    df_hcp["_cle"] = df_hcp["libelle_commune"].map(_normaliser_commune)

    # Remplacement des NaN de distance route goudronnee (communes urbaines) par 0 km
    if "distance_route_goudronnee_km" in df_hcp.columns:
        df_hcp["distance_route_goudronnee_km"] = df_hcp[
            "distance_route_goudronnee_km"
        ].fillna(0.0)

    fusion = df_acc.merge(df_hcp, on="_cle", how="inner", suffixes=("", "_hcp"))
    fusion = fusion.drop(columns=["_cle"])
    logger.info("Donnees fusionnees : %d communes", len(fusion))
    return fusion


def normaliser_minmax(series: pd.Series, inverser: bool = False) -> pd.Series:
    """Normalise une serie numerique entre 0 et 1 (Min-Max).

    Si inverser=True, la valeur la plus elevee recoit 0 et la plus faible 1.
    """
    s = series.astype(float).copy()
    # Remplacement des valeurs manquantes par la mediane
    if s.isna().any():
        mediane = s.median()
        s = s.fillna(mediane if not np.isnan(mediane) else 0.0)

    val_min = s.min()
    val_max = s.max()
    if np.isclose(val_max, val_min):
        res = pd.Series(0.0, index=s.index)
    else:
        res = (s - val_min) / (val_max - val_min)

    if inverser:
        res = 1.0 - res
    return res.round(4)


def calculer_composante_acces(df: pd.DataFrame) -> pd.Series:
    """Calcule la composante de difficulte d'acces (0 = tres accessible, 1 = tres enclave)."""
    # 1. Temps d'acces et parts hors seuil (remplacement des NaN par le max)
    t_ecole = df["temps_ecole_marche_min"].copy()
    if t_ecole.isna().any():
        t_ecole = t_ecole.fillna(t_ecole.max() * 1.2 if t_ecole.max() > 0 else 60.0)

    norm_t_ecole = normaliser_minmax(t_ecole)
    norm_part_ecole = normaliser_minmax(df["part_hors_seuil_ecole"])
    norm_t_sante = normaliser_minmax(df["temps_sante_vehicule_min"])
    norm_part_sante = normaliser_minmax(df["part_hors_seuil_sante"])
    norm_dist_route = normaliser_minmax(df["distance_route_goudronnee_km"])

    # Combinaison ponderee interne : acces ecole (35%), acces sante (45%), distance route (20%)
    acces_ecole = 0.5 * norm_t_ecole + 0.5 * norm_part_ecole
    acces_sante = 0.5 * norm_t_sante + 0.5 * norm_part_sante
    comp_acces = 0.35 * acces_ecole + 0.45 * acces_sante + 0.20 * norm_dist_route

    return normaliser_minmax(comp_acces)


def calculer_composante_population(df: pd.DataFrame) -> pd.Series:
    """Calcule la composante de population concernee (volume absolu impacte)."""
    # 1. Population hors seuils WorldPop (ecole et sante)
    pop_hors_ecole = normaliser_minmax(df["pop_hors_seuil_ecole"])
    pop_hors_sante = normaliser_minmax(df["pop_hors_seuil_sante"])

    # 2. Population rurale totale (HCP)
    pop_rurale = normaliser_minmax(df["population_rurale"])

    # Combinaison : 40% hors seuil ecole + 40% hors seuil sante + 20% pop rurale
    comp_pop = 0.40 * pop_hors_ecole + 0.40 * pop_hors_sante + 0.20 * pop_rurale
    return normaliser_minmax(comp_pop)


def calculer_composante_besoins(df: pd.DataFrame) -> pd.Series:
    """Calcule la composante de besoins socio-economiques HCP."""
    norm_analph = normaliser_minmax(df["taux_analphabetisme_10_plus_pct"])
    norm_non_eau = normaliser_minmax(100.0 - df["part_eau_courante_pct"])
    norm_non_scol = normaliser_minmax(100.0 - df["taux_scolarisation_6_11_pct"])
    norm_handicap = normaliser_minmax(df["taux_prevalence_handicap_pct"])

    # Moyenne des deficits
    comp_besoins = (
        0.30 * norm_analph
        + 0.30 * norm_non_eau
        + 0.20 * norm_non_scol
        + 0.20 * norm_handicap
    )
    return normaliser_minmax(comp_besoins)


def calculer_score_communes(
    df: pd.DataFrame,
    w1: float = 0.4,
    w2: float = 0.4,
    w3: float = 0.2,
) -> pd.DataFrame:
    """Calcule le score composite de priorite et le rang des communes."""
    total_poids = w1 + w2 + w3
    if not np.isclose(total_poids, 1.0):
        # Normalisation automatique des poids pour somme = 1.0
        w1, w2, w3 = w1 / total_poids, w2 / total_poids, w3 / total_poids

    res = df.copy()
    res["difficulte_acces"] = calculer_composante_acces(res)
    res["population_concernee"] = calculer_composante_population(res)
    res["besoins"] = calculer_composante_besoins(res)

    res["score_priorite"] = (
        w1 * res["difficulte_acces"]
        + w2 * res["population_concernee"]
        + w3 * res["besoins"]
    ).round(4)

    # Rang de priorite : 1 = la commune la plus critique / prioritaire
    res["rang_priorite"] = (
        res["score_priorite"].rank(ascending=False, method="min").astype(int)
    )
    return res


def generer_grille_poids(pas: float = 0.1) -> list[tuple[float, float, float]]:
    """Genere une grille systematique de triplets (w1, w2, w3) avec somme = 1."""
    triplets = []
    valeurs = np.arange(0.1, 0.9, pas).round(2)
    for w1 in valeurs:
        for w2 in valeurs:
            w3 = round(1.0 - w1 - w2, 2)
            if w3 >= 0.1:
                triplets.append((w1, w2, w3))
    return triplets


def analyse_sensibilite(
    df: pd.DataFrame,
    poids_reference: tuple[float, float, float] = (0.4, 0.4, 0.2),
    pas: float = 0.1,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Execute l'analyse de sensibilite (F8) en balayant les poids.

    Returns
    -------
    tuple[pd.DataFrame, pd.DataFrame]
        - stats_scenarios : tableau des scenarios avec correlation de rang de Spearman.
        - stabilite_communes : statistiques de rang par commune (min, max, moyenne, ecart-type).
    """
    grille = generer_grille_poids(pas=pas)

    # Score de reference
    df_ref = calculer_score_communes(
        df,
        w1=poids_reference[0],
        w2=poids_reference[1],
        w3=poids_reference[2],
    )
    rangs_ref = df_ref.set_index("commune")["rang_priorite"]

    scenarios = []
    rangs_tous_scenarios = pd.DataFrame(index=df_ref["commune"])

    for w1, w2, w3 in grille:
        df_scen = calculer_score_communes(df, w1=w1, w2=w2, w3=w3)
        nom_scen = f"w_{w1}_{w2}_{w3}"
        rangs_scen = df_scen.set_index("commune")["rang_priorite"]
        rangs_tous_scenarios[nom_scen] = rangs_scen

        rho, p_val = spearmanr(rangs_ref, rangs_scen)
        scenarios.append(
            {
                "scenario": nom_scen,
                "w1_acces": w1,
                "w2_population": w2,
                "w3_besoins": w3,
                "correlation_spearman": round(float(rho), 4),
                "p_value": round(float(p_val), 6),
            }
        )

    df_scenarios = pd.DataFrame(scenarios)

    # Stabilite des communes
    stabilite = pd.DataFrame(
        {
            "rang_reference": rangs_ref,
            "rang_moyen": rangs_tous_scenarios.mean(axis=1).round(2),
            "rang_min": rangs_tous_scenarios.min(axis=1).astype(int),
            "rang_max": rangs_tous_scenarios.max(axis=1).astype(int),
            "ecart_type_rang": rangs_tous_scenarios.std(axis=1).round(2),
            "top5_frequence_pct": (
                (rangs_tous_scenarios <= 5).mean(axis=1) * 100.0
            ).round(1),
            "top10_frequence_pct": (
                (rangs_tous_scenarios <= 10).mean(axis=1) * 100.0
            ).round(1),
        }
    ).sort_values("rang_reference")

    return df_scenarios, stabilite


def executer_score(
    chemin_acc: Path = ACCESSIBILITE_CSV,
    chemin_hcp: Path = HCP_CSV,
    chemin_sortie: Path = SORTIE_SCORE_CSV,
) -> pd.DataFrame:
    """Execute le pipeline complet de l'Etape 3 et exporte les resultats."""
    config = graphe.charger_config()
    poids = config.get("score", {})
    w1 = float(poids.get("w1_difficulte_acces", 0.4))
    w2 = float(poids.get("w2_population_concernee", 0.4))
    w3 = float(poids.get("w3_besoins", 0.2))

    logger.info("Chargement des donnees...")
    df = charger_donnees(chemin_acc=chemin_acc, chemin_hcp=chemin_hcp)

    logger.info(
        "Calcul du score de priorite (w1=%.2f, w2=%.2f, w3=%.2f)...", w1, w2, w3
    )
    res = calculer_score_communes(df, w1=w1, w2=w2, w3=w3)

    logger.info("Analyse de sensibilite des poids (F8)...")
    _df_scen, stabilite = analyse_sensibilite(df, poids_reference=(w1, w2, w3), pas=0.1)

    chemin_sortie.parent.mkdir(parents=True, exist_ok=True)
    res.to_csv(chemin_sortie, index=False, encoding="utf-8-sig")
    SORTIE_SENSIBILITE_CSV.parent.mkdir(parents=True, exist_ok=True)
    stabilite.to_csv(SORTIE_SENSIBILITE_CSV, encoding="utf-8-sig")

    # Mise a jour du GeoJSON d'accessibilite si present
    if ACCESSIBILITE_GEOJSON.exists():
        try:
            gdf = gpd.read_file(ACCESSIBILITE_GEOJSON)
            cols_score = [
                "difficulte_acces",
                "population_concernee",
                "besoins",
                "score_priorite",
                "rang_priorite",
            ]
            cols_a_supprimer = cols_score + ["commune_score"]
            gdf = gdf.drop(columns=[c for c in cols_a_supprimer if c in gdf.columns])

            nom_col = (
                "commune"
                if "commune" in gdf.columns
                else (
                    "libelle_commune"
                    if "libelle_commune" in gdf.columns
                    else gdf.columns[0]
                )
            )
            df_score_join = res[["commune"] + cols_score].copy()
            if nom_col == "commune":
                gdf = gdf.merge(df_score_join, on="commune", how="left")
            else:
                gdf = gdf.merge(
                    df_score_join,
                    left_on=nom_col,
                    right_on="commune",
                    how="left",
                ).drop(columns=["commune"])

            gdf.to_file(ACCESSIBILITE_GEOJSON, driver="GeoJSON")
            logger.info("GeoJSON actualise avec les scores : %s", ACCESSIBILITE_GEOJSON)
        except (OSError, ValueError, KeyError) as err:
            logger.warning("Impossible de mettre a jour le GeoJSON : %s", err)

    logger.info("Scores exportes vers %s et %s", chemin_sortie, SORTIE_SENSIBILITE_CSV)
    return res


if __name__ == "__main__":
    executer_score()
