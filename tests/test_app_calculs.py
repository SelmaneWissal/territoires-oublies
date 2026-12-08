"""Tests du tableau de bord : calculs du score et chargement des données."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import calculs  # noqa: E402
import donnees  # noqa: E402


@pytest.fixture(scope="module")
def demo():
    return donnees._generer_demo(
        donnees._preparer_geojson(
            __import__("json").loads(donnees.DEMO_GEOJSON.read_text(encoding="utf-8"))
        )
    )


def test_demo_36_communes(demo):
    assert len(demo) == 36
    assert demo["commune"].is_unique
    for col in calculs.COMPOSANTES:
        assert demo[col].between(0, 1).all()


def test_score_et_rang(demo):
    res = calculs.scorer(demo, 0.4, 0.4, 0.2)
    attendu = (
        0.4 * demo["difficulte_acces"]
        + 0.4 * demo["population_concernee"]
        + 0.2 * demo["besoins"]
    ).round(4)
    assert np.allclose(res["score_priorite"], attendu)
    assert res.loc[res["score_priorite"].idxmax(), "rang_priorite"] == 1


def test_poids_normalises():
    assert np.isclose(sum(calculs.normaliser_poids(2, 2, 1)), 1.0)


def test_grille_36_scenarios():
    assert len(calculs.grille_poids(0.1)) == 36


def test_sensibilite_reference_parfaite(demo):
    scen, stab = calculs.sensibilite(demo, (0.4, 0.4, 0.2))
    ligne = scen[scen["scenario"] == "0.4 / 0.4 / 0.2"]
    assert np.isclose(ligne["correlation_spearman"].iloc[0], 1.0)
    assert len(stab) == 36


def test_coherence_avec_src_score(demo):
    """Les composantes du tableau de bord = celles de src/score.py."""
    score = pytest.importorskip("src.score")
    brut = demo.drop(columns=calculs.COMPOSANTES)
    ref = score.calculer_score_communes(brut, 0.4, 0.4, 0.2)
    app = calculs.scorer(calculs.ajouter_composantes(brut), 0.4, 0.4, 0.2)
    assert np.allclose(ref["score_priorite"], app["score_priorite"])


def test_chargement_mode_demo(tmp_path, monkeypatch):
    monkeypatch.setattr(donnees, "DOSSIER", tmp_path)
    d = donnees.charger()
    assert d.demo is True
    assert {"profil", "densite_hab_km2", "lat", "lon"} <= set(d.communes.columns)
    assert not d.equipements.empty
    assert {"École", "Centre de santé"} <= set(d.equipements["categorie"].unique())


def test_recommander_actions_critique_et_osm_faible():
    ligne = pd.Series(
        {
            "temps_ecole_marche_min": 65.0,
            "part_hors_seuil_ecole": 0.65,
            "pop_hors_seuil_ecole": 4200.0,
            "temps_sante_vehicule_min": 75.0,
            "part_hors_seuil_sante": 0.70,
            "pop_hors_seuil_sante": 4500.0,
            "distance_route_goudronnee_km": 6.5,
            "besoins": 0.80,
            "part_eau_courante_pct": 25.0,
            "taux_analphabetisme_10_plus_pct": 55.0,
            "taux_couverture_osm": 0.30,
        }
    )
    recs = calculs.recommander_actions(ligne, seuil_ecole=45.0, seuil_sante=60.0)
    domaines = {r["domaine"] for r in recs}
    assert "Éducation & mobilité scolaire" in domaines
    assert "Santé de proximité" in domaines
    assert "Désenclavement routier" in domaines
    assert "Vulnérabilité socio-économique" in domaines
    assert "Fiabilité des données (F13)" in domaines


def test_simuler_intervention_reduit_score_et_sauve_habitants(demo):
    base = calculs.scorer(demo, 0.4, 0.4, 0.2).sort_values("rang_priorite")
    cible = str(base.iloc[0]["commune"])

    av0, _ap0, res0 = calculs.simuler_intervention(demo, cible, 0.4, 0.4, 0.2)
    assert np.isclose(res0["score_avant"], res0["score_apres"])
    assert res0["places_sorties_urgence"] == 0

    _, ap, res = calculs.simuler_intervention(
        demo,
        cible,
        0.4,
        0.4,
        0.2,
        reduction_ecole_pct=50.0,
        reduction_sante_pct=50.0,
    )
    assert res["score_apres"] < res["score_avant"]
    assert res["rang_apres"] >= res["rang_avant"]
    assert res["habitants_sauves_ecole"] > 0
    assert res["habitants_sauves_sante"] > 0
    # Les autres communes gardent leur score de référence.
    autres = ap["commune"] != cible
    assert np.allclose(
        ap.loc[autres, "score_priorite"], av0.loc[autres, "score_priorite"]
    )
