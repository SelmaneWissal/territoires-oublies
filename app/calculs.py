"""Calculs légers utilisés par le tableau de bord (sans geopandas ni osmnx).

Les formules reprennent exactement celles de ``src/score.py`` et
``src/clustering.py`` afin que le tableau de bord reste cohérent avec le
pipeline, tout en restant installable rapidement (Streamlit Cloud, poste
portable). Les trois composantes du score (difficulté d'accès, population
concernée, besoins) ne dépendent pas des poids : on peut donc recalculer le
score et l'analyse de sensibilité en direct quand l'utilisateur bouge les
curseurs.
"""

from __future__ import annotations

import re
import unicodedata

import numpy as np
import pandas as pd

COMPOSANTES = ["difficulte_acces", "population_concernee", "besoins"]
FEATURES_CLUSTERING = [
    "temps_ecole_marche_min",
    "temps_sante_vehicule_min",
    "population",
    "densite_hab_km2",
    "besoins",
]


def normaliser_nom(nom: object) -> str:
    """Clé de jointure robuste (identique à ``src.accessibilite._normaliser_commune``)."""
    texte = unicodedata.normalize("NFKD", str(nom))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    texte = re.sub(r"[^a-z0-9]+", " ", texte.lower())
    return re.sub(r"\s+", " ", texte).strip()


def minmax(series: pd.Series) -> pd.Series:
    """Normalisation min-max 0-1 avec imputation médiane (comme ``src.score``)."""
    s = pd.to_numeric(series, errors="coerce").astype(float)
    if s.isna().any():
        med = s.median()
        s = s.fillna(0.0 if np.isnan(med) else med)
    lo, hi = s.min(), s.max()
    if np.isclose(lo, hi):
        return pd.Series(0.0, index=s.index)
    return ((s - lo) / (hi - lo)).round(4)


# --- Composantes du score (copie fidèle de src/score.py) ----------------------
def composante_acces(df: pd.DataFrame) -> pd.Series:
    t_ecole = df["temps_ecole_marche_min"].copy()
    if t_ecole.isna().any():
        t_ecole = t_ecole.fillna(t_ecole.max() * 1.2 if t_ecole.max() > 0 else 60.0)
    acces_ecole = 0.5 * minmax(t_ecole) + 0.5 * minmax(df["part_hors_seuil_ecole"])
    acces_sante = 0.5 * minmax(df["temps_sante_vehicule_min"]) + 0.5 * minmax(
        df["part_hors_seuil_sante"]
    )
    dist = df["distance_route_goudronnee_km"].fillna(0.0)
    return minmax(0.35 * acces_ecole + 0.45 * acces_sante + 0.20 * minmax(dist))


def composante_population(df: pd.DataFrame) -> pd.Series:
    return minmax(
        0.40 * minmax(df["pop_hors_seuil_ecole"])
        + 0.40 * minmax(df["pop_hors_seuil_sante"])
        + 0.20 * minmax(df["population_rurale"])
    )


def composante_besoins(df: pd.DataFrame) -> pd.Series:
    return minmax(
        0.30 * minmax(df["taux_analphabetisme_10_plus_pct"])
        + 0.30 * minmax(100.0 - df["part_eau_courante_pct"])
        + 0.20 * minmax(100.0 - df["taux_scolarisation_6_11_pct"])
        + 0.20 * minmax(df["taux_prevalence_handicap_pct"])
    )


def ajouter_composantes(df: pd.DataFrame) -> pd.DataFrame:
    """Ajoute les 3 composantes si elles sont absentes (cas des données brutes)."""
    res = df.copy()
    if "difficulte_acces" not in res:
        res["difficulte_acces"] = composante_acces(res)
    if "population_concernee" not in res:
        res["population_concernee"] = composante_population(res)
    if "besoins" not in res:
        res["besoins"] = composante_besoins(res)
    return res


def normaliser_poids(w1: float, w2: float, w3: float) -> tuple[float, float, float]:
    total = w1 + w2 + w3
    if total <= 0:
        return 0.4, 0.4, 0.2
    return w1 / total, w2 / total, w3 / total


def scorer(df: pd.DataFrame, w1: float, w2: float, w3: float) -> pd.DataFrame:
    """Score = w1·Accès + w2·Population + w3·Besoins, puis rang (1 = prioritaire)."""
    w1, w2, w3 = normaliser_poids(w1, w2, w3)
    res = df.copy()
    res["score_priorite"] = (
        w1 * res["difficulte_acces"]
        + w2 * res["population_concernee"]
        + w3 * res["besoins"]
    ).round(4)
    res["rang_priorite"] = (
        res["score_priorite"].rank(ascending=False, method="min").astype(int)
    )
    return res


def grille_poids(pas: float = 0.1) -> list[tuple[float, float, float]]:
    """Même grille que ``src.score.generer_grille_poids`` (chaque poids >= 0,1)."""
    valeurs = np.arange(0.1, 0.9, pas).round(2)
    return [
        (w1, w2, round(1.0 - w1 - w2, 2))
        for w1 in valeurs
        for w2 in valeurs
        if round(1.0 - w1 - w2, 2) >= 0.1
    ]


def spearman(a: pd.Series, b: pd.Series) -> float:
    ra, rb = a.rank(), b.rank()
    if ra.std() == 0 or rb.std() == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def sensibilite(
    df: pd.DataFrame, reference: tuple[float, float, float], pas: float = 0.1
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Balaye les poids et mesure la stabilité du classement (F8)."""
    ref = scorer(df, *reference).set_index("commune")["rang_priorite"]
    rangs = pd.DataFrame(index=ref.index)
    lignes = []
    for w1, w2, w3 in grille_poids(pas):
        r = scorer(df, w1, w2, w3).set_index("commune")["rang_priorite"]
        nom = f"{w1:.1f} / {w2:.1f} / {w3:.1f}"
        rangs[nom] = r
        lignes.append(
            {
                "scenario": nom,
                "w1_acces": w1,
                "w2_population": w2,
                "w3_besoins": w3,
                "correlation_spearman": round(spearman(ref, r), 4),
            }
        )
    stab = pd.DataFrame(
        {
            "rang_reference": ref,
            "rang_moyen": rangs.mean(axis=1).round(2),
            "rang_min": rangs.min(axis=1).astype(int),
            "rang_max": rangs.max(axis=1).astype(int),
            "ecart_type_rang": rangs.std(axis=1).round(2),
            "top5_frequence_pct": ((rangs <= 5).mean(axis=1) * 100).round(1),
            "top10_frequence_pct": ((rangs <= 10).mean(axis=1) * 100).round(1),
        }
    ).sort_values("rang_reference")
    stab.index.name = "commune"
    return pd.DataFrame(lignes), stab


# --- Clustering (utilisé seulement si les sorties du pipeline manquent) -------
def nommer_profils(centres: pd.DataFrame) -> dict[int, str]:
    """Copie de ``src.clustering.nommer_profils``."""
    acces = centres[["temps_ecole_marche_min", "temps_sante_vehicule_min"]].max(axis=1)
    peuplement = centres[["population", "densite_hab_km2"]].mean(axis=1)
    profils: dict[int, str] = {}
    vus: set[str] = set()
    for c in centres.index:
        a, p = float(acces[c]), float(peuplement[c])
        d, b = (
            float(centres.loc[c, "densite_hab_km2"]),
            float(centres.loc[c, "besoins"]),
        )
        if a > 0.25 and p > 0.25:
            base = "enclavée et peuplée"
        elif a > 0.25 and d < -0.25:
            base = "enclavée et dispersée"
        elif b > 0.25:
            base = "besoins socio-économiques élevés"
        elif a < -0.25 and d > 0.5:
            base = "mieux desservie et dense"
        elif a < -0.25 and b < -0.25:
            base = "mieux desservie"
        else:
            base = "vulnérabilité intermédiaire"
        if base in vus:
            sig = {
                "accès marqué": abs(a),
                "population marquée": abs(float(centres.loc[c, "population"])),
                "densité marquée": abs(d),
                "besoins marqués": abs(b),
            }
            base = f"{base} ({max(sig, key=sig.get)})"
        vus.add(base)
        profils[int(c)] = base
    return profils


def kmeans_profils(
    df: pd.DataFrame, k_min: int = 3, k_max: int = 6, random_state: int = 42
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """K-means standardisé, k choisi par silhouette (comme ``src.clustering``)."""
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    from sklearn.preprocessing import StandardScaler

    X = df[FEATURES_CLUSTERING].apply(pd.to_numeric, errors="coerce")
    X = X.fillna(X.median())
    Z = StandardScaler().fit_transform(X.to_numpy(float))
    diag = []
    for k in range(k_min, k_max + 1):
        m = KMeans(n_clusters=k, random_state=random_state, n_init=10).fit(Z)
        diag.append(
            {
                "k": k,
                "inertia": round(float(m.inertia_), 4),
                "silhouette": round(float(silhouette_score(Z, m.labels_)), 4),
            }
        )
    diag = pd.DataFrame(diag)
    k = int(diag.sort_values(["silhouette", "k"], ascending=[False, True]).iloc[0]["k"])
    diag["k_retenu"] = diag["k"] == k
    m = KMeans(n_clusters=k, random_state=random_state, n_init=10).fit(Z)
    centres = pd.DataFrame(m.cluster_centers_, columns=FEATURES_CLUSTERING)
    noms = nommer_profils(centres)
    out = pd.DataFrame({"commune": df["commune"].values, "cluster": m.labels_})
    out["profil"] = out["cluster"].map(noms)
    return out, diag
