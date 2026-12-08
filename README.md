# Territoires oubliés

**Cartographie intelligente et aide à la décision pour l'accessibilité aux écoles et aux centres de santé dans la province d'Al Hoceima** *(Datathon Data-Territoires 2026 — Équipe Nexus)*.

---

## Problématique et objectif

Dans les zones rurales et montagneuses du Rif, la distance administrative « à vol d'oiseau » masque l'enclavement réel des habitants. **Territoires oubliés** croise les données officielles du recensement (**HCP RGPH 2024**, référentiels ministériels) avec des sources géospatiales ouvertes (**OpenStreetMap**, **WorldPop**) afin de :

1. **Mesurer les temps d'accès réels** sur le réseau routier et les pistes (à pied vers l'école, en véhicule vers les soins) via l'algorithme de **Dijkstra multi-cibles**.
2. **Estimer la population exposée** au-delà des seuils critiques (`> 45 min` à pied pour l'école, `> 60 min` en véhicule pour la santé).
3. **Prioriser les communes** grâce à un score composite transparent validé par une **analyse de sensibilité** (36 scénarios de pondération).
4. **Typologiser les territoires** par clustering **K-means** et outiller les décideurs avec un **tableau de bord interactif et un simulateur d'intervention (« What-If »)**.

---

## Ce qui a été réalisé (pipeline complet en 5 étapes)

| Étape | Module / Livrables | Réalisations techniques |
|---|---|---|
| **1. Collecte & Nettoyage** | [src/collecte.py](src/collecte.py), [src/nettoyage.py](src/nettoyage.py), `notebooks/01_collecte.ipynb`, `02_nettoyage.ipynb` | Extraction HCP RGPH 2024, data.gov.ma, OSM (routes + POI), raster WorldPop 100 m ; projection métrique `EPSG:32630` ; indice de complétude OSM par commune (**F13**). |
| **2. Graphe & Accessibilité** | [src/graphe.py](src/graphe.py), [src/accessibilite.py](src/accessibilite.py), `notebooks/03_accessibilite.ipynb` | Graphe routier multimodal pondéré par vitesse (marche, piste, route secondaire/principale) ; calcul Dijkstra multi-cibles sur les cellules WorldPop et agrégation sur les 36 communes. |
| **3. Score & Sensibilité** | [src/score.py](src/score.py), `notebooks/04_score.ipynb` | Score composite (`0.4` accès + `0.4` population hors seuil + `0.2` besoins HCP) et test de robustesse sur 36 combinaisons de poids (**F8**). |
| **4. Clustering territorial** | [src/clustering.py](src/clustering.py), `notebooks/05_clustering.ipynb` | Standardisation des variables communales, sélection de $k \in [3, 6]$ par méthode du coude et indice de silhouette (**F9**), attribution des profils de vulnérabilité. |
| **5. Dashboard décisionnel** | [app/app.py](app/app.py), [app/calculs.py](app/calculs.py), [app/donnees.py](app/donnees.py) | Application Streamlit à 8 onglets : carte interactive avec équipements & routes, filtres décisionnels, simulateur What-If, recommandations automatiques et exports CSV/GeoJSON. |

---

## Résultats clés obtenus (Al Hoceïma — 36 communes)

- **Population analysée :** `393 718` habitants (grille WorldPop agrégée sur les 36 communes).
- **Population hors seuil d'accès :**
  - **École (> 45 min à pied) :** `180 028` habitants concernés.
  - **Santé (> 60 min en véhicule) :** `20 511` habitants concernés.
- **Top 5 des communes prioritaires (poids de référence `0.40 / 0.40 / 0.20`) :**

| Rang | Commune | Score | École à pied (moy.) | Santé véhicule (moy.) | Hab. hors seuil école | Hab. hors seuil santé | Présence Top 5 (36 scénarios) |
|:---:|---|:---:|:---:|:---:|---:|---:|:---:|
| **1** | **Chakrane** | `0.8728` | 18,1 min | 54,1 min | 5 144 | 5 102 | **100 %** |
| **2** | **Abdelghaya Souahel** | `0.7895` | 21,2 min | 20,6 min | 24 008 | 1 933 | **86,1 %** |
| **3** | **Sidi Bouzineb** | `0.7059` | 30,7 min | 55,7 min | 2 341 | 2 271 | **91,7 %** |
| **4** | **Zaouiat Sidi Abdelkader** | `0.6658` | 23,0 min | 50,7 min | 4 346 | 2 402 | **100 %** |
| **5** | **Bni Bchir** | `0.6175` | 14,7 min | 50,0 min | 5 877 | 2 332 | **33,3 %** *(91,7 % Top 10)* |

- **Typologie territoriale K-means ($k = 3$ retenu, silhouette = `0.3187`) :**
  - **Enclavée et dispersée :** `18` communes
  - **Enclavée et dispersée (besoins marqués) :** `14` communes
  - **Mieux desservie et dense :** `4` communes

---

## Lancer le tableau de bord Streamlit

### En local (démarrage rapide)

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate   |   Linux/macOS : source .venv/bin/activate
pip install -r requirements-app.txt      # dépendances légères du tableau de bord seul
streamlit run app/app.py                 # ou : make app
```

L'application s'ouvre sur <http://localhost:8501>.

- **Avec les vraies données** : lancez d'abord `make run` (ou les notebooks `01` → `05`). Le tableau de bord lit automatiquement `data/processed/communes_score_priorite.csv`, `communes_clustering.csv`, `diagnostics_clustering.csv`, `sensibilite_poids.csv`, `completude_osm_communes.csv`, `coordonnees_administrations_al_hoceima.csv`, `limites_communes_al_hoceima.geojson`, ainsi que les POI et le réseau routier structurant s'ils sont présents.
- **Sans données** : l'application bascule automatiquement en **mode démonstration** (bandeau orange) avec des valeurs **fictives** posées sur les vrais contours des 36 communes. Ne pas utiliser ces chiffres dans un rapport.
- Pour pointer vers un autre dossier : `TERRITOIRES_DATA_DIR=/chemin/vers/processed streamlit run app/app.py`.

### Fonctionnalités du tableau de bord

- **Barre latérale interactive :** curseurs de pondération ($w_1, w_2, w_3$) recalculés en direct, vues décisionnelles rapides (*enclavement école/santé, urgence critique, couverture OSM faible*), filtres par profil, type rural/urbain, population et seuils avancés.

| Onglet | Exigence | Contenu |
|---|---|---|
| **Carte** | F10 | Carte choroplèthe par commune, 10 indicateurs, top $N$ numéroté, superposition des **écoles**, **centres de santé** et du **réseau routier structurant** |
| **Classement** | F11, F7 | Contributions par composante ($w_1, w_2, w_3$), écart de rang en direct selon les poids, export CSV |
| **Accès et besoins** | Problématique | Nuage accès × besoins (taille = population) et corrélation de Spearman |
| **Sensibilité** | F8 | 36 scénarios de poids, corrélations de rang, communes toujours dans le top 5, plage de rangs |
| **Profils** | F9 | Courbes du coude et de silhouette, heatmap d'écart à la moyenne provinciale et liste par profil |
| **Fiche commune** | F11, F13 | 15 indicateurs vs médiane provinciale, indice de fiabilité OSM et **recommandations d'intervention automatiques** |
| **Simulation & Décision** | Valeur ajoutée | **Simulateur What-If** : impact d'une baisse des temps d'accès / distance route / besoins sur le score, le rang et les habitants désenclavés |
| **Méthode et export** | F12, transparence | Formules LaTeX, hypothèses (`config.yaml`), limites, sources et export CSV / GeoJSON enrichi |

---

## Reproduire le pipeline complet et les tests

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate   |   Linux/macOS : source .venv/bin/activate
make install
make run        # collecte -> nettoyage -> accessibilité -> score -> clustering
make lint       # ruff check & format
make test       # suite de tests unitaires (30 tests pytest)
```

---

## Structure du dépôt

```text
territoires-oublies/
├── README.md
├── requirements.txt
├── requirements-dev.txt
├── requirements-app.txt   # dépendances minimales du tableau de bord
├── config.yaml            # vitesses, seuils critiques, poids et paramètres K-means
├── Makefile
├── data/{raw,interim,processed}/
├── notebooks/             # 01_collecte ... 05_clustering
├── src/                   # collecte, nettoyage, graphe, accessibilité, score, clustering
├── app/                   # tableau de bord Streamlit (app.py, calculs.py, donnees.py, demo/)
├── docs/                  # contrats de données, sources, méthodologie, contribution
├── outputs/               # cartes et exports générés
└── tests/                 # tests unitaires (accessibilité, score, clustering, dashboard)
```

---

## Sources et licences

- **HCP (RGPH 2024)** : population, limites communales, indicateurs socio-économiques et distance à la route goudronnée.
- **data.gov.ma** : répertoires officiels et coordonnées géographiques des établissements publics (Éducation nationale, Santé).
- **OpenStreetMap** : réseau routier, pistes rurales et points d'intérêt — licence **ODbL** (« © contributeurs OpenStreetMap »).
- **WorldPop (2020, 100 m)** : grille de population haute résolution — licence **CC BY 4.0** (donnée modélisée, non un recensement).

Aucune donnée brute réelle n'est versionnée dans ce dépôt.

---

## Équipe — Nexus

- Khallou Yousra
- Wissal Selmane
- Hafsa El Mahdi

Ingénierie des données 3, **ENSA Al Hoceima (ENSAH)**.

---

## Conventions et déploiement (Streamlit Community Cloud)

- **Workflow Git :** branches par fonctionnalité (`feat/...`, `score/...`, `fix/...`), formatage `ruff`, commits conventionnels et relecture via Pull Request ([docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)).
- **Déploiement Streamlit :**
  1. Pousser la branche cible (ex. `main`) sur GitHub.
  2. Sur <https://share.streamlit.io> → *New app* → dépôt `SelmaneWissal/territoires-oublies`, fichier principal `app/app.py`.
  3. Laisser `requirements-app.txt` / `requirements.txt` gérer les dépendances et cliquer sur **Deploy**.
