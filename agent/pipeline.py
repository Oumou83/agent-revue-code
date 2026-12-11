# pipeline.py
# Le chef d'orchestre de l'agent : utilisé À L'IDENTIQUE par l'interface (app.py)
# et par le mode GitHub (main.py).
#
#   1. Chargement du code    : détection du langage, découpage en blocs
#   2. Analyse locale        : règles + classifieur
#   3. Vérification syntaxique locale, sans exécuter le code utilisateur
#   4. Génération du rapport local à partir des constats étayés

from agent import fusion
from agent.categories import CATEGORIES
from agent.contrats import Constat, Rapport
from agent.decoupage import MAX_LIGNES, decouper
from agent.detecteur import analyser_blocs
from agent.langages import LANGAGES, deduire_nom, detecter_langage
from agent.regles import analyser_regles
from agent.syntaxe import verifier_syntaxe


class ErreurAnalyse(Exception):
    """Erreur affichable telle quelle au développeur."""


class LangageNonReconnu(ErreurAnalyse):
    """Le texte ne permet pas d'identifier un langage sans choix utilisateur."""


def analyser(code, nom_fichier=None, langage=None, etape=lambda message: None) -> Rapport:
    """Analyse un fichier localement et retourne son rapport structuré.
    - etape : fonction appelée avec le nom de chaque étape (pour l'affichage de la progression)"""
    # 1. Chargement du code
    etape("Chargement du code")
    code = (code or "").replace("\r\n", "\n")
    if not code.strip():
        raise ErreurAnalyse("Le code est vide.")
    nb_lignes = len(code.splitlines())
    if nb_lignes > MAX_LIGNES:
        raise ErreurAnalyse(f"Le fichier contient {nb_lignes} lignes : la limite est de {MAX_LIGNES} lignes "
                            "par analyse. Découpez-le en plusieurs fichiers.")
    langage = langage or detecter_langage(code, nom_fichier)
    if langage not in LANGAGES:
        raise LangageNonReconnu(
            "Le langage ne peut pas être déterminé avec certitude. Sélectionnez-le manuellement "
            "pour lancer l'analyse.")
    nom_fichier = nom_fichier or deduire_nom(langage, code)
    blocs = decouper(code, langage)

    # 2. Cerveau n°1 : règles + modèle entraîné
    etape("Analyse en cours")
    constats: list[Constat] = fusion.dedoublonner(
        analyser_regles(code, langage), analyser_blocs(blocs, langage))

    # 3. Vérification syntaxique locale, uniquement avec des outils de parsing non exécutants.
    etape("Vérification de la syntaxe")
    erreur = verifier_syntaxe(langage, nom_fichier, code)
    notes_validation = []
    if erreur and erreur.get("type") == "validation_incomplete":
        notes_validation.append({
            "message": erreur["message"],
            "correction": erreur.get("correction"),
            "correction_note": erreur.get("correction_note", ""),
        })
    elif erreur:
        constats.append({
            "source": "regle",
            "ligne": erreur["ligne"],
            "categorie": "syntaxe",
            "gravite": "Élevé",
            "titre": "Erreur de syntaxe",
            "explication": f"{CATEGORIES['syntaxe']['explication']} Message : {erreur['message']}",
            "correction": CATEGORIES["syntaxe"]["correction"],
            "extrait": (code.splitlines()[erreur["ligne"] - 1].strip()
                        if 0 < erreur["ligne"] <= nb_lignes else ""),
        })
    fusion.numeroter(constats)

    # 4. Le rapport repose uniquement sur les moteurs locaux effectivement appelés.
    etape("Génération du rapport")
    rapport = fusion.construire_rapport(
        nom_fichier, LANGAGES[langage], nb_lignes, constats, analyse_complete=True,
        code_source=code)
    if notes_validation:
        rapport["notes_validation"] = notes_validation
        rapport["resume"] = (
            "Les contrôles statiques n'ont relevé aucun constat confirmé. "
            "La compilation n'a pas pu être vérifiée complètement dans ce contexte isolé."
            if not rapport["problemes"] else rapport["resume"]
        )
        if not rapport["problemes"]:
            rapport["verdict"] = "Validation à compléter"
    return rapport
