"""Profils de vulnérabilité territoriale par clustering K-means (Étape 4).

Le module standardise les variables communales du cahier des charges, teste
k = 3 à 6 par la méthode du coude et l'indice de silhouette, puis nomme les
profils obtenus à partir des centroïdes.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import geopandas as gpd
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from src import graphe
from src.accessibilite import _normaliser_commune
from src.score import ACCESSIBILITE_GEOJSON, SORTIE_SCORE_CSV

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

ZONE_GEOJSON = Path("data/processed/limites_communes_al_hoceima.geojson")
CONFIG_YAML = Path("config.yaml")
SORTIE_CLUSTERING_CSV = Path("data/processed/communes_clustering.csv")
SORTIE_DIAGNOSTICS_CSV = Path("data/processed/diagnostics_clustering.csv")

FEATURES_PAR_DEFAUT = [
    "temps_ecole_marche_min",
    "temps_sante_vehicule_min",
    "population",
    "densite_hab_km2",
    "besoins",
]
NB_COMMUNES_ATTENDU = 36


def charger_donnees(
    chemin_score: Path = SORTIE_SCORE_CSV,
    chemin_zone: Path = ZONE_GEOJSON,
) -> pd.DataFrame:
    """Charge le score par commune et ajoute la densité calculée depuis les limites."""
    if not chemin_score.exists():
        raise FileNotFoundError(
            f"Fichier de score introuvable : {chemin_score}. "
            "Exécutez d'abord 'python -m src.score'."
        )
    if not chemin_zone.exists():
        raise FileNotFoundError(
            f"Fichier de limites communales introuvable : {chemin_zone}."
        )

    df = pd.read_csv(chemin_score)
    if "commune" not in df.columns:
        raise ValueError("La colonne 'commune' est absente du fichier de score.")
    if "population" not in df.columns:
        raise ValueError("La colonne 'population' est absente du fichier de score.")

    zone = gpd.read_file(chemin_zone)
    if zone.crs is None:
        zone = zone.set_crs("EPSG:4326")
    nom_commune = "commune" if "commune" in zone.columns else "libelle_commune"
    if nom_commune not in zone.columns:
        raise ValueError("Les limites communales n'ont pas de libellé de commune.")

    zone = zone.to_crs("EPSG:32630")
    zone["_cle"] = zone[nom_commune].map(_normaliser_commune)
    zone["surface_km2"] = zone.geometry.area / 1_000_000.0
    surface = zone[["_cle", "surface_km2"]].drop_duplicates(subset=["_cle"])

    df["_cle"] = df["commune"].map(_normaliser_commune)
    fusion = df.merge(surface, on="_cle", how="left").drop(columns="_cle")
    fusion["densite_hab_km2"] = (
        fusion["population"] / fusion["surface_km2"].replace(0, np.nan)
    ).replace([np.inf, -np.inf], np.nan)

    communes_sans_surface = fusion["surface_km2"].isna().sum()
    if communes_sans_surface:
        logger.warning(
            "%d commune(s) sans surface : densité imputée lors de la préparation",
            communes_sans_surface,
        )
    logger.info("Données de clustering chargées : %d communes", len(fusion))
    return fusion


def verifier_communes(
    df: pd.DataFrame,
    attendu: Optional[int] = NB_COMMUNES_ATTENDU,
) -> None:
    """Vérifie l'unicité des communes et leur nombre attendu."""
    if "commune" not in df.columns:
        raise ValueError("La colonne 'commune' est absente des données.")
    doublons = df["commune"][df["commune"].duplicated()].unique().tolist()
    if doublons:
        raise ValueError(f"Communes dupliquées : {doublons}")
    if attendu is not None and len(df) != attendu:
        raise ValueError(f"{len(df)} communes trouvées ; {attendu} attendues.")


def preparer_variables(
    df: pd.DataFrame,
    features: list[str] = FEATURES_PAR_DEFAUT,
    nb_communes_attendu: Optional[int] = NB_COMMUNES_ATTENDU,
) -> tuple[pd.DataFrame, np.ndarray, StandardScaler]:
    """Impute les valeurs manquantes puis standardise les variables de clustering."""
    verifier_communes(df, attendu=nb_communes_attendu)
    manquantes = [colonne for colonne in features if colonne not in df.columns]
    if manquantes:
        raise ValueError(f"Colonnes manquantes pour le clustering : {manquantes}")
    if not features:
        raise ValueError("La liste des variables de clustering est vide.")

    prepare = df.copy()
    for colonne in features:
        valeurs = pd.to_numeric(prepare[colonne], errors="coerce").astype(float)
        mediane = valeurs.median()
        if np.isnan(mediane):
            raise ValueError(
                f"La colonne '{colonne}' ne contient aucune valeur valide."
            )
        prepare[colonne] = valeurs.fillna(mediane)

    scaler = StandardScaler()
    matrice = scaler.fit_transform(prepare[features].to_numpy(dtype=float))
    return prepare, matrice, scaler


def evaluer_k(
    matrice: np.ndarray,
    k_min: int = 3,
    k_max: int = 6,
    random_state: int = 42,
    n_init: int = 10,
) -> pd.DataFrame:
    """Calcule inertie et silhouette pour chaque k de la plage Demandée."""
    n_echantillons = matrice.shape[0]
    if k_min < 2 or k_max < k_min or k_max >= n_echantillons:
        raise ValueError(
            f"Plage de k invalide : {k_min}..{k_max} pour {n_echantillons} communes."
        )

    lignes = []
    for k in range(k_min, k_max + 1):
        modele = KMeans(n_clusters=k, random_state=random_state, n_init=n_init).fit(
            matrice
        )
        etiquettes = modele.labels_
        lignes.append(
            {
                "k": k,
                "inertia": round(float(modele.inertia_), 4),
                "silhouette": round(float(silhouette_score(matrice, etiquettes)), 4),
            }
        )
    return pd.DataFrame(lignes)


def choisir_k(diagnostics: pd.DataFrame, regle: str = "silhouette") -> int:
    """Choisit k par silhouette maximale ou par point de coude."""
    if diagnostics.empty:
        raise ValueError("Aucun diagnostic de clustering disponible.")
    if "k" not in diagnostics.columns:
        raise ValueError("La colonne 'k' est absente des diagnostics.")

    if regle == "coude" and "inertia" in diagnostics.columns and len(diagnostics) >= 3:
        k = diagnostics["k"].to_numpy(dtype=float)
        inertie = diagnostics["inertia"].to_numpy(dtype=float)
        amplitude_k = k.max() - k.min()
        amplitude_inertie = inertie.max() - inertie.min()
        if amplitude_k > 0 and amplitude_inertie > 0:
            x = (k - k.min()) / amplitude_k
            y = (inertie - inertie.min()) / amplitude_inertie
            numerator = np.abs(
                (y[-1] - y[0]) * x - (x[-1] - x[0]) * y + x[-1] * y[0] - y[-1] * x[0]
            )
            denominator = np.hypot(y[-1] - y[0], x[-1] - x[0])
            if denominator > 0:
                return int(k[int(np.argmax(numerator / denominator))])

    if "silhouette" not in diagnostics.columns:
        raise ValueError("La colonne 'silhouette' est absente des diagnostics.")
    meilleur = diagnostics.sort_values(
        ["silhouette", "k"], ascending=[False, True]
    ).iloc[0]
    return int(meilleur["k"])


def nommer_profils(centres: pd.DataFrame) -> dict[int, str]:
    """Nomme les clusters à partir du signe des centroïdes standardisés."""
    colonnes_requises = set(FEATURES_PAR_DEFAUT)
    absentes = colonnes_requises.difference(centres.columns)
    if absentes:
        raise ValueError(f"Centroïdes incomplets pour le nommage : {sorted(absentes)}")

    acces = centres[["temps_ecole_marche_min", "temps_sante_vehicule_min"]].max(axis=1)
    peuplement = centres[["population", "densite_hab_km2"]].mean(axis=1)
    densite = centres["densite_hab_km2"]
    besoins = centres["besoins"]

    profils: dict[int, str] = {}
    comptages: dict[str, int] = {}
    for cluster in centres.index:
        valeur_acces = float(acces.loc[cluster])
        valeur_peuplement = float(peuplement.loc[cluster])
        valeur_densite = float(densite.loc[cluster])
        valeur_besoins = float(besoins.loc[cluster])

        if valeur_acces > 0.25 and valeur_peuplement > 0.25:
            base = "enclavée et peuplée"
        elif valeur_acces > 0.25 and valeur_densite < -0.25:
            base = "enclavée et dispersée"
        elif valeur_besoins > 0.25:
            base = "besoins socio-économiques élevés"
        elif valeur_acces < -0.25 and valeur_densite > 0.5:
            base = "mieux desservie et dense"
        elif valeur_acces < -0.25 and valeur_besoins < -0.25:
            base = "mieux desservie"
        else:
            base = "vulnérabilité intermédiaire"

        if base in comptages:
            signatures = {
                "accès marqué": abs(valeur_acces),
                "population marquée": abs(float(centres.loc[cluster, "population"])),
                "densité marquée": abs(valeur_densite),
                "besoins marqués": abs(valeur_besoins),
            }
            base = f"{base} ({max(signatures, key=signatures.get)})"
        comptages[base] = comptages.get(base, 0) + 1
        profils[int(cluster)] = base
    return profils


def charger_parametres(config: Optional[dict] = None) -> dict:
    """Lit les paramètres de clustering depuis la configuration."""
    section = (config or {}).get("clustering", {})
    features = section.get("features", FEATURES_PAR_DEFAUT)
    if not isinstance(features, list) or not features:
        features = FEATURES_PAR_DEFAUT
    features = [str(feature) for feature in features]
    if set(FEATURES_PAR_DEFAUT).difference(features):
        logger.warning(
            "Features de clustering incomplètes ; valeurs par défaut utilisées"
        )
        features = FEATURES_PAR_DEFAUT

    k_min = int(section.get("k_min", 3))
    k_max = int(section.get("k_max", 6))
    if k_min < 2 or k_max < k_min:
        raise ValueError(
            f"Plage de k invalide dans la configuration : {k_min}..{k_max}"
        )

    regle = str(section.get("regle_selection", "silhouette")).lower()
    if regle not in {"silhouette", "coude"}:
        logger.warning("Règle de choix de k inconnue : %s ; silhouette utilisée", regle)
        regle = "silhouette"

    nb_raw = section.get("nb_communes_attendu", NB_COMMUNES_ATTENDU)
    try:
        nb_communes = int(nb_raw) if nb_raw is not None else None
    except (TypeError, ValueError):
        nb_communes = NB_COMMUNES_ATTENDU

    return {
        "features": features,
        "k_min": k_min,
        "k_max": k_max,
        "regle_selection": regle,
        "random_state": int(section.get("random_state", 42)),
        "n_init": int(section.get("n_init", 10)),
        "nb_communes_attendu": nb_communes,
    }


def mettre_a_jour_geojson(
    resultat: pd.DataFrame,
    chemin_geojson: Path = ACCESSIBILITE_GEOJSON,
) -> bool:
    """Ajoute cluster et profil au GeoJSON d'accessibilité lorsqu'il existe."""
    if not chemin_geojson.exists():
        return False
    try:
        gdf = gpd.read_file(chemin_geojson)
        nom_commune = "commune" if "commune" in gdf.columns else "libelle_commune"
        if nom_commune not in gdf.columns:
            raise ValueError("Le GeoJSON n'a pas de libellé de commune.")

        gdf["_cle"] = gdf[nom_commune].map(_normaliser_commune)
        a_jouter = resultat[["commune", "cluster", "profil"]].copy()
        a_jouter["_cle"] = a_jouter["commune"].map(_normaliser_commune)
        gdf = gdf.drop(columns=[c for c in ["cluster", "profil"] if c in gdf.columns])
        gdf = gdf.merge(a_jouter.drop(columns="commune"), on="_cle", how="left").drop(
            columns="_cle"
        )
        gdf.to_file(chemin_geojson, driver="GeoJSON")
        logger.info("GeoJSON actualisé avec les profils : %s", chemin_geojson)
        return True
    except (OSError, ValueError, KeyError) as err:
        logger.warning("Impossible de mettre à jour le GeoJSON : %s", err)
        return False


def executer_clustering(
    chemin_score: Path = SORTIE_SCORE_CSV,
    chemin_zone: Path = ZONE_GEOJSON,
    chemin_sortie: Path = SORTIE_CLUSTERING_CSV,
    chemin_diagnostics: Path = SORTIE_DIAGNOSTICS_CSV,
    chemin_config: Path = CONFIG_YAML,
    chemin_geojson: Path = ACCESSIBILITE_GEOJSON,
    config: Optional[dict] = None,
) -> pd.DataFrame:
    """Exécute l'Étape 4 complète et exporte profils et diagnostics."""
    if config is None:
        config = graphe.charger_config(chemin_config)
    parametres = charger_parametres(config)

    df = charger_donnees(chemin_score=chemin_score, chemin_zone=chemin_zone)
    prepare, matrice, _ = preparer_variables(
        df,
        features=parametres["features"],
        nb_communes_attendu=parametres["nb_communes_attendu"],
    )

    diagnostics = evaluer_k(
        matrice,
        k_min=parametres["k_min"],
        k_max=parametres["k_max"],
        random_state=parametres["random_state"],
        n_init=parametres["n_init"],
    )
    k_retenu = choisir_k(diagnostics, regle=parametres["regle_selection"])
    diagnostics["k_retenu"] = diagnostics["k"] == k_retenu

    modele = KMeans(
        n_clusters=k_retenu,
        random_state=parametres["random_state"],
        n_init=parametres["n_init"],
    ).fit(matrice)
    centres = pd.DataFrame(modele.cluster_centers_, columns=parametres["features"])
    centres.index.name = "cluster"
    profils = nommer_profils(centres)

    colonnes = ["commune"]
    for colonne in [
        "difficulte_acces",
        "population_concernee",
        "besoins",
        "score_priorite",
        "rang_priorite",
        "densite_hab_km2",
        *parametres["features"],
    ]:
        if colonne in prepare.columns and colonne not in colonnes:
            colonnes.append(colonne)

    resultat = prepare[colonnes].copy()
    resultat["cluster"] = modele.labels_.astype(int)
    resultat["profil"] = resultat["cluster"].map(profils)
    colonnes_finales = ["commune", "cluster", "profil", *colonnes[1:]]
    resultat = resultat[colonnes_finales]
    resultat = resultat.sort_values(["cluster", "commune"]).reset_index(drop=True)

    chemin_sortie.parent.mkdir(parents=True, exist_ok=True)
    chemin_diagnostics.parent.mkdir(parents=True, exist_ok=True)
    resultat.to_csv(chemin_sortie, index=False, encoding="utf-8-sig")
    diagnostics.to_csv(chemin_diagnostics, index=False, encoding="utf-8-sig")
    mettre_a_jour_geojson(resultat, chemin_geojson=chemin_geojson)

    logger.info(
        "Clustering terminé : k=%d, %d communes, export vers %s",
        k_retenu,
        len(resultat),
        chemin_sortie,
    )
    return resultat


if __name__ == "__main__":
    executer_clustering()
