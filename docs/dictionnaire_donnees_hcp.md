# Dictionnaire des Données HCP - RGPH 2024 (Province d'Al Hoceïma)

## Source officielle
- **Organisme :** Haut-Commissariat au Plan (HCP) - Direction Régionale Tanger-Tétouan-Al Hoceïma
- **Plateforme :** Portail interactif des résultats officiels du RGPH 2024 (`https://resultats2024.rgphapps.ma`)
- **Périmètre spatial :** Province d'Al Hoceïma (36 communes : 5 urbaines, 31 rurales)
- **Script d'extraction automatique :** [`src/crawler_hcp.py`](file:///c:/Users/hp/Desktop/territoire%20oubliees/src/crawler_hcp.py)

---

## 1. Données brutes extraites (`data/raw/hcp/`)
| Fichier | Thème | Nombre d'enregistrements |
| :--- | :--- | :--- |
| `rgph2024_al_hoceima_demographie.csv` | Démographie, pyramide des âges, ménages | 3 564 |
| `rgph2024_al_hoceima_education.csv` | Scolarisation, analphabétisme, diplômes | 3 564 |
| `rgph2024_al_hoceima_sante.csv` | Taux de prévalence du handicap | 324 |
| `rgph2024_al_hoceima_habitat.csv` | Distance route goudronnée, eau, électricité, assainissement | 7 128 |
| `rgph2024_al_hoceima_activite.csv` | Taux d'activité, taux de chômage, statut professionnel | 2 592 |

---

## 2. Matrice consolidée finale (`data/processed/hcp_communes_al_hoceima_rgph2024.csv`)
Ce jeu de données contient exactement **36 lignes** (une par commune) et **18 variables** prêtes pour les calculs d'accessibilité, le score de priorité et le clustering K-means.

| Variable | Description | Unité | Usage dans le projet |
| :--- | :--- | :--- | :--- |
| `code_commune` | Code géographique officiel HCP (ex. `MA-010511107`) | Texte | **Clé primaire de jointure** avec les contours cartographiques GeoJSON/Shapefiles |
| `libelle_commune` | Nom officiel de la commune | Texte | Identification textuelle et restitution cartographique |
| `population_totale` | Population municipale légale RGPH 2024 | Effectif | Pondération du score de priorité ($w_2 \times \text{Population}$) |
| `population_rurale` | Population résidant en milieu rural | Effectif | Poids de la population rurale exposée à l'enclavement |
| `population_urbaine` | Population résidant en milieu urbain | Effectif | Distinction urbain / rural |
| `part_moins_15_ans_pct` | Proportion des moins de 15 ans | % | Population cible pour le besoin en **Écoles** (primaire/collège) |
| `part_15_59_ans_pct` | Proportion des 15 à 59 ans | % | Population en âge d'activité |
| `part_60_ans_et_plus_pct` | Proportion des 60 ans et plus | % | Population cible prioritaire pour l'accès aux **Centres de santé** |
| `nombre_menages` | Nombre total de ménages ordinaires | Effectif | Évaluation de la charge par foyer |
| `distance_route_goudronnee_km` | Distance moyenne des logements à la route goudronnée | Km | **Mesure directe de l'enclavement physique (Inspiré du Rural Access Index - RAI)** |
| `part_eau_courante_pct` | Ménages disposant de l'eau courante | % | Indicateur de sous-équipement infrastructurel |
| `part_electricite_pct` | Ménages disposant de l'électricité | % | Niveau de viabilisation de l'habitat |
| `part_assainissement_pct` | Raccordement au réseau public d'assainissement | % | Niveau de salubrité publique |
| `taux_scolarisation_6_11_pct`| Taux de scolarisation des enfants de 6-11 ans | % | Indicateur de performance/déficit éducatif |
| `taux_analphabetisme_10_plus_pct` | Taux d'analphabétisme des 10 ans et plus | % | Composante clé du besoin socio-éducatif |
| `taux_prevalence_handicap_pct` | Taux de prévalence du handicap | % | Composante de vulnérabilité sanitaire |
| `taux_activite_pct` | Taux d'activité des 15 ans et plus | % | Contexte économique |
| `taux_chomage_pct` | Taux de chômage | % | Précarité économique locale |
