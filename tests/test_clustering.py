"""Tests unitaires du clustering territorial (Étape 4)."""

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box
from sklearn.datasets import make_blobs

from src import clustering

FEATURES = clustering.FEATURES_PAR_DEFAUT


def _score_synthetique(n: int = 12) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "commune": [f"Commune {i:02d}" for i in range(n)],
            "temps_ecole_marche_min": np.linspace(10.0, 60.0, n),
            "temps_sante_vehicule_min": np.linspace(15.0, 75.0, n),
            "population": np.linspace(1_000.0, 50_000.0, n),
            "densite_hab_km2": np.linspace(10.0, 500.0, n),
            "besoins": np.linspace(0.1, 0.9, n),
            "difficulte_acces": np.linspace(0.1, 0.9, n),
            "population_concernee": np.linspace(0.1, 0.9, n),
            "score_priorite": np.linspace(0.1, 0.9, n),
            "rang_priorite": list(range(1, n + 1)),
        }
    )


def _ecrire_zone(communes: list[str], chemin: Path) -> None:
    zone = gpd.GeoDataFrame(
        {
            "libelle_commune": communes,
            "geometry": [box(i, 0, i + 1, 1) for i in range(len(communes))],
        },
        crs="EPSG:4326",
    )
    zone.to_file(chemin, driver="GeoJSON")


def test_charger_donnees_ajoute_densite(tmp_path: Path) -> None:
    df = _score_synthetique(n=4)
    chemin_score = tmp_path / "score.csv"
    chemin_zone = tmp_path / "zone.geojson"
    df.to_csv(chemin_score, index=False)
    _ecrire_zone(df["commune"].tolist(), chemin_zone)

    resultat = clustering.charger_donnees(chemin_score, chemin_zone)

    assert len(resultat) == 4
    assert "densite_hab_km2" in resultat.columns
    assert (resultat["densite_hab_km2"] > 0).all()


def test_preparer_variables_impute_et_standardise() -> None:
    df = _score_synthetique()
    df.loc[0, "besoins"] = np.nan

    prepare, matrice, _ = clustering.preparer_variables(
        df, features=FEATURES, nb_communes_attendu=None
    )

    assert not prepare[FEATURES].isna().any().any()
    assert matrice.shape == (12, len(FEATURES))
    assert np.allclose(matrice.mean(axis=0), 0.0, atol=1e-6)
    assert np.allclose(matrice.std(axis=0), 1.0, atol=1e-6)


def test_evaluer_k_et_choisir_par_silhouette() -> None:
    matrice, _ = make_blobs(n_samples=30, centers=3, cluster_std=0.15, random_state=7)

    diagnostics = clustering.evaluer_k(matrice, k_min=2, k_max=4)

    assert diagnostics["k"].tolist() == [2, 3, 4]
    assert {"inertia", "silhouette"}.issubset(diagnostics.columns)
    assert clustering.choisir_k(diagnostics, regle="silhouette") == 3


def test_nommer_profils_rend_des_noms_distincts() -> None:
    centres = pd.DataFrame(
        {
            "temps_ecole_marche_min": [1.0, -1.0, -0.2, 1.0, -1.5],
            "temps_sante_vehicule_min": [1.2, -0.9, -0.3, 1.1, -1.3],
            "population": [0.9, -0.8, 0.6, -0.8, 0.2],
            "densite_hab_km2": [0.7, -0.9, 0.5, -0.9, 2.0],
            "besoins": [0.1, -0.4, 0.9, 0.0, -0.6],
        },
        index=[0, 1, 2, 3, 4],
    )

    profils = clustering.nommer_profils(centres)

    assert profils[0] == "enclavée et peuplée"
    assert profils[1] == "mieux desservie"
    assert profils[2] == "besoins socio-économiques élevés"
    assert profils[3] == "enclavée et dispersée"
    assert profils[4] == "mieux desservie et dense"
    assert len(set(profils.values())) == 5


def test_executer_clustering_exporte_les_resultats(tmp_path: Path) -> None:
    df = _score_synthetique()
    chemin_score = tmp_path / "score.csv"
    chemin_zone = tmp_path / "zone.geojson"
    chemin_sortie = tmp_path / "clustering.csv"
    chemin_diagnostics = tmp_path / "diagnostics.csv"
    chemin_config = tmp_path / "config.yaml"
    chemin_geojson = tmp_path / "absent.geojson"
    df.to_csv(chemin_score, index=False)
    _ecrire_zone(df["commune"].tolist(), chemin_zone)
    chemin_config.write_text(
        "clustering:\n"
        "  k_min: 2\n"
        "  k_max: 3\n"
        "  features:\n"
        "    - temps_ecole_marche_min\n"
        "    - temps_sante_vehicule_min\n"
        "    - population\n"
        "    - densite_hab_km2\n"
        "    - besoins\n"
        "  regle_selection: silhouette\n"
        "  random_state: 42\n"
        "  n_init: 10\n"
        "  nb_communes_attendu: 12\n",
        encoding="utf-8",
    )

    resultat = clustering.executer_clustering(
        chemin_score=chemin_score,
        chemin_zone=chemin_zone,
        chemin_sortie=chemin_sortie,
        chemin_diagnostics=chemin_diagnostics,
        chemin_config=chemin_config,
        chemin_geojson=chemin_geojson,
    )
    diagnostics = pd.read_csv(chemin_diagnostics)

    assert len(resultat) == 12
    assert {
        "commune",
        "cluster",
        "profil",
        "score_priorite",
        "densite_hab_km2",
    }.issubset(resultat.columns)
    assert set(resultat["cluster"]).issubset({0, 1, 2})
    assert resultat["profil"].notna().all()
    assert chemin_sortie.exists()
    assert len(diagnostics) == 2
    assert diagnostics["k_retenu"].sum() == 1


def test_mettre_a_jour_geojson_ajoute_les_profils(tmp_path: Path) -> None:
    communes = ["Commune 00", "Commune 01"]
    chemin_geojson = tmp_path / "accessibilite.geojson"
    _ecrire_zone(communes, chemin_geojson)
    resultat = pd.DataFrame(
        {
            "commune": communes,
            "cluster": [0, 1],
            "profil": ["enclavée et peuplée", "mieux desservie"],
        }
    )

    succes = clustering.mettre_a_jour_geojson(resultat, chemin_geojson)
    gdf = gpd.read_file(chemin_geojson)

    assert succes is True
    assert {"cluster", "profil"}.issubset(gdf.columns)
    assert gdf["profil"].notna().all()
    assert "_cle" not in gdf.columns


def test_executer_clustering_erreur_si_score_absent(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        clustering.executer_clustering(
            chemin_score=tmp_path / "score_absent.csv",
            chemin_zone=tmp_path / "zone_absente.geojson",
            chemin_sortie=tmp_path / "clustering.csv",
            chemin_diagnostics=tmp_path / "diagnostics.csv",
            chemin_config=tmp_path / "config_absente.yaml",
            chemin_geojson=tmp_path / "geojson_absent.geojson",
            config={"clustering": {}},
        )
