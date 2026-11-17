# Contribuer

## Branches

Une branche par fonctionnalité, avec l'un des préfixes suivants :

- `data/` : collecte, nettoyage, contrats de données ;
- `spatial/` : graphe routier, temps de trajet, accessibilité ;
- `score/` : score de priorité, sensibilité, clustering ;
- `app/` : carte interactive et tableau de bord.

Exemple : `data/ajout-overpass-ecoles`.

## Commits

Format : `type(portee): description courte`.

Exemples :

- `feat(data): ajoute la collecte OSM`
- `fix(spatial): corrige le rattachement au graphe`
- `docs: precisionne les hypotheses de vitesse`
- `chore: initialise l'arborescence et la CI`

## Pull requests

- PR obligatoire pour toute modification de `main`.
- Au moins **une relecture** d'un autre membre de l'équipe.
- Checks requis : `lint`, `test`, `notebooks`.
- Ne pas pousser directement sur `main`.
- Les notebooks doivent être commités sans sorties.
