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


def minmax_borne(series: pd.Series, ref: pd.Series) -> pd.Series:
    """Normalisation min-max bornée sur les extrêmes de référence (pour simulation)."""
    s = pd.to_numeric(series, errors="coerce").astype(float)
    r = pd.to_numeric(ref, errors="coerce").astype(float)
    med = r.median()
    fill = 0.0 if np.isnan(med) else med
    s = s.fillna(fill)
    r = r.fillna(fill)
    lo, hi = r.min(), r.max()
    if np.isclose(lo, hi):
        return pd.Series(0.0, index=s.index)
    return ((s - lo) / (hi - lo)).clip(0.0, 1.0).round(4)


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


# --- Valeur ajoutée décisionnelle : recommandations & simulation What-If ------
def recommander_actions(
    ligne: pd.Series,
    seuil_ecole: float = 45.0,
    seuil_sante: float = 60.0,
) -> list[dict[str, str]]:
    """Génère des recommandations d'intervention ciblées pour une commune."""
    actions: list[dict[str, str]] = []

    t_ecole = float(ligne.get("temps_ecole_marche_min", 0.0) or 0.0)
    part_ecole = float(ligne.get("part_hors_seuil_ecole", 0.0) or 0.0)
    pop_ecole = float(ligne.get("pop_hors_seuil_ecole", 0.0) or 0.0)
    if t_ecole > seuil_ecole or part_ecole >= 0.40:
        actions.append(
            {
                "domaine": "Éducation & mobilité scolaire",
                "priorite": "Critique" if t_ecole > seuil_ecole else "Élevée",
                "action": (
                    f"Déployer du transport scolaire rural, une annexe scolaire ou "
                    f"sécuriser les cheminements piétons ({t_ecole:.0f} min en moyenne, "
                    f"{pop_ecole:,.0f} hab. hors seuil)."
                ).replace(",", " "),
            }
        )

    t_sante = float(ligne.get("temps_sante_vehicule_min", 0.0) or 0.0)
    part_sante = float(ligne.get("part_hors_seuil_sante", 0.0) or 0.0)
    pop_sante = float(ligne.get("pop_hors_seuil_sante", 0.0) or 0.0)
    if t_sante > seuil_sante or part_sante >= 0.40:
        actions.append(
            {
                "domaine": "Santé de proximité",
                "priorite": "Critique" if t_sante > seuil_sante else "Élevée",
                "action": (
                    f"Déployer une unité médicale mobile ou renforcer un dispensaire "
                    f"rural ({t_sante:.0f} min en véhicule, {pop_sante:,.0f} hab. hors seuil)."
                ).replace(",", " "),
            }
        )

    dist = float(ligne.get("distance_route_goudronnee_km", 0.0) or 0.0)
    if dist >= 3.0:
        actions.append(
            {
                "domaine": "Désenclavement routier",
                "priorite": "Élevée" if dist >= 5.0 else "Modérée",
                "action": (
                    f"Aménager ou goudronner les pistes rurales prioritaires "
                    f"(distance moyenne au réseau goudronné : {dist:.1f} km)."
                ),
            }
        )

    besoins = float(ligne.get("besoins", 0.0) or 0.0)
    eau = float(ligne.get("part_eau_courante_pct", 100.0) or 100.0)
    alpha = float(ligne.get("taux_analphabetisme_10_plus_pct", 0.0) or 0.0)
    if besoins >= 0.60:
        actions.append(
            {
                "domaine": "Vulnérabilité socio-économique",
                "priorite": "Élevée",
                "action": (
                    f"Coupler l'accès physique à un programme social : raccordement AEP "
                    f"({eau:.0f} % d'eau courante) et alphabétisation ({alpha:.0f} %)."
                ),
            }
        )

    couv = ligne.get("taux_couverture_osm", np.nan)
    if pd.notna(couv) and float(couv) < 0.50:
        actions.append(
            {
                "domaine": "Fiabilité des données (F13)",
                "priorite": "Vérification",
                "action": (
                    f"Couverture OSM faible ({float(couv):.0%}) : effectuer une "
                    f"vérification terrain des équipements locaux avant décision budgétaire."
                ),
            }
        )

    if not actions:
        actions.append(
            {
                "domaine": "Suivi territorial",
                "priorite": "Maintien",
                "action": (
                    "Commune relativement bien desservie : maintenir la capacité des "
                    "équipements et suivre l'évolution démographique."
                ),
            }
        )
    return actions


def _composante_acces_simulee(sim: pd.DataFrame, ref: pd.DataFrame) -> pd.Series:
    def _ecole(df: pd.DataFrame) -> pd.Series:
        t = df["temps_ecole_marche_min"].copy()
        if t.isna().any():
            m = ref["temps_ecole_marche_min"].max()
            t = t.fillna(m * 1.2 if m > 0 else 60.0)
        return t

    t_sim, t_ref = _ecole(sim), _ecole(ref)
    acces_e_ref = 0.5 * minmax(t_ref) + 0.5 * minmax(ref["part_hors_seuil_ecole"])
    acces_e_sim = 0.5 * minmax_borne(t_sim, t_ref) + 0.5 * minmax_borne(
        sim["part_hors_seuil_ecole"], ref["part_hors_seuil_ecole"]
    )
    acces_s_ref = 0.5 * minmax(ref["temps_sante_vehicule_min"]) + 0.5 * minmax(
        ref["part_hors_seuil_sante"]
    )
    acces_s_sim = 0.5 * minmax_borne(
        sim["temps_sante_vehicule_min"], ref["temps_sante_vehicule_min"]
    ) + 0.5 * minmax_borne(sim["part_hors_seuil_sante"], ref["part_hors_seuil_sante"])

    d_ref = ref["distance_route_goudronnee_km"].fillna(0.0)
    d_sim = sim["distance_route_goudronnee_km"].fillna(0.0)
    brut_ref = 0.35 * acces_e_ref + 0.45 * acces_s_ref + 0.20 * minmax(d_ref)
    brut_sim = (
        0.35 * acces_e_sim + 0.45 * acces_s_sim + 0.20 * minmax_borne(d_sim, d_ref)
    )
    return minmax_borne(brut_sim, brut_ref)


def _composante_pop_simulee(sim: pd.DataFrame, ref: pd.DataFrame) -> pd.Series:
    brut_ref = (
        0.40 * minmax(ref["pop_hors_seuil_ecole"])
        + 0.40 * minmax(ref["pop_hors_seuil_sante"])
        + 0.20 * minmax(ref["population_rurale"])
    )
    brut_sim = (
        0.40 * minmax_borne(sim["pop_hors_seuil_ecole"], ref["pop_hors_seuil_ecole"])
        + 0.40 * minmax_borne(sim["pop_hors_seuil_sante"], ref["pop_hors_seuil_sante"])
        + 0.20 * minmax_borne(sim["population_rurale"], ref["population_rurale"])
    )
    return minmax_borne(brut_sim, brut_ref)


def simuler_intervention(
    df: pd.DataFrame,
    commune_cible: str,
    w1: float,
    w2: float,
    w3: float,
    reduction_ecole_pct: float = 0.0,
    reduction_sante_pct: float = 0.0,
    reduction_route_pct: float = 0.0,
    reduction_besoins_pct: float = 0.0,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, float | int | str]]:
    """Simule l'effet d'une intervention territoriale sur une commune cible.

    Les bornes min-max de référence restent fixées sur la situation initiale afin
    d'isoler strictement le gain de la commune simulée par rapport à la province.
    """
    avant = scorer(df, w1, w2, w3).copy()
    sim = df.copy()
    for col_num in (
        "temps_ecole_marche_min",
        "part_hors_seuil_ecole",
        "pop_hors_seuil_ecole",
        "temps_sante_vehicule_min",
        "part_hors_seuil_sante",
        "pop_hors_seuil_sante",
        "distance_route_goudronnee_km",
        "besoins",
    ):
        if col_num in sim.columns:
            sim[col_num] = pd.to_numeric(sim[col_num], errors="coerce").astype(float)
    masque = sim["commune"] == commune_cible
    if not masque.any():
        raise ValueError(f"Commune introuvable : {commune_cible}")

    fe = max(0.0, 1.0 - reduction_ecole_pct / 100.0)
    fs = max(0.0, 1.0 - reduction_sante_pct / 100.0)
    fr = max(0.0, 1.0 - reduction_route_pct / 100.0)
    fb = max(0.0, 1.0 - reduction_besoins_pct / 100.0)

    sim.loc[masque, "temps_ecole_marche_min"] = (
        sim.loc[masque, "temps_ecole_marche_min"] * fe
    )
    sim.loc[masque, "part_hors_seuil_ecole"] = (
        sim.loc[masque, "part_hors_seuil_ecole"] * fe
    ).clip(0.0, 1.0)
    sim.loc[masque, "pop_hors_seuil_ecole"] = (
        sim.loc[masque, "pop_hors_seuil_ecole"] * fe
    )

    sim.loc[masque, "temps_sante_vehicule_min"] = (
        sim.loc[masque, "temps_sante_vehicule_min"] * fs
    )
    sim.loc[masque, "part_hors_seuil_sante"] = (
        sim.loc[masque, "part_hors_seuil_sante"] * fs
    ).clip(0.0, 1.0)
    sim.loc[masque, "pop_hors_seuil_sante"] = (
        sim.loc[masque, "pop_hors_seuil_sante"] * fs
    )

    if "distance_route_goudronnee_km" in sim.columns:
        sim.loc[masque, "distance_route_goudronnee_km"] = (
            sim.loc[masque, "distance_route_goudronnee_km"] * fr
        )

    # Recalcule uniquement les composantes affectées pour la commune cible, en
    # conservant les valeurs de référence des autres communes.
    acc_sim = _composante_acces_simulee(sim, df)
    pop_sim = _composante_pop_simulee(sim, df)
    sim["difficulte_acces"] = avant["difficulte_acces"].values
    sim["population_concernee"] = avant["population_concernee"].values
    sim.loc[masque, "difficulte_acces"] = acc_sim.loc[masque].values
    sim.loc[masque, "population_concernee"] = pop_sim.loc[masque].values
    sim.loc[masque, "besoins"] = (sim.loc[masque, "besoins"] * fb).round(4)

    apres = scorer(sim, w1, w2, w3).copy()

    r_av = avant.loc[masque].iloc[0]
    r_ap = apres.loc[masque].iloc[0]
    resume: dict[str, float | int | str] = {
        "commune": commune_cible,
        "score_avant": float(r_av["score_priorite"]),
        "score_apres": float(r_ap["score_priorite"]),
        "delta_score": round(
            float(r_ap["score_priorite"]) - float(r_av["score_priorite"]), 4
        ),
        "rang_avant": int(r_av["rang_priorite"]),
        "rang_apres": int(r_ap["rang_priorite"]),
        "places_sorties_urgence": int(r_ap["rang_priorite"])
        - int(r_av["rang_priorite"]),
        "habitants_sauves_ecole": round(
            float(r_av["pop_hors_seuil_ecole"]) - float(r_ap["pop_hors_seuil_ecole"])
        ),
        "habitants_sauves_sante": round(
            float(r_av["pop_hors_seuil_sante"]) - float(r_ap["pop_hors_seuil_sante"])
        ),
        "temps_ecole_avant": float(r_av["temps_ecole_marche_min"]),
        "temps_ecole_apres": float(r_ap["temps_ecole_marche_min"]),
        "temps_sante_avant": float(r_av["temps_sante_vehicule_min"]),
        "temps_sante_apres": float(r_ap["temps_sante_vehicule_min"]),
    }
    return avant, apres, resume
