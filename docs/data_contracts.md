# Contrats de données

Description des jeux de données produits par le pipeline. Aucune donnée brute
n'est versionnée (voir `.gitignore`) ; les chemins indiquent où les régénérer.

## 1. Entrées brutes (collecte)

| Fichier | Source | Granularité | Statut |
| --- | --- | --- | --- |
| `data/raw/hcp/rgph2024_al_hoceima_*.csv` | HCP (RGPH 2024) | commune | produit par `src/crawler_hcp.py` |
| `data/raw/etablissements/*.xlsx` | data.gov.ma (MENPS, Santé) | établissement | produit par `src/download_official_data.py` |
| `data/raw/osm/routes_al_hoceima.parquet` | OpenStreetMap (osmnx) | tronçon | produit par `src/collecte.py` |
| `data/raw/osm/poi_ecoles_sante_al_hoceima.geojson` | OpenStreetMap (osmnx) | point | produit par `src/collecte.py` |
| `data/raw/worldpop/mar_ppp_2020.tif` | WorldPop (CC BY 4.0) | raster 100 m | produit par `src/collecte.py` |

## 2. Sorties de l'étape 1 (nettoyage)

| Fichier | Contenu | CRS | Statut |
| --- | --- | --- | --- |
| `data/processed/limites_communes_al_hoceima.geojson` | 36 communes enrichies HCP | EPSG:4326 | OK |
| `data/processed/limites_communes_al_hoceima_utm30n.geojson` | mêmes limites | EPSG:32630 | produit par `src/nettoyage.py` |
| `data/processed/hcp_communes_al_hoceima_rgph2024.csv` | matrice consolidée HCP (36 × 18) | — | OK |
| `data/processed/etablissements_officiels_al_hoceima.csv` | établissements officiels | — | OK |
| `data/processed/coordonnees_administrations_al_hoceima.xlsx` | points GPS (géoportail) | EPSG:4326 | OK |
| `data/processed/worldpop_population_communes.csv` | population WorldPop par commune | — | produit par `src/collecte.py` |
| `data/processed/completude_osm_communes.csv` | taux de couverture OSM par commune (F13) | — | produit par `src/nettoyage.py` |
| `data/interim/routes_al_hoceima_propres.parquet` | réseau OSM nettoyé | EPSG:4326 | produit par `src/nettoyage.py` |
| `data/interim/poi_ecoles_sante_propres.geojson` | POI OSM nettoyés et classés | EPSG:4326 | produit par `src/nettoyage.py` |

## 3. Jeu de données final (étapes 2 à 4)

- **Nom** : `communes_accessibilite`
- **Format** : GeoJSON + CSV
- **Granularité** : commune (zone pilote : Al Hoceima)
- **CRS** : EPSG:32630
- **Clé primaire** : `code_commune` (code HCP)

| Champ | Type | Définition | Source | Statut |
| --- | --- | --- | --- | --- |
| `code_commune` | string | Identifiant communal HCP | HCP | OK |
| `temps_ecole_min` | float | Temps jusqu'à l'école la plus proche | OSM + réseau | à définir |
| `temps_sante_min` | float | Temps jusqu'au centre de santé le plus proche | OSM + réseau | à définir |
| `pop_hors_seuil` | int | Population au-delà du seuil d'accès | WorldPop | à définir |
| `score_priorite` | float | Score normalisé entre 0 et 1 | calculé | à définir |
| `profil` | string | Profil issu du K-means | calculé | à définir |

## 4. Contrôles de qualité

- Complétude OSM par commune : `data/processed/completude_osm_communes.csv` (F13).
- Taux de couverture de la population par les temps de trajet (étape 2).
- Versions et dates d'extraction des sources : voir `docs/sources.md`.
- Transformations documentées : doublons, géométries invalides, catégories
  harmonisées, valeurs manquantes (`src/nettoyage.py`).
