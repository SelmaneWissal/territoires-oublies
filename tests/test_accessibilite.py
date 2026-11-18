"""Tests des fonctions d'agregation de l'accessibilite (Etape 2)."""

import math

import pandas as pd

from src import accessibilite


def test_seuils_par_couple():
    config = {"seuils_minutes": {"ecole_pied_max": 45, "sante_vehicule_max": 60}}
    seuils = accessibilite.seuils_par_couple(config)
    assert seuils[("ecole", "marche")] == 45
    assert seuils[("ecole", "vehicule")] == 45
    assert seuils[("sante", "vehicule")] == 60
    assert seuils[("sante", "marche")] == 60


def test_agreger_par_commune_seuil_et_ponderation():
    df = pd.DataFrame(
        {
            "commune": ["A", "A", "B"],
            "population": [100.0, 100.0, 50.0],
            "temps": [10.0, 50.0, math.nan],
        }
    )
    resultat = accessibilite.agreger_par_commune(df, "temps", seuil_min=45)

    a = resultat.loc["A"]
    assert a["population"] == 200.0
    assert a["pop_hors_seuil"] == 100.0
    assert a["part_hors_seuil"] == 0.5
    assert a["temps_moyen_pondere"] == 10.0

    b = resultat.loc["B"]
    assert b["pop_hors_seuil"] == 50.0
    assert math.isnan(b["temps_moyen_pondere"])
