# Sources des données — Projet Territoires Oubliés

Ce document répertorie l'ensemble des sources officielles et non conventionnelles intégrées au projet, leurs conditions d'accès, licences et usages spécifiques.

---

## 1. HCP (Haut-Commissariat au Plan) — Officiel

- **Portail :** Plateforme officielle interactive des résultats du RGPH 2024
- **URL :** [https://resultats2024.rgphapps.ma](https://resultats2024.rgphapps.ma)
- **Granularité :** Commune (36 communes de la province d'Al Hoceïma)
- **Date d'extraction :** 17 novembre 2026
- **Licence :** Données publiques officielles du Royaume du Maroc
- **Fichiers produits :**
  - Données brutes thématiques : `data/raw/hcp/rgph2024_al_hoceima_*.csv` (Démographie, Éducation, Santé, Habitat, Activité)
  - Matrice consolidée : `data/processed/hcp_communes_al_hoceima_rgph2024.xlsx` (et `.csv`)
- **Usage :**
  - Clé primaire communale (`code_commune`)
  - Population légale et rurale (pondération $w_2$)
  - Variables de besoins socio-économiques et d'enclavement ($w_3$) : scolarisation 6-11 ans, analphabétisme, handicap, distance moyenne à la route goudronnée, eau potable, électricité.

---

## 2. Listes Officielles des Établissements (Ministères via Data.gov.ma)

Ces listes officielles constituent le **véritable référentiel terrain** pour réaliser le **contrôle de complétude d'OpenStreetMap (Exigence F13 / Critères de validation)**.

### A. Établissements Scolaires (Ministère de l'Éducation Nationale - MENPS)
- **Portails :** [data.gov.ma](https://data.gov.ma) & [men.gov.ma](https://www.men.gov.ma)
- **Jeux de données téléchargés :**
  - Primaire public : `data/raw/etablissements/primaire_public.xlsx` (136 écoles à Al Hoceïma)
  - Collèges publics : `data/raw/etablissements/collegial_public.xlsx` (38 collèges à Al Hoceïma)
  - Lycées qualifiants : `data/raw/etablissements/qualifiant_public.xlsx` (27 lycées à Al Hoceïma)
  - Classes préparatoires (CPGE) et BTS : 8 structures à Al Hoceïma
- **Fichier consolidé :** `data/processed/etablissements_officiels_al_hoceima.xlsx` (Total : **209 établissements scolaires**)

### B. Établissements de Santé (Ministère de la Santé et de la Protection Sociale)
- **Portail :** [data.gov.ma](https://data.gov.ma)
- **Jeu de données :** Répartition des ESSP et hôpitaux 2025 (`data/raw/etablissements/hopitaux_sante_2025.xlsx`)
- **Recensement Al Hoceïma :** **64 structures de santé** (19 centres ruraux niveau 2, 12 centres ruraux niveau 1, 17 dispensaires ruraux, 13 centres urbains, hôpitaux et centres spécialisés).
- **Usage :** Comparer les points OSM extraits avec la liste officielle pour calculer le taux de couverture OSM par commune.

### C. Coordonnées Alphanumériques et GPS (maps.service-public.ma)
- **Portail :** Open Data Géoportail Service Public (`ae610ab4-9300-41cd-876b-f66ff60cc05e`)
- **Fichier :** `data/processed/coordonnees_administrations_al_hoceima.xlsx` (127 points géoréférencés WKT / Latitude-Longitude dans la province).

---

## 3. WorldPop — Grille de Population à Haute Résolution

- **Produit :** WorldPop Population Counts (GeoTIFF 100m, année 2020)
- **URL :** `https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/MAR/mar_ppp_2020.tif`
- **Licence :** Creative Commons Attribution 4.0 International (CC BY 4.0)
- **Usage :** Estimation de la population désagrégée à échelle fine (cellule de 100m) pour pondérer les zones mal desservies par le réseau routier.

---

## 4. OpenStreetMap (OSM) — Non conventionnelle

- **API d'extraction :** Overpass API / OSMnx
- **Licence :** Open Database License (ODbL) — © contributeurs OpenStreetMap
- **Usage :**
  - Réseau routier (routes principales, secondaires, tertiaires, pistes rurales) pour construire le graphe de déplacement.
  - Écoles et centres de santé géolocalisés (croisés avec les listes officielles pour validation).
