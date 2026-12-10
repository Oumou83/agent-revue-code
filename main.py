# main.py
# Mode GitHub : lancé automatiquement par GitHub Actions à chaque pull request.
# Il analyse chaque fichier de code modifié avec LE MÊME pipeline que l'interface,
# puis publie UN SEUL commentaire de revue sur la pull request.

import os
import re

from agent.executeur import _lire_resultats
from agent.github_client import publier_commentaire, recuperer_fichiers_modifies
from agent.langages import langage_depuis_nom
from agent.pipeline import ErreurAnalyse, analyser
from agent.rapport_texte import en_markdown

TAILLE_MAX_COMMENTAIRE = 60000          # limite GitHub : 65 536 caractères
MOTIF_FICHIER_TEST = re.compile(r"(^|/)(test_[^/]*|[^/]*_test\.\w+|[^/]*\.test\.\w+|[^/]*Test\.(java|php))$")


def resultats_pytest():
    """Résultats de pytest lancés par le workflow (fichier resultats_tests.txt)."""
    if not os.path.exists("resultats_tests.txt"):
        return None
    with open("resultats_tests.txt", encoding="utf-8", errors="ignore") as f:
        sortie = f.read()[-6000:]
    if "no tests ran" in sortie or "collected 0 items" in sortie:
        return {"statut": "non exécuté", "reussis": 0, "echoues": 0, "non_executes": 0,
                "message": "Aucun test trouvé dans le dépôt.", "sortie": sortie}
    reussis, echoues, ignores = _lire_resultats("python", 0 if " passed" in sortie else 1, sortie)
    statut = "réussi" if echoues == 0 and reussis > 0 else "échoué"
    return {"statut": statut, "reussis": reussis, "echoues": echoues, "non_executes": ignores,
            "message": "Tests exécutés par GitHub Actions.", "sortie": sortie}


def main():
    depot = os.environ["GITHUB_REPOSITORY"]
    numero_pr = os.environ["PR_NUMBER"]
    print(f"Analyse de la pull request n°{numero_pr} du dépôt {depot}...")

    fichiers = recuperer_fichiers_modifies(depot, numero_pr)
    a_analyser = [f["filename"] for f in fichiers
                  if f.get("status") != "removed" and langage_depuis_nom(f["filename"])
                  and not MOTIF_FICHIER_TEST.search(f["filename"]) and os.path.exists(f["filename"])]

    if not a_analyser:
        publier_commentaire(depot, numero_pr, "## Revue automatique\n\nAucun fichier de code à analyser.")
        return

    tests_python = resultats_pytest()
    sections, verdicts = [], []
    for chemin in a_analyser:
        print(f"  - {chemin}")
        with open(chemin, encoding="utf-8", errors="replace") as f:
            code = f.read()
        langage = langage_depuis_nom(chemin)
        tests = tests_python if (langage == "python" and tests_python) else {
            "statut": "non exécuté", "reussis": 0, "echoues": 0, "non_executes": 0,
            "message": "Tests de ce langage exécutables depuis l'interface (environnements isolés).", "sortie": ""}
        try:
            rapport = analyser(code, nom_fichier=os.path.basename(chemin), langage=langage,
                               tests_deja_executes=tests)
            rapport["nom_fichier"] = chemin
            verdicts.append(rapport["verdict"])
            sections.append(en_markdown(rapport, titre_niveau="###"))
        except ErreurAnalyse as erreur:
            sections.append(f"### {chemin}\n\nAnalyse impossible : {erreur}")

    global_verdict = ("Corrections nécessaires" if "Corrections nécessaires" in verdicts else
                      "Améliorations recommandées" if "Améliorations recommandées" in verdicts else
                      "Prêt à être intégré")
    commentaire = (f"## Revue automatique de la pull request\n\n**Verdict global : {global_verdict}** "
                   f"({len(a_analyser)} fichier(s) analysé(s))\n\n" + "\n\n---\n\n".join(sections))
    if len(commentaire) > TAILLE_MAX_COMMENTAIRE:
        commentaire = commentaire[:TAILLE_MAX_COMMENTAIRE] + "\n\n_(rapport tronqué : trop long pour un commentaire)_"
    publier_commentaire(depot, numero_pr, commentaire)
    print("Commentaire publié avec succès.")


if __name__ == "__main__":
    main()
