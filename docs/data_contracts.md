# Contrats de données

Squelette à compléter au fur et à mesure de l'implémentation des notebooks.

## Jeu de données final

- **Nom** : `communes_accessibilite`
- **Format** : GeoJSON + CSV
- **Granularité** : commune (zone pilote : Al Hoceima)
- **CRS** : EPSG:32630
- **Clé primaire** : à définir (code commune HCP)

## Champs prévus

| Champ | Type | Définition | Source | Statut |
| --- | --- | --- | --- | --- |
| `code_commune` | string | Identifiant communal | HCP | à définir |
| `temps_ecole_min` | float | Temps jusqu'à l'école la plus proche | OSM + réseau | à définir |
| `temps_sante_min` | float | Temps jusqu'au centre de santé le plus proche | OSM + réseau | à définir |
| `pop_hors_seuil` | int | Population au-delà du seuil d'accès | WorldPop | à définir |
| `score_priorite` | float | Score normalisé entre 0 et 1 | calculé | à définir |
| `profil` | string | Profil issu du K-means | calculé | à définir |

## Contrôles de qualité

- Complétude OSM à renseigner par commune.
- Taux de couverture de la population par les temps de trajet.
- Versions et dates d'extraction des sources dans `docs/sources.md`.
