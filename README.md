# Territoires oubliés

Cartographie intelligente de l'accessibilité aux écoles et aux centres de santé dans la province d'Al Hoceima (datathon Data-Territoires 2026).

## Objectif

Mesurer finement le temps d'accès aux services publics, estimer la population concernée, construire un score de priorité transparent et restituer les résultats sur une carte interactive et un tableau de bord.

## Installation

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate
# Linux/macOS : source .venv/bin/activate
make install
```

## Relancer l'analyse

```bash
make run
```

`make run` enchaîne la collecte, le nettoyage, l'accessibilité, le score et le clustering territorial. Les résultats sont exportés dans `data/processed/`, puis restitués par la carte et le tableau de bord (Étape 5).

```bash
make lint
make test
make app
```

## Tableau de bord Streamlit (Étape 5)

### Lancer en 3 commandes

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate   |   Linux/macOS : source .venv/bin/activate
pip install -r requirements-app.txt      # dépendances légères du tableau de bord seul
streamlit run app/app.py                 # ou : make app
```

L'application s'ouvre sur <http://localhost:8501>.

- **Avec les vraies données** : lancez d'abord `make run` (ou les notebooks 01 → 05). Le tableau de bord lit
  automatiquement `data/processed/communes_score_priorite.csv`, `communes_clustering.csv`,
  `diagnostics_clustering.csv`, `sensibilite_poids.csv`, `completude_osm_communes.csv` et
  `limites_communes_al_hoceima.geojson`. Un bandeau vert liste les fichiers chargés.
- **Sans données** : l'application démarre en **mode démonstration** (bandeau orange) avec des valeurs
  **fictives** posées sur les vrais contours des 36 communes. Ne pas utiliser ces chiffres dans le rapport.
- Pour lire les données ailleurs : `TERRITOIRES_DATA_DIR=/chemin/vers/processed streamlit run app/app.py`.

### Ce que contient le tableau de bord

| Onglet | Exigence | Contenu |
| --- | --- | --- |
| Carte | F10 | Carte choroplèthe par commune, 10 couches (score, temps d'accès, parts hors seuil, besoins, densité, distance à la route, confiance OSM, profil), info-bulles, filtres, top N numéroté |
| Classement | F11, F7 | Classement des communes avec contribution de chaque composante, Δ de rang quand on change les poids, export CSV |
| Accès vs besoins | Problématique | Nuage accès × besoins (taille = population) et corrélation de Spearman |
| Sensibilité des poids | F8 | 36 scénarios de poids, corrélations de rang, communes toujours dans le top 5, plage de rangs |
| Profils K-means | F9 | Coude, silhouette, portrait moyen et écart à la moyenne de chaque profil |
| Fiche commune | F11, F13 | Tous les indicateurs d'une commune vs la médiane provinciale, indice de confiance OSM |
| Méthode & export | F12, transparence | Formules, hypothèses (`config.yaml`), sources et licences, export CSV et GeoJSON |

Les curseurs de la barre latérale recalculent le score **en direct** (mêmes formules que `src/score.py`,
vérifiées par `tests/test_app_calculs.py`).

## Structure du dépôt

```text
territoires-oublies/
├── README.md
├── requirements.txt
├── requirements-dev.txt
├── requirements-app.txt   # dépendances du tableau de bord seul
├── config.yaml
├── Makefile
├── .gitignore
├── .pre-commit-config.yaml
├── data/{raw,interim,processed}/
├── notebooks/        # 01_collecte ... 05_clustering
├── src/              # modules Python réutilisables
├── app/              # tableau de bord Streamlit (app.py, calculs.py, donnees.py, demo/)
├── docs/             # contrats de données, sources, rapport, pitch
├── outputs/          # cartes, tableaux, exports CSV/GeoJSON
└── tests/
```

## Sources et licences

- **HCP** (officiel) : population, limites communales, indicateurs territoriaux. Conditions d'usage du portail HCP ; citation obligatoire.
- **OpenStreetMap** (source non conventionnelle) : écoles, centres de santé, routes. Licence **ODbL** ; attribution « © contributeurs OpenStreetMap ».
- **WorldPop** : grille de population haute résolution. Citation des conditions d'accès WorldPop ; donnée modélisée, non un recensement.

Aucune donnée réelle n'est versionnée dans ce dépôt.

## Équipe

- Khallou Yousra
- Wissal Selmane
- Hafsa El Mahdi

Ingénierie des données 3, ENSA Al Hoceima (ENSAH).

## Conventions

- Branches : `data/`, `spatial/`, `score/`, `app/` (une branche par fonctionnalité).
- Commits : `feat(data): ...`, `fix(spatial): ...`, `chore: ...`, `docs: ...`.
- Toute modification passe par une PR avec au moins une relecture. Voir [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).
- Les notebooks sont commités sans sorties (`nbstripout`).

## Déploiement (Streamlit Community Cloud)

1. Pousser la branche `main` sur GitHub.
2. Se connecter à <https://share.streamlit.io> avec le compte GitHub.
3. « New app » → dépôt `SelmaneWissal/territoires-oublies`, branche `main`.
4. Main file path : `app/app.py`.
5. Laisser `requirements.txt` à la racine ; ne renseigner aucun secret pour l'instant.
6. « Deploy » ; l'URL publique est générée par Streamlit.

Un workflow de déploiement commenté est conservé dans `.github/workflows/deploy_streamlit.yml.example` comme piste, mais n'est pas activé.
