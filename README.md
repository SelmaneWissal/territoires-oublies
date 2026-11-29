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

## Structure du dépôt

```text
territoires-oublies/
├── README.md
├── requirements.txt
├── requirements-dev.txt
├── config.yaml
├── Makefile
├── .gitignore
├── .pre-commit-config.yaml
├── data/{raw,interim,processed}/
├── notebooks/        # 01_collecte ... 05_clustering
├── src/              # modules Python réutilisables
├── app/              # tableau de bord Streamlit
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
