"""Tests du tableau de bord : calculs du score et chargement des données."""

import sys
from pathlib import Path

import numpy as np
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
