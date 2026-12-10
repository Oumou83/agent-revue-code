# fusion.py
# Regroupe, compare et harmonise les résultats des deux cerveaux pour produire
# UN SEUL rapport. Le développeur ne voit jamais quel cerveau a trouvé quel problème.

from datetime import datetime

from agent.categories import RANG_GRAVITE
from agent.contrats import Constat, Optimisation, Probleme, Rapport


def dedoublonner(constats_regles: list[Constat],
                 constats_modele: list[Constat]) -> list[Constat]:
    """Les règles sont plus précises (ligne exacte) : si le modèle signale la même catégorie
    dans le même bloc qu'une règle, on garde seulement le constat de la règle."""
    gardes = list(constats_regles)
    for c in constats_modele:
        debut, fin = c["bloc"]
        doublon = any(r["categorie"] == c["categorie"] and debut <= r["ligne"] <= fin for r in constats_regles)
        if not doublon:
            gardes.append(c)
    return gardes


def numeroter(constats: list[Constat]) -> list[Constat]:
    for i, c in enumerate(constats, start=1):
        c["id"] = f"C{i}"
    return constats


def appliquer_verifications(constats: list[Constat]) -> list[Probleme]:
    """Convertit uniquement les constats étayés en problèmes présentés au développeur."""
    problemes: list[Probleme] = []
    for constat in constats:
        probleme = constat["explication"]
        solution = constat["correction"]
        problemes.append({
            "ligne": constat["ligne"],
            "categorie": constat["categorie"],
            "gravite": constat["gravite"],
            "titre": constat["titre"],
            "explication": probleme,
            "extrait": constat["extrait"],
            "probleme": probleme,
            "cause": "",
            "risque": "",
            "partie": "",
            "solution": solution,
            "conseil": solution,
            "correction": "",
        })

    problemes.sort(key=lambda p: (RANG_GRAVITE.get(p["gravite"], 9), p["ligne"]))
    return problemes


def verdict(problemes):
    gravites = {p["gravite"] for p in problemes}
    if "Critique" in gravites or "Élevé" in gravites:
        return "Corrections nécessaires"
    if "Moyen" in gravites:
        return "Améliorations recommandées"
    return "Prêt à être intégré"


def resume_general(problemes: list[Probleme]) -> str:
    if problemes:
        return "Des points à corriger ont été relevés dans le code."
    return "Aucun problème n'a été détecté par les contrôles exécutés."


def construire_rapport(nom_fichier: str, langage, nb_lignes: int, constats: list[Constat],
                       analyse_complete: bool) -> Rapport:
    problemes = appliquer_verifications(constats)
    optimisations: list[Optimisation] = []
    rapport: Rapport = {
        "date": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "nom_fichier": nom_fichier,
        "langage": langage.nom,
        "code_langage": langage.code,
        "nb_lignes": nb_lignes,
        "problemes": problemes,
        "optimisations": optimisations,
        "resume": resume_general(problemes),
        "verdict": verdict(problemes),
        "analyse_complete": analyse_complete,
    }
    return rapport
