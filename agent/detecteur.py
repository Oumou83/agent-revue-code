# detecteur.py
# Cerveau n°1 — partie B : notre modèle d'apprentissage automatique.
# Pour chaque bloc de code, il prédit la catégorie de vulnérabilité (ou « aucune »).
# Il complète les règles : il repère des formes de failles que les règles ne connaissent pas.

import os
import re
import warnings

import joblib
import sklearn
from sklearn.exceptions import InconsistentVersionWarning

from agent.categories import CATEGORIES, preparer_texte
from agent.contrats import Constat

CHEMIN_MODELE = os.path.join(os.path.dirname(__file__), "..", "modele", "detecteur_failles.joblib")
SEUIL_CONFIANCE = 0.60   # en dessous, le modèle n'est pas assez sûr : on ne signale rien
VERSIONS_MODELE_COMPATIBLES = {("1.9.1", "1.10.0")}

_cache = {}


def charger_modele():
    """Charge une fois le modèle et accepte uniquement les versions vérifiées."""
    if "modele" not in _cache:
        if not os.path.exists(CHEMIN_MODELE):
            paquet = None
        elif sklearn.__version__ == "1.10.0":
            # Cette seule transition a été vérifiée sur le modèle du dépôt.
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", InconsistentVersionWarning)
                paquet = joblib.load(CHEMIN_MODELE)
        else:
            paquet = joblib.load(CHEMIN_MODELE)
        if paquet is not None:
            version_modele = paquet.get("sklearn") if isinstance(paquet, dict) else None
            versions = (version_modele, sklearn.__version__)
            if version_modele != sklearn.__version__ and versions not in VERSIONS_MODELE_COMPATIBLES:
                version_affichee = version_modele or "inconnue"
                raise RuntimeError(
                    f"Le modèle a été sérialisé avec scikit-learn {version_affichee}, "
                    f"mais l'environnement utilise {sklearn.__version__}. "
                    "Cette combinaison n'a pas été vérifiée. Utilisez la version épinglée "
                    "dans requirements.txt.")
        _cache["modele"] = paquet
    return _cache["modele"]


def _ligne_probable(bloc, categorie):
    """Cherche dans le bloc la ligne la plus probablement concernée par la catégorie prédite."""
    indices = CATEGORIES.get(categorie, {}).get("indices", [])
    import_ = re.compile(r"^\s*(import|from|#include|using|require|package)\b")
    for i, ligne in enumerate(bloc.texte.splitlines()):
        if not ligne.strip() or import_.match(ligne):
            continue
        for motif in indices:
            correspondance = re.search(motif, ligne)
            if correspondance:
                return bloc.debut + i, ligne.strip(), correspondance.group(0)
    return None, "", ""


def analyser_blocs(blocs, langage) -> list[Constat]:
    """Retourne les constats du modèle (un au maximum par bloc)."""
    paquet = charger_modele()
    if paquet is None:
        return []
    modele = paquet["pipeline"]
    # Le dataset ne contient pas de C pur : le C utilise les connaissances apprises sur le C++
    langage_modele = "cpp" if langage == "c" else langage
    textes = [preparer_texte(b.texte, langage_modele) for b in blocs]
    probabilites = modele.predict_proba(textes)
    classes = list(modele.classes_)

    constats = []
    for bloc, probas in zip(blocs, probabilites):
        indice = int(probas.argmax())
        categorie, confiance = classes[indice], float(probas[indice])
        if categorie == "aucune" or confiance < SEUIL_CONFIANCE or categorie not in CATEGORIES:
            continue
        ligne, extrait, partie = _ligne_probable(bloc, categorie)
        constats.append({
            "source": "modele",
            "ligne": ligne,
            "categorie": categorie,
            "gravite": CATEGORIES[categorie]["gravite"],
            "titre": CATEGORIES[categorie]["libelle"],
            "explication": CATEGORIES[categorie]["explication"],
            "correction": CATEGORIES[categorie]["correction"],
            "extrait": extrait[:200],
            "partie_problematique": partie,
            "bloc": (bloc.debut, bloc.fin),
            "confiance": round(confiance, 3),   # usage interne uniquement (jamais affiché)
        })
    return constats
