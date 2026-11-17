"""Tests de fumée : les modules métier doivent être importables."""

from src import clustering, collecte, graphe, nettoyage, score


def test_imports_modules():
    """Vérifie l'import sans données locales ni accès réseau."""
    modules = (collecte, nettoyage, graphe, score, clustering)
    assert all(module.__name__.startswith("src.") for module in modules)
