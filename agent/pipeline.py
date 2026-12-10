# pipeline.py
# Le chef d'orchestre de l'agent : utilisé À L'IDENTIQUE par l'interface (app.py)
# et par le mode GitHub (main.py).
#
#   1. Chargement du code    : détection du langage, découpage en blocs
#   2. Analyse en cours      : cerveau n°1 (syntaxe + règles + modèle)
#   3. Vérification des tests: exécution dans l'environnement isolé du langage
#   4. Analyse en cours      : cerveau n°2 (vérification, explications, corrections)
#   5. Génération du rapport : fusion en un rapport unique

from agent import fusion
from agent.categories import CATEGORIES
from agent.decoupage import MAX_LIGNES, decouper
from agent.detecteur import analyser_blocs
from agent.executeur import executer_tests, verifier_syntaxe
from agent.langages import LANGAGES, deduire_nom, detecter_langage
from agent.llm_reviewer import analyser_bloc, llm_disponible
from agent.regles import analyser_regles

MAX_APPELS_LLM = 12   # au-delà, les blocs sans constat ne sont pas envoyés au cerveau n°2


class ErreurAnalyse(Exception):
    """Erreur affichable telle quelle au développeur."""


def _texte_tests(tests):
    if tests["statut"] == "non exécuté":
        return f"Tests non exécutés : {tests['message']}"
    return (f"Statut : {tests['statut']} — réussis : {tests['reussis']}, échoués : {tests['echoues']}, "
            f"non exécutés : {tests['non_executes']}\n{tests['sortie'][-2500:]}")


def analyser(code, nom_fichier=None, langage=None, tests=None, executer_les_tests=True,
             tests_deja_executes=None, etape=lambda message: None):
    """Analyse un fichier et retourne le rapport unique (dictionnaire).
    - tests : {nom_fichier: contenu} (facultatif, utilisé par le mode GitHub)
    - tests_deja_executes : résultats fournis de l'extérieur (mode GitHub)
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
        raise ErreurAnalyse("Langage non reconnu. Importez le fichier avec son extension "
                            "(.py, .java, .js, .php, .c, .cpp).")
    nom_fichier = nom_fichier or deduire_nom(langage, code, tests)
    blocs = decouper(code, langage)

    # 2. Cerveau n°1 : syntaxe + règles + modèle entraîné
    etape("Analyse en cours")
    constats = fusion.dedoublonner(analyser_regles(code, langage), analyser_blocs(blocs, langage))
    erreur = verifier_syntaxe(langage, nom_fichier, code)
    if erreur:
        constats.append({"source": "regle", "ligne": erreur["ligne"], "categorie": "syntaxe", "gravite": "Élevé",
                         "titre": "Erreur de syntaxe", "explication": f"{CATEGORIES['syntaxe']['explication']} "
                         f"Message : {erreur['message']}", "correction": CATEGORIES["syntaxe"]["correction"],
                         "extrait": (code.splitlines()[erreur["ligne"] - 1].strip()
                                     if 0 < erreur["ligne"] <= nb_lignes else "")})
    fusion.numeroter(constats)

    # 3. Tests dans l'environnement isolé
    etape("Vérification des tests")
    if tests_deja_executes is not None:
        resultats_tests = tests_deja_executes
    elif tests and executer_les_tests:
        resultats_tests = executer_tests(langage, nom_fichier, code, tests)
    else:
        resultats_tests = {"statut": "non exécuté", "reussis": 0, "echoues": 0, "non_executes": len(tests or {}),
                           "message": "Aucun test fourni." if not tests else "Exécution des tests désactivée.",
                           "sortie": ""}

    # 4. Cerveau n°2 : seulement sur les blocs utiles (ceux qui ont des constats + le premier)
    etape("Analyse en cours")
    reponses = []
    if llm_disponible():
        a_envoyer = [b for i, b in enumerate(blocs)
                     if i == 0 or any(b.debut <= c["ligne"] <= b.fin for c in constats)][:MAX_APPELS_LLM]
        for i, bloc in enumerate(a_envoyer):
            constats_bloc = [c for c in constats if bloc.debut <= c["ligne"] <= bloc.fin]
            reponse = analyser_bloc(LANGAGES[langage].nom, nom_fichier, bloc, constats_bloc,
                                    _texte_tests(resultats_tests) if i == 0 else None)
            if reponse is not None:
                reponse["_ids"] = [c["id"] for c in constats_bloc]
                reponses.append(reponse)

    # 5. Rapport unique
    etape("Génération du rapport")
    return fusion.construire_rapport(nom_fichier, LANGAGES[langage], nb_lignes, constats, reponses,
                                     resultats_tests, analyse_complete=bool(reponses))
