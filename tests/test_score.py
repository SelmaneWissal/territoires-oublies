"""Tests unitaires du module de score et analyse de sensibilite (Etape 3)."""

import numpy as np
import pandas as pd
import pytest

from src import score


def test_normaliser_minmax_basique():
    s = pd.Series([10.0, 20.0, 30.0, 40.0])
    norm = score.normaliser_minmax(s)
    assert norm.iloc[0] == 0.0
    assert norm.iloc[-1] == 1.0
    assert norm.iloc[1] == pytest.approx(0.3333, abs=1e-3)


def test_normaliser_minmax_inverse():
    s = pd.Series([10.0, 20.0, 30.0])
    norm = score.normaliser_minmax(s, inverser=True)
    assert norm.iloc[0] == 1.0
    assert norm.iloc[-1] == 0.0


def test_normaliser_minmax_constant():
    s = pd.Series([5.0, 5.0, 5.0])
    norm = score.normaliser_minmax(s)
    assert (norm == 0.0).all()


def test_normaliser_minmax_avec_nan():
    s = pd.Series([10.0, np.nan, 30.0])
    norm = score.normaliser_minmax(s)
    assert not norm.isna().any()
    assert 0.0 <= norm.iloc[1] <= 1.0


def test_calculer_score_communes_bornes():
    # Mini-dataframe de test
    df_test = pd.DataFrame(
        {
            "commune": ["A", "B", "C"],
            "temps_ecole_marche_min": [10.0, 30.0, 50.0],
            "part_hors_seuil_ecole": [0.0, 0.2, 0.8],
            "temps_sante_vehicule_min": [15.0, 45.0, 80.0],
            "part_hors_seuil_sante": [0.0, 0.3, 0.9],
            "distance_route_goudronnee_km": [0.0, 2.0, 8.0],
            "pop_hors_seuil_ecole": [0.0, 500.0, 2000.0],
            "pop_hors_seuil_sante": [0.0, 800.0, 3500.0],
            "population_rurale": [1000.0, 5000.0, 15000.0],
            "taux_analphabetisme_10_plus_pct": [20.0, 35.0, 55.0],
            "part_eau_courante_pct": [95.0, 60.0, 10.0],
            "taux_scolarisation_6_11_pct": [98.0, 85.0, 70.0],
            "taux_prevalence_handicap_pct": [3.0, 5.0, 8.0],
        }
    )
    res = score.calculer_score_communes(df_test, w1=0.4, w2=0.4, w3=0.2)
    assert "score_priorite" in res.columns
    assert "rang_priorite" in res.columns
    assert (res["score_priorite"] >= 0.0).all()
    assert (res["score_priorite"] <= 1.0).all()
    # La commune C la plus enclavement cumule le score le plus élevé (rang 1)
    assert res.loc[res["commune"] == "C", "rang_priorite"].iloc[0] == 1
    assert res.loc[res["commune"] == "A", "rang_priorite"].iloc[0] == 3


def test_generer_grille_poids():
    grille = score.generer_grille_poids(pas=0.1)
    assert len(grille) > 0
    for w1, w2, w3 in grille:
        assert np.isclose(w1 + w2 + w3, 1.0)
        assert w1 >= 0.1 and w2 >= 0.1 and w3 >= 0.1


def test_analyse_sensibilite():
    df_test = pd.DataFrame(
        {
            "commune": ["A", "B", "C"],
            "temps_ecole_marche_min": [10.0, 30.0, 50.0],
            "part_hors_seuil_ecole": [0.0, 0.2, 0.8],
            "temps_sante_vehicule_min": [15.0, 45.0, 80.0],
            "part_hors_seuil_sante": [0.0, 0.3, 0.9],
            "distance_route_goudronnee_km": [0.0, 2.0, 8.0],
            "pop_hors_seuil_ecole": [0.0, 500.0, 2000.0],
            "pop_hors_seuil_sante": [0.0, 800.0, 3500.0],
            "population_rurale": [1000.0, 5000.0, 15000.0],
            "taux_analphabetisme_10_plus_pct": [20.0, 35.0, 55.0],
            "part_eau_courante_pct": [95.0, 60.0, 10.0],
            "taux_scolarisation_6_11_pct": [98.0, 85.0, 70.0],
            "taux_prevalence_handicap_pct": [3.0, 5.0, 8.0],
        }
    )
    df_scen, stabilite = score.analyse_sensibilite(df_test, pas=0.2)
    assert len(df_scen) > 0
    assert "correlation_spearman" in df_scen.columns
    assert "rang_reference" in stabilite.columns
    assert "ecart_type_rang" in stabilite.columns
