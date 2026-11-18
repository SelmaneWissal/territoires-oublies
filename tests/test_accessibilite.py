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


def test_classer_service():
    assert accessibilite._classer_service("Lycée Al Hoceima") == "ecole"
    assert accessibilite._classer_service("Centre de Santé Rural") == "sante"
    assert accessibilite._classer_service("Hôpital Provincial") == "sante"
    assert accessibilite._classer_service("Préfecture") is None


def test_normaliser_commune():
    assert accessibilite._normaliser_commune("Al Hoceïma") == "al hoceima"
    assert accessibilite._normaliser_commune("  Targuist ") == "targuist"


def test_charger_services_officiels(tmp_path):
    csv = tmp_path / "coords.csv"
    csv.write_text(
        "Nom français (fr),longitude,latitude\n"
        "Lycée Ibn Sina,-3.9,35.2\n"
        "Centre de Santé,-3.8,35.1\n"
        "Préfecture,-3.7,35.0\n",
        encoding="utf-8",
    )
    gdf = accessibilite.charger_services_officiels(csv)
    assert len(gdf) == 2
    assert set(gdf["categorie_service"]) == {"ecole", "sante"}
    assert (gdf["source"] == "officiel").all()


def test_charger_completude(tmp_path):
    csv = tmp_path / "completude.csv"
    csv.write_text(
        "libelle_commune,commune_norm,ecoles_osm,ecoles_officielles,taux_couverture_osm\n"
        "Al Hoceïma,al hoceima,10,12,0.83\n",
        encoding="utf-8",
    )
    df = accessibilite.charger_completude(csv)
    assert df is not None
    assert "taux_couverture_osm" in df.columns
    assert df.iloc[0]["taux_couverture_osm"] == 0.83
